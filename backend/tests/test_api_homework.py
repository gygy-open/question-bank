"""不建题库的作业:只有题目编号,记对 / 半对 / 错;知识点直接标在题目上。"""
import io
import os
import time
from decimal import Decimal

import pytest
import pymupdf
from openpyxl import load_workbook
from PIL import Image
from sqlalchemy import func, select

from app.core import storage
from app.models.assessment import AssessmentAttachment, LearningRecord, StudentMistake
from app.models.knowledge_point import KnowledgePoint
from app.models.question import Question
from app.services import learning_record_service
from app.services.media_gc import collect_garbage
from tests.test_api_assessment_core import (  # noqa: F401  (ctx 为 fixture)
    API,
    _auth,
    _grade_attempt,
    _make_session,
    _seed_classroom,
    _seed_question,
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


# --------------------------------------------------------------------------- #
# 题目原件
# --------------------------------------------------------------------------- #
def _png(color="white") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 60), color).save(buffer, "PNG")
    return buffer.getvalue()


def _pdf(pages: int, **save) -> bytes:
    with pymupdf.open() as doc:
        for _ in range(pages):
            doc.new_page(width=200, height=300)
        return doc.tobytes(**save)


async def _attach(client, headers, session_id, data, name="p23.png"):
    return await client.post(
        f"{API}/assessment-sessions/{session_id}/attachments", files={"file": (name, data)}, headers=headers
    )


async def test_attachments_are_shared_and_scoped_to_the_team(client, ctx, db_session):
    """照片与 PDF 各页按顺序保存,再布置后共用;只读成员能看不能改,外人看不到。"""
    team = await _seed_team(db_session, ctx, {"manager": "manager", "viewer": "viewer"})
    classroom = await _seed_team_roster(db_session, team)
    h = _auth(ctx["manager"])
    session = await _assign(client, h, classroom.id, owner=f"team:{team.id}")
    r = await _attach(client, h, session["id"], _png())
    assert r.status_code == 201 and (r.json()[0]["width"], r.json()[0]["height"]) == (40, 60)
    r = await _attach(client, h, session["id"], _pdf(2), "练习册.pdf")
    assert [p["position"] for p in r.json()] == [1, 2]

    again = (
        await client.post(
            f"{API}/assessments/{session['assessment_id']}/sessions",
            json={"purpose": "homework", "classroom_ids": [classroom.id]}, headers=h,
        )
    ).json()
    url = f"{API}/assessment-sessions/{again['id']}/attachments"
    viewer, outsider = _auth(ctx["viewer"]), _auth(ctx["outsider"])
    rows = (await client.get(url, headers=viewer)).json()
    assert [p["filename"] for p in rows] == ["p23.png", "练习册.pdf", "练习册.pdf"]
    page = f"{url}/{rows[1]['id']}"
    r = await client.get(f"{page}/content", headers=viewer)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert (await client.get(f"{page}/content", headers=outsider)).status_code == 404
    assert (await client.delete(page, headers=viewer)).status_code == 403
    assert (await client.delete(page, headers=h)).status_code == 204
    assert len((await client.get(url, headers=h)).json()) == 2

    other = await _assign(client, h, classroom.id, owner=f"team:{team.id}")
    r = await client.get(f"{API}/assessment-sessions/{other['id']}/attachments/{rows[0]['id']}/content", headers=h)
    assert r.status_code == 404


