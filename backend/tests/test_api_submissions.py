"""答卷采集 API:收卷凭证的作用域与失效、照片幂等 / 改归属 / 清除、团队判权与存储回收。"""
import io
import os
import time
from datetime import datetime, timedelta

import pytest
from PIL import Image
from sqlalchemy import select, update

from app.core import storage
from app.core.config import settings
from app.models.assessment import AssessmentAttempt
from app.models.submission import CaptureTicket, SubmissionPage
from app.models.team import TeamMember
from app.services.media_gc import collect_garbage
from tests.test_api_assessment_core import (  # noqa: F401  (ctx 为 fixture)
    API,
    _auth,
    _grade_attempt,
    _make_session,
    _seed_team,
    _team_session,
    ctx,
)


@pytest.fixture(autouse=True)
def _tmp_storage(tmp_path, monkeypatch):
    # 先导入 app.main:它在导入时按 DATA_DIR 挂载静态目录。
    import app.main  # noqa: F401

    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)


def _jpeg(color=(200, 200, 200)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 60), color).save(buffer, "JPEG")
    return buffer.getvalue()


def _attempt_ids(session) -> list[int]:
    return [p["attempts"][0]["attempt_id"] for p in session["participants"]]


async def _ticket(client, headers, session_id) -> dict:
    r = await client.post(f"{API}/assessment-sessions/{session_id}/capture-tickets", headers=headers)
    assert r.status_code == 201, r.text
    return {"X-Capture-Ticket": r.json()["token"]}


async def _capture(client, ticket, attempt_id, *, upload_id="upload-0001", data=None):
    return await client.post(
        f"{API}/capture/attempts/{attempt_id}/pages",
        data={"client_upload_id": upload_id},
        files={"file": ("p.jpg", data or _jpeg(), "image/jpeg")},
        headers=ticket,
    )


async def _overview(client, headers, session_id) -> dict:
    r = await client.get(f"{API}/assessment-sessions/{session_id}/submissions", headers=headers)
    assert r.status_code == 200, r.text
    return {p["attempt_id"]: p for p in r.json()["participants"]}


async def test_capture_to_finalized_without_login_or_ai(client, ctx, db_session):
    """扫码收卷 → 看图打分 → 完成批改;手机端全程只带凭证,库内不留凭证明文。"""
    _sid, h, _qs, _v, session = await _make_session(client, ctx, db_session, students=2)
    ticket = await _ticket(client, h, session["id"])
    first, second = _attempt_ids(session)

    view = (await client.get(f"{API}/capture/session", headers=ticket)).json()
    assert [p["attempt_id"] for p in view["participants"]] == [first, second]
    assert "total_score" not in view["participants"][0]
    assert "identifier" not in view["participants"][0]

    r = await client.post(f"{API}/capture/attempts/{first}/submit", headers=ticket)
    assert r.status_code == 400 and r.json()["code"] == "capture.no_pages"

    for attempt_id in (first, second):
        r = await _capture(client, ticket, attempt_id)
        assert r.status_code == 201, r.text
        r = await client.post(f"{API}/capture/attempts/{attempt_id}/submit", headers=ticket)
        assert r.status_code == 200, r.text
    rows = await _overview(client, h, session["id"])
    assert all(rows[a]["page_count"] == 1 and rows[a]["submitted_at"] for a in (first, second))

    for attempt_id in (first, second):
        detail = (await client.get(f"{API}/assessment-attempts/{attempt_id}/submission", headers=h)).json()
        content = await client.get(
            f"{API}/submission-pages/{detail['pages'][0]['id']}/content", headers=h
        )
        assert content.status_code == 200 and content.content == _jpeg()
        r = await _grade_attempt(
            client, None, h, detail["attempt"], [(i["id"], 10) for i in session["items"]]
        )
        assert r.status_code == 200, r.text
    r = await client.post(f"{API}/assessment-sessions/{session['id']}/grading/finalize", headers=h)
    assert r.status_code == 200, r.text

    # 完成批改后答卷只读,名单仍可查看。
    r = await _capture(client, ticket, first, upload_id="upload-late")
    assert r.status_code == 409 and r.json()["code"] == "capture.grading_finalized"
    assert (await client.get(f"{API}/capture/session", headers=ticket)).json()["finalized"] is True
    hashes = list(await db_session.scalars(select(CaptureTicket.token_hash)))
    assert ticket["X-Capture-Ticket"] not in hashes


