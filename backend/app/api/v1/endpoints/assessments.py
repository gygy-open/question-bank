"""教学闭环 API:名册 / 任务(评测与投放)/ 录分 / 统计 / 错题本 / 个人学情。

路由与 `/api/v1/compositions` 同构,不再挂在 `/subjects/{subject_id}` 下:
- 空间级资源(学生、班级、评测、投放列表 / 新建)用 `?owner=me|team:{id}` 指定空间(默认 me);
- 实体级资源按 id 访问,由 capability 按实体归属空间判权(不可见统一 404)。
业务逻辑全部经 capability 入口,端点只做请求收敛与响应投影。
"""

from datetime import datetime
from typing import Any, List, Optional, Tuple

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse

from app import capabilities, models
from app.api import deps
from app.capabilities import assessments as assessment_caps
from app.core.api_errors import ApiError, ErrorCode
from app.models.composition import OwnerType
from app.schemas.assessment import (
    AssessmentCreateRequest,
    AssessmentDetail,
    AssessmentRead,
    AssignmentPreview,
    AttemptGradeResult,
    AttendanceRead,
    AttendanceUpdateRequest,
    ClassroomCreateRequest,
    ClassroomRead,
    ClassroomStudentsAddRequest,
    ClassroomUpdateRequest,
    GradeAppendRequest,
    GradebookRead,
    GradingItemRead,
    ItemKnowledgePointsRequest,
    ItemStatisticsRead,
    KnowledgePointStatisticsRead,
    RemedialCompositionRequest,
    RemedialCompositionResult,
    ScoreImportPreview,
    ScoreImportResult,
    SessionCreateRequest,
    SessionDetail,
    SessionRead,
    SessionSettingsUpdateRequest,
    StudentBatchCreateRequest,
    StudentBatchResult,
    StudentCreateRequest,
    StudentLearningProfile,
    StudentMistakePage,
    StudentMistakeRead,
    StudentMistakeUpdateRequest,
    StudentPage,
    StudentRead,
    StudentUpdateRequest,
)

router = APIRouter()

MAX_IMPORT_SIZE = 5 * 1024 * 1024  # 5 MB


# region 公共辅助

def _parse_owner(owner: str, current_user: models.User) -> Tuple[OwnerType, int]:
    """解析 owner 参数:'me'(默认,个人空间)| 'team:{id}'(团队空间)。"""
    raw = (owner or "me").strip()
    if raw == "me":
        return OwnerType.USER, current_user.id
    if raw.startswith("team:"):
        try:
            return OwnerType.TEAM, int(raw.split(":", 1)[1])
        except ValueError as exc:
            raise ApiError(
                400, ErrorCode.VALIDATION_FAILED, "Invalid team owner parameter"
            ) from exc
    raise ApiError(400, ErrorCode.VALIDATION_FAILED, "owner must be 'me' or 'team:{id}'")


def _ctx(db: Any, current_user: models.User) -> Any:
    return deps.api_context(db, current_user)


async def _read_import_file(file: UploadFile) -> bytes:
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="仅支持 .xlsx 格式的文件")
    content = await file.read()
    if len(content) > MAX_IMPORT_SIZE:
        raise HTTPException(status_code=400, detail="文件过大，请确保文件小于 5MB")
    return content

# endregion


# region 学生名册

