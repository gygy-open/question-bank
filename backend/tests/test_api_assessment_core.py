"""名册 API:批量导入、班级成员、团队权限,以及有名册的团队不能删除。"""

import pytest

from app.core.security import create_access_token
from app.models.assessment import (
    Classroom,
    ClassroomStudent,
    Student,
)
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.team import Team, TeamMember
from app.models.user import User

API = "/api/v1"


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id)}"}


# --------------------------------------------------------------------------- #
# seed helpers
# --------------------------------------------------------------------------- #
async def _seed_user(db_session, *, username: str, is_superuser: bool = False) -> User:
    user = User(
        username=username, full_name=username, hashed_password="x",
        is_active=True, is_superuser=is_superuser,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


async def _seed_subject(db_session, *, name="数学", slug="math") -> Subject:
    subject = Subject(name=name, slug=slug)
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)
    return subject


async def _grant(db_session, user, subject, role) -> None:
    db_session.add(SubjectMember(user_id=user.id, subject_id=subject.id, role=role))
    await db_session.commit()


async def _seed_classroom(db_session, *, owner_id: int, name="一班", students=2) -> Classroom:
    classroom = Classroom(owner_type="user", owner_id=owner_id, name=name)
    db_session.add(classroom)
    await db_session.commit()
    await db_session.refresh(classroom)
    for i in range(students):
        student = Student(owner_type="user", owner_id=owner_id, student_no=f"{name}-{i:03d}", name=f"学生{i}")
        db_session.add(student)
        await db_session.commit()
        await db_session.refresh(student)
        db_session.add(ClassroomStudent(classroom_id=classroom.id, student_id=student.id))
    await db_session.commit()
    return classroom


# --------------------------------------------------------------------------- #
# fixtures
# --------------------------------------------------------------------------- #
@pytest.fixture
async def ctx(db_session):
    admin = await _seed_user(db_session, username="admin", is_superuser=True)
    subject = await _seed_subject(db_session)
    subject2 = await _seed_subject(db_session, name="物理", slug="phys")
    editor = await _seed_user(db_session, username="editor")
    viewer = await _seed_user(db_session, username="viewer")
    manager = await _seed_user(db_session, username="manager")
    outsider = await _seed_user(db_session, username="outsider")
    for u, role in [(editor, "editor"), (viewer, "viewer"), (manager, "manager")]:
        await _grant(db_session, u, subject, role)
    await _grant(db_session, manager, subject2, "manager")
    return {
        "admin": admin, "subject": subject, "subject2": subject2,
        "editor": editor, "viewer": viewer, "manager": manager, "outsider": outsider,
    }


# --------------------------------------------------------------------------- #
# 团队空间权限矩阵(与题库角色无关)
# --------------------------------------------------------------------------- #
async def _seed_team(db_session, ctx, roles: dict) -> Team:
    team = Team(name="高一数学备课组")
    db_session.add(team)
    await db_session.flush()
    for username, role in roles.items():
        db_session.add(TeamMember(team_id=team.id, user_id=ctx[username].id, role=role))
    await db_session.commit()
    await db_session.refresh(team)
    return team


async def _seed_team_roster(db_session, team) -> Classroom:
    """团队空间:一个班级 + 一名学生。"""
    classroom = Classroom(owner_type="team", owner_id=team.id, name="一班")
    student = Student(owner_type="team", owner_id=team.id, student_no="T001", name="团队学生")
    db_session.add_all([classroom, student])
    await db_session.flush()
    db_session.add(ClassroomStudent(classroom_id=classroom.id, student_id=student.id))
    await db_session.commit()
    return classroom


async def test_team_with_roster_cannot_be_deleted(client, ctx, db_session):
    """团队名下仍有名册时拒绝删除,避免孤儿数据。"""
    team = await _seed_team(db_session, ctx, {"manager": "manager"})
    db_session.add(Student(owner_type="team", owner_id=team.id, student_no="T001", name="x"))
    await db_session.commit()
    r = await client.delete(f"{API}/teams/{team.id}", headers=_auth(ctx["manager"]))
    assert r.status_code == 409
    assert r.json()["code"] == "team.has_content"