async def test_ticket_is_confined_to_its_session(client, ctx, db_session):
    _sid, h, _qs, _v, mine = await _make_session(client, ctx, db_session, students=1)
    r = await client.post(
        f"{API}/assessments/{mine['assessment_id']}/sessions",
        json={"student_ids": [mine["participants"][0]["student_id"]]},
        headers=h,
    )
    assert r.status_code == 201, r.text
    other = r.json()
    ticket = await _ticket(client, h, mine["id"])

    assert (await _capture(client, ticket, _attempt_ids(other)[0])).status_code == 404
    # 凭证不是登录令牌:无论放在哪个头里都不能访问老师端接口。
    token = ticket["X-Capture-Ticket"]
    for headers in (ticket, {"Authorization": f"Bearer {token}"}):
        r = await client.get(f"{API}/assessment-sessions/{mine['id']}/gradebook", headers=headers)
        assert r.status_code in (401, 403)
    # 反之,登录令牌也不能代替凭证。
    assert (await client.get(f"{API}/capture/session", headers=h)).status_code == 401

    # 手机端只能删除本凭证上传的页面。
    r = await client.post(
        f"{API}/assessment-attempts/{_attempt_ids(mine)[0]}/pages",
        data={"client_upload_id": "desktop-01"},
        files={"file": ("p.jpg", _jpeg(), "image/jpeg")},
        headers=h,
    )
    assert r.status_code == 201, r.text
    r = await client.delete(f"{API}/capture/pages/{r.json()['id']}", headers=ticket)
    assert r.status_code == 404


async def test_ticket_stops_working_when_expired_or_revoked(client, ctx, db_session):
    _sid, h, _qs, _v, session = await _make_session(client, ctx, db_session, students=1)
    expired = await _ticket(client, h, session["id"])
    await db_session.execute(
        update(CaptureTicket).values(expires_at=datetime.utcnow() - timedelta(seconds=1))
    )
    await db_session.commit()
    active = await _ticket(client, h, session["id"])
    r = await client.get(f"{API}/capture/session", headers=expired)
    assert r.status_code == 401 and r.json()["code"] == "capture.ticket_invalid"
    assert (await client.get(f"{API}/capture/session", headers=active)).status_code == 200

    r = await client.delete(f"{API}/assessment-sessions/{session['id']}/capture-tickets", headers=h)
    assert r.status_code == 204
    assert (await client.get(f"{API}/capture/session", headers=active)).status_code == 401


async def test_retry_keeps_one_page_and_limit_is_enforced(client, ctx, db_session):
    _sid, h, _qs, _v, session = await _make_session(client, ctx, db_session, students=1)
    ticket = await _ticket(client, h, session["id"])
    attempt_id = _attempt_ids(session)[0]
    pages = [(await _capture(client, ticket, attempt_id)).json()["id"] for _ in range(2)]
    assert pages[0] == pages[1]
    for i in range(11):
        assert (await _capture(client, ticket, attempt_id, upload_id=f"upload-x{i:03d}")).status_code == 201
    r = await _capture(client, ticket, attempt_id, upload_id="upload-overflow")
    assert r.status_code == 409 and r.json()["params"] == {"limit": 12}
    r = await _capture(client, ticket, attempt_id, upload_id="upload-text", data=b"not an image")
    assert r.status_code == 422


async def test_reassign_reorder_and_delete_update_progress(client, ctx, db_session):
    _sid, h, _qs, _v, session = await _make_session(client, ctx, db_session, students=2)
    ticket = await _ticket(client, h, session["id"])
    first, second = _attempt_ids(session)
    a = (await _capture(client, ticket, first, upload_id="upload-a001")).json()["id"]
    b = (await _capture(client, ticket, first, upload_id="upload-b001")).json()["id"]
    await client.post(f"{API}/capture/attempts/{first}/submit", headers=ticket)

    r = await client.patch(f"{API}/submission-pages/{b}", json={"position": 0}, headers=h)
    assert r.status_code == 200, r.text
    detail = (await client.get(f"{API}/assessment-attempts/{first}/submission", headers=h)).json()
    assert [p["id"] for p in detail["pages"]] == [b, a]

    # 整份拍错学生:逐页移走后,原学生回到“未拍”,接收方视为已完成。
    for page_id in (a, b):
        r = await client.patch(f"{API}/submission-pages/{page_id}", json={"attempt_id": second}, headers=h)
        assert r.status_code == 200, r.text
    rows = await _overview(client, h, session["id"])
    assert (rows[first]["page_count"], rows[first]["submitted_at"]) == (0, None)
    assert rows[second]["page_count"] == 2 and rows[second]["submitted_at"]

    for page_id in (a, b):
        assert (await client.delete(f"{API}/capture/pages/{page_id}", headers=ticket)).status_code == 204
    rows = await _overview(client, h, session["id"])
    assert (rows[second]["page_count"], rows[second]["submitted_at"]) == (0, None)


