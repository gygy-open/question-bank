"""名册 API:学生与班级。

- 列表 / 新建用 `?owner=me|team:{id}` 指定空间(默认 me);
- 实体按 id 访问,由 capability 按实体归属空间判权(不可见统一 404)。
"""

from typing import Any, List, Optional, Tuple

from fastapi import APIRouter, Depends, Query, status

from app import capabilities, models
from app.api import deps
from app.capabilities import assessments as assessment_caps
from app.core.api_errors import ApiError, ErrorCode
from app.models.composition import OwnerType
from app.schemas.assessment import (
    ClassroomCreateRequest,
    ClassroomRead,
    ClassroomStudentsAddRequest,
    ClassroomUpdateRequest,
    StudentBatchCreateRequest,
    StudentBatchResult,
    StudentCreateRequest,
    StudentPage,
    StudentRead,
    StudentUpdateRequest,
)

router = APIRouter()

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

# endregion


# region 评测(布置 / 再布置 / 列表 / 详情)

# endregion


# region 投放 session

# endregion


# region 录分与成绩册 Excel

# endregion
