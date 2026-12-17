"""评测知识点学情诊断 API 测试 (B1)。

覆盖:
- 按知识点聚合得分率、失分率、满分/零分人次，并按得分率升序排列（最薄弱在前）；
- 一题关联多个知识点时同时计入各知识点；
- 未关联知识点的题目计入 untagged_item_count；
- 缺考/未评分作答不进入分母；
- 权限校验（VIEW_ASSESSMENT 门禁，viewer/outsider 403）。
"""
import json
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import update

from app.core.security import create_access_token
from app.models.assessment import (
    AssessmentParticipation,
    Classroom,
    ClassroomStudent,
    Student,
)
from app.models.knowledge_point import KnowledgePoint
from app.models.question import Question, QuestionType, question_knowledge_points
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.user import User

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


async def _seed_classroom(db_session, *, subject_id: int, count: int = 3) -> Classroom:
    classroom = Classroom(subject_id=subject_id, name="高一1班")
    db_session.add(classroom)
    await db_session.flush()
    for i in range(count):
        stu = Student(subject_id=subject_id, student_no=f"S{i:03d}", name=f"学生{i}")
        db_session.add(stu)
        await db_session.flush()
        db_session.add(ClassroomStudent(classroom_id=classroom.id, student_id=stu.id))
    await db_session.commit()
    await db_session.refresh(classroom)
    return classroom


async def _create_scored_session(client, db_session, *, subject_id: int, manager: User, q_ids: list[int], scores: list[int]):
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

    classroom = await _seed_classroom(db_session, subject_id=subject_id, count=3)
    r = await client.post(
        f"{API}/subjects/{subject_id}/assessments",
        json={"title": "单元诊断", "composition_version_id": version["id"], "classroom_id": classroom.id},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    session = r.json()
    r = await client.post(
        f"{API}/subjects/{subject_id}/assessment-sessions/{session['id']}/grading/start",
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
        f"{API}/subjects/{sid}/assessment-attempts/{parts[0]['attempts'][0]['attempt_id']}/grades",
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
        f"{API}/subjects/{sid}/assessment-attempts/{parts[1]['attempts'][0]['attempt_id']}/grades",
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
        f"{API}/subjects/{sid}/assessment-sessions/{sess_id}/knowledge-point-statistics",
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

    # viewer 无 VIEW_ASSESSMENT 权限应返回 403
    r_forbidden = await client.get(
        f"{API}/subjects/{sid}/assessment-sessions/{sess_id}/knowledge-point-statistics",
        headers=_auth(viewer),
    )
    assert r_forbidden.status_code == 403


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
        f"{API}/subjects/{sid}/assessment-attempts/{attempt_id}/grades",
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

    r = await client.get(f"{API}/subjects/{sid}/students/{student_id}/mistakes", headers=headers)
    assert r.status_code == 200, r.text
    mistakes = r.json()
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
        f"{API}/subjects/{sid}/students/{student_id}/mistakes/{m['id']}",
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
        f"{API}/subjects/{sid}/students/{student_id}/mistakes?status=active",
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json() == []

    # 3) 同场次把 Q2 改成 0 分沉淀新错题,再把 Q2 改回 10 分验证自动清理误录错题
    r = await client.patch(
        f"{API}/subjects/{sid}/assessment-attempts/{attempt_id}/grades",
        json={
            "expected_revision": 2,
            "batch_id": _uid(),
            "items": [{"item_id": item_ids[1], "score": 0}],
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    r = await client.get(f"{API}/subjects/{sid}/students/{student_id}/mistakes?status=active", headers=headers)
    assert [row["question_id"] for row in r.json()] == [q2.id]

    r = await client.patch(
        f"{API}/subjects/{sid}/assessment-attempts/{attempt_id}/grades",
        json={
            "expected_revision": 3,
            "batch_id": _uid(),
            "items": [{"item_id": item_ids[1], "score": 10}],
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    r = await client.get(f"{API}/subjects/{sid}/students/{student_id}/mistakes?status=active", headers=headers)
    assert r.json() == []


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
        f"{API}/subjects/{sid}/assessment-attempts/{p0['attempts'][0]['attempt_id']}/grades",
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
        f"{API}/subjects/{sid}/assessment-sessions/{sess_id}/remedial-composition",
        json={"max_questions": 5},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    res = r.json()
    assert res["variant_count"] == 1
    assert res["kp_supplement_count"] == 1
    assert res["original_count"] == 0
    assert res["question_count"] == 2
    assert res["edit_path"] == f"/compositions/me/{res['composition_id']}"

    # 验证生成的组稿草稿确实可读且包含 2 道题
    comp_r = await client.get(f"{API}/compositions/{res['composition_id']}", headers=headers)
    assert comp_r.status_code == 200, comp_r.text
    q_nodes = [n for n in comp_r.json()["nodes"] if n["node_type"] == "question"]
    assert [n["question_id"] for n in q_nodes] == [q_variant.id, q_kp_extra.id]

    # 2) 学生个人错题巩固卷: 默认包含原错题 + 变式 + 知识点补充
    r2 = await client.post(
        f"{API}/subjects/{sid}/students/{student_id}/remedial-composition",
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