async def test_team_members_share_photos_by_role(client, ctx, db_session):
    team = await _seed_team(db_session, ctx, {"manager": "manager", "editor": "editor", "viewer": "viewer"})
    _c, _v, session = await _team_session(client, ctx, db_session, team)
    attempt_id = _attempt_ids(session)[0]
    ticket = await _ticket(client, _auth(ctx["editor"]), session["id"])
    page_id = (await _capture(client, ticket, attempt_id)).json()["id"]
    url = f"{API}/submission-pages/{page_id}"

    assert (await client.get(f"{url}/content", headers=_auth(ctx["viewer"]))).status_code == 200
    assert (await client.delete(url, headers=_auth(ctx["viewer"]))).status_code == 403
    assert (await client.get(f"{url}/content", headers=_auth(ctx["outsider"]))).status_code == 404
    r = await client.post(
        f"{API}/assessment-sessions/{session['id']}/capture-tickets", headers=_auth(ctx["viewer"])
    )
    assert r.status_code == 403

    # 创建者降为只读后,已发出的凭证立即失效。
    await db_session.execute(
        update(TeamMember).where(TeamMember.user_id == ctx["editor"].id).values(role="viewer")
    )
    await db_session.commit()
    assert (await client.get(f"{API}/capture/session", headers=ticket)).status_code == 401


async def test_clear_removes_photos_but_keeps_grades(client, ctx, db_session):
    """清除在完成批改后也可执行;清除前照片不被存储回收,清除后才回收。"""
    _sid, h, _qs, _v, session = await _make_session(client, ctx, db_session, students=1)
    ticket = await _ticket(client, h, session["id"])
    attempt = session["participants"][0]["attempts"][0]
    await _capture(client, ticket, attempt["attempt_id"])
    await client.post(f"{API}/capture/attempts/{attempt['attempt_id']}/submit", headers=ticket)
    await _grade_attempt(client, None, h, attempt, [(i["id"], 10) for i in session["items"]])
    await client.post(f"{API}/assessment-sessions/{session['id']}/grading/finalize", headers=h)

    sha = await db_session.scalar(select(SubmissionPage.sha256))
    old = time.time() - 30 * 86400
    os.utime(storage.object_path(sha), (old, old))
    await collect_garbage(db_session, apply=True)
    assert storage.exists(sha)

    r = await client.delete(f"{API}/assessment-sessions/{session['id']}/submissions", headers=h)
    assert r.status_code == 200 and r.json() == {"deleted": 1}
    assert (await client.get(f"{API}/capture/session", headers=ticket)).status_code == 401
    row = (await _overview(client, h, session["id"]))[attempt["attempt_id"]]
    assert (row["page_count"], row["submitted_at"]) == (0, None)
    db_session.expire_all()
    stored = await db_session.get(AssessmentAttempt, attempt["attempt_id"])
    assert stored.total_score == 20
    await collect_garbage(db_session, apply=True)
    assert not storage.exists(sha)


async def test_late_submission_clears_not_submitted_only(client, ctx, db_session):
    """标为未交的学生补交后自动改回出席;缺席是老师的判断,不自动更改。"""
    _sid, h, _qs, _v, session = await _make_session(client, ctx, db_session, students=2)
    ticket = await _ticket(client, h, session["id"])
    attempts = _attempt_ids(session)
    for participant, status in zip(session["participants"], ("not_submitted", "absent")):
        r = await client.patch(
            f"{API}/assessment-participations/{participant['id']}/attendance",
            json={"attendance_status": status}, headers=h,
        )
        assert r.status_code == 200, r.text
    for attempt_id in attempts:
        assert (await _capture(client, ticket, attempt_id)).status_code == 201
    rows = await _overview(client, h, session["id"])
    assert [rows[a]["attendance_status"] for a in attempts] == ["present", "absent"]
