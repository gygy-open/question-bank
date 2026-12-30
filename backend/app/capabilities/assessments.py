"""教学闭环(名册 / 评测任务 / 成绩 / 学情)能力 —— API、AI 工具共用的唯一业务入口。

归属与判权(docs/specs/teaching-loop.md §4):资源归属个人或团队空间(owner_type + owner_id),与题库权限无关。
全部能力 `authz = Authz.CUSTOM`,由 `assessment_authz.require_owner_access` 判权:
- VIEW:查看名册、任务、成绩册、统计、错题本、个人学情,以及生成巩固卷草稿;
- EDIT:录分 / 导分 / 开始与定稿批改 / 改错题状态;
- MANAGE:建学生 / 班级、维护成员、布置与再布置任务、改任务设置。

三段式 `load → authorize → execute`:
- 空间级能力(列表 / 新建):入参携带 owner_type + owner_id(缺省为操作人个人空间);
- 实体级能力:`load` 仅按 id 定位实体,`authorize` 按实体自身归属判权
  (完全不可见统一 404 防枚举),`execute` 再按同一 owner 做 scoped 查询。
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from app.crud import crud_assessment
from app.models.assessment import Assessment, AssessmentSession, AttendanceStatus, Classroom, GradingStatus, OwnerRef, Student
from app.models.composition import OwnerType
from app.schemas.assessment import AssessmentSessionSettingsPatch
from app.services import (
    assessment_authz,
    assessment_service,
    assessment_statistics,
    capture_batch_service,
    grading_service,
    learning_service,
    remedial_service,
    roster_service,
    composition_authz,
    recognition_service,
)
from app.services.assessment_authz import AssessmentAccess

from .base import Authz, Capability, Scope
from .context import ExecutionContext
from .errors import Invalid, NotFound
from .registry import register

PurposeLiteral = Literal["exam", "homework"]


# region 输入模型

class OwnerScopedInput(BaseModel):
    """空间级入参:owner_type + owner_id;owner_id 缺省为操作人本人(个人空间)。"""

    owner_type: OwnerType = OwnerType.USER
    owner_id: Optional[int] = None

    def owner(self, ctx: ExecutionContext) -> OwnerRef:
        return OwnerRef(
            owner_type=self.owner_type.value,
            owner_id=self.owner_id if self.owner_id is not None else ctx.actor.id,
        )


class StudentCreateInput(OwnerScopedInput):
    student_no: str
    name: str
    user_id: Optional[int] = None


class StudentBatchRow(BaseModel):
    student_no: str
    name: str


class StudentBatchCreateInput(OwnerScopedInput):
    students: List[StudentBatchRow] = Field(default_factory=list)
    classroom_id: Optional[int] = None


class StudentListInput(OwnerScopedInput):
    keyword: Optional[str] = None
    classroom_id: Optional[int] = None
    unassigned: bool = False
    page: int = 1
    page_size: int = 50


class ClassroomCreateInput(OwnerScopedInput):
    name: str


class ClassroomListInput(OwnerScopedInput):
    pass


class ClassroomRefInput(BaseModel):
    classroom_id: int


class ClassroomUpdateInput(ClassroomRefInput):
    name: str


class ClassroomStudentsAddInput(ClassroomRefInput):
    student_ids: List[int] = Field(default_factory=list)


class ClassroomStudentRemoveInput(ClassroomRefInput):
    student_id: int


class AudienceInput(BaseModel):
    """多态受众 + 场景设置(一键布置与再布置共用)。"""

    purpose: PurposeLiteral = "exam"
    classroom_ids: List[int] = Field(default_factory=list)
    student_ids: List[int] = Field(default_factory=list)
    session_name: Optional[str] = None
    settings: Optional[AssessmentSessionSettingsPatch] = None


class AssignmentPreviewInput(BaseModel):
    composition_version_id: int


class AssessmentCreateInput(OwnerScopedInput, AudienceInput):
    title: str
    # 题目来源二选一,由接口层校验。
    composition_version_id: Optional[int] = None
    question_labels: Optional[List[str]] = None
    knowledge_point_ids: List[int] = Field(default_factory=list)


class SessionCreateInput(AudienceInput):
    assessment_id: int


class AssessmentListInput(OwnerScopedInput):
    status: Optional[str] = None


class AssessmentRefInput(BaseModel):
    assessment_id: int


class SessionListInput(OwnerScopedInput):
    grading_status: Optional[str] = None
    assessment_id: Optional[int] = None
    purpose: Optional[PurposeLiteral] = None


class SessionRefInput(BaseModel):
    session_id: int


class GroupFilterInput(SessionRefInput):
    """按班级筛选:group_label 指定班级;ungrouped=True 只看“未分班”。"""

    group_label: Optional[str] = None
    ungrouped: bool = False


class GradebookInput(GroupFilterInput):
    page: int = 1
    page_size: int = 50


class ItemKnowledgePointsInput(SessionRefInput):
    item_ids: List[int]
    knowledge_point_ids: List[int] = Field(default_factory=list)


class SessionSettingsUpdateInput(SessionRefInput):
    settings: AssessmentSessionSettingsPatch


class AttendanceUpdateInput(BaseModel):
    participation_id: int
    attendance_status: AttendanceStatus


class GradeAppendInput(BaseModel):
    attempt_id: int
    expected_revision: int
    batch_id: Optional[str] = None
    items: List[Dict[str, Any]] = Field(default_factory=list)


class ExportGradebookInput(SessionRefInput):
    pass


class PreviewGradeImportInput(SessionRefInput):
    file_bytes: bytes


class ApplyGradeImportInput(SessionRefInput):
    file_bytes: bytes
    batch_id: Optional[str] = None


class StudentRefInput(BaseModel):
    student_id: int


class StudentUpdateInput(StudentRefInput):
    student_no: Optional[str] = None
    name: Optional[str] = None


class StudentMistakesListInput(StudentRefInput):
    status: Optional[str] = None
    subject_id: Optional[int] = None
    knowledge_point_id: Optional[int] = None


class StudentMistakeUpdateInput(StudentRefInput):
    mistake_id: int
    status: Optional[str] = None
    notes: Optional[str] = None
    notes_provided: bool = False


class StudentLearningProfileInput(StudentRefInput):
    subject_id: Optional[int] = None
    purpose: Optional[PurposeLiteral] = None
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None


class RemedialCompositionInput(BaseModel):
    session_id: Optional[int] = None
    student_id: Optional[int] = None
    group_label: Optional[str] = None
    ungrouped: bool = False
    title: Optional[str] = None
    max_questions: int = 10
    score_rate_threshold: Decimal = Decimal("0.8")
    knowledge_point_ids: Optional[List[int]] = None
    include_variants: bool = True
    include_originals: Optional[bool] = None

# endregion


# region 共享 load / authorize 辅助

async def _require(
    ctx: ExecutionContext, owner: OwnerRef, minimum: AssessmentAccess, detail: str
) -> None:
    await assessment_authz.require_owner_access(
        ctx.db, ctx.actor, owner, minimum, not_found_detail=detail
    )


async def _load_classroom(ctx: ExecutionContext, classroom_id: int) -> Classroom:
    classroom = await crud_assessment.assessment.get_classroom(ctx.db, classroom_id=classroom_id)
    if classroom is None:
        raise NotFound("Classroom not found")
    return classroom


async def _load_student(ctx: ExecutionContext, student_id: int) -> Student:
    student = await crud_assessment.assessment.get_student(ctx.db, student_id=student_id)
    if student is None:
        raise NotFound("Student not found")
    return student


async def _load_assessment(ctx: ExecutionContext, assessment_id: int) -> Assessment:
    assessment = await crud_assessment.assessment.get_assessment_unscoped(
        ctx.db, assessment_id=assessment_id
    )
    if assessment is None:
        raise NotFound("Assessment not found")
    return assessment


async def _load_session(ctx: ExecutionContext, session_id: int) -> AssessmentSession:
    session = await crud_assessment.assessment.get_session_unscoped(
        ctx.db, session_id=session_id
    )
    if session is None:
        raise NotFound("Assessment session not found")
    return session


class _SessionCapability(Capability[Any, Any]):
    """按 session_id 定位并按投放归属判权的能力基类;子类声明 minimum 即可。"""

    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    minimum: AssessmentAccess = AssessmentAccess.VIEW

    async def load(self, ctx: ExecutionContext, inp: Any) -> AssessmentSession:
        return await _load_session(ctx, inp.session_id)

    async def authorize(self, ctx: ExecutionContext, inp: Any, target: AssessmentSession) -> None:
        await _require(ctx, OwnerRef.of(target), self.minimum, "Assessment session not found")


class _StudentCapability(Capability[Any, Any]):
    """按 student_id 定位并按学生归属判权的能力基类。"""

    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    minimum: AssessmentAccess = AssessmentAccess.VIEW

    async def load(self, ctx: ExecutionContext, inp: Any) -> Student:
        return await _load_student(ctx, inp.student_id)

    async def authorize(self, ctx: ExecutionContext, inp: Any, target: Student) -> None:
        await _require(ctx, OwnerRef.of(target), self.minimum, "Student not found")


class _ClassroomCapability(Capability[Any, Any]):
    """按 classroom_id 定位并按班级归属判权的能力基类。"""

    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    minimum: AssessmentAccess = AssessmentAccess.VIEW

    async def load(self, ctx: ExecutionContext, inp: Any) -> Classroom:
        return await _load_classroom(ctx, inp.classroom_id)

    async def authorize(self, ctx: ExecutionContext, inp: Any, target: Classroom) -> None:
        await _require(ctx, OwnerRef.of(target), self.minimum, "Classroom not found")

# endregion


# region 名册

@register
class CreateStudent(Capability[StudentCreateInput, Any]):
    name = "assessment.create_student"
    description = "Create a student record in a personal or team roster."
    input_model = StudentCreateInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def authorize(self, ctx: ExecutionContext, inp: StudentCreateInput, target: Any) -> None:
        await _require(ctx, inp.owner(ctx), AssessmentAccess.MANAGE, "Space not found")

    async def execute(self, ctx: ExecutionContext, inp: StudentCreateInput, target: Any) -> Any:
        return await roster_service.create_student(
            ctx.db,
            owner=inp.owner(ctx),
            student_no=inp.student_no,
            name=inp.name,
            user_id=inp.user_id,
            actor=ctx.actor,
        )


@register
class CreateStudentsBatch(Capability[StudentBatchCreateInput, Dict[str, Any]]):
    name = "assessment.create_students_batch"
    description = (
        "Batch-create students in a roster (existing student numbers are reused), "
        "optionally adding all of them to a classroom."
    )
    input_model = StudentBatchCreateInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def authorize(
        self, ctx: ExecutionContext, inp: StudentBatchCreateInput, target: Any
    ) -> None:
        await _require(ctx, inp.owner(ctx), AssessmentAccess.MANAGE, "Space not found")

    async def execute(
        self, ctx: ExecutionContext, inp: StudentBatchCreateInput, target: Any
    ) -> Dict[str, Any]:
        return await roster_service.create_students_batch(
            ctx.db,
            owner=inp.owner(ctx),
            students=[row.model_dump() for row in inp.students],
            classroom_id=inp.classroom_id,
            actor=ctx.actor,
        )


@register
class ListStudents(Capability[StudentListInput, Dict[str, Any]]):
    name = "assessment.list_students"
    description = "List students in a personal or team roster (paginated)."
    input_model = StudentListInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = False

    async def authorize(self, ctx: ExecutionContext, inp: StudentListInput, target: Any) -> None:
        await _require(ctx, inp.owner(ctx), AssessmentAccess.VIEW, "Space not found")

    async def execute(
        self, ctx: ExecutionContext, inp: StudentListInput, target: Any
    ) -> Dict[str, Any]:
        return await roster_service.list_students(
            ctx.db,
            owner=inp.owner(ctx),
            keyword=inp.keyword,
            classroom_id=inp.classroom_id,
            unassigned=inp.unassigned,
            page=inp.page,
            page_size=inp.page_size,
        )


@register
class UpdateStudent(_StudentCapability):
    name = "assessment.update_student"
    description = "Update a student's number or name; already assigned work keeps the frozen values."
    input_model = StudentUpdateInput
    mutating = True
    minimum = AssessmentAccess.MANAGE

    async def execute(self, ctx: ExecutionContext, inp: StudentUpdateInput, target: Student) -> Any:
        return await roster_service.update_student(
            ctx.db, student=target, student_no=inp.student_no, name=inp.name, actor=ctx.actor
        )


@register
class DeleteStudent(_StudentCapability):
    name = "assessment.delete_student"
    description = "Delete a student who has never been assigned any exam or homework."
    input_model = StudentRefInput
    mutating = True
    minimum = AssessmentAccess.MANAGE

    async def execute(self, ctx: ExecutionContext, inp: StudentRefInput, target: Student) -> None:
        await roster_service.delete_student(ctx.db, student=target)


@register
class CreateClassroom(Capability[ClassroomCreateInput, Any]):
    name = "assessment.create_classroom"
    description = "Create a classroom/group in a personal or team roster."
    input_model = ClassroomCreateInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def authorize(self, ctx: ExecutionContext, inp: ClassroomCreateInput, target: Any) -> None:
        await _require(ctx, inp.owner(ctx), AssessmentAccess.MANAGE, "Space not found")

    async def execute(self, ctx: ExecutionContext, inp: ClassroomCreateInput, target: Any) -> Any:
        return await roster_service.create_classroom(
            ctx.db, owner=inp.owner(ctx), name=inp.name, actor=ctx.actor
        )


@register
class ListClassrooms(Capability[ClassroomListInput, Any]):
    name = "assessment.list_classrooms"
    description = "List classrooms/groups (with member counts) in a personal or team roster."
    input_model = ClassroomListInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = False

    async def authorize(self, ctx: ExecutionContext, inp: ClassroomListInput, target: Any) -> None:
        await _require(ctx, inp.owner(ctx), AssessmentAccess.VIEW, "Space not found")

    async def execute(self, ctx: ExecutionContext, inp: ClassroomListInput, target: Any) -> Any:
        return await roster_service.list_classrooms(ctx.db, owner=inp.owner(ctx))


@register
class ListClassroomStudents(_ClassroomCapability):
    name = "assessment.list_classroom_students"
    description = "List the students of a classroom."
    input_model = ClassroomRefInput
    mutating = False

    async def execute(self, ctx: ExecutionContext, inp: ClassroomRefInput, target: Classroom) -> Any:
        return await crud_assessment.assessment.list_classroom_students(
            ctx.db, classroom_id=target.id
        )


@register
class UpdateClassroom(_ClassroomCapability):
    name = "assessment.update_classroom"
    description = "Rename a classroom; already assigned work keeps the frozen class name."
    input_model = ClassroomUpdateInput
    mutating = True
    minimum = AssessmentAccess.MANAGE

    async def execute(
        self, ctx: ExecutionContext, inp: ClassroomUpdateInput, target: Classroom
    ) -> Any:
        return await roster_service.update_classroom(
            ctx.db, classroom=target, name=inp.name, actor=ctx.actor
        )


@register
class DeleteClassroom(_ClassroomCapability):
    name = "assessment.delete_classroom"
    description = "Delete a classroom; its students and past results are kept."
    input_model = ClassroomRefInput
    mutating = True
    minimum = AssessmentAccess.MANAGE

    async def execute(self, ctx: ExecutionContext, inp: ClassroomRefInput, target: Classroom) -> None:
        await roster_service.delete_classroom(ctx.db, classroom=target)


@register
class AddClassroomStudents(_ClassroomCapability):
    name = "assessment.add_classroom_students"
    description = "Add existing students to a classroom (current members are skipped)."
    input_model = ClassroomStudentsAddInput
    mutating = True
    minimum = AssessmentAccess.MANAGE

    async def execute(
        self, ctx: ExecutionContext, inp: ClassroomStudentsAddInput, target: Classroom
    ) -> Any:
        return await roster_service.add_classroom_students(
            ctx.db, classroom=target, student_ids=inp.student_ids, actor=ctx.actor
        )


@register
class RemoveClassroomStudent(_ClassroomCapability):
    name = "assessment.remove_classroom_student"
    description = "Remove a student from a classroom without deleting the student."
    input_model = ClassroomStudentRemoveInput
    mutating = True
    minimum = AssessmentAccess.MANAGE

    async def execute(
        self, ctx: ExecutionContext, inp: ClassroomStudentRemoveInput, target: Classroom
    ) -> None:
        await roster_service.remove_classroom_student(
            ctx.db, classroom=target, student_id=inp.student_id, actor=ctx.actor
        )

# endregion


# region 布置(评测身份 + 投放)

@register
class PreviewAssignment(Capability[AssignmentPreviewInput, Dict[str, Any]]):
    name = "assessment.preview_assignment"
    description = (
        "Preview the gradable items of a finalized composition version before assigning it "
        "(with default 'record in mistake book' flags)."
    )
    input_model = AssignmentPreviewInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = False

    async def load(self, ctx: ExecutionContext, inp: AssignmentPreviewInput) -> Any:
        version = await crud_assessment.assessment.get_version_with_composition(
            ctx.db, version_id=inp.composition_version_id
        )
        if version is None or version.composition is None or version.composition.deleted_at is not None:
            raise NotFound("Composition version not found")
        return version

    async def authorize(self, ctx: ExecutionContext, inp: AssignmentPreviewInput, target: Any) -> None:
        # 只要求操作人可读该组稿;不可读一律 404
        if await composition_authz.composition_role(ctx.db, ctx.actor, target.composition) is None:
            raise NotFound("Composition version not found")

    async def execute(
        self, ctx: ExecutionContext, inp: AssignmentPreviewInput, target: Any
    ) -> Dict[str, Any]:
        return await assessment_service.preview_assignment(
            ctx.db, composition_version_id=inp.composition_version_id, actor=ctx.actor
        )


@register
class CreateAssessment(Capability[AssessmentCreateInput, Dict[str, Any]]):
    name = "assessment.create_assessment"
    description = (
        "Assign an exam/homework to classrooms and/or students, either from a finalized composition "
        "version or from question labels only (homework whose questions live outside the system)."
    )
    input_model = AssessmentCreateInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def authorize(self, ctx: ExecutionContext, inp: AssessmentCreateInput, target: Any) -> None:
        await _require(ctx, inp.owner(ctx), AssessmentAccess.MANAGE, "Space not found")

    async def execute(
        self, ctx: ExecutionContext, inp: AssessmentCreateInput, target: Any
    ) -> Dict[str, Any]:
        common: Dict[str, Any] = {
            "owner": inp.owner(ctx),
            "title": inp.title,
            "purpose": inp.purpose,
            "classroom_ids": inp.classroom_ids,
            "student_ids": inp.student_ids,
            "session_name": inp.session_name,
            "settings_patch": inp.settings,
            "actor": ctx.actor,
        }
        if inp.question_labels:
            return await assessment_service.assign_marked_homework(
                ctx.db,
                question_labels=inp.question_labels,
                knowledge_point_ids=inp.knowledge_point_ids,
                **common,
            )
        if inp.composition_version_id is None:
            raise Invalid("请选择稿件,或填写有几道题")
        return await assessment_service.assign_composition(
            ctx.db, composition_version_id=inp.composition_version_id, **common
        )


@register
class CreateSession(Capability[SessionCreateInput, Dict[str, Any]]):
    name = "assessment.create_session"
    description = (
        "Reassign an existing assessment (its current version) to other classrooms or students "
        "as a new session, e.g. for another class or a make-up exam."
    )
    input_model = SessionCreateInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: SessionCreateInput) -> Assessment:
        return await _load_assessment(ctx, inp.assessment_id)

    async def authorize(
        self, ctx: ExecutionContext, inp: SessionCreateInput, target: Assessment
    ) -> None:
        await _require(ctx, OwnerRef.of(target), AssessmentAccess.MANAGE, "Assessment not found")

    async def execute(
        self, ctx: ExecutionContext, inp: SessionCreateInput, target: Assessment
    ) -> Dict[str, Any]:
        return await assessment_service.create_session(
            ctx.db,
            owner=OwnerRef.of(target),
            assessment_id=target.id,
            purpose=inp.purpose,
            classroom_ids=inp.classroom_ids,
            student_ids=inp.student_ids,
            session_name=inp.session_name,
            settings_patch=inp.settings,
            actor=ctx.actor,
        )


@register
class ListAssessments(Capability[AssessmentListInput, Any]):
    name = "assessment.list_assessments"
    description = "List assessments in a personal or team space."
    input_model = AssessmentListInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = False

    async def authorize(self, ctx: ExecutionContext, inp: AssessmentListInput, target: Any) -> None:
        await _require(ctx, inp.owner(ctx), AssessmentAccess.VIEW, "Space not found")

    async def execute(self, ctx: ExecutionContext, inp: AssessmentListInput, target: Any) -> Any:
        return await crud_assessment.assessment.list_assessments(
            ctx.db, owner=inp.owner(ctx), status=inp.status
        )


@register
class GetAssessment(Capability[AssessmentRefInput, Dict[str, Any]]):
    name = "assessment.get_assessment"
    description = "Get an assessment with its versions and current items."
    input_model = AssessmentRefInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = False

    async def load(self, ctx: ExecutionContext, inp: AssessmentRefInput) -> Assessment:
        return await _load_assessment(ctx, inp.assessment_id)

    async def authorize(
        self, ctx: ExecutionContext, inp: AssessmentRefInput, target: Assessment
    ) -> None:
        await _require(ctx, OwnerRef.of(target), AssessmentAccess.VIEW, "Assessment not found")

    async def execute(
        self, ctx: ExecutionContext, inp: AssessmentRefInput, target: Assessment
    ) -> Dict[str, Any]:
        return await assessment_service.get_assessment_detail(
            ctx.db, owner=OwnerRef.of(target), assessment_id=target.id
        )

# endregion


# region 投放 session

@register
class ListSessions(Capability[SessionListInput, Any]):
    name = "assessment.list_sessions"
    description = (
        "List assessment sessions (tasks) in a personal or team space, filterable by purpose "
        "and grading status."
    )
    input_model = SessionListInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = False

    async def authorize(self, ctx: ExecutionContext, inp: SessionListInput, target: Any) -> None:
        await _require(ctx, inp.owner(ctx), AssessmentAccess.VIEW, "Space not found")

    async def execute(self, ctx: ExecutionContext, inp: SessionListInput, target: Any) -> Any:
        sessions = await assessment_service.list_sessions(
            ctx.db,
            owner=inp.owner(ctx),
            grading_status=inp.grading_status,
            assessment_id=inp.assessment_id,
            purpose=inp.purpose,
        )
        progress = await recognition_service.session_progress(
            ctx.db,
            [
                s["id"]
                for s in sessions
                if s["settings"].ai_grading and s["grading_status"] != GradingStatus.FINALIZED.value
            ],
        )
        pending = await capture_batch_service.pending_summaries(ctx.db, [s["id"] for s in sessions])
        return [
            {
                **s,
                "ai_progress": progress.get(s["id"]),
                "pending_stacks": pending.get(s["id"], {}).get("batches", 0),
            }
            for s in sessions
        ]


@register
class GetSession(_SessionCapability):
    name = "assessment.get_session"
    description = "Get an assessment session with frozen items, participants and attempts."
    input_model = SessionRefInput
    mutating = False
    minimum = AssessmentAccess.VIEW

    async def execute(
        self, ctx: ExecutionContext, inp: SessionRefInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await assessment_service.get_session_detail(
            ctx.db, owner=OwnerRef.of(target), session_id=target.id
        )


@register
class UpdateSessionSettings(_SessionCapability):
    name = "assessment.update_session_settings"
    description = (
        "Update a session's settings (mistake-book recording, threshold and excluded items); "
        "only allowed before grading starts."
    )
    input_model = SessionSettingsUpdateInput
    mutating = True
    minimum = AssessmentAccess.MANAGE

    async def execute(
        self, ctx: ExecutionContext, inp: SessionSettingsUpdateInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await assessment_service.update_session_settings(
            ctx.db,
            owner=OwnerRef.of(target),
            session_id=target.id,
            settings_patch=inp.settings,
            actor=ctx.actor,
        )


@register
class SetItemKnowledgePoints(_SessionCapability):
    name = "assessment.set_item_knowledge_points"
    description = "Replace the knowledge points tagged on some questions of a session."
    input_model = ItemKnowledgePointsInput
    minimum = AssessmentAccess.EDIT
    mutating = True

    async def execute(
        self, ctx: ExecutionContext, inp: ItemKnowledgePointsInput, target: AssessmentSession
    ) -> None:
        await assessment_service.set_item_knowledge_points(
            ctx.db,
            session=target,
            item_ids=inp.item_ids,
            knowledge_point_ids=inp.knowledge_point_ids,
            actor=ctx.actor,
        )


@register
class StartGrading(_SessionCapability):
    name = "assessment.start_grading"
    description = (
        "Explicitly move a session's grading status from not_started to in_progress. "
        "Optional: the first grade entry or import starts grading automatically."
    )
    input_model = SessionRefInput
    mutating = True
    minimum = AssessmentAccess.EDIT

    async def execute(
        self, ctx: ExecutionContext, inp: SessionRefInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await grading_service.start_grading(
            ctx.db, owner=OwnerRef.of(target), session_id=target.id, actor=ctx.actor
        )


@register
class FinalizeGrading(_SessionCapability):
    name = "assessment.finalize_grading"
    description = (
        "Finish grading and lock the scores (read-only); every gradable participant must be "
        "fully graded. Statistics and mistake books are already live and do not depend on this."
    )
    input_model = SessionRefInput
    mutating = True
    minimum = AssessmentAccess.EDIT

    async def execute(
        self, ctx: ExecutionContext, inp: SessionRefInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await grading_service.finalize_grading(
            ctx.db, owner=OwnerRef.of(target), session_id=target.id, actor=ctx.actor
        )


@register
class ReopenGrading(_SessionCapability):
    name = "assessment.reopen_grading"
    description = (
        "Reopen a finished (finalized) session so scores can be edited again; "
        "each reopen is recorded in the session's event log."
    )
    input_model = SessionRefInput
    mutating = True
    minimum = AssessmentAccess.EDIT

    async def execute(
        self, ctx: ExecutionContext, inp: SessionRefInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await grading_service.reopen_grading(
            ctx.db, owner=OwnerRef.of(target), session_id=target.id, actor=ctx.actor
        )


@register
class GetGradebook(_SessionCapability):
    name = "assessment.get_gradebook"
    description = "Read a session's gradebook matrix (paginated, optionally filtered by class group)."
    input_model = GradebookInput
    mutating = False
    minimum = AssessmentAccess.VIEW

    async def execute(
        self, ctx: ExecutionContext, inp: GradebookInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await grading_service.get_gradebook(
            ctx.db,
            owner=OwnerRef.of(target),
            session_id=target.id,
            page=inp.page,
            page_size=inp.page_size,
            group_label=inp.group_label,
            ungrouped=inp.ungrouped,
        )


@register
class ItemStatistics(_SessionCapability):
    name = "assessment.item_statistics"
    description = "Per-item score statistics of a session (optionally filtered by class group)."
    input_model = GroupFilterInput
    mutating = False
    minimum = AssessmentAccess.VIEW

    async def execute(
        self, ctx: ExecutionContext, inp: GroupFilterInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await assessment_statistics.get_item_statistics(
            ctx.db,
            owner=OwnerRef.of(target),
            session_id=target.id,
            group_label=inp.group_label,
            ungrouped=inp.ungrouped,
        )


@register
class KnowledgePointStatistics(_SessionCapability):
    name = "assessment.knowledge_point_statistics"
    description = (
        "Knowledge-point mastery of a session sorted by score rate, with per-class comparisons "
        "for multi-class sessions."
    )
    input_model = GroupFilterInput
    mutating = False
    minimum = AssessmentAccess.VIEW

    async def execute(
        self, ctx: ExecutionContext, inp: GroupFilterInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await assessment_statistics.get_knowledge_point_statistics(
            ctx.db,
            owner=OwnerRef.of(target),
            session_id=target.id,
            group_label=inp.group_label,
            ungrouped=inp.ungrouped,
        )

# endregion


# region 学生错题本与个人学情

@register
class ListStudentMistakes(_StudentCapability):
    name = "assessment.list_student_mistakes"
    description = (
        "List a student's cross-question-bank mistake book; mistakes from banks the viewer "
        "cannot access are only counted in hidden_count."
    )
    input_model = StudentMistakesListInput
    mutating = False
    minimum = AssessmentAccess.VIEW

    async def execute(
        self, ctx: ExecutionContext, inp: StudentMistakesListInput, target: Student
    ) -> Dict[str, Any]:
        return await learning_service.list_student_mistakes(
            ctx.db,
            student=target,
            viewer=ctx.actor,
            status=inp.status,
            subject_id=inp.subject_id,
            knowledge_point_id=inp.knowledge_point_id,
        )


@register
class UpdateStudentMistake(_StudentCapability):
    name = "assessment.update_student_mistake"
    description = "Update the mastery status and notes of a student's mistake record."
    input_model = StudentMistakeUpdateInput
    mutating = True
    minimum = AssessmentAccess.EDIT

    async def execute(
        self, ctx: ExecutionContext, inp: StudentMistakeUpdateInput, target: Student
    ) -> Dict[str, Any]:
        return await learning_service.update_student_mistake(
            ctx.db,
            student=target,
            viewer=ctx.actor,
            mistake_id=inp.mistake_id,
            status=inp.status,
            notes=inp.notes,
            notes_provided=inp.notes_provided,
        )


@register
class StudentLearningProfile(_StudentCapability):
    name = "assessment.student_learning_profile"
    description = (
        "Aggregate a student's cross-session learning profile (knowledge points, score trend, "
        "per item type, free-response trend); includes every graded item regardless of "
        "mistake-book settings."
    )
    input_model = StudentLearningProfileInput
    mutating = False
    minimum = AssessmentAccess.VIEW

    async def execute(
        self, ctx: ExecutionContext, inp: StudentLearningProfileInput, target: Student
    ) -> Dict[str, Any]:
        return await learning_service.get_student_learning_profile(
            ctx.db,
            student=target,
            viewer=ctx.actor,
            subject_id=inp.subject_id,
            purpose=inp.purpose,
            date_from=inp.date_from,
            date_to=inp.date_to,
        )


@register
class GenerateRemedialComposition(Capability[RemedialCompositionInput, Dict[str, Any]]):
    name = "assessment.generate_remedial_composition"
    description = (
        "Generate a remedial/variant composition draft from a session's weak items "
        "(optionally for one class group) or from a student's mistakes and weak knowledge points."
    )
    input_model = RemedialCompositionInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: RemedialCompositionInput) -> OwnerRef:
        # 恰好一个来源;定位来源实体后用其归属空间判权
        if inp.session_id is not None and inp.student_id is None:
            return OwnerRef.of(await _load_session(ctx, inp.session_id))
        if inp.student_id is not None and inp.session_id is None:
            return OwnerRef.of(await _load_student(ctx, inp.student_id))
        raise Invalid("Provide exactly one of session_id or student_id")

    async def authorize(
        self, ctx: ExecutionContext, inp: RemedialCompositionInput, target: OwnerRef
    ) -> None:
        detail = "Assessment session not found" if inp.session_id else "Student not found"
        await _require(ctx, target, AssessmentAccess.VIEW, detail)

    async def execute(
        self, ctx: ExecutionContext, inp: RemedialCompositionInput, target: OwnerRef
    ) -> Dict[str, Any]:
        return await remedial_service.generate_remedial_composition(
            ctx,
            owner=target,
            session_id=inp.session_id,
            student_id=inp.student_id,
            group_label=inp.group_label,
            ungrouped=inp.ungrouped,
            title=inp.title,
            max_questions=inp.max_questions,
            score_rate_threshold=inp.score_rate_threshold,
            knowledge_point_ids=inp.knowledge_point_ids,
            include_variants=inp.include_variants,
            include_originals=inp.include_originals,
        )

# endregion


# region 录分与成绩册 Excel

@register
class SetAttendance(Capability[AttendanceUpdateInput, Any]):
    name = "assessment.set_attendance"
    description = "Mark a participant as present, absent, excused or not submitted; only present ones are graded."
    input_model = AttendanceUpdateInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: AttendanceUpdateInput) -> AssessmentSession:
        session = await crud_assessment.assessment.get_participation_session(
            ctx.db, participation_id=inp.participation_id
        )
        if session is None:
            raise NotFound("Participation not found")
        return session

    async def authorize(
        self, ctx: ExecutionContext, inp: AttendanceUpdateInput, target: AssessmentSession
    ) -> None:
        await _require(ctx, OwnerRef.of(target), AssessmentAccess.EDIT, "Participation not found")

    async def execute(
        self, ctx: ExecutionContext, inp: AttendanceUpdateInput, target: AssessmentSession
    ) -> Any:
        return await grading_service.set_attendance(
            ctx.db,
            session=target,
            participation_id=inp.participation_id,
            attendance_status=inp.attendance_status,
            actor=ctx.actor,
        )


@register
class GetGradingItems(_SessionCapability):
    name = "assessment.grading_items"
    description = "Full questions with answers and explanations, for graders only."
    input_model = SessionRefInput
    mutating = False
    minimum = AssessmentAccess.EDIT

    async def execute(
        self, ctx: ExecutionContext, inp: SessionRefInput, target: AssessmentSession
    ) -> List[Dict[str, Any]]:
        return await assessment_service.get_grading_items(
            ctx.db, owner=OwnerRef.of(target), session_id=target.id
        )


@register
class AppendGrades(Capability[GradeAppendInput, Dict[str, Any]]):
    name = "assessment.append_grades"
    description = "Append grades to an attempt (optimistic revision lock + idempotent batch id)."
    input_model = GradeAppendInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: GradeAppendInput) -> AssessmentSession:
        session = await crud_assessment.assessment.get_attempt_session(
            ctx.db, attempt_id=inp.attempt_id
        )
        if session is None:
            raise NotFound("Assessment attempt not found")
        return session

    async def authorize(
        self, ctx: ExecutionContext, inp: GradeAppendInput, target: AssessmentSession
    ) -> None:
        await _require(ctx, OwnerRef.of(target), AssessmentAccess.EDIT, "Assessment attempt not found")

    async def execute(
        self, ctx: ExecutionContext, inp: GradeAppendInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await grading_service.append_grades(
            ctx.db,
            owner=OwnerRef.of(target),
            attempt_id=inp.attempt_id,
            expected_revision=inp.expected_revision,
            batch_id=inp.batch_id,
            items=inp.items,
            actor=ctx.actor,
        )


@register
class ExportGradebook(_SessionCapability):
    name = "assessment.export_gradebook"
    description = "Export the gradebook of a session as an Excel file (latest grades)."
    input_model = ExportGradebookInput
    mutating = False
    minimum = AssessmentAccess.VIEW

    async def execute(
        self, ctx: ExecutionContext, inp: ExportGradebookInput, target: AssessmentSession
    ) -> bytes:
        return await grading_service.export_gradebook(
            ctx.db, owner=OwnerRef.of(target), session_id=target.id
        )


@register
class PreviewGradeImport(_SessionCapability):
    name = "assessment.preview_grade_import"
    description = "Validate a gradebook Excel import and summarize changes without writing."
    input_model = PreviewGradeImportInput
    mutating = False
    minimum = AssessmentAccess.EDIT

    async def execute(
        self, ctx: ExecutionContext, inp: PreviewGradeImportInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await grading_service.preview_grade_import(
            ctx.db, owner=OwnerRef.of(target), session_id=target.id, file_bytes=inp.file_bytes
        )


@register
class ApplyGradeImport(_SessionCapability):
    name = "assessment.apply_grade_import"
    description = "Apply a gradebook Excel import atomically (idempotent by batch id + file hash)."
    input_model = ApplyGradeImportInput
    mutating = True
    minimum = AssessmentAccess.EDIT

    async def execute(
        self, ctx: ExecutionContext, inp: ApplyGradeImportInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await grading_service.apply_grade_import(
            ctx.db,
            owner=OwnerRef.of(target),
            session_id=target.id,
            file_bytes=inp.file_bytes,
            batch_id=inp.batch_id,
            actor=ctx.actor,
        )

# endregion