# --------------------------------------------------------------------------- #
# 批量导入学生
# --------------------------------------------------------------------------- #
async def test_batch_import_students_reuses_existing_and_joins_classroom(client, ctx, db_session):
    """重复粘贴同一份名单:已存在学号复用原档案,全部学生加入所选班级且不重复。"""
    mgr = ctx["manager"]
    h = _auth(mgr)
    classroom = await _seed_classroom(db_session, owner_id=mgr.id, name="三班", students=0)
    body = {
        "classroom_id": classroom.id,
        "students": [
            {"student_no": "2024001", "name": "张三"},
            {"student_no": "2024002", "name": "李四"},
            {"student_no": "2024001", "name": "张三(重复行)"},
        ],
    }
    r = await client.post(f"{API}/students/batch", json=body, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["created_count"] == 2 and r.json()["existing_count"] == 0

    r = await client.post(f"{API}/students/batch", json=body, headers=h)
    assert r.json()["created_count"] == 0 and r.json()["existing_count"] == 2

    r = await client.get(f"{API}/classrooms/{classroom.id}/students", headers=h)
    assert [s["name"] for s in r.json()] == ["张三", "李四"]
    r = await client.get(f"{API}/classrooms", headers=h)
    assert r.json()[0]["member_count"] == 2


async def test_roster_views_and_membership(client, ctx, db_session):
    """按班级 / 未分班筛选学生;加入与移出班级幂等,移出后学生仍在名单里。"""
    mgr = ctx["manager"]
    h = _auth(mgr)
    first = await _seed_classroom(db_session, owner_id=mgr.id, name="一班", students=2)
    second = await _seed_classroom(db_session, owner_id=mgr.id, name="二班", students=1)

    async def listed(**params) -> dict[str, list[str]]:
        r = await client.get(f"{API}/students", params=params, headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["total"] == len(body["items"])
        return {s["student_no"]: [c["name"] for c in s["classrooms"]] for s in body["items"]}

    assert await listed(classroom_id=first.id) == {"一班-000": ["一班"], "一班-001": ["一班"]}
    assert await listed(classroom_id=first.id, keyword="001") == {"一班-001": ["一班"]}
    assert await listed(unassigned=True) == {}

    r = await client.get(f"{API}/students", params={"keyword": "一班-000"}, headers=h)
    sid = r.json()["items"][0]["id"]
    for _ in range(2):
        r = await client.post(
            f"{API}/classrooms/{second.id}/students", json={"student_ids": [sid]}, headers=h
        )
        assert r.status_code == 200 and r.json()["member_count"] == 2, r.text
    assert (await listed(classroom_id=second.id))["一班-000"] == ["一班", "二班"]

    for classroom in (first, second, second):
        r = await client.delete(f"{API}/classrooms/{classroom.id}/students/{sid}", headers=h)
        assert r.status_code == 204, r.text
    assert await listed(unassigned=True) == {"一班-000": []}

    # 其他空间的学生不能加入本班
    foreign = Student(owner_type="user", owner_id=ctx["editor"].id, student_no="X1", name="外部")
    db_session.add(foreign)
    await db_session.commit()
    r = await client.post(
        f"{API}/classrooms/{first.id}/students", json={"student_ids": [foreign.id]}, headers=h
    )
    assert r.status_code == 422


async def test_team_viewer_cannot_change_roster(client, ctx, db_session):
    """团队 viewer 对改名 / 删除 / 成员增减一律 403,非成员 404。"""
    team = await _seed_team(db_session, ctx, {"manager": "manager", "viewer": "viewer"})
    classroom = await _seed_team_roster(db_session, team)
    r = await client.get(f"{API}/students?owner=team:{team.id}", headers=_auth(ctx["viewer"]))
    sid = r.json()["items"][0]["id"]
    calls = [
        ("PATCH", f"/students/{sid}", {"name": "x"}),
        ("DELETE", f"/students/{sid}", None),
        ("PATCH", f"/classrooms/{classroom.id}", {"name": "x"}),
        ("DELETE", f"/classrooms/{classroom.id}", None),
        ("POST", f"/classrooms/{classroom.id}/students", {"student_ids": [sid]}),
        ("DELETE", f"/classrooms/{classroom.id}/students/{sid}", None),
    ]
    for actor, expected in (("viewer", 403), ("outsider", 404)):
        for method, path, body in calls:
            r = await client.request(method, f"{API}{path}", json=body, headers=_auth(ctx[actor]))
            assert r.status_code == expected, (actor, method, path, r.text)
