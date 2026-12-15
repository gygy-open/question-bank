"""Dashboard 统计口径:学科隔离、软删除、私有题可见性、权限与趋势补零。"""
import json
from datetime import datetime, timedelta

import pytest

from app.core.security import create_access_token
from app.models.activity_log import ActivityLog
from app.models.composition import (
    Composition,
    CompositionGrant,
    CompositionNode,
    CompositionNodeKind,
    CompositionSource,
    CompositionVersion,
    GrantRole,
    NODE_TYPE_QUESTION,
    OwnerType,
)
from app.models.import_task import ImportTask, ImportTaskStatus
from app.models.knowledge_point import KnowledgePoint
from app.models.question import Question, QuestionType, QuestionVisibility
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.team import Team, TeamMember, TeamRole
from app.models.user import User

API = "/api/v1"
_DOC = json.dumps({"type": "doc", "content": [{"type": "paragraph"}]})


def _auth(user: User) -> dict:
    return {"Authorization": "Bearer " + create_access_token(user.id)}


async def _add(db, obj):
    db.add(obj)
    await db.commit()
    await db.refresh(obj)
    return obj


@pytest.fixture
async def ctx(db_session):
    db = db_session
    math = await _add(db, Subject(name="数学", slug="math"))
    phys = await _add(db, Subject(name="物理", slug="phys"))
    editor = await _add(db, User(username="editor", full_name="Ed", hashed_password="x", is_active=True))
    other = await _add(db, User(username="other", hashed_password="x", is_active=True))
    outsider = await _add(db, User(username="outsider", hashed_password="x", is_active=True))
    for u in (editor, other):
        db.add(SubjectMember(user_id=u.id, subject_id=math.id, role="editor"))
    await db.commit()

    kp_a = await _add(db, KnowledgePoint(name="函数", slug="fn", subject_id=math.id))
    kp_b = await _add(db, KnowledgePoint(name="几何", slug="geo", subject_id=math.id))

    def q(**kw):
        base = dict(content=_DOC, q_type=QuestionType.SINGLE_CHOICE, subject_id=math.id,
                    created_by=editor.id, difficulty=2, status="draft")
        base.update(kw)
        return Question(**base)

    now = datetime.utcnow()
    q1 = await _add(db, q(status="published", created_at=now - timedelta(days=60)))
    await _add(db, q(q_type=QuestionType.FREE_RESPONSE, status="pending", difficulty=5))
    await _add(db, q(status="draft", created_by=other.id, created_at=now - timedelta(days=2)))
    # 别人的私有题:editor 不应计入。
    await _add(db, q(created_by=other.id, visibility=QuestionVisibility.PRIVATE.value))
    # 软删除:不计入。
    await _add(db, q(deleted_at=now))
    # 其他学科:不计入。
    await _add(db, q(subject_id=phys.id))

    await db.refresh(q1, ["knowledge_points"])
    q1.knowledge_points.append(kp_a)
    db.add(ActivityLog(user_id=other.id, action="review", resource_type="question", resource_id=q1.id))
    await db.commit()
    return {"math": math, "phys": phys, "editor": editor, "other": other,
            "outsider": outsider, "kp_a": kp_a, "kp_b": kp_b}


async def test_stats_scope_and_visibility(client, ctx):
    r = await client.get(f"{API}/dashboard/stats", params={"subject_id": ctx["math"].id},
                         headers=_auth(ctx["editor"]))
    assert r.status_code == 200, r.text
    data = r.json()
    ov = data["overview"]
    assert ov["total_questions"] == 3
    assert ov["new_questions_7d"] == 2
    assert ov["published"] == 1
    assert ov["pending"] == 1
    assert ov["knowledge_points"] == 2

    dist = data["distribution"]
    q_type = {i["key"]: i["count"] for i in dist["q_type"]}
    assert q_type["single_choice"] == 2 and q_type["free_response"] == 1
    assert [i["key"] for i in dist["difficulty"]] == ["1", "2", "3", "4", "5"]
    assert {i["key"]: i["count"] for i in dist["difficulty"]}["5"] == 1
    assert {i["key"]: i["count"] for i in dist["visibility"]}["private"] == 0

    kc = data["knowledge_coverage"]
    assert kc["total"] == 2 and kc["covered"] == 1
    assert kc["top"] == [{"id": ctx["kp_a"].id, "name": "函数", "count": 1}]
    assert [k["id"] for k in kc["uncovered"]] == [ctx["kp_b"].id]
    assert kc["questions_without_kp"] == 2
    assert kc["questions_without_tag"] == 3

    trend = data["trend"]
    assert len(trend) == 30
    assert trend[0]["total"] == 1  # 60 天前那道题作为基线
    assert trend[-1]["total"] == 3
    assert sum(p["created"] for p in trend) == 2