@router.post("/students", response_model=StudentRead, status_code=status.HTTP_201_CREATED)
async def create_student(
    payload: StudentCreateRequest,
    db: deps.SessionDep,
    owner: str = Query("me"),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_type, owner_id = _parse_owner(owner, current_user)
    return await capabilities.run(
        "assessment.create_student",
        _ctx(db, current_user),
        assessment_caps.StudentCreateInput(
            owner_type=owner_type,
            owner_id=owner_id,
            student_no=payload.student_no,
            name=payload.name,
            user_id=payload.user_id,
        ),
    )


@router.post(
    "/students/batch", response_model=StudentBatchResult, status_code=status.HTTP_201_CREATED
)
async def create_students_batch(
    payload: StudentBatchCreateRequest,
    db: deps.SessionDep,
    owner: str = Query("me"),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_type, owner_id = _parse_owner(owner, current_user)
    return await capabilities.run(
        "assessment.create_students_batch",
        _ctx(db, current_user),
        assessment_caps.StudentBatchCreateInput(
            owner_type=owner_type,
            owner_id=owner_id,
            students=[
                assessment_caps.StudentBatchRow(student_no=s.student_no, name=s.name)
                for s in payload.students
            ],
            classroom_id=payload.classroom_id,
        ),
    )


@router.get("/students", response_model=StudentPage)
async def list_students(
    db: deps.SessionDep,
    owner: str = Query("me"),
    keyword: Optional[str] = None,
    classroom_id: Optional[int] = Query(default=None),
    unassigned: bool = Query(default=False),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_type, owner_id = _parse_owner(owner, current_user)
    return await capabilities.run(
        "assessment.list_students",
        _ctx(db, current_user),
        assessment_caps.StudentListInput(
            owner_type=owner_type,
            owner_id=owner_id,
            keyword=keyword,
            classroom_id=classroom_id,
            unassigned=unassigned,
            page=page,
            page_size=page_size,
        ),
    )


@router.patch("/students/{student_id}", response_model=StudentRead)
async def update_student(
    student_id: int,
    payload: StudentUpdateRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.update_student",
        _ctx(db, current_user),
        assessment_caps.StudentUpdateInput(
            student_id=student_id, student_no=payload.student_no, name=payload.name
        ),
    )


@router.delete("/students/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_student(
    student_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await capabilities.run(
        "assessment.delete_student",
        _ctx(db, current_user),
        assessment_caps.StudentRefInput(student_id=student_id),
    )

# endregion


# region 班级名册

@router.post("/classrooms", response_model=ClassroomRead, status_code=status.HTTP_201_CREATED)
async def create_classroom(
    payload: ClassroomCreateRequest,
    db: deps.SessionDep,
    owner: str = Query("me"),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_type, owner_id = _parse_owner(owner, current_user)
    return await capabilities.run(
        "assessment.create_classroom",
        _ctx(db, current_user),
        assessment_caps.ClassroomCreateInput(
            owner_type=owner_type, owner_id=owner_id, name=payload.name
        ),
    )


@router.get("/classrooms", response_model=List[ClassroomRead])
async def list_classrooms(
    db: deps.SessionDep,
    owner: str = Query("me"),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_type, owner_id = _parse_owner(owner, current_user)
    return await capabilities.run(
        "assessment.list_classrooms",
        _ctx(db, current_user),
        assessment_caps.ClassroomListInput(owner_type=owner_type, owner_id=owner_id),
    )


@router.get("/classrooms/{classroom_id}/students", response_model=List[StudentRead])
async def list_classroom_students(
    classroom_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.list_classroom_students",
        _ctx(db, current_user),
        assessment_caps.ClassroomRefInput(classroom_id=classroom_id),
    )


@router.patch("/classrooms/{classroom_id}", response_model=ClassroomRead)
async def update_classroom(
    classroom_id: int,
    payload: ClassroomUpdateRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.update_classroom",
        _ctx(db, current_user),
        assessment_caps.ClassroomUpdateInput(classroom_id=classroom_id, name=payload.name),
    )


@router.delete("/classrooms/{classroom_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_classroom(
    classroom_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await capabilities.run(
        "assessment.delete_classroom",
        _ctx(db, current_user),
        assessment_caps.ClassroomRefInput(classroom_id=classroom_id),
    )


@router.post("/classrooms/{classroom_id}/students", response_model=ClassroomRead)
async def add_classroom_students(
    classroom_id: int,
    payload: ClassroomStudentsAddRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.add_classroom_students",
        _ctx(db, current_user),
        assessment_caps.ClassroomStudentsAddInput(
            classroom_id=classroom_id, student_ids=payload.student_ids
        ),
    )


@router.delete(
    "/classrooms/{classroom_id}/students/{student_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def remove_classroom_student(
    classroom_id: int,
    student_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await capabilities.run(
        "assessment.remove_classroom_student",
        _ctx(db, current_user),
        assessment_caps.ClassroomStudentRemoveInput(
            classroom_id=classroom_id, student_id=student_id
        ),
    )

# endregion


# region 学生错题本 / 个人学情 / 个人巩固卷

@router.get("/students/{student_id}/mistakes", response_model=StudentMistakePage)
async def list_student_mistakes(
    student_id: int,
    db: deps.SessionDep,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    subject_id: Optional[int] = Query(default=None),
    knowledge_point_id: Optional[int] = Query(default=None),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.list_student_mistakes",
        _ctx(db, current_user),
        assessment_caps.StudentMistakesListInput(
            student_id=student_id,
            status=status_filter,
            subject_id=subject_id,
            knowledge_point_id=knowledge_point_id,
        ),
    )


@router.patch(
    "/students/{student_id}/mistakes/{mistake_id}", response_model=StudentMistakeRead
)
async def update_student_mistake(
    student_id: int,
    mistake_id: int,
    payload: StudentMistakeUpdateRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.update_student_mistake",
        _ctx(db, current_user),
        assessment_caps.StudentMistakeUpdateInput(
            student_id=student_id,
            mistake_id=mistake_id,
            status=payload.status,
            notes=payload.notes,
            notes_provided="notes" in payload.model_fields_set,
        ),
    )


@router.get("/students/{student_id}/learning-profile", response_model=StudentLearningProfile)
async def get_student_learning_profile(
    student_id: int,
    db: deps.SessionDep,
    subject_id: Optional[int] = Query(default=None),
    purpose: Optional[str] = Query(default=None, pattern="^(exam|homework)$"),
    date_from: Optional[datetime] = Query(default=None, alias="from"),
    date_to: Optional[datetime] = Query(default=None, alias="to"),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.student_learning_profile",
        _ctx(db, current_user),
        assessment_caps.StudentLearningProfileInput(
            student_id=student_id,
            subject_id=subject_id,
            purpose=purpose,
            date_from=date_from,
            date_to=date_to,
        ),
    )


@router.post(
    "/students/{student_id}/remedial-composition",
    response_model=RemedialCompositionResult,
    status_code=status.HTTP_201_CREATED,
)
async def generate_student_remedial_composition(
    student_id: int,
    payload: RemedialCompositionRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.generate_remedial_composition",
        _ctx(db, current_user),
        assessment_caps.RemedialCompositionInput(
            student_id=student_id,
            title=payload.title,
            max_questions=payload.max_questions,
            score_rate_threshold=payload.score_rate_threshold,
            knowledge_point_ids=payload.knowledge_point_ids,
            include_variants=payload.include_variants,
            include_originals=payload.include_originals,
        ),
    )

# endregion


# region 评测(布置 / 再布置 / 列表 / 详情)

@router.get("/assessments/assignment-preview", response_model=AssignmentPreview)
async def preview_assignment(
    db: deps.SessionDep,
    composition_version_id: int = Query(...),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.preview_assignment",
        _ctx(db, current_user),
        assessment_caps.AssignmentPreviewInput(composition_version_id=composition_version_id),
    )


@router.get("/assessments", response_model=List[AssessmentRead])
async def list_assessments(
    db: deps.SessionDep,
    owner: str = Query("me"),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_type, owner_id = _parse_owner(owner, current_user)
    return await capabilities.run(
        "assessment.list_assessments",
        _ctx(db, current_user),
        assessment_caps.AssessmentListInput(
            owner_type=owner_type, owner_id=owner_id, status=status_filter
        ),
    )


@router.post("/assessments", response_model=SessionDetail, status_code=status.HTTP_201_CREATED)
async def create_assessment(
    payload: AssessmentCreateRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_type, owner_id = _parse_owner(payload.owner, current_user)
    return await capabilities.run(
        "assessment.create_assessment",
        _ctx(db, current_user),
        assessment_caps.AssessmentCreateInput(
            owner_type=owner_type,
            owner_id=owner_id,
            title=payload.title,
            composition_version_id=payload.composition_version_id,
            question_labels=payload.question_labels,
            knowledge_point_ids=payload.knowledge_point_ids,
            purpose=payload.purpose,
            classroom_ids=payload.classroom_ids,
            student_ids=payload.student_ids,
            session_name=payload.session_name,
            settings=payload.settings,
        ),
    )


@router.get("/assessments/{assessment_id}", response_model=AssessmentDetail)
async def get_assessment(
    assessment_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.get_assessment",
        _ctx(db, current_user),
        assessment_caps.AssessmentRefInput(assessment_id=assessment_id),
    )


@router.post(
    "/assessments/{assessment_id}/sessions",
    response_model=SessionDetail,
    status_code=status.HTTP_201_CREATED,
)
async def create_assessment_session(
    assessment_id: int,
    payload: SessionCreateRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.create_session",
        _ctx(db, current_user),
        assessment_caps.SessionCreateInput(
            assessment_id=assessment_id,
            purpose=payload.purpose,
            classroom_ids=payload.classroom_ids,
            student_ids=payload.student_ids,
            session_name=payload.session_name,
            settings=payload.settings,
        ),
    )

# endregion


# region 投放 session

@router.get("/assessment-sessions", response_model=List[SessionRead])
async def list_assessment_sessions(
    db: deps.SessionDep,
    owner: str = Query("me"),
    grading_status: Optional[str] = Query(default=None),
    assessment_id: Optional[int] = Query(default=None),
    purpose: Optional[str] = Query(default=None, pattern="^(exam|homework)$"),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_type, owner_id = _parse_owner(owner, current_user)
    return await capabilities.run(
        "assessment.list_sessions",
        _ctx(db, current_user),
        assessment_caps.SessionListInput(
            owner_type=owner_type,
            owner_id=owner_id,
            grading_status=grading_status,
            assessment_id=assessment_id,
            purpose=purpose,
        ),
    )


@router.get("/assessment-sessions/{session_id}", response_model=SessionDetail)
async def get_assessment_session(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.get_session",
        _ctx(db, current_user),
        assessment_caps.SessionRefInput(session_id=session_id),
    )


@router.patch("/assessment-sessions/{session_id}/settings", response_model=SessionDetail)
async def update_session_settings(
    session_id: int,
    payload: SessionSettingsUpdateRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.update_session_settings",
        _ctx(db, current_user),
        assessment_caps.SessionSettingsUpdateInput(
            session_id=session_id, settings=payload.settings
        ),
    )


@router.put(
    "/assessment-sessions/{session_id}/knowledge-points", status_code=status.HTTP_204_NO_CONTENT
)
async def set_item_knowledge_points(
    session_id: int,
    payload: ItemKnowledgePointsRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await capabilities.run(
        "assessment.set_item_knowledge_points",
        _ctx(db, current_user),
        assessment_caps.ItemKnowledgePointsInput(
            session_id=session_id,
            item_ids=payload.item_ids,
            knowledge_point_ids=payload.knowledge_point_ids,
        ),
    )


@router.post("/assessment-sessions/{session_id}/grading/start", response_model=SessionDetail)
async def start_grading(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.start_grading",
        _ctx(db, current_user),
        assessment_caps.SessionRefInput(session_id=session_id),
    )


@router.post("/assessment-sessions/{session_id}/grading/finalize", response_model=SessionDetail)
async def finalize_grading(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.finalize_grading",
        _ctx(db, current_user),
        assessment_caps.SessionRefInput(session_id=session_id),
    )


@router.post("/assessment-sessions/{session_id}/grading/reopen", response_model=SessionDetail)
async def reopen_grading(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.reopen_grading",
        _ctx(db, current_user),
        assessment_caps.SessionRefInput(session_id=session_id),
    )


@router.get("/assessment-sessions/{session_id}/gradebook", response_model=GradebookRead)
async def get_gradebook(
    session_id: int,
    db: deps.SessionDep,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    group_label: Optional[str] = Query(default=None),
    ungrouped: bool = Query(default=False),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.get_gradebook",
        _ctx(db, current_user),
        assessment_caps.GradebookInput(
            session_id=session_id,
            page=page,
            page_size=page_size,
            group_label=group_label,
            ungrouped=ungrouped,
        ),
    )


@router.get(
    "/assessment-sessions/{session_id}/item-statistics", response_model=ItemStatisticsRead
)
async def get_item_statistics(
    session_id: int,
    db: deps.SessionDep,
    group_label: Optional[str] = Query(default=None),
    ungrouped: bool = Query(default=False),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.item_statistics",
        _ctx(db, current_user),
        assessment_caps.GroupFilterInput(
            session_id=session_id, group_label=group_label, ungrouped=ungrouped
        ),
    )


@router.get(
    "/assessment-sessions/{session_id}/knowledge-point-statistics",
    response_model=KnowledgePointStatisticsRead,
)
async def get_knowledge_point_statistics(
    session_id: int,
    db: deps.SessionDep,
    group_label: Optional[str] = Query(default=None),
    ungrouped: bool = Query(default=False),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.knowledge_point_statistics",
        _ctx(db, current_user),
        assessment_caps.GroupFilterInput(
            session_id=session_id, group_label=group_label, ungrouped=ungrouped
        ),
    )


@router.post(
    "/assessment-sessions/{session_id}/remedial-composition",
    response_model=RemedialCompositionResult,
    status_code=status.HTTP_201_CREATED,
)
async def generate_session_remedial_composition(
    session_id: int,
    payload: RemedialCompositionRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.generate_remedial_composition",
        _ctx(db, current_user),
        assessment_caps.RemedialCompositionInput(
            session_id=session_id,
            group_label=payload.group_label,
            ungrouped=payload.ungrouped,
            title=payload.title,
            max_questions=payload.max_questions,
            score_rate_threshold=payload.score_rate_threshold,
            knowledge_point_ids=payload.knowledge_point_ids,
            include_variants=payload.include_variants,
            include_originals=payload.include_originals,
        ),
    )

# endregion


# region 录分与成绩册 Excel

@router.patch("/assessment-participations/{participation_id}/attendance", response_model=AttendanceRead)
async def set_attendance(
    participation_id: int,
    payload: AttendanceUpdateRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    """标记出席 / 缺席 / 请假;缺席与请假的学生不需要录分,也不计入统计。"""
    return await capabilities.run(
        "assessment.set_attendance",
        _ctx(db, current_user),
        assessment_caps.AttendanceUpdateInput(
            participation_id=participation_id, attendance_status=payload.attendance_status
        ),
    )


@router.get("/assessment-sessions/{session_id}/grading-items", response_model=List[GradingItemRead])
async def get_grading_items(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    """批改用的完整题目(含答案与解析),需要录分权限。"""
    return await capabilities.run(
        "assessment.grading_items",
        _ctx(db, current_user),
        assessment_caps.SessionRefInput(session_id=session_id),
    )


@router.patch("/assessment-attempts/{attempt_id}/grades", response_model=AttemptGradeResult)
async def append_grades(
    attempt_id: int,
    payload: GradeAppendRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "assessment.append_grades",
        _ctx(db, current_user),
        assessment_caps.GradeAppendInput(
            attempt_id=attempt_id,
            expected_revision=payload.expected_revision,
            batch_id=payload.batch_id,
            items=[item.model_dump() for item in payload.items],
        ),
    )


@router.get("/assessment-sessions/{session_id}/gradebook.xlsx")
async def export_gradebook(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    content: bytes = await capabilities.run(
        "assessment.export_gradebook",
        _ctx(db, current_user),
        assessment_caps.ExportGradebookInput(session_id=session_id),
    )
    return StreamingResponse(
        iter([content]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="gradebook_session_{session_id}.xlsx"'
        },
    )


@router.post(
    "/assessment-sessions/{session_id}/grade-imports/preview",
    response_model=ScoreImportPreview,
)
async def preview_grade_import(
    session_id: int,
    db: deps.SessionDep,
    file: UploadFile = File(...),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    content = await _read_import_file(file)
    return await capabilities.run(
        "assessment.preview_grade_import",
        _ctx(db, current_user),
        assessment_caps.PreviewGradeImportInput(session_id=session_id, file_bytes=content),
    )


@router.post(
    "/assessment-sessions/{session_id}/grade-imports/apply",
    response_model=ScoreImportResult,
)
async def apply_grade_import(
    session_id: int,
    db: deps.SessionDep,
    file: UploadFile = File(...),
    batch_id: Optional[str] = Form(default=None),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    content = await _read_import_file(file)
    return await capabilities.run(
        "assessment.apply_grade_import",
        _ctx(db, current_user),
        assessment_caps.ApplyGradeImportInput(
            session_id=session_id, file_bytes=content, batch_id=batch_id
        ),
    )

# endregion
