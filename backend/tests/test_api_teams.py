"""P2 团队管理 API 与领域规则测试。"""
import pytest
from sqlalchemy import select

from app.core.permissions import SubjectRole
from app.core.security import create_access_token, get_password_hash
from app.models.activity_log import ActivityLog
from app.models.subject import Subject
from app.models.team import Team
from app.models.user import User


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


async def _make_user(db, username: str, *, is_superuser: bool = False, is_active: bool = True) -> User:
    u = User(
        username=username,
        full_name=username,
        hashed_password=get_password_hash("password"),
        is_superuser=is_superuser,
        is_active=is_active,
    )
    db.add(u)
    await db.commit()
    await db.refresh(u)
    return u


@pytest.mark.asyncio
async def test_team_crud_and_member_lifecycle(client, db_session):
    alice = await _make_user(db_session, "alice_team")
    bob = await _make_user(db_session, "bob_team")
    inactive = await _make_user(db_session, "inactive_team", is_active=False)

    # 任意已登录用户均可创建团队，自动成为 manager
    res = await client.post(
        "/api/v1/teams",
        json={"name": "初二数学组", "description": "跨题库教研"},
        headers=_auth(alice),
    )
    assert res.status_code == 201
    team = res.json()
    assert team["name"] == "初二数学组"
    assert team["my_role"] == "manager"
    assert team["member_count"] == 1
    assert team["is_legacy"] is False
    tid = team["id"]

    # 未加入团队的 bob 看不到该团队
    res_bob_list = await client.get("/api/v1/teams", headers=_auth(bob))
    assert res_bob_list.status_code == 200
    assert [t["id"] for t in res_bob_list.json()] == []

    # 不能添加已停用用户
    res_inactive = await client.put(
        f"/api/v1/teams/{tid}/members/{inactive.id}",
        json={"role": "viewer"},
        headers=_auth(alice),
    )
    assert res_inactive.status_code == 400
    assert res_inactive.json()["code"] == "team.user_inactive"

    # 添加 bob 为 viewer -> 升级为 editor
    res_add = await client.put(
        f"/api/v1/teams/{tid}/members/{bob.id}",
        json={"role": "viewer"},
        headers=_auth(alice),
    )
    assert res_add.status_code == 200
    assert res_add.json()["role"] == "viewer"

    # bob 不是 manager，不能修改团队信息
    res_bob_patch = await client.patch(
        f"/api/v1/teams/{tid}",
        json={"name": "非法改名"},
        headers=_auth(bob),
    )
    assert res_bob_patch.status_code == 403

    # 不能把最后一个 manager (alice) 降级或移除
    res_last = await client.put(
        f"/api/v1/teams/{tid}/members/{alice.id}",
        json={"role": "editor"},
        headers=_auth(alice),
    )
    assert res_last.status_code == 400
    assert res_last.json()["code"] == "team.last_manager"

    res_del_last = await client.delete(
        f"/api/v1/teams/{tid}/members/{alice.id}",
        headers=_auth(alice),
    )
    assert res_del_last.status_code == 400
    assert res_del_last.json()["code"] == "team.last_manager"

    # 移除 bob 并软删除团队
    res_rm = await client.delete(
        f"/api/v1/teams/{tid}/members/{bob.id}",
        headers=_auth(alice),
    )
    assert res_rm.status_code == 204

    res_del = await client.delete(f"/api/v1/teams/{tid}", headers=_auth(alice))
    assert res_del.status_code == 204

    res_after = await client.get("/api/v1/teams", headers=_auth(alice))
    assert res_after.json() == []

    # 审计日志应包含创建、成员增删与删除记录
    logs = (
        await db_session.execute(
            select(ActivityLog.action).where(
                ActivityLog.resource_type == "team",
                ActivityLog.resource_id == tid,
            )
        )
    ).scalars().all()
    assert "team.create" in logs
    assert "team.member_upsert" in logs
    assert "team.member_remove" in logs
    assert "team.delete" in logs


@pytest.mark.asyncio
async def test_legacy_bank_team_derived_members_and_convert(client, db_session, grant_role):
    mgr = await _make_user(db_session, "bank_mgr")
    viewer = await _make_user(db_session, "bank_viewer")
    newcomer = await _make_user(db_session, "bank_newcomer")

    subject = Subject(name="七上数学", slug="math-7a")
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)

    await grant_role(mgr, subject, SubjectRole.MANAGER)
    await grant_role(viewer, subject, SubjectRole.VIEWER)

    # 模拟迁移创建的关联题库团队
    legacy_team = Team(name="七上数学", legacy_subject_id=subject.id)
    db_session.add(legacy_team)
    await db_session.commit()
    await db_session.refresh(legacy_team)

    # 成员实时从 subject_members 派生
    res_members = await client.get(
        f"/api/v1/teams/{legacy_team.id}/members", headers=_auth(viewer)
    )
    assert res_members.status_code == 200
    roles = {m["user_id"]: m["role"] for m in res_members.json()}
    assert roles == {mgr.id: "manager", viewer.id: "viewer"}

    # 关联题库团队不能直接加人
    res_ro = await client.put(
        f"/api/v1/teams/{legacy_team.id}/members/{newcomer.id}",
        json={"role": "viewer"},
        headers=_auth(mgr),
    )
    assert res_ro.status_code == 400
    assert res_ro.json()["code"] == "team.legacy_readonly"

    # 题库新增成员时，派生成员实时可见
    await grant_role(newcomer, subject, SubjectRole.EDITOR)
    res_members2 = await client.get(
        f"/api/v1/teams/{legacy_team.id}/members", headers=_auth(newcomer)
    )
    assert res_members2.status_code == 200
    assert newcomer.id in {m["user_id"] for m in res_members2.json()}

    # 转为独立团队：复制成员并清空 legacy_subject_id
    res_conv = await client.post(
        f"/api/v1/teams/{legacy_team.id}/convert-standalone",
        headers=_auth(mgr),
    )
    assert res_conv.status_code == 200
    body = res_conv.json()
    assert body["is_legacy"] is False
    assert body["legacy_subject_id"] is None
    assert body["member_count"] == 3

    # 转换后可以直接修改成员角色
    res_edit = await client.put(
        f"/api/v1/teams/{legacy_team.id}/members/{viewer.id}",
        json={"role": "editor"},
        headers=_auth(mgr),
    )
    assert res_edit.status_code == 200
    assert res_edit.json()["role"] == "editor"
