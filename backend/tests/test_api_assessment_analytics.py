"""评测知识点学情诊断 API 测试。

覆盖:
- 按知识点聚合得分率、失分率、满分/零分人次，并按得分率升序排列（最薄弱在前）；
- 一题关联多个知识点时同时计入各知识点；
- 未关联知识点的题目计入 untagged_item_count；
- 缺考/未评分作答不进入分母；
- 空间可见性（非任务所属空间的用户 404）；
- 错题本按 settings 沉淀（阈值 / 作文标签默认排除 / 可整份关闭），但个人学情全部计入；
- 开始批改后错题设置锁定；多班对比与按班筛选；无题库权限的错题只计 hidden_count。
"""
import json
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select, update

from app.core.security import create_access_token
from app.models.assessment import (
    AssessmentParticipation,
    Classroom,
    ClassroomStudent,
    Student,
    assessment_item_knowledge_points,
)
from app.models.tag import Tag
from app.models.team import Team, TeamMember
from app.models.knowledge_point import KnowledgePoint
from app.models.question import Question, QuestionType, question_knowledge_points, question_tags
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.user import User
from app.models.assessment import AssessmentItem, LearningRecord, StudentMistake
from app.services import learning_record_service

API = "/api/v1"


def _uid() -> str:
    return str(uuid.uuid4())


def _rich_doc(text: str) -> dict:
    return {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]}


def _auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


async def _seed_user(db_session, *, username: str, is_superuser: bool = False) -> User:
    u = User(username=username, full_name=username, hashed_password="x", is_superuser=is_superuser)
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u


async def _seed_subject(db_session, *, name="数学", slug="math") -> Subject:
    s = Subject(name=name, slug=slug)
    db_session.add(s)
    await db_session.commit()
    await db_session.refresh(s)
    return s


async def _seed_kp(db_session, *, subject_id: int, name: str, slug: str) -> KnowledgePoint:
    kp = KnowledgePoint(subject_id=subject_id, name=name, slug=slug)
    db_session.add(kp)
    await db_session.commit()
    await db_session.refresh(kp)
    return kp


async def _seed_question(db_session, *, subject_id: int, stem: str, kp_ids: list[int]) -> Question:
    q = Question(
        content=json.dumps(_rich_doc(stem), ensure_ascii=False),
        options=[
            {"id": "opt_a", "label": "A", "content": _rich_doc("1")},
            {"id": "opt_b", "label": "B", "content": _rich_doc("2")},
        ],
        answer=json.dumps({"kind": "single_choice", "correct": "opt_a"}, ensure_ascii=False),
        q_type=QuestionType.SINGLE_CHOICE,
        subject_id=subject_id,
        difficulty=3,
        source="seed",
        content_revision=1,
    )
    db_session.add(q)
    await db_session.flush()
    for kp_id in kp_ids:
        await db_session.execute(
            question_knowledge_points.insert().values(question_id=q.id, knowledge_point_id=kp_id)
        )
    await db_session.commit()
    await db_session.refresh(q)
    return q


async def _seed_classroom(
    db_session, *, owner_id: int, count: int = 3, name: str = "高一1班", no_prefix: str = "S"
) -> Classroom:
    classroom = Classroom(owner_type="user", owner_id=owner_id, name=name)
    db_session.add(classroom)
    await db_session.flush()
    for i in range(count):
        stu = Student(
            owner_type="user", owner_id=owner_id, student_no=f"{no_prefix}{i:03d}", name=f"学生{i}"
        )
        db_session.add(stu)
        await db_session.flush()
        db_session.add(ClassroomStudent(classroom_id=classroom.id, student_id=stu.id))
    await db_session.commit()
    await db_session.refresh(classroom)
    return classroom