async def test_private_visible_to_creator(client, ctx):
    r = await client.get(f"{API}/dashboard/stats", params={"subject_id": ctx["math"].id},
                         headers=_auth(ctx["other"]))
    assert r.status_code == 200, r.text
    assert r.json()["overview"]["total_questions"] == 4


async def test_outsider_forbidden(client, ctx):
    for path in ("stats", "contributors"):
        r = await client.get(f"{API}/dashboard/{path}", params={"subject_id": ctx["math"].id},
                             headers=_auth(ctx["outsider"]))
        assert r.status_code == 403, r.text


async def test_contributors(client, ctx):
    r = await client.get(f"{API}/dashboard/contributors",
                         params={"subject_id": ctx["math"].id, "days": 30},
                         headers=_auth(ctx["editor"]))
    assert r.status_code == 200, r.text
    items = {i["username"]: i for i in r.json()["items"]}
    # editor: 近 30 天建了 1 道可见题(60 天前的不算);other: 1 道公开题 + 1 次审核(私有题对 editor 不可见)。
    assert items["editor"]["created"] == 1 and items["editor"]["reviewed"] == 0
    assert items["other"]["created"] == 1 and items["other"]["reviewed"] == 1

    r = await client.get(f"{API}/dashboard/contributors",
                         params={"subject_id": ctx["math"].id, "days": 90},
                         headers=_auth(ctx["editor"]))
    assert {i["username"]: i for i in r.json()["items"]}["editor"]["created"] == 2


