"""通用评测 (Assessment) 域 CRUD。

所有 scoped 读取按归属空间 `OwnerRef`(owner_type + owner_id)过滤,不再按题库。
提供 scoped 读取:学生/班级名册、组稿定稿版本 provenance、评测身份/版本/条目、
投放 session、作答 attempt(经 participation 推导 session)与 gradebook 所需的带上下文加载。
写路径的事务与领域不变量在 services/assessment_service.py。
"""
from typing import Optional, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.assessment import (
    AssessmentParticipation,
    AssessmentSession,
    AssessmentVersion,
    Classroom,
    ClassroomStudent,
    OwnerRef,
    Student,
)
from app.models.composition import CompositionVersion


# 列表与详情只需要稿件的标识字段;快照体积大,不随之加载。
_COMPOSITION_REF = (
    selectinload(AssessmentSession.version)
    .selectinload(AssessmentVersion.composition_version)
    .load_only(
        CompositionVersion.composition_id, CompositionVersion.title, CompositionVersion.version_no
    )
)


class CRUDAssessment:
    # ----------------------------------------------------------------- #
    # 学生名册
    # ----------------------------------------------------------------- #
    async def get_student(self, db: AsyncSession, *, student_id: int) -> Optional[Student]:
        result = await db.execute(select(Student).where(Student.id == student_id))
        return result.scalars().first()

    async def get_student_by_no(
        self, db: AsyncSession, *, owner: OwnerRef, student_no: str
    ) -> Optional[Student]:
        result = await db.execute(
            select(Student).where(owner.clause(Student), Student.student_no == student_no)
        )
        return result.scalars().first()

    async def list_students_by_nos(
        self, db: AsyncSession, *, owner: OwnerRef, student_nos: Sequence[str]
    ) -> list[Student]:
        """按学号批量查询空间内已存在的学生(批量导入时用于复用已有档案)。"""
        if not student_nos:
            return []
        result = await db.execute(
            select(Student).where(
                owner.clause(Student), Student.student_no.in_(list(student_nos))
            )
        )
        return list(result.scalars().all())

    async def get_student_by_user(
        self, db: AsyncSession, *, owner: OwnerRef, user_id: int
    ) -> Optional[Student]:
        result = await db.execute(
            select(Student).where(owner.clause(Student), Student.user_id == user_id)
        )
        return result.scalars().first()

    async def list_students(
        self,
        db: AsyncSession,
        *,
        owner: OwnerRef,
        keyword: Optional[str] = None,
        classroom_id: Optional[int] = None,
        unassigned: bool = False,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[Student], int]:
        """分页列出空间内学生;classroom_id 只看某班成员,unassigned 只看不属于任何班级的学生。"""
        base = select(Student).where(owner.clause(Student))
        if classroom_id is not None:
            base = base.where(
                Student.id.in_(
                    select(ClassroomStudent.student_id).where(
                        ClassroomStudent.classroom_id == classroom_id
                    )
                )
            )
        if unassigned:
            base = base.where(Student.id.not_in(select(ClassroomStudent.student_id)))
        if keyword:
            like = f"%{keyword}%"
            base = base.where(
                (Student.student_no.ilike(like)) | (Student.name.ilike(like))
            )
        total = await db.scalar(
            select(func.count()).select_from(base.order_by(None).subquery())
        )
        rows = await db.execute(
            base.order_by(Student.student_no, Student.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(rows.scalars().all()), int(total or 0)

    async def list_students_by_ids(
        self, db: AsyncSession, *, student_ids: Sequence[int]
    ) -> list[Student]:
        if not student_ids:
            return []
        result = await db.execute(
            select(Student).where(Student.id.in_(list(student_ids)))
        )
        return list(result.scalars().all())

    async def student_has_participations(self, db: AsyncSession, *, student_id: int) -> bool:
        """学生是否被布置过作业 / 考试(不论是否已录分)。"""
        found = await db.scalar(
            select(AssessmentParticipation.id)
            .where(AssessmentParticipation.student_id == student_id)
            .limit(1)
        )
        return found is not None

    async def classrooms_by_student(
        self, db: AsyncSession, *, student_ids: Sequence[int]
    ) -> dict[int, list[Classroom]]:
        """各学生所在的班级(一次批量查询,避免 N+1)。"""
        if not student_ids:
            return {}
        rows = await db.execute(
            select(ClassroomStudent.student_id, Classroom)
            .join(Classroom, Classroom.id == ClassroomStudent.classroom_id)
            .where(ClassroomStudent.student_id.in_(list(student_ids)))
            .order_by(Classroom.id)
        )
        result: dict[int, list[Classroom]] = {}
        for student_id, classroom in rows.all():
            result.setdefault(int(student_id), []).append(classroom)
        return result

    # ----------------------------------------------------------------- #
    # 班级名册
    # ----------------------------------------------------------------- #
    async def get_classroom(self, db: AsyncSession, *, classroom_id: int) -> Optional[Classroom]:
        result = await db.execute(select(Classroom).where(Classroom.id == classroom_id))
        return result.scalars().first()

    async def get_classroom_by_name(
        self, db: AsyncSession, *, owner: OwnerRef, name: str
    ) -> Optional[Classroom]:
        result = await db.execute(
            select(Classroom).where(owner.clause(Classroom), Classroom.name == name)
        )
        return result.scalars().first()

    async def list_classrooms(self, db: AsyncSession, *, owner: OwnerRef) -> list[Classroom]:
        result = await db.execute(
            select(Classroom).where(owner.clause(Classroom)).order_by(Classroom.id)
        )
        return list(result.scalars().all())

    async def classroom_member_counts(
        self, db: AsyncSession, *, classroom_ids: Sequence[int]
    ) -> dict[int, int]:
        """各班级成员人数(列表页展示用,一次聚合避免 N+1)。"""
        if not classroom_ids:
            return {}
        rows = await db.execute(
            select(ClassroomStudent.classroom_id, func.count(ClassroomStudent.id))
            .where(ClassroomStudent.classroom_id.in_(list(classroom_ids)))
            .group_by(ClassroomStudent.classroom_id)
        )
        return {int(cid): int(cnt) for cid, cnt in rows.all()}

    async def list_classroom_members(
        self, db: AsyncSession, *, classroom_id: int
    ) -> list[ClassroomStudent]:
        result = await db.execute(
            select(ClassroomStudent)
            .where(ClassroomStudent.classroom_id == classroom_id)
            .options(selectinload(ClassroomStudent.student))
            .order_by(ClassroomStudent.id)
        )
        return list(result.scalars().all())

    async def list_classroom_students(
        self, db: AsyncSession, *, classroom_id: int
    ) -> list[Student]:
        members = await self.list_classroom_members(db, classroom_id=classroom_id)
        return [m.student for m in members]


assessment = CRUDAssessment()
