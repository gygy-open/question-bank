"""不建题库的作业:只有题目编号,记对 / 半对 / 错;知识点直接标在题目上。"""
import io
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select

from app.models.assessment import LearningRecord, StudentMistake
from app.models.knowledge_point import KnowledgePoint
from tests.test_api_assessment_core import (  # noqa: F401  (ctx 为 fixture)
    API,
    _auth,
    _grade_attempt,
    _seed_classroom,
    _seed_subject,
    _seed_team,
    _seed_team_roster,
    ctx,
)

LABELS = ["1", "2(1)", "2(2)"]


async def _assign(client, headers, classroom_id, *, status=201, **extra) -> dict:
    r = await client.post(
        f"{API}/assessments",
        json={
            "title": "练习册 P23", "purpose": "homework", "classroom_ids": [classroom_id],
            "question_labels": LABELS, **extra,
        },
        headers=headers,
    )
    assert r.status_code == status, r.text
    return r.json()


async def _kp(db_session, subject, name) -> KnowledgePoint:
    kp = KnowledgePoint(name=name, slug=name, subject_id=subject.id)
    db_session.add(kp)
    await db_session.commit()
    return kp


async def test_homework_from_labels_feeds_statistics_and_profile(client, ctx, db_session):
    """布置 → 记错题 → 题目统计、知识点学情;没有题目内容的错题不进错题本。"""
    h = _auth(ctx["manager"])
    classroom = await _seed_classroom(db_session, owner_id=ctx["manager"].id, students=2)
    kp = await _kp(db_session, ctx["subject"], "二次函数")
    session = await _assign(client, h, classroom.id, knowledge_point_ids=[kp.id])
    assert [i["label"] for i in session["items"]] == LABELS
    assert {(i["item_type"], Decimal(i["max_score"])) for i in session["items"]} == {("mark", Decimal(1))}
    assert session["composition"] is None and Decimal(session["total_score"]) == 3

    ids = [i["id"] for i in session["items"]]
    first, second = session["participants"]
    await _grade_attempt(client, None, h, first["attempts"][0], [(ids[0], 1), (ids[1], 0), (ids[2], 0.5)])
    await _grade_attempt(client, None, h, second["attempts"][0], [(i, 1) for i in ids])
    url = f"{API}/assessment-sessions/{session['id']}"
    assert (await client.post(f"{url}/grading/finalize", headers=h)).status_code == 200

    stats = (await client.get(f"{url}/item-statistics", headers=h)).json()["items"]
    assert [(s["label"], s["incorrect_count"]) for s in stats] == [("1", 0), ("2(1)", 1), ("2(2)", 0)]
    profile = (await client.get(f"{API}/students/{first['student_id']}/learning-profile", headers=h)).json()
    assert [(k["name"], k["score_rate"]) for k in profile["knowledge_points"]] == [("二次函数", "0.5000")]
    assert await db_session.scalar(select(func.count(LearningRecord.id))) == 6
    assert await db_session.scalar(select(func.count(StudentMistake.id))) == 0

    r = await client.get(f"{url}/gradebook.xlsx", headers=h)
    header = [c.value for c in load_workbook(io.BytesIO(r.content)).active[1]]
    assert header[3].startswith("第 2(1) 题")


async def test_knowledge_points_can_change_after_finishing(client, ctx, db_session):
    """知识点是标注:完成批改后仍可修改,以往学情随之更新;清空后不再计入。"""
    h = _auth(ctx["manager"])
    classroom = await _seed_classroom(db_session, owner_id=ctx["manager"].id, students=1)
    session = await _assign(client, h, classroom.id)
    ids = [i["id"] for i in session["items"]]
    student = session["participants"][0]
    await _grade_attempt(client, None, h, student["attempts"][0], [(i, 1) for i in ids])
    url = f"{API}/assessment-sessions/{session['id']}"
    await client.post(f"{url}/grading/finalize", headers=h)
    kp = await _kp(db_session, ctx["subject"], "不等式")

    async def names():
        r = await client.get(f"{API}/students/{student['student_id']}/learning-profile", headers=h)
        return [(k["name"], k["item_count"]) for k in r.json()["knowledge_points"]]

    assert await names() == []
    r = await client.put(f"{url}/knowledge-points", json={"item_ids": ids[:2], "knowledge_point_ids": [kp.id]}, headers=h)
    assert r.status_code == 204, r.text
    assert await names() == [("不等式", 2)]
    r = await client.put(f"{url}/knowledge-points", json={"item_ids": ids, "knowledge_point_ids": []}, headers=h)
    assert r.status_code == 204 and await names() == []


