"""名册(学生 / 班级)能力 —— API 与 AI 工具共用的唯一业务入口。

归属与判权(docs/specs/teaching-loop.md §4):资源归属个人或团队空间(owner_type + owner_id),与题库权限无关。
全部能力 `authz = Authz.CUSTOM`,由 `assessment_authz.require_owner_access` 判权:查看需 VIEW,维护需 MANAGE。
实体级能力在 `load` 中仅按 id 定位实体,`authorize` 按实体自身归属判权(完全不可见统一 404 防枚举)。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.crud import crud_assessment
from app.models.assessment import Classroom, OwnerRef, Student
from app.models.composition import OwnerType
from app.services import (
    assessment_authz,
    roster_service,
)
from app.services.assessment_authz import AssessmentAccess

from .base import Authz, Capability, Scope
from .context import ExecutionContext
from .errors import NotFound
from .registry import register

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


class StudentRefInput(BaseModel):
    student_id: int


class StudentUpdateInput(StudentRefInput):
    student_no: Optional[str] = None
    name: Optional[str] = None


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

# endregion


# region 投放 session

# endregion


# region 学生错题本与个人学情

# endregion


# region 录分与成绩册 Excel

# endregion