async def test_attachment_files_are_validated(client, ctx, db_session):
    h = _auth(ctx["manager"])
    classroom = await _seed_classroom(db_session, owner_id=ctx["manager"].id)
    sid = (await _assign(client, h, classroom.id))["id"]
    assert (await _attach(client, h, sid, b"not an image", "a.docx")).status_code == 422
    locked = _pdf(1, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    for data in (b"%PDF-broken", locked, _pdf(31)):
        r = await _attach(client, h, sid, data, "a.pdf")
        assert r.status_code == 422 and r.json()["code"] == "homework.pdf_unreadable"
    assert (await _attach(client, h, sid, _pdf(30), "a.pdf")).status_code == 201
    r = await _attach(client, h, sid, _png())
    assert r.status_code == 409 and r.json()["code"] == "homework.too_many_attachments"


async def test_attachments_survive_garbage_collection_until_deleted(client, ctx, db_session):
    h = _auth(ctx["manager"])
    classroom = await _seed_classroom(db_session, owner_id=ctx["manager"].id)
    sid = (await _assign(client, h, classroom.id))["id"]
    row = (await _attach(client, h, sid, _png("red"))).json()[0]
    sha256 = await db_session.scalar(select(AssessmentAttachment.sha256))
    old = time.time() - 30 * 86400
    os.utime(storage.object_path(sha256), (old, old))
    await collect_garbage(db_session, apply=True)
    assert storage.exists(sha256)
    await client.delete(f"{API}/assessment-sessions/{sid}/attachments/{row['id']}", headers=h)
    await collect_garbage(db_session, apply=True)
    assert not storage.exists(sha256)


# --------------------------------------------------------------------------- #
# 关联题库题目
# --------------------------------------------------------------------------- #
async def _mistake_counts(client, headers, student_ids) -> list[int]:
    out = []
    for student_id in student_ids:
        r = await client.get(f"{API}/students/{student_id}/mistakes", headers=headers)
        out.append(len(r.json()["items"]))
    return out


async def test_link_question_records_mistakes_only_when_asked(client, ctx, db_session):
    """关联后做错的学生进错题本(包括另一次布置);选择不记时只影响错题本,重建后不变。"""
    h = _auth(ctx["manager"])
    classroom = await _seed_classroom(db_session, owner_id=ctx["manager"].id, students=2)
    session = await _assign(client, h, classroom.id)
    again = (
        await client.post(
            f"{API}/assessments/{session['assessment_id']}/sessions",
            json={"purpose": "homework", "classroom_ids": [classroom.id]}, headers=h,
        )
    ).json()
    ids = [i["id"] for i in session["items"]]
    students = [p["student_id"] for p in session["participants"]]
    await _grade_attempt(client, None, h, session["participants"][0]["attempts"][0], [(i, 0) for i in ids])
    await _grade_attempt(client, None, h, again["participants"][1]["attempts"][0], [(ids[0], 0.5)])
    await client.post(f"{API}/assessment-sessions/{session['id']}/grading/finalize", headers=h)
    question = await _seed_question(db_session, subject_id=ctx["subject"].id)
    question_id = question.id
    url = f"{API}/assessment-sessions/{session['id']}/items/{ids[0]}/question"

    async def link(**body):
        r = await client.put(url, json=body, headers=h)
        assert r.status_code == 200, r.text
        db_session.expire_all()
        return r.json()["mistake_student_count"]

    assert await _mistake_counts(client, h, students) == [0, 0]
    assert await link(question_id=question_id) == 2
    assert await _mistake_counts(client, h, students) == [1, 1]
    detail = (await client.get(f"{API}/assessment-sessions/{again['id']}", headers=h)).json()
    assert detail["items"][0]["source_question_id"] == question_id

    assert await link(question_id=question_id, record_mistakes=False) == 0
    await learning_record_service.rebuild(db_session)
    await db_session.commit()
    assert await _mistake_counts(client, h, students) == [0, 0]
    profile = (await client.get(f"{API}/students/{students[0]}/learning-profile", headers=h)).json()
    assert profile["items_by_type"][0]["item_count"] == 3

    assert await link(question_id=question_id) == 2
    assert await link(question_id=None) == 0
    assert await _mistake_counts(client, h, students) == [0, 0]


async def test_link_question_checks_access(client, ctx, db_session):
    """看不到或已删除的题、别的作业的题目 404;从稿件布置的题不能改;只读成员 403。"""
    team = await _seed_team(db_session, ctx, {"manager": "manager", "viewer": "viewer"})
    classroom = await _seed_team_roster(db_session, team)
    h = _auth(ctx["manager"])
    session = await _assign(client, h, classroom.id, owner=f"team:{team.id}")
    other = await _assign(client, h, classroom.id, owner=f"team:{team.id}")
    hidden_subject = await _seed_subject(db_session, name="化学", slug="chem-hidden")
    hidden = await _seed_question(db_session, subject_id=hidden_subject.id, stem="看不到")
    visible = await _seed_question(db_session, subject_id=ctx["subject"].id, stem="看得到")
    hidden_id, visible_id = hidden.id, visible.id

    async def put(item_id, question_id, who="manager", session_id=session["id"]):
        r = await client.put(
            f"{API}/assessment-sessions/{session_id}/items/{item_id}/question",
            json={"question_id": question_id}, headers=_auth(ctx[who]),
        )
        return r.status_code

    item = session["items"][0]["id"]
    assert await put(item, hidden_id) == 404
    assert await put(other["items"][0]["id"], visible_id) == 404
    assert await put(item, visible_id, "viewer") == 403
    assert await put(item, visible_id) == 200
    _sid, _h, _qs, _v, paper = await _make_session(client, ctx, db_session)
    assert await put(paper["items"][0]["id"], visible_id, session_id=paper["id"]) == 400
    await db_session.delete(await db_session.get(Question, visible_id))
    await db_session.commit()
    assert await put(item, visible_id) == 404