async def test_dashboard_home_multi_bank_roles_and_alerts(client, db_session):
    """验证 /dashboard/home 的跨题库聚合、按审题权限过滤待审数、组稿提醒、导入任务、趋势切换与协作标识。"""
    db = db_session
    math = await _add(db, Subject(name="数学", slug="home-math"))
    phys = await _add(db, Subject(name="物理", slug="home-phys"))
    chem = await _add(db, Subject(name="化学", slug="home-chem"))

    alice = await _add(db, User(username="home_alice", full_name="Alice", hashed_password="x", is_active=True))
    bob = await _add(db, User(username="home_bob", full_name="Bob", hashed_password="x", is_active=True))

    # Alice 在数学是 editor（有审题权），在物理是 viewer（只读，不应计入待我审核），不在化学
    db.add(SubjectMember(user_id=alice.id, subject_id=math.id, role="editor"))
    db.add(SubjectMember(user_id=alice.id, subject_id=phys.id, role="viewer"))
    db.add(SubjectMember(user_id=bob.id, subject_id=math.id, role="editor"))
    db.add(SubjectMember(user_id=bob.id, subject_id=phys.id, role="editor"))
    await db.commit()

    kp_math = await _add(db, KnowledgePoint(name="代数", slug="alg", subject_id=math.id))
    now = datetime.utcnow()

    q_math_1 = await _add(db, Question(
        content=_DOC, q_type=QuestionType.SINGLE_CHOICE, subject_id=math.id,
        created_by=alice.id, difficulty=2, status="pending", content_revision=2,
        created_at=now - timedelta(days=1),
    ))
    q_math_2 = await _add(db, Question(
        content=_DOC, q_type=QuestionType.SINGLE_CHOICE, subject_id=math.id,
        created_by=bob.id, difficulty=2, status="published", content_revision=1,
        created_at=now - timedelta(days=2),
    ))
    # 物理题库中的待审题：Alice 仅只读，不应计入 pending_review_questions
    await _add(db, Question(
        content=_DOC, q_type=QuestionType.SINGLE_CHOICE, subject_id=phys.id,
        created_by=bob.id, difficulty=3, status="pending", content_revision=1,
        created_at=now - timedelta(days=1),
    ))
    # 化学题库：Alice 无权访问，不计入任何指标
    await _add(db, Question(
        content=_DOC, q_type=QuestionType.SINGLE_CHOICE, subject_id=chem.id,
        created_by=bob.id, difficulty=2, status="pending", content_revision=1,
    ))

    await db.refresh(q_math_1, ["knowledge_points"])
    q_math_1.knowledge_points.append(kp_math)
    await db.commit()

    # 团队与组稿：个人稿（含原题待同步节点）、团队稿、他人共享稿（含受限来源）
    team = await _add(db, Team(name="理科教研组"))
    db.add(TeamMember(team_id=team.id, user_id=alice.id, role=TeamRole.EDITOR.value))
    db.add(TeamMember(team_id=team.id, user_id=bob.id, role=TeamRole.MANAGER.value))
    await db.commit()

    comp_me = await _add(db, Composition(
        title="Alice 个人练习卷",
        owner_type=OwnerType.USER.value,
        owner_id=alice.id,
        created_by=alice.id,
        updated_by=alice.id,
    ))
    # 节点钉住 revision=1，而 q_math_1 当前 content_revision=2 -> 应计入 outdated
    await _add(db, CompositionNode(
        id="n-outdated",
        composition_id=comp_me.id,
        node_kind=CompositionNodeKind.BLOCK,
        node_type=NODE_TYPE_QUESTION,
        position=0,
        question_id=q_math_1.id,
        question_revision=1,
        content={"type": "doc", "content": []},
    ))
    await _add(db, CompositionVersion(
        composition_id=comp_me.id,
        version_no=1,
        source_revision=1,
        title=comp_me.title,
        snapshot={},
        finalized_by=alice.id,
        finalized_at=now - timedelta(days=3),
    ))

    comp_team = await _add(db, Composition(
        title="教研组月考卷",
        owner_type=OwnerType.TEAM.value,
        owner_id=team.id,
        created_by=bob.id,
        updated_by=bob.id,
    ))
    comp_shared = await _add(db, Composition(
        title="Bob 共享讲义",
        owner_type=OwnerType.USER.value,
        owner_id=bob.id,
        created_by=bob.id,
        updated_by=bob.id,
    ))
    await _add(db, CompositionGrant(
        composition_id=comp_shared.id,
        principal_type=OwnerType.USER.value,
        principal_id=alice.id,
        role=GrantRole.VIEWER.value,
    ))
    # 受限来源：来自 Alice 无权访问的化学题库 -> 应计入 restricted
    await _add(db, CompositionSource(
        composition_id=comp_shared.id,
        holder_type="node",
        holder_id="n-restricted",
        source_type="question",
        source_id=9999,
        subject_id=chem.id,
        is_restricted=False,
    ))

    # 跨题库导入任务：1 待审核 + 1 暂停 + 1 已完成（不计入待处理）
    await _add(db, ImportTask(
        user_id=alice.id, subject_id=math.id, file_path="/tmp/a.docx",
        original_filename="七上期中.docx", file_type="docx",
        status=ImportTaskStatus.REVIEW_READY,
    ))
    await _add(db, ImportTask(
        user_id=alice.id, subject_id=phys.id, file_path="/tmp/b.docx",
        original_filename="力学专题.docx", file_type="docx",
        status=ImportTaskStatus.PAUSED, paused_reason="quota",
    ))
    await _add(db, ImportTask(
        user_id=alice.id, subject_id=math.id, file_path="/tmp/c.docx",
        original_filename="已入库.docx", file_type="docx",
        status=ImportTaskStatus.COMPLETED,
    ))

    # 请求 trend_scope=all
    r = await client.get(f"{API}/dashboard/home", headers=_auth(alice))
    assert r.status_code == 200, r.text
    data = r.json()
    ov = data["overview"]
    assert ov["total_questions"] == 3  # 数学 2 + 物理 1（不含化学）
    assert ov["pending_review_questions"] == 1  # 仅数学（editor），不含物理（viewer）
    assert ov["actionable_imports"] == 2
    assert ov["compositions_total"] == 3
    assert ov["compositions_personal"] == 1
    assert ov["compositions_collab"] == 2
    assert ov["accessible_banks"] == 2
    assert ov["team_count"] == 1
    assert ov["has_any_syllabus"] is True
    assert ov["my_created_7d"] == 1
    assert ov["my_finalized_30d"] == 1
    assert data["has_collaboration"] is True

    # 导入列表应包含题库名与状态
    assert data["import_attention_total"] == 2
    imp_by_name = {i["original_filename"]: i for i in data["recent_imports"]}
    assert imp_by_name["七上期中.docx"]["subject_name"] == "数学"
    assert imp_by_name["力学专题.docx"]["status"] == "paused"
    assert imp_by_name["力学专题.docx"]["paused_reason"] == "quota"

    # 组稿提醒
    att = data["attention"]
    assert att["review_ready_imports"] == 1
    assert att["paused_imports"] == 1
    assert att["failed_imports"] == 0
    assert att["outdated_compositions_total"] == 1
    assert att["outdated_compositions"][0]["id"] == comp_me.id
    assert att["restricted_compositions_total"] == 1
    assert att["restricted_compositions"][0]["id"] == comp_shared.id

    # 分库摘要
    banks = {b["name"]: b for b in data["banks"]}
    assert banks["数学"]["can_review"] is True
    assert banks["数学"]["pending_questions"] == 1
    assert banks["数学"]["knowledge_points_total"] == 1
    assert banks["数学"]["knowledge_points_covered"] == 1
    assert banks["物理"]["can_review"] is False
    assert banks["物理"]["pending_questions"] == 1

    # 协作动态仅包含团队稿与共享稿
    collab_ids = {c["composition_id"] for c in data["collab_feed"]}
    assert collab_ids == {comp_team.id, comp_shared.id}

    # 切换 trend_scope=mine 时仅统计 Alice 创建的 1 道题
    r_mine = await client.get(
        f"{API}/dashboard/home", params={"trend_scope": "mine"}, headers=_auth(alice)
    )
    assert r_mine.status_code == 200, r_mine.text
    assert r_mine.json()["trend_scope"] == "mine"
    assert sum(p["created"] for p in r_mine.json()["trend"]) == 1


