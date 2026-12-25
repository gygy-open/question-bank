"""名册:学生(含批量导入)、班级与班级成员。

所有资源归属个人或团队空间(`OwnerRef`),判权在 capability 层经 `assessment_authz` 完成。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import Conflict, Invalid, NotFound, Unprocessable
from app.core.api_errors import ErrorCode
from app.crud import crud_assessment
from app.models.assessment import (
    Classroom,
    ClassroomStudent,
    OwnerRef,
    Student,
)
from app.models.user import User

# region 公开方法

async def create_student(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    student_no: str,
    name: str,
    user_id: Optional[int],
    actor: User,
) -> Student:
    """在空间名册中新建学生(学号空间内唯一;可选绑定系统用户,空间内一人一档)。"""
    if await crud_assessment.assessment.get_student_by_no(
        db, owner=owner, student_no=student_no
    ):
        raise Conflict("学号已存在", ErrorCode.ASSESSMENT_STUDENT_NO_EXISTS)
    if user_id is not None:
        if await db.get(User, user_id) is None:
            raise Invalid("绑定的用户不存在")
        if await crud_assessment.assessment.get_student_by_user(
            db, owner=owner, user_id=user_id
        ):
            raise Conflict("该用户已在该空间绑定学生")
    student = Student(
        owner_type=owner.owner_type,
        owner_id=owner.owner_id,
        student_no=student_no,
        name=name,
        user_id=user_id,
        created_by=actor.id,
        updated_by=actor.id,
    )
    db.add(student)
    await db.commit()
    await db.refresh(student)
    return student


async def list_students(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    keyword: Optional[str] = None,
    classroom_id: Optional[int] = None,
    unassigned: bool = False,
    page: int = 1,
    page_size: int = 50,
) -> Dict[str, Any]:
    """分页列出空间内学生,并附上每名学生所在的班级。"""
    students, total = await crud_assessment.assessment.list_students(
        db,
        owner=owner,
        keyword=keyword,
        classroom_id=classroom_id,
        unassigned=unassigned,
        page=page,
        page_size=page_size,
    )
    classrooms = await crud_assessment.assessment.classrooms_by_student(
        db, student_ids=[s.id for s in students]
    )
    return {
        "items": [
            {
                "id": s.id,
                "owner_type": s.owner_type,
                "owner_id": s.owner_id,
                "user_id": s.user_id,
                "student_no": s.student_no,
                "name": s.name,
                "classrooms": [{"id": c.id, "name": c.name} for c in classrooms.get(s.id, [])],
            }
            for s in students
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


async def update_student(
    db: AsyncSession,
    *,
    student: Student,
    student_no: Optional[str],
    name: Optional[str],
    actor: User,
) -> Student:
    """修改学号 / 姓名。已布置的作业和考试保留布置时冻结的姓名学号,不随之改变。"""
    if student_no is not None:
        student_no = student_no.strip()
        if not student_no:
            raise Invalid("学号不能为空")
        if student_no != student.student_no:
            if await crud_assessment.assessment.get_student_by_no(
                db, owner=OwnerRef.of(student), student_no=student_no
            ):
                raise Conflict("学号已存在", ErrorCode.ASSESSMENT_STUDENT_NO_EXISTS)
            student.student_no = student_no
    if name is not None:
        name = name.strip()
        if not name:
            raise Invalid("姓名不能为空")
        student.name = name
    student.updated_by = actor.id
    await db.commit()
    await db.refresh(student)
    return student


async def delete_student(db: AsyncSession, *, student: Student) -> None:
    """删除学生档案(班级成员关系随之级联删除)。

    只要布置过作业 / 考试就拒绝:删除会让历史成绩失去归属、错题本丢失,
    这类学生应当移出班级而不是删除。
    """
    if await crud_assessment.assessment.student_has_participations(db, student_id=student.id):
        raise Conflict(
            "该学生已有作业或考试记录,不能删除", ErrorCode.ASSESSMENT_STUDENT_HAS_RECORDS
        )
    await db.delete(student)
    await db.commit()


async def create_students_batch(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    students: Sequence[Dict[str, Any]],
    classroom_id: Optional[int],
    actor: User,
) -> Dict[str, Any]:
    """批量导入 / 粘贴名单(单事务):

    - 同一批内学号重复时以第一次出现为准;
    - 空间内已存在的学号直接复用原档案(不改名、不报错),便于重复粘贴同一份名单;
    - 指定 classroom_id 时把本批全部学生(含复用的)追加进该班级,已在班内的跳过。
    """
    classroom: Optional[Classroom] = None
    if classroom_id is not None:
        classroom = await crud_assessment.assessment.get_classroom(db, classroom_id=classroom_id)
        if classroom is None or not owner.matches(classroom):
            raise NotFound("Classroom not found")

    # 1. 批内去重(保留首次出现的顺序)
    unique_rows: Dict[str, Dict[str, Any]] = {}
    for row in students:
        no = str(row["student_no"]).strip()
        name = str(row["name"]).strip()
        if not no or not name:
            raise Invalid("学号和姓名不能为空")
        unique_rows.setdefault(no, {"student_no": no, "name": name})

    # 2. 复用空间内已存在的学号
    existing = {
        s.student_no: s
        for s in await crud_assessment.assessment.list_students_by_nos(
            db, owner=owner, student_nos=list(unique_rows.keys())
        )
    }

    try:
        ordered: List[Student] = []
        created_count = 0
        for no, row in unique_rows.items():
            student = existing.get(no)
            if student is None:
                student = Student(
                    owner_type=owner.owner_type,
                    owner_id=owner.owner_id,
                    student_no=no,
                    name=row["name"],
                    created_by=actor.id,
                    updated_by=actor.id,
                )
                db.add(student)
                created_count += 1
            ordered.append(student)
        await db.flush()

        # 3. 可选:加入班级(跳过已是成员的学生)
        if classroom is not None:
            member_ids = {
                m.student_id
                for m in await crud_assessment.assessment.list_classroom_members(
                    db, classroom_id=classroom.id
                )
            }
            for student in ordered:
                if student.id not in member_ids:
                    db.add(ClassroomStudent(classroom_id=classroom.id, student_id=student.id))
                    member_ids.add(student.id)
            classroom.updated_by = actor.id
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    for student in ordered:
        await db.refresh(student)
    return {
        "created_count": created_count,
        "existing_count": len(ordered) - created_count,
        "items": ordered,
    }


async def create_classroom(
    db: AsyncSession, *, owner: OwnerRef, name: str, actor: User
) -> Dict[str, Any]:
    """在空间内新建班级 / 分组(名称空间内唯一)。"""
    if await crud_assessment.assessment.get_classroom_by_name(db, owner=owner, name=name):
        raise Conflict("班级名称已存在", ErrorCode.ASSESSMENT_CLASSROOM_NAME_EXISTS)
    classroom = Classroom(
        owner_type=owner.owner_type,
        owner_id=owner.owner_id,
        name=name,
        created_by=actor.id,
        updated_by=actor.id,
    )
    db.add(classroom)
    await db.commit()
    await db.refresh(classroom)
    return _classroom_read(classroom, 0)


async def list_classrooms(db: AsyncSession, *, owner: OwnerRef) -> List[Dict[str, Any]]:
    """列出空间内班级(附成员人数)。"""
    classrooms = await crud_assessment.assessment.list_classrooms(db, owner=owner)
    counts = await crud_assessment.assessment.classroom_member_counts(
        db, classroom_ids=[c.id for c in classrooms]
    )
    return [_classroom_read(c, counts.get(c.id, 0)) for c in classrooms]


async def update_classroom(
    db: AsyncSession, *, classroom: Classroom, name: str, actor: User
) -> Dict[str, Any]:
    """班级改名(名称空间内唯一)。已布置的作业和考试保留布置时冻结的班级名。"""
    name = name.strip()
    if not name:
        raise Invalid("班级名称不能为空")
    if name != classroom.name and await crud_assessment.assessment.get_classroom_by_name(
        db, owner=OwnerRef.of(classroom), name=name
    ):
        raise Conflict("班级名称已存在", ErrorCode.ASSESSMENT_CLASSROOM_NAME_EXISTS)
    classroom.name = name
    classroom.updated_by = actor.id
    await db.commit()
    await db.refresh(classroom)
    return await _classroom_read_with_count(db, classroom)


async def delete_classroom(db: AsyncSession, *, classroom: Classroom) -> None:
    """删除班级:只解除成员关系,学生档案与历史成绩(含冻结的班级名)都保留。"""
    await db.delete(classroom)
    await db.commit()


async def add_classroom_students(
    db: AsyncSession, *, classroom: Classroom, student_ids: Sequence[int], actor: User
) -> Dict[str, Any]:
    """把已有学生加入班级(已在班内的跳过);学生必须与班级属于同一空间(不变量)。"""
    owner = OwnerRef.of(classroom)
    unique_ids = list(dict.fromkeys(student_ids))
    found = {
        s.id: s
        for s in await crud_assessment.assessment.list_students_by_ids(db, student_ids=unique_ids)
    }
    for sid in unique_ids:
        student = found.get(sid)
        if student is None or not owner.matches(student):
            raise Unprocessable("学生不存在或不属于该空间")
    member_ids = {
        m.student_id
        for m in await crud_assessment.assessment.list_classroom_members(
            db, classroom_id=classroom.id
        )
    }
    for sid in unique_ids:
        if sid not in member_ids:
            db.add(ClassroomStudent(classroom_id=classroom.id, student_id=sid))
    classroom.updated_by = actor.id
    await db.commit()
    await db.refresh(classroom)
    return await _classroom_read_with_count(db, classroom)


async def remove_classroom_student(
    db: AsyncSession, *, classroom: Classroom, student_id: int, actor: User
) -> None:
    """把学生移出班级(幂等);学生档案与成绩不受影响。"""
    await db.execute(
        delete(ClassroomStudent).where(
            ClassroomStudent.classroom_id == classroom.id,
            ClassroomStudent.student_id == student_id,
        )
    )
    classroom.updated_by = actor.id
    await db.commit()

# endregion


# region 私有方法

def _classroom_read(classroom: Classroom, member_count: int) -> Dict[str, Any]:
    return {
        "id": classroom.id,
        "owner_type": classroom.owner_type,
        "owner_id": classroom.owner_id,
        "name": classroom.name,
        "member_count": member_count,
    }


async def _classroom_read_with_count(db: AsyncSession, classroom: Classroom) -> Dict[str, Any]:
    counts = await crud_assessment.assessment.classroom_member_counts(
        db, classroom_ids=[classroom.id]
    )
    return _classroom_read(classroom, counts.get(classroom.id, 0))

# endregion