async def _create_scored_session(
    client,
    db_session,
    *,
    subject_id: int,
    manager: User,
    q_ids: list[int],
    scores: list[int],
    assign_extra: dict | None = None,
    classroom_ids: list[int] | None = None,
    start: bool = True,
):
    """建组稿定稿并布置给班级;assign_extra 透传 purpose/settings,start=False 时不开始批改。"""
    headers = _auth(manager)
    r = await client.post(f"{API}/compositions", json={"title": "诊断卷", "owner_type": "user"}, headers=headers)
    assert r.status_code == 201, r.text
    comp = r.json()
    r = await client.patch(
        f"{API}/compositions/{comp['id']}",
        json={"expected_revision": comp["revision"], "numbering_enabled": True, "scoring_enabled": True},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    rev = r.json()["revision"]
    nodes = [
        {
            "id": _uid(),
            "node_kind": "block",
            "node_type": "question",
            "question_id": qid,
            "props": {"score": sc},
        }
        for qid, sc in zip(q_ids, scores)
    ]
    r = await client.put(
        f"{API}/compositions/{comp['id']}/nodes",
        json={"expected_revision": rev, "nodes": nodes},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    r = await client.post(
        f"{API}/compositions/{comp['id']}/versions",
        json={"expected_revision": rev + 1},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    version = r.json()

    if classroom_ids is None:
        classroom_ids = [(await _seed_classroom(db_session, owner_id=manager.id, count=3)).id]
    r = await client.post(
        f"{API}/assessments",
        json={
            "title": "单元诊断",
            "composition_version_id": version["id"],
            "classroom_ids": classroom_ids,
            **(assign_extra or {}),
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    session = r.json()
    if not start:
        return session
    r = await client.post(
        f"{API}/assessment-sessions/{session['id']}/grading/start",
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()


async def test_knowledge_point_statistics_aggregation_and_ordering(client, db_session):
    """验证多知识点聚合、一题多知识点、未标注计数、缺考过滤与得分率升序排序。"""
    subject = await _seed_subject(db_session)
    manager = await _seed_user(db_session, username="mgr")
    viewer = await _seed_user(db_session, username="vwr")
    db_session.add_all([
        SubjectMember(user_id=manager.id, subject_id=subject.id, role="manager"),
        SubjectMember(user_id=viewer.id, subject_id=subject.id, role="viewer"),
    ])
    await db_session.commit()

    kp_func = await _seed_kp(db_session, subject_id=subject.id, name="函数单调性", slug="func-mono")
    kp_ineq = await _seed_kp(db_session, subject_id=subject.id, name="基本不等式", slug="ineq")

    # Q1: 仅关联 kp_func (满分 10)
    # Q2: 同时关联 kp_func 和 kp_ineq (满分 20)
    # Q3: 未关联任何知识点 (满分 10)
    q1 = await _seed_question(db_session, subject_id=subject.id, stem="Q1", kp_ids=[kp_func.id])
    q2 = await _seed_question(db_session, subject_id=subject.id, stem="Q2", kp_ids=[kp_func.id, kp_ineq.id])
    q3 = await _seed_question(db_session, subject_id=subject.id, stem="Q3", kp_ids=[])

    session = await _create_scored_session(
        client, db_session, subject_id=subject.id, manager=manager,
        q_ids=[q1.id, q2.id, q3.id], scores=[10, 20, 10],
    )
    headers = _auth(manager)
    sid = subject.id
    sess_id = session["id"]
    item_ids = [it["id"] for it in session["items"]]
    parts = session["participants"]

    # 将第 3 位学生标记为缺考,验证缺考不计入分母
    await db_session.execute(
        update(AssessmentParticipation)
        .where(AssessmentParticipation.id == parts[2]["id"])
        .values(attendance_status="absent")
    )
    await db_session.commit()

    # 学生 0: Q1=10 (满), Q2=10 (半), Q3=10
    r = await client.patch(
        f"{API}/assessment-attempts/{parts[0]['attempts'][0]['attempt_id']}/grades",
        json={
            "expected_revision": 1,
            "batch_id": _uid(),
            "items": [
                {"item_id": item_ids[0], "score": 10},
                {"item_id": item_ids[1], "score": 10},
                {"item_id": item_ids[2], "score": 10},
            ],
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text

    # 学生 1: Q1=10 (满), Q2=0 (零), Q3 未评
    r = await client.patch(
        f"{API}/assessment-attempts/{parts[1]['attempts'][0]['attempt_id']}/grades",
        json={
            "expected_revision": 1,
            "batch_id": _uid(),
            "items": [
                {"item_id": item_ids[0], "score": 10},
                {"item_id": item_ids[1], "score": 0},
            ],
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text

    # 查询知识点学情统计
    r = await client.get(
        f"{API}/assessment-sessions/{sess_id}/knowledge-point-statistics",
        headers=headers,
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["participation_count"] == 2
    assert data["untagged_item_count"] == 1
    assert len(data["knowledge_points"]) == 2

    # kp_ineq: Q2(10 + 0) / (20 + 20) = 10/40 = 0.2500 -> 最薄弱,排第一
    # kp_func: Q1(10 + 10) + Q2(10 + 0) = 30 / (20 + 40) = 30/60 = 0.5000 -> 排第二
    first, second = data["knowledge_points"]
    assert first["knowledge_point_id"] == kp_ineq.id
    assert first["question_count"] == 1
    assert first["graded_instances"] == 2
    assert Decimal(first["earned_score"]) == Decimal("10.00")
    assert Decimal(first["possible_score"]) == Decimal("40.00")
    assert Decimal(first["score_rate"]) == Decimal("0.2500")
    assert first["full_marks_instances"] == 0
    assert first["incorrect_instances"] == 1
    assert Decimal(first["error_rate"]) == Decimal("1.0000")

    assert second["knowledge_point_id"] == kp_func.id
    assert second["question_count"] == 2
    assert second["graded_instances"] == 4
    assert Decimal(second["earned_score"]) == Decimal("30.00")
    assert Decimal(second["possible_score"]) == Decimal("60.00")
    assert Decimal(second["score_rate"]) == Decimal("0.5000")
    assert second["full_marks_instances"] == 2
    assert second["incorrect_instances"] == 1
    assert Decimal(second["error_rate"]) == Decimal("0.5000")

    # 题库 viewer 不在任务所属空间(manager 个人空间)内:不可见 → 404
    r_forbidden = await client.get(
        f"{API}/assessment-sessions/{sess_id}/knowledge-point-statistics",
        headers=_auth(viewer),
    )
    assert r_forbidden.status_code == 404


async def test_student_mistake_book_auto_sync_and_lifecycle(client, db_session):
    """验证 B2: 录分自动沉淀错题、同场次改满分自动清理、状态流转(active->mastered)与备注更新。"""
    subject = await _seed_subject(db_session, name="物理", slug="physics")
    manager = await _seed_user(db_session, username="phys_mgr")
    db_session.add(SubjectMember(user_id=manager.id, subject_id=subject.id, role="manager"))
    await db_session.commit()

    kp = await _seed_kp(db_session, subject_id=subject.id, name="牛顿第二定律", slug="newton-2")
    q1 = await _seed_question(db_session, subject_id=subject.id, stem="已知质量求加速度", kp_ids=[kp.id])
    q2 = await _seed_question(db_session, subject_id=subject.id, stem="受力分析基础题", kp_ids=[kp.id])

    session = await _create_scored_session(
        client, db_session, subject_id=subject.id, manager=manager,
        q_ids=[q1.id, q2.id], scores=[10, 10],
    )
    headers = _auth(manager)
    sid = subject.id
    item_ids = [it["id"] for it in session["items"]]
    p0 = session["participants"][0]
    student_id = p0["student_id"]
    attempt_id = p0["attempts"][0]["attempt_id"]

    # 1) 录分: Q1=4(未满分->沉淀错题), Q2=10(满分->不进错题本)
    r = await client.patch(
        f"{API}/assessment-attempts/{attempt_id}/grades",
        json={
            "expected_revision": 1,
            "batch_id": _uid(),
            "items": [
                {"item_id": item_ids[0], "score": 4},
                {"item_id": item_ids[1], "score": 10},
            ],
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text

    r = await client.get(f"{API}/students/{student_id}/mistakes", headers=headers)
    assert r.status_code == 200, r.text
    mistakes = r.json()["items"]
    assert r.json()["hidden_count"] == 0
    assert len(mistakes) == 1
    m = mistakes[0]
    assert m["question_id"] == q1.id
    assert m["status"] == "active"
    assert m["mistake_count"] == 1
    assert Decimal(m["last_score"]) == Decimal("4.00")
    assert "已知质量求加速度" in m["stem_preview"]
    assert m["knowledge_point_names"] == ["牛顿第二定律"]

    # 2) 状态流转 -> mastered 并写备注
    r = await client.patch(
        f"{API}/students/{student_id}/mistakes/{m['id']}",
        json={"status": "mastered", "notes": "已订正并掌握公式推导"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    updated = r.json()
    assert updated["status"] == "mastered"
    assert updated["mastered_at"] is not None
    assert updated["notes"] == "已订正并掌握公式推导"

    # 按 status=active 筛选应为空
    r = await client.get(
        f"{API}/students/{student_id}/mistakes?status=active",
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["items"] == []

    # 3) 同场次把 Q2 改成 0 分沉淀新错题,再把 Q2 改回 10 分验证自动清理误录错题
    r = await client.patch(
        f"{API}/assessment-attempts/{attempt_id}/grades",
        json={
            "expected_revision": 2,
            "batch_id": _uid(),
            "items": [{"item_id": item_ids[1], "score": 0}],
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    r = await client.get(f"{API}/students/{student_id}/mistakes?status=active", headers=headers)
    assert [row["question_id"] for row in r.json()["items"]] == [q2.id]

    r = await client.patch(
        f"{API}/assessment-attempts/{attempt_id}/grades",
        json={
            "expected_revision": 3,
            "batch_id": _uid(),
            "items": [{"item_id": item_ids[1], "score": 10}],
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    r = await client.get(f"{API}/students/{student_id}/mistakes?status=active", headers=headers)
    assert r.json()["items"] == []


async def test_generate_remedial_composition_from_session_and_student(client, db_session):
    """验证 B3: 班级薄弱点巩固卷(优先关联变式 + 知识点补充)、学生个人错题卷以及 AI 工具调用。"""
    from app.ai.tools import dispatch
    from app.capabilities.context import ExecutionContext, Surface
    from app.models.question_relation import QuestionRelation, QuestionRelationType

    subject = await _seed_subject(db_session, name="化学", slug="chemistry")
    manager = await _seed_user(db_session, username="chem_mgr")
    db_session.add(SubjectMember(user_id=manager.id, subject_id=subject.id, role="manager"))
    await db_session.commit()

    kp = await _seed_kp(db_session, subject_id=subject.id, name="氧化还原反应", slug="redox")
    q_weak = await _seed_question(db_session, subject_id=subject.id, stem="原薄弱题", kp_ids=[kp.id])
    q_strong = await _seed_question(db_session, subject_id=subject.id, stem="原满分题", kp_ids=[])
    q_variant = await _seed_question(db_session, subject_id=subject.id, stem="原薄弱题的变式题", kp_ids=[kp.id])
    q_kp_extra = await _seed_question(db_session, subject_id=subject.id, stem="同知识点补充题", kp_ids=[kp.id])

    # 建立 q_weak -> q_variant 变式关系
    db_session.add(
        QuestionRelation(
            source_question_id=q_weak.id,
            target_question_id=q_variant.id,
            relation_type=QuestionRelationType.DECOMPOSED_FROM.value,
            created_by=manager.id,
        )
    )
    await db_session.commit()

    session = await _create_scored_session(
        client, db_session, subject_id=subject.id, manager=manager,
        q_ids=[q_weak.id, q_strong.id], scores=[10, 10],
    )
    headers = _auth(manager)
    sid = subject.id
    sess_id = session["id"]
    item_ids = [it["id"] for it in session["items"]]
    p0 = session["participants"][0]
    student_id = p0["student_id"]

    # 录分: q_weak=2(得分率 20% < 80%), q_strong=10(满分)
    r = await client.patch(
        f"{API}/assessment-attempts/{p0['attempts'][0]['attempt_id']}/grades",
        json={
            "expected_revision": 1,
            "batch_id": _uid(),
            "items": [
                {"item_id": item_ids[0], "score": 2},
                {"item_id": item_ids[1], "score": 10},
            ],
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text

    # 1) 班级巩固卷: 默认优先变式 + 知识点补充,不包含原题
    r = await client.post(
        f"{API}/assessment-sessions/{sess_id}/remedial-composition",
        json={"max_questions": 5},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    res = r.json()
    assert res["variant_count"] == 1
    assert res["kp_supplement_count"] == 1
    assert res["original_count"] == 0
    assert res["question_count"] == 2
    # 个人空间任务 → 巩固卷落在操作人个人空间
    assert res["owner_type"] == "user"
    assert res["edit_path"] == f"/compositions/personal/{res['composition_id']}"

    # 验证生成的组稿草稿确实可读且包含 2 道题
    comp_r = await client.get(f"{API}/compositions/{res['composition_id']}", headers=headers)
    assert comp_r.status_code == 200, comp_r.text
    q_nodes = [n for n in comp_r.json()["nodes"] if n["node_type"] == "question"]
    assert [n["question_id"] for n in q_nodes] == [q_variant.id, q_kp_extra.id]

    # 2) 学生个人错题巩固卷: 默认包含原错题 + 变式 + 知识点补充
    r2 = await client.post(
        f"{API}/students/{student_id}/remedial-composition",
        json={"max_questions": 5},
        headers=headers,
    )
    assert r2.status_code == 201, r2.text
    res2 = r2.json()
    assert res2["original_count"] == 1
    assert res2["variant_count"] == 1
    assert res2["kp_supplement_count"] == 1
    assert res2["question_count"] == 3

    # 3) AI 工具端到端调用
    # 重新加载带 subject_memberships 的用户以符合 ExecutionContext 约定
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    loaded_mgr = (
        await db_session.execute(
            select(User)
            .where(User.id == manager.id)
            .options(selectinload(User.subject_memberships))
        )
    ).scalars().first()
    ctx = ExecutionContext(
        db=db_session, actor=loaded_mgr, surface=Surface.CHAT, subject_id=sid
    )
    tool_res = await dispatch(
        "generate_remedial_composition",
        ctx,
        {"session_id": sess_id, "title": "AI 生成的化学巩固卷", "max_questions": 5},
    )
    assert tool_res.data is not None
    assert tool_res.data["title"] == "AI 生成的化学巩固卷"
    assert tool_res.data["question_count"] == 2


# --------------------------------------------------------------------------- #
# 错题本 settings / 个人学情 / 分班对比 / 题库可见性
# --------------------------------------------------------------------------- #
async def _grade(client, headers, attempt_id: int, revision: int, scores: list[tuple[int, int]]):
    r = await client.patch(
        f"{API}/assessment-attempts/{attempt_id}/grades",
        json={
            "expected_revision": revision,
            "batch_id": _uid(),
            "items": [{"item_id": iid, "score": sc} for iid, sc in scores],
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()


async def test_mistake_threshold_and_essay_exclusion_still_in_profile(client, db_session):
    """阈值以上与“作文”标签条目不进错题本,但个人学情(知识点 / 解答题曲线)完整计入。"""
    subject = await _seed_subject(db_session, name="语文", slug="chinese")
    manager = await _seed_user(db_session, username="cn_mgr")
    db_session.add(SubjectMember(user_id=manager.id, subject_id=subject.id, role="manager"))
    await db_session.commit()
    kp_read = await _seed_kp(db_session, subject_id=subject.id, name="阅读理解", slug="reading")
    kp_write = await _seed_kp(db_session, subject_id=subject.id, name="审题立意", slug="writing")
    q_read = await _seed_question(db_session, subject_id=subject.id, stem="阅读题", kp_ids=[kp_read.id])
    q_essay = await _seed_question(db_session, subject_id=subject.id, stem="作文题", kp_ids=[kp_write.id])
    q_essay.q_type = QuestionType.FREE_RESPONSE
    tag = Tag(name="作文", subject_id=subject.id)
    db_session.add(tag)
    await db_session.flush()
    await db_session.execute(question_tags.insert().values(question_id=q_essay.id, tag_id=tag.id))
    await db_session.commit()

    headers = _auth(manager)
    session = await _create_scored_session(
        client, db_session, subject_id=subject.id, manager=manager,
        q_ids=[q_read.id, q_essay.id], scores=[10, 60],
        assign_extra={"settings": {"mistake_threshold": "0.6"}},
    )
    read_item, essay_item = session["items"]
    # 作文标签条目默认不计入错题本;阈值按教师输入保存
    assert session["settings"]["mistake_excluded_item_keys"] == [essay_item["item_key"]]
    assert session["settings"]["mistake_threshold"] == "0.6"

    p0 = session["participants"][0]
    student_id = p0["student_id"]
    attempt_id = p0["attempts"][0]["attempt_id"]
    # 阅读 7/10(得分率 0.7 ≥ 0.6,不算错题);作文 20/60(被排除)
    result = await _grade(client, headers, attempt_id, 1, [(read_item["id"], 7), (essay_item["id"], 20)])
    r = await client.get(f"{API}/students/{student_id}/mistakes", headers=headers)
    assert r.json()["items"] == []
    # 阅读改为 5/10(0.5 < 0.6)→ 记为错题
    await _grade(client, headers, attempt_id, result["revision"], [(read_item["id"], 5)])
    r = await client.get(f"{API}/students/{student_id}/mistakes", headers=headers)
    assert [m["question_id"] for m in r.json()["items"]] == [q_read.id]

    # 个人学情:作文照样计入知识点与解答题曲线
    r = await client.get(f"{API}/students/{student_id}/learning-profile", headers=headers)
    assert r.status_code == 200, r.text
    profile = r.json()
    assert profile["session_count"] == 1
    kps = {kp["name"]: kp for kp in profile["knowledge_points"]}
    assert Decimal(kps["审题立意"]["score_rate"]) == Decimal("0.3333")
    assert Decimal(kps["阅读理解"]["score_rate"]) == Decimal("0.5000")
    assert list(kps) == ["审题立意", "阅读理解"]  # 最薄弱在前
    assert [p["item_key"] for p in profile["free_response_trend"]] == [essay_item["item_key"]]
    assert Decimal(profile["sessions"][0]["score_rate"]) == Decimal("0.3571")  # 25 / 70

    # 布置预览给出相同的默认勾选
    r = await client.get(
        f"{API}/assessments/assignment-preview?composition_version_id={session['composition_version_id']}",
        headers=headers,
    )
    assert r.status_code == 200, r.text
    flags = {it["item_key"]: it["default_record_mistake"] for it in r.json()["items"]}
    assert flags == {read_item["item_key"]: True, essay_item["item_key"]: False}


async def test_mistakes_filter_by_knowledge_point(client, db_session):
    """按知识点筛选错题:一题多知识点不重复,可与状态叠加,无错题的知识点返回空。"""
    subject = await _seed_subject(db_session)
    manager = await _seed_user(db_session, username="kp_filter_mgr")
    db_session.add(SubjectMember(user_id=manager.id, subject_id=subject.id, role="manager"))
    await db_session.commit()
    kp_a = await _seed_kp(db_session, subject_id=subject.id, name="函数", slug="func")
    kp_b = await _seed_kp(db_session, subject_id=subject.id, name="方程", slug="equation")
    kp_ok = await _seed_kp(db_session, subject_id=subject.id, name="几何", slug="geometry")
    q_both = await _seed_question(db_session, subject_id=subject.id, stem="综合题", kp_ids=[kp_a.id, kp_b.id])
    q_b = await _seed_question(db_session, subject_id=subject.id, stem="方程题", kp_ids=[kp_b.id])
    q_ok = await _seed_question(db_session, subject_id=subject.id, stem="几何题", kp_ids=[kp_ok.id])

    headers = _auth(manager)
    session = await _create_scored_session(
        client, db_session, subject_id=subject.id, manager=manager,
        q_ids=[q_both.id, q_b.id, q_ok.id], scores=[10, 10, 10],
    )
    p0 = session["participants"][0]
    item_ids = [it["id"] for it in session["items"]]
    await _grade(client, headers, p0["attempts"][0]["attempt_id"], 1, list(zip(item_ids, [2, 3, 10])))

    async def listed(**params) -> list[int]:
        r = await client.get(
            f"{API}/students/{p0['student_id']}/mistakes", params=params, headers=headers
        )
        assert r.status_code == 200, r.text
        return sorted(m["question_id"] for m in r.json()["items"])

    assert await listed(knowledge_point_id=kp_a.id) == [q_both.id]
    assert await listed(knowledge_point_id=kp_b.id) == sorted([q_both.id, q_b.id])
    assert await listed(knowledge_point_id=kp_ok.id) == []
    assert await listed(knowledge_point_id=kp_b.id, status="mastered") == []


async def test_record_mistakes_off_and_settings_lock_after_grading(client, db_session):
    """关闭“计入错题本”后不进错题本(个人学情仍计入);错题设置在开始批改后锁定。"""
    subject = await _seed_subject(db_session, name="英语", slug="english")
    manager = await _seed_user(db_session, username="en_mgr")
    db_session.add(SubjectMember(user_id=manager.id, subject_id=subject.id, role="manager"))
    await db_session.commit()
    q = await _seed_question(db_session, subject_id=subject.id, stem="单选", kp_ids=[])
    headers = _auth(manager)

    session = await _create_scored_session(
        client, db_session, subject_id=subject.id, manager=manager,
        q_ids=[q.id], scores=[10], assign_extra={"purpose": "homework", "settings": {"record_mistakes": False}}, start=False,
    )
    assert session["settings"]["record_mistakes"] is False
    # 未开始批改:可修改设置
    r = await client.patch(
        f"{API}/assessment-sessions/{session['id']}/settings",
        json={"settings": {"mistake_threshold": "0.5"}},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["settings"]["mistake_threshold"] == "0.5"
    # 未声明的设置键被拒绝
    r = await client.patch(
        f"{API}/assessment-sessions/{session['id']}/settings",
        json={"settings": {"unknown": True}},
        headers=headers,
    )
    assert r.status_code == 422

    r = await client.post(f"{API}/assessment-sessions/{session['id']}/grading/start", headers=headers)
    assert r.status_code == 200
    r = await client.patch(
        f"{API}/assessment-sessions/{session['id']}/settings",
        json={"settings": {"record_mistakes": True}},
        headers=headers,
    )
    assert r.status_code == 409

    p0 = session["participants"][0]
    await _grade(client, headers, p0["attempts"][0]["attempt_id"], 1, [(session["items"][0]["id"], 0)])
    r = await client.get(f"{API}/students/{p0['student_id']}/mistakes", headers=headers)
    assert r.json()["items"] == []
    r = await client.get(f"{API}/students/{p0['student_id']}/learning-profile", headers=headers)
    assert r.json()["session_count"] == 1
    r = await client.get(
        f"{API}/students/{p0['student_id']}/learning-profile?purpose=exam", headers=headers
    )
    assert r.json()["session_count"] == 0


async def test_group_comparisons_and_group_filter(client, db_session):
    """多班联考:知识点统计附各班对比;题目统计可按班级筛选。"""
    subject = await _seed_subject(db_session, name="生物", slug="bio")
    manager = await _seed_user(db_session, username="bio_mgr")
    db_session.add(SubjectMember(user_id=manager.id, subject_id=subject.id, role="manager"))
    await db_session.commit()
    q = await _seed_question(db_session, subject_id=subject.id, stem="细胞", kp_ids=[])
    class_a = await _seed_classroom(db_session, owner_id=manager.id, count=1, name="A班", no_prefix="A")
    class_b = await _seed_classroom(db_session, owner_id=manager.id, count=1, name="B班", no_prefix="B")
    headers = _auth(manager)
    session = await _create_scored_session(
        client, db_session, subject_id=subject.id, manager=manager,
        q_ids=[q.id], scores=[10], classroom_ids=[class_a.id, class_b.id],
    )
    item_id = session["items"][0]["id"]
    by_label = {p["group_label"]: p for p in session["participants"]}
    await _grade(client, headers, by_label["A班"]["attempts"][0]["attempt_id"], 1, [(item_id, 10)])
    await _grade(client, headers, by_label["B班"]["attempts"][0]["attempt_id"], 1, [(item_id, 4)])

    r = await client.get(
        f"{API}/assessment-sessions/{session['id']}/knowledge-point-statistics", headers=headers
    )
    comps = {c["group_label"]: c for c in r.json()["group_comparisons"]}
    assert list(comps) == ["A班", "B班"]
    assert Decimal(comps["A班"]["full_marks_rate"]) == Decimal("1.0000")
    assert Decimal(comps["B班"]["average_score"]) == Decimal("4.00")

    r = await client.get(
        f"{API}/assessment-sessions/{session['id']}/item-statistics?group_label=B班", headers=headers
    )
    body = r.json()
    assert body["participation_count"] == 1
    assert Decimal(body["items"][0]["average_score"]) == Decimal("4.00")


async def test_mistakes_hidden_without_subject_access(client, db_session):
    """团队成员对错题所在题库无权限时,只看到 hidden_count,不返回题目明细。"""
    subject = await _seed_subject(db_session, name="历史", slug="history")
    manager = await _seed_user(db_session, username="his_mgr")
    teammate = await _seed_user(db_session, username="his_teammate")
    db_session.add(SubjectMember(user_id=manager.id, subject_id=subject.id, role="manager"))
    await db_session.commit()
    q = await _seed_question(db_session, subject_id=subject.id, stem="朝代", kp_ids=[])
    headers = _auth(manager)
    session = await _create_scored_session(
        client, db_session, subject_id=subject.id, manager=manager, q_ids=[q.id], scores=[10],
    )
    p0 = session["participants"][0]
    await _grade(client, headers, p0["attempts"][0]["attempt_id"], 1, [(session["items"][0]["id"], 0)])

    # 把学生归属移到团队空间,teammate 是团队成员但不是该题库成员
    team = Team(name="文综组")
    db_session.add(team)
    await db_session.flush()
    db_session.add_all([
        TeamMember(team_id=team.id, user_id=manager.id, role="manager"),
        TeamMember(team_id=team.id, user_id=teammate.id, role="viewer"),
    ])
    student = await db_session.get(Student, p0["student_id"])
    student.owner_type = "team"
    student.owner_id = team.id
    await db_session.commit()

    r = await client.get(f"{API}/students/{p0['student_id']}/mistakes", headers=_auth(teammate))
    assert r.status_code == 200, r.text
    assert r.json() == {"items": [], "hidden_count": 1}
    r = await client.get(f"{API}/students/{p0['student_id']}/mistakes", headers=headers)
    assert len(r.json()["items"]) == 1 and r.json()["hidden_count"] == 0


async def test_profile_survives_deleted_question_bank(client, db_session):
    """题库删除后题目 subject_id 置空:个人学情与个人巩固卷不应 500。"""
    subject = await _seed_subject(db_session, name="地理", slug="geo")
    manager = await _seed_user(db_session, username="geo_mgr")
    db_session.add(SubjectMember(user_id=manager.id, subject_id=subject.id, role="manager"))
    await db_session.commit()
    q = await _seed_question(db_session, subject_id=subject.id, stem="洋流", kp_ids=[])
    headers = _auth(manager)
    session = await _create_scored_session(
        client, db_session, subject_id=subject.id, manager=manager, q_ids=[q.id], scores=[10],
    )
    p0 = session["participants"][0]
    await _grade(client, headers, p0["attempts"][0]["attempt_id"], 1, [(session["items"][0]["id"], 3)])
    await db_session.execute(update(Question).where(Question.id == q.id).values(subject_id=None))
    await db_session.commit()

    r = await client.get(f"{API}/students/{p0['student_id']}/learning-profile", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["session_count"] == 1


async def test_team_remedial_only_uses_questions_readable_by_whole_team(client, db_session):
    """团队任务的巩固卷落在团队空间,且只选全体成员可读的题;无可用题时报错且不留下空草稿。"""
    from app.models.assessment import AssessmentSession
    from app.models.composition import Composition

    subject = await _seed_subject(db_session, name="政治", slug="politics")
    manager = await _seed_user(db_session, username="pol_mgr")
    teammate = await _seed_user(db_session, username="pol_mate")
    db_session.add(SubjectMember(user_id=manager.id, subject_id=subject.id, role="manager"))
    await db_session.commit()
    q = await _seed_question(db_session, subject_id=subject.id, stem="原题", kp_ids=[])
    headers = _auth(manager)
    session = await _create_scored_session(
        client, db_session, subject_id=subject.id, manager=manager, q_ids=[q.id], scores=[10],
    )
    p0 = session["participants"][0]
    await _grade(client, headers, p0["attempts"][0]["attempt_id"], 1, [(session["items"][0]["id"], 0)])

    team = Team(name="政治组")
    db_session.add(team)
    await db_session.flush()
    db_session.add_all([
        TeamMember(team_id=team.id, user_id=manager.id, role="manager"),
        TeamMember(team_id=team.id, user_id=teammate.id, role="editor"),
    ])
    row = await db_session.get(AssessmentSession, session["id"])
    row.owner_type, row.owner_id = "team", team.id
    await db_session.commit()

    body = {"include_originals": True, "max_questions": 5}
    # teammate 不在该题库:没有全员可读的题 → 400,且团队空间不残留草稿
    r = await client.post(
        f"{API}/assessment-sessions/{session['id']}/remedial-composition", json=body, headers=headers
    )
    assert r.status_code == 400, r.text
    team_comps = await db_session.scalar(
        select(func.count(Composition.id)).where(
            Composition.owner_type == "team", Composition.owner_id == team.id
        )
    )
    assert team_comps == 0

    # teammate 加入题库后,巩固卷落在团队空间
    db_session.add(SubjectMember(user_id=teammate.id, subject_id=subject.id, role="viewer"))
    await db_session.commit()
    r = await client.post(
        f"{API}/assessment-sessions/{session['id']}/remedial-composition", json=body, headers=headers
    )
    assert r.status_code == 201, r.text
    assert r.json()["owner_type"] == "team"
    assert r.json()["edit_path"].startswith("/compositions/shared/")


# --------------------------------------------------------------------------- #
# 学习记录(docs/specs/learning-architecture.md)
# --------------------------------------------------------------------------- #
async def _two_sessions(client, db_session):
    """同一名学生、同一道 5 分题,布置两次;返回 (headers, 学生 id, [(attempt_id, item_id), ...])。"""
    subject = await _seed_subject(db_session, name="数学", slug="math-lr")
    manager = await _seed_user(db_session, username="lr_mgr")
    db_session.add(SubjectMember(user_id=manager.id, subject_id=subject.id, role="manager"))
    await db_session.commit()
    kp = await _seed_kp(db_session, subject_id=subject.id, name="函数", slug="func")
    q = await _seed_question(db_session, subject_id=subject.id, stem="求值", kp_ids=[kp.id])
    classroom = await _seed_classroom(db_session, owner_id=manager.id, count=1)
    headers = _auth(manager)
    first = await _create_scored_session(
        client, db_session, subject_id=subject.id, manager=manager,
        q_ids=[q.id], scores=[5], classroom_ids=[classroom.id],
    )
    r = await client.post(
        f"{API}/assessments/{first['assessment_id']}/sessions",
        json={"purpose": "homework", "classroom_ids": [classroom.id]}, headers=headers,
    )
    assert r.status_code == 201, r.text
    slots = [
        (s["participants"][0]["attempts"][0]["attempt_id"], s["items"][0]["id"])
        for s in (first, r.json())
    ]
    return headers, first["participants"][0]["student_id"], slots


async def _mistakes(client, headers, student_id):
    r = await client.get(f"{API}/students/{student_id}/mistakes", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def test_mistake_count_follows_regrading(client, db_session):
    """错误次数由当前成绩决定:更正、微调、清空分数后都准确。"""
    headers, student_id, [(a1, item), (a2, _)] = await _two_sessions(client, db_session)
    await _grade(client, headers, a1, 1, [(item, 0)])
    await _grade(client, headers, a2, 1, [(item, 0)])
    [m] = await _mistakes(client, headers, student_id)
    assert m["mistake_count"] == 2

    # 只微调第一次的分数:次数不变,最近一次仍是第二次
    await _grade(client, headers, a1, 2, [(item, 1)])
    [m] = await _mistakes(client, headers, student_id)
    assert (m["mistake_count"], Decimal(m["last_score"])) == (2, Decimal("0"))

    # 第二次更正为满分:只剩第一次,最近得分随之改变
    await _grade(client, headers, a2, 2, [(item, 5)])
    [m] = await _mistakes(client, headers, student_id)
    assert (m["mistake_count"], Decimal(m["last_score"])) == (1, Decimal("1"))

    # 清空第一次的分数:不再是错题
    await _grade(client, headers, a1, 3, [(item, None)])
    assert await _mistakes(client, headers, student_id) == []


async def test_mastered_reopens_only_on_new_mistake(client, db_session):
    """标为已掌握后,改旧分数不影响状态;之后又做错则重新视为未掌握,备注保留。"""
    headers, student_id, [(a1, item), (a2, _)] = await _two_sessions(client, db_session)
    await _grade(client, headers, a1, 1, [(item, 0)])
    [m] = await _mistakes(client, headers, student_id)
    r = await client.patch(
        f"{API}/students/{student_id}/mistakes/{m['id']}",
        json={"status": "mastered", "notes": "已订正"}, headers=headers,
    )
    assert r.json()["status"] == "mastered"
    await _grade(client, headers, a1, 2, [(item, 2)])
    assert (await _mistakes(client, headers, student_id))[0]["status"] == "mastered"

    await _grade(client, headers, a2, 1, [(item, 0)])
    [m] = await _mistakes(client, headers, student_id)
    assert (m["status"], m["mastered_at"], m["notes"]) == ("active", None, "已订正")


async def test_rebuild_matches_incremental_records(client, db_session):
    headers, student_id, [(a1, item), (a2, _)] = await _two_sessions(client, db_session)
    await _grade(client, headers, a1, 1, [(item, 0)])
    await _grade(client, headers, a2, 1, [(item, 3)])
    await _grade(client, headers, a1, 2, [(item, 5)])

    async def snapshot():
        rows = await db_session.execute(
            select(
                LearningRecord.response_id, LearningRecord.student_id, LearningRecord.question_id,
                LearningRecord.score, LearningRecord.is_mistake, LearningRecord.recorded_at,
            ).order_by(LearningRecord.response_id)
        )
        return [tuple(row) for row in rows.all()]

    before = await snapshot()
    assert [(row[3], row[4]) for row in before] == [(Decimal("5"), False), (Decimal("3"), True)]
    mistakes = await _mistakes(client, headers, student_id)
    await db_session.execute(LearningRecord.__table__.delete())
    db_session.expunge_all()
    await learning_record_service.rebuild(db_session)
    await learning_record_service.rebuild(db_session, student_id=student_id)
    await db_session.commit()
    assert await snapshot() == before
    assert await _mistakes(client, headers, student_id) == mistakes


async def test_item_knowledge_points_override_and_work_without_question(client, db_session):
    """条目自己标注的知识点优先;没有关联题目时也能计入知识点学情,但不进错题本。"""
    headers, student_id, [(a1, item), _] = await _two_sessions(client, db_session)
    subject_id = await db_session.scalar(select(Subject.id))
    own = await _seed_kp(db_session, subject_id=subject_id, name="二次函数", slug="quadratic")
    await db_session.execute(
        assessment_item_knowledge_points.insert().values(item_id=item, knowledge_point_id=own.id)
    )
    await db_session.execute(
        update(AssessmentItem).where(AssessmentItem.id == item).values(source_question_id=None)
    )
    await db_session.commit()
    db_session.expire_all()
    await _grade(client, headers, a1, 1, [(item, 1)])

    for query in ("", f"?subject_id={subject_id}"):
        r = await client.get(f"{API}/students/{student_id}/learning-profile{query}", headers=headers)
        assert [kp["name"] for kp in r.json()["knowledge_points"]] == ["二次函数"]
    session_id = await db_session.scalar(select(LearningRecord.session_id))
    r = await client.get(
        f"{API}/assessment-sessions/{session_id}/knowledge-point-statistics", headers=headers
    )
    assert [kp["name"] for kp in r.json()["knowledge_points"]] == ["二次函数"]
    assert await _mistakes(client, headers, student_id) == []
    assert await db_session.scalar(select(func.count(StudentMistake.id))) == 0
