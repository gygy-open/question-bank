"""组稿域门禁的聚焦测试。

组稿按归属(owner_type + owner_id:个人或团队)及协作者授权判定权限:
- 团队内按团队角色(viewer / editor / admin)与超管控制读写;非成员不可见(404)或不可写(403/404)。
- 个人稿件仅归属者本人(及超管/受邀协作者)可读写,不依赖题库成员身份。
"""
import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.composition import Composition, OwnerType
from app.models.subject import Subject
from app.models.team import Team, TeamMember
from app.models.user import User

API = "/api/v1"


async def _seed_user(db_session, *, username, is_superuser=False) -> User:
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


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id)}"}


@pytest.fixture
async def ctx(db_session):
    admin = await _seed_user(db_session, username="admin", is_superuser=True)
    viewer = await _seed_user(db_session, username="viewer")
    editor = await _seed_user(db_session, username="editor")
    manager = await _seed_user(db_session, username="manager")
    outsider = await _seed_user(db_session, username="outsider")

    subject = await _seed_subject(db_session)
    team = Team(name="数学教研组")
    db_session.add(team)
    await db_session.flush()
    db_session.add_all([
        TeamMember(team_id=team.id, user_id=viewer.id, role="viewer"),
        TeamMember(team_id=team.id, user_id=editor.id, role="editor"),
        TeamMember(team_id=team.id, user_id=manager.id, role="manager"),
    ])

    # 由 editor 建一份团队稿件作为读写目标。
    comp = Composition(
        title="期中卷",
        default_subject_id=subject.id,
        owner_type=OwnerType.TEAM.value,
        owner_id=team.id,
        created_by=editor.id,
        revision=1,
    )
    db_session.add(comp)
    await db_session.commit()
    await db_session.refresh(comp)

    return {
        "admin": admin, "viewer": viewer, "editor": editor, "manager": manager,
        "outsider": outsider, "subject": subject, "team": team, "comp": comp,
    }


# --------------------------------------------------------------------------- #
# 读路径 —— 团队成员可见,非成员 404
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "actor, expected",
    [("viewer", 200), ("editor", 200), ("manager", 200), ("admin", 200), ("outsider", 404)],
)
async def test_list_compositions_permission_matrix(client, ctx, actor, expected):
    r = await client.get(
        f"{API}/compositions?owner=team:{ctx['team'].id}",
        headers=_auth(ctx[actor]),
    )
    assert r.status_code == expected


@pytest.mark.parametrize(
    "actor, expected",
    [("viewer", 200), ("editor", 200), ("manager", 200), ("admin", 200), ("outsider", 404)],
)
async def test_list_folders_permission_matrix(client, ctx, actor, expected):
    r = await client.get(
        f"{API}/folders?owner=team:{ctx['team'].id}",
        headers=_auth(ctx[actor]),
    )
    assert r.status_code == expected


@pytest.mark.parametrize(
    "path_suffix",
    ["", "/question-revisions", "/question-group-revisions", "/versions", "/events"],
)
async def test_composition_reads_reject_non_member(client, ctx, path_suffix):
    """稿件维度的读路径全部要成员/协作者身份,不能靠任一入口绕过。"""
    cid = ctx["comp"].id
    r = await client.get(
        f"{API}/compositions/{cid}{path_suffix}",
        headers=_auth(ctx["outsider"]),
    )
    assert r.status_code == 404


# --------------------------------------------------------------------------- #
# 写路径 —— 团队 editor/admin 或超管
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "actor, expected",
    [("editor", 201), ("manager", 201), ("admin", 201), ("viewer", 403), ("outsider", 403)],
)
async def test_create_composition_permission_matrix(client, ctx, actor, expected):
    r = await client.post(
        f"{API}/compositions",
        json={"title": "新稿", "owner_type": "team", "owner_id": ctx["team"].id},
        headers=_auth(ctx[actor]),
    )
    assert r.status_code == expected


@pytest.mark.parametrize(
    "actor, expected",
    [("editor", 201), ("manager", 201), ("admin", 201), ("viewer", 403), ("outsider", 403)],
)
async def test_create_folder_permission_matrix(client, ctx, actor, expected):
    r = await client.post(
        f"{API}/folders",
        json={"name": "目录", "owner_type": "team", "owner_id": ctx["team"].id},
        headers=_auth(ctx[actor]),
    )
    assert r.status_code == expected


@pytest.mark.parametrize(
    "actor, expected",
    [("editor", 200), ("manager", 200), ("admin", 200), ("viewer", 403), ("outsider", 404)],
)
async def test_update_composition_permission_matrix(client, ctx, actor, expected):
    cid = ctx["comp"].id
    r = await client.patch(
        f"{API}/compositions/{cid}",
        json={"expected_revision": 1, "title": "改名"},
        headers=_auth(ctx[actor]),
    )
    assert r.status_code == expected


@pytest.mark.parametrize(
    "actor, expected",
    [("editor", 200), ("manager", 200), ("admin", 200), ("viewer", 403), ("outsider", 404)],
)
async def test_replace_nodes_permission_matrix(client, ctx, actor, expected):
    cid = ctx["comp"].id
    r = await client.put(
        f"{API}/compositions/{cid}/nodes",
        json={"expected_revision": 1, "nodes": []},
        headers=_auth(ctx[actor]),
    )
    assert r.status_code == expected


# --------------------------------------------------------------------------- #
# 边界:个人稿件不依赖题库成员 / 未知团队 / 撤销成员
# --------------------------------------------------------------------------- #
async def test_personal_composition_accessible_without_subject_membership(client, ctx, db_session):
    """无任何题库/团队成员身份的用户仍可读写自己的个人稿件,但他人不可见。"""
    comp = Composition(
        title="我的草稿",
        default_subject_id=None,
        owner_type=OwnerType.USER.value,
        owner_id=ctx["outsider"].id,
        created_by=ctx["outsider"].id,
        revision=1,
    )
    db_session.add(comp)
    await db_session.commit()
    await db_session.refresh(comp)

    h = _auth(ctx["outsider"])
    assert (await client.get(f"{API}/compositions/{comp.id}", headers=h)).status_code == 200
    assert (await client.patch(
        f"{API}/compositions/{comp.id}",
        json={"expected_revision": 1, "title": "x"}, headers=h,
    )).status_code == 200
    assert (await client.get(f"{API}/compositions/{comp.id}", headers=_auth(ctx["editor"]))).status_code == 404


async def test_unknown_team_is_404(client, ctx):
    r = await client.get(
        f"{API}/compositions?owner=team:999999", headers=_auth(ctx["outsider"])
    )
    assert r.status_code == 404


async def test_revoked_member_loses_write_access(client, ctx, db_session):
    """撤销团队成员关系后立即失去写权限。"""
    tid = ctx["team"].id
    h = _auth(ctx["editor"])
    r = await client.post(
        f"{API}/compositions", json={"title": "a", "owner_type": "team", "owner_id": tid}, headers=h
    )
    assert r.status_code == 201

    member = (
        await db_session.execute(
            select(TeamMember).where(
                TeamMember.user_id == ctx["editor"].id,
                TeamMember.team_id == tid,
            )
        )
    ).scalar_one()
    await db_session.delete(member)
    await db_session.commit()

    r = await client.post(
        f"{API}/compositions", json={"title": "b", "owner_type": "team", "owner_id": tid}, headers=h
    )
    assert r.status_code == 403