async def test_dashboard_home_zero_banks_and_solo_mode(client, db_session):
    """验证 0 题库用户在单人模式下访问 /dashboard/home 不报错，且 has_collaboration=False。"""
    db = db_session
    solo = await _add(db, User(username="solo_user", hashed_password="x", is_active=True))
    await _add(db, Composition(
        title="独立个人稿",
        owner_type=OwnerType.USER.value,
        owner_id=solo.id,
        created_by=solo.id,
    ))

    r = await client.get(f"{API}/dashboard/home", headers=_auth(solo))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["overview"]["accessible_banks"] == 0
    assert data["overview"]["total_questions"] == 0
    assert data["overview"]["compositions_personal"] == 1
    assert data["has_collaboration"] is False
    assert data["collab_feed"] == []
    assert len(data["trend"]) == 30
    assert data["recent_compositions"][0]["owner_kind"] == "me"


async def test_subject_appearance_and_auto_slug(client, db_session):
    """验证题库创建支持省略 slug 自动生成、读写 icon/color，以及 /dashboard/home 透传外观字段。"""
    db = db_session
    admin = await _add(
        db,
        User(username="appearance_admin", hashed_password="x", is_active=True, is_superuser=True),
    )

    # 1. 创建纯中文题库且省略 slug，同时传入 icon 和 color
    r_create = await client.post(
        f"{API}/subjects",
        json={"name": "七上错题精选", "icon": "target", "color": "emerald", "required_review_count": 2},
        headers=_auth(admin),
    )
    assert r_create.status_code == 200, r_create.text
    created = r_create.json()
    assert created["slug"].startswith("bank-")
    assert created["icon"] == "target"
    assert created["color"] == "emerald"
    assert created["required_review_count"] == 2

    # 2. /dashboard/home 应透传 icon 和 color
    r_home = await client.get(f"{API}/dashboard/home", headers=_auth(admin))
    assert r_home.status_code == 200, r_home.text
    bank = next(b for b in r_home.json()["banks"] if b["id"] == created["id"])
    assert bank["icon"] == "target"
    assert bank["color"] == "emerald"

    # 3. 更新 icon/color 为空串应规范化为 None（回退自动规则）
    r_update = await client.put(
        f"{API}/subjects/{created['id']}",
        json={"icon": "  ", "color": ""},
        headers=_auth(admin),
    )
    assert r_update.status_code == 200, r_update.text
    updated = r_update.json()
    assert updated["icon"] is None
    assert updated["color"] is None