async def test_knowledge_point_permissions(client, ctx, db_session):
    """只读成员不能改;看不到的题库的知识点、别的作业的题目一律 404。"""
    team = await _seed_team(db_session, ctx, {"manager": "manager", "viewer": "viewer"})
    classroom = await _seed_team_roster(db_session, team)
    h = _auth(ctx["manager"])
    session = await _assign(client, h, classroom.id, owner=f"team:{team.id}")
    other = await _assign(client, h, classroom.id, owner=f"team:{team.id}")
    hidden = await _kp(db_session, await _seed_subject(db_session, name="化学", slug="chem-hidden"), "电路")
    url = f"{API}/assessment-sessions/{session['id']}/knowledge-points"
    item = session["items"][0]["id"]

    async def put(who, item_ids, kp_ids):
        body = {"item_ids": item_ids, "knowledge_point_ids": kp_ids}
        return (await client.put(url, json=body, headers=_auth(ctx[who]))).status_code

    assert await put("viewer", [item], []) == 403
    assert await put("outsider", [item], []) == 404
    assert await put("manager", [item], [hidden.id]) == 404
    assert await put("manager", [other["items"][0]["id"]], []) == 404
    await _assign(client, h, classroom.id, status=404, owner=f"team:{team.id}", knowledge_point_ids=[hidden.id])


@pytest.mark.parametrize("extra", [
    {"question_labels": []},
    {"question_labels": ["1", " 1 "]},
    {"question_labels": ["x" * 17]},
    {"question_labels": None},
    {"composition_version_id": 1},
])
async def test_question_source_is_validated(client, ctx, db_session, extra):
    classroom = await _seed_classroom(db_session, owner_id=ctx["manager"].id)
    await _assign(client, _auth(ctx["manager"]), classroom.id, status=422, **extra)


async def test_ai_grading_needs_question_content(client, ctx, db_session):
    h = _auth(ctx["manager"])
    classroom = await _seed_classroom(db_session, owner_id=ctx["manager"].id)
    await _assign(client, h, classroom.id, status=400, settings={"ai_grading": True})
    session = await _assign(client, h, classroom.id)
    r = await client.patch(
        f"{API}/assessment-sessions/{session['id']}/settings", json={"settings": {"ai_grading": True}}, headers=h
    )
    assert r.status_code == 400


async def test_reassign_reuses_labels_and_knowledge_points(client, ctx, db_session):
    h = _auth(ctx["manager"])
    first = await _seed_classroom(db_session, owner_id=ctx["manager"].id)
    second = await _seed_classroom(db_session, owner_id=ctx["manager"].id, name="二班")
    kp = await _kp(db_session, ctx["subject"], "函数")
    session = await _assign(client, h, first.id, knowledge_point_ids=[kp.id])
    r = await client.post(
        f"{API}/assessments/{session['assessment_id']}/sessions",
        json={"purpose": "homework", "classroom_ids": [second.id]}, headers=h,
    )
    assert r.status_code == 201, r.text
    again = r.json()
    assert [i["label"] for i in again["items"]] == LABELS
    r = await client.get(f"{API}/assessment-sessions/{again['id']}/knowledge-point-statistics", headers=h)
    assert [k["name"] for k in r.json()["knowledge_points"]] == ["函数"] and r.json()["untagged_item_count"] == 0
