"""整叠收卷:上传、分份、确认入库、拆页、正反面合并、改归属与顺移、AI 认名字。"""
import io
from datetime import datetime

import pymupdf
import pytest
from PIL import Image, ImageDraw
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import storage
from app.core.config import settings
from app.models.submission import CaptureBatch, CaptureBatchPage, SubmissionPage
from app.services import answer_images, capture_batch_service, capture_naming, capture_split
from app.services.media_gc import collect_garbage
from app.worker import ProviderBreaker
from tests.test_ai_grading import _add_model
from tests.test_api_assessment_core import API, _make_session, ctx  # noqa: F401
from tests.test_api_submissions import _attempt_ids, _capture, _ticket


@pytest.fixture(autouse=True)
def _tmp_storage(tmp_path, monkeypatch):
    import app.main  # noqa: F401

    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)


@pytest.fixture
def sessions(engine):
    return async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


def _photo(mark: int = 0, *, blank: bool = False) -> bytes:
    image = Image.new("RGB", (400, 600), (255, 255, 255))
    if not blank:
        draw = ImageDraw.Draw(image)
        for row in range(6):
            draw.rectangle((40, 60 + row * 50, 200 + mark * 7, 70 + row * 50), fill=(30, 30, 30))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG")
    return buffer.getvalue()


def _pdf(pages: int, *, password: str | None = None) -> bytes:
    doc = pymupdf.open()
    for index in range(pages):
        page = doc.new_page(width=300, height=400)
        page.insert_text((50, 80), f"page {index + 1}", fontsize=40)
    options = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": password} if password else {}
    data = doc.tobytes(**options)
    doc.close()
    return data


async def _setup(client, ctx, db_session, students=3):
    _sid, h, _qs, _v, session = await _make_session(client, ctx, db_session, students=students)
    return h, session, _attempt_ids(session)


async def _batch(client, h, session_id, count, *, upload=None) -> dict:
    r = await client.post(
        f"{API}/assessment-sessions/{session_id}/capture-batches", json={"expected_pages": count}, headers=h
    )
    assert r.status_code == 201, r.text
    batch = r.json()
    for seq in range(count if upload is None else upload):
        r = await _upload(client, h, batch["id"], seq)
        assert r.status_code == 201, r.text
    return await _detail(client, h, batch["id"])


async def _upload(client, headers, batch_id, seq, *, path="capture-batches", data=None):
    return await client.post(
        f"{API}/{path}/{batch_id}/pages",
        data={"client_upload_id": f"upload-{seq:05d}", "source_seq": str(seq)},
        files={"file": ("p.jpg", data or _photo(seq), "image/jpeg")},
        headers=headers,
    )


async def _detail(client, h, batch_id) -> dict:
    r = await client.get(f"{API}/capture-batches/{batch_id}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _layout(batch, *, starts=(), owners=None, excluded=()) -> list:
    owners = owners or {}
    return [
        {
            "id": page["id"],
            "starts_sheet": index in starts,
            "attempt_id": owners.get(index),
            "excluded": index in excluded,
        }
        for index, page in enumerate(batch["pages"])
    ]


async def _arrange(client, h, batch, **kwargs) -> dict:
    r = await client.put(
        f"{API}/capture-batches/{batch['id']}/layout",
        json={"revision": batch["revision"], "pages": _layout(batch, **kwargs)},
        headers=h,
    )
    assert r.status_code == 200, r.text
    return await _detail(client, h, batch["id"])


async def _confirm(client, h, batch, page_indexes, *, modes=None, existing=None, revision=None):
    if existing is None:
        existing = {entry["attempt_id"]: entry["page_ids"] for entry in batch["roster"]}
    return await client.post(
        f"{API}/capture-batches/{batch['id']}/confirm",
        json={
            "revision": batch["revision"] if revision is None else revision,
            "page_ids": [batch["pages"][i]["id"] for i in page_indexes],
            "modes": modes or {},
            "existing": existing,
        },
        headers=h,
    )


async def _pages_of(db_session, attempt_id) -> list[SubmissionPage]:
    return list(
        await db_session.scalars(
            select(SubmissionPage)
            .where(SubmissionPage.attempt_id == attempt_id)
            .order_by(SubmissionPage.position)
            .execution_options(populate_existing=True)
        )
    )


async def test_images_are_split_assigned_and_confirmed(client, ctx, db_session):
    h, session, (first, second, _third) = await _setup(client, ctx, db_session)

    partial = await _batch(client, h, session["id"], 4, upload=3)
    assert partial["finished"] is False and partial["uploaded_pages"] == 3
    r = await client.put(
        f"{API}/capture-batches/{partial['id']}/layout",
        json={"revision": partial["revision"], "pages": _layout(partial)},
        headers=h,
    )
    assert r.status_code == 409 and r.json()["code"] == "capture.batch_not_ready"
    assert (await _upload(client, h, partial["id"], 3)).status_code == 201
    batch = await _detail(client, h, partial["id"])
    assert batch["finished"] is True and [p["source_seq"] for p in batch["pages"]] == [0, 1, 2, 3]

    batch = await _arrange(client, h, batch, starts=(0, 2), owners={0: first, 2: second})
    overview = (await client.get(f"{API}/assessment-sessions/{session['id']}/submissions", headers=h)).json()
    assert overview["pending_stacks"] == {"batches": 1, "pages": 4}
    assert all(p["page_count"] == 0 for p in overview["participants"])

    r = await _confirm(client, h, batch, [0])
    assert r.status_code == 409, "a sheet cannot be split across confirmations"
    r = await _confirm(client, h, batch, [0, 1])
    assert r.status_code == 200, r.text
    assert r.json() == {"confirmed": 1, "attempt_ids": [first], "completed": False}
    # 响应丢失后原样重试不重复入库,也不因版本号过期报错。
    r = await _confirm(client, h, batch, [0, 1])
    assert r.status_code == 200 and r.json()["confirmed"] == 0
    assert len(await _pages_of(db_session, first)) == 2

    r = await _confirm(client, h, batch, [2, 3])
    assert r.status_code == 409 and r.json()["code"] == "capture.batch_changed", "stale revision"
    batch = await _detail(client, h, batch["id"])
    assert len(batch["pages"]) == 2
    r = await _confirm(client, h, batch, [0, 1])
    assert r.status_code == 200 and r.json()["completed"] is True, r.text
    listed = await client.get(f"{API}/assessment-sessions/{session['id']}/capture-batches", headers=h)
    assert listed.json() == []


async def test_confirm_respects_existing_pages_and_blockers(client, ctx, db_session):
    h, session, (first, second, third) = await _setup(client, ctx, db_session)
    ticket = await _ticket(client, h, session["id"])
    assert (await _capture(client, ticket, first)).status_code == 201

    batch = await _batch(client, h, session["id"], 4)
    batch = await _arrange(client, h, batch, starts=(0, 2), owners={0: first, 2: first})
    r = await _confirm(client, h, batch, [0, 1, 2, 3])
    assert r.status_code == 409 and r.json()["code"] == "capture.sheet_duplicate"

    batch = await _arrange(client, h, batch, starts=(0, 2), owners={0: first, 2: second})
    r = await _confirm(client, h, batch, [0, 1])
    assert r.status_code == 400 and r.json()["code"] == "capture.mode_required"
    r = await _confirm(client, h, batch, [0, 1], modes={first: "append"}, existing={first: []})
    assert r.status_code == 409 and r.json()["code"] == "capture.batch_changed", "originals changed"
    # 整次失败:版本号不前进,什么都没写入。
    assert (await _detail(client, h, batch["id"]))["revision"] == batch["revision"]
    assert len(await _pages_of(db_session, first)) == 1

    r = await _confirm(client, h, batch, [0, 1], modes={first: "replace"})
    assert r.status_code == 200, r.text
    pages = await _pages_of(db_session, first)
    assert len(pages) == 2 and all(p.client_upload_id.startswith("batch-") for p in pages)

    participation = session["participants"][1]["id"]
    r = await client.patch(
        f"{API}/assessment-participations/{participation}/attendance",
        json={"attendance_status": "absent"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    batch = await _detail(client, h, batch["id"])
    r = await _confirm(client, h, batch, [0, 1])
    assert r.status_code == 409 and r.json()["code"] == "capture.sheet_absent"


async def test_excluded_pages_are_not_collected_and_stack_can_be_completed(client, ctx, db_session):
    h, session, (first, _second, _third) = await _setup(client, ctx, db_session)
    batch = await _batch(client, h, session["id"], 3)
    batch = await _arrange(client, h, batch, starts=(0, 2), owners={0: first}, excluded=(1, 2))
    r = await _confirm(client, h, batch, [0, 1])
    assert r.status_code == 200 and r.json()["completed"] is False, r.text
    assert len(await _pages_of(db_session, first)) == 1

    batch = await _detail(client, h, batch["id"])
    r = await client.post(
        f"{API}/capture-batches/{batch['id']}/complete", json={"revision": batch["revision"]}, headers=h
    )
    assert r.status_code == 204, r.text
    assert (await _detail(client, h, batch["id"]))["status"] == "completed"


async def test_blank_pages_are_flagged_but_kept(client, ctx, db_session):
    h, session, _attempts = await _setup(client, ctx, db_session)
    r = await client.post(
        f"{API}/assessment-sessions/{session['id']}/capture-batches", json={"expected_pages": 2}, headers=h
    )
    batch_id = r.json()["id"]
    await _upload(client, h, batch_id, 0, data=_photo(blank=True))
    await _upload(client, h, batch_id, 1)
    pages = (await _detail(client, h, batch_id))["pages"]
    assert [(p["is_blank"], p["excluded"]) for p in pages] == [(True, False), (False, False)]


async def test_oversized_images_and_staging_quota_are_rejected(client, ctx, db_session, monkeypatch):
    h, session, _attempts = await _setup(client, ctx, db_session)
    monkeypatch.setattr(answer_images, "MAX_PIXELS", 400 * 600 - 1)
    batch_id = (await client.post(
        f"{API}/assessment-sessions/{session['id']}/capture-batches", json={"expected_pages": 2}, headers=h
    )).json()["id"]
    r = await _upload(client, h, batch_id, 0)
    assert r.status_code == 422 and r.json()["code"] == "capture.image_too_large"

    monkeypatch.setattr(answer_images, "MAX_PIXELS", 40_000_000)
    monkeypatch.setattr(capture_batch_service, "MAX_STAGED_BYTES", len(_photo(0)))
    assert (await _upload(client, h, batch_id, 0)).status_code == 201
    r = await _upload(client, h, batch_id, 1)
    assert r.status_code == 409 and r.json()["code"] == "capture.staging_full"

    monkeypatch.setattr(capture_batch_service, "MAX_PENDING_BATCHES", 1)
    r = await client.post(
        f"{API}/assessment-sessions/{session['id']}/capture-batches", json={"expected_pages": 1}, headers=h
    )
    assert r.status_code == 409 and r.json()["code"] == "capture.staging_full"


async def test_phone_ticket_only_appends_to_its_own_batches(client, ctx, db_session):
    h, session, _attempts = await _setup(client, ctx, db_session)
    mine = await _ticket(client, h, session["id"])
    other = await _ticket(client, h, session["id"])
    r = await client.post(f"{API}/capture/batches", json={"expected_pages": 1}, headers=mine)
    assert r.status_code == 201 and r.json()["source"] == "mobile", r.text
    batch_id = r.json()["id"]

    r = await _upload(client, other, batch_id, 0, path="capture/batches")
    assert r.status_code == 404
    r = await _upload(client, mine, batch_id, 0, path="capture/batches")
    assert r.status_code == 201, r.text
    page_id = r.json()["id"]
    for url in (f"{API}/capture-batches/{batch_id}", f"{API}/capture-batch-pages/{page_id}/content"):
        assert (await client.get(url, headers=mine)).status_code == 401
    content = await client.get(f"{API}/capture-batch-pages/{page_id}/content?thumb=true", headers=h)
    assert content.status_code == 200 and content.headers["cache-control"] == "private, no-store"


async def test_staged_pages_survive_gc_and_are_cleared(client, ctx, db_session):
    h, session, _attempts = await _setup(client, ctx, db_session)
    await _batch(client, h, session["id"], 2)
    hashes = list(await db_session.scalars(select(CaptureBatchPage.sha256)))
    await collect_garbage(db_session, apply=True, grace_days=-1)
    assert all(storage.exists(sha) for sha in hashes)

    r = await client.delete(f"{API}/assessment-sessions/{session['id']}/submissions", headers=h)
    assert r.status_code == 200, r.text
    assert list(await db_session.scalars(select(CaptureBatch.id))) == []
    await collect_garbage(db_session, apply=True, grace_days=-1)
    assert not any(storage.exists(sha) for sha in hashes)


async def test_pdf_is_split_and_duplex_merged(client, ctx, db_session, sessions):
    h, session, (first, _second, _third) = await _setup(client, ctx, db_session)
    base = f"{API}/assessment-sessions/{session['id']}/capture-batches/pdf"
    r = await client.post(base, files={"file": ("a.pdf", b"not a pdf", "application/pdf")}, headers=h)
    assert r.status_code == 400 and r.json()["code"] == "capture.pdf_invalid"

    fronts = (await client.post(base, files={"file": ("f.pdf", _pdf(2), "application/pdf")}, headers=h)).json()
    backs = (await client.post(base, files={"file": ("b.pdf", _pdf(2), "application/pdf")}, headers=h)).json()
    locked = (await client.post(base, files={"file": ("l.pdf", _pdf(1, password="x"), "application/pdf")}, headers=h)).json()
    assert fronts["status"] == "processing"
    while await capture_split.run_once(sessions):
        pass
    assert (await _detail(client, h, locked["id"]))["error_code"] == "encrypted"
    front = await _detail(client, h, fronts["id"])
    back = await _detail(client, h, backs["id"])
    assert front["status"] == "draft" and front["finished"] and front["source_done_pages"] == 2
    assert [p["has_image"] for p in front["pages"]] == [True, True]

    r = await client.post(
        f"{API}/capture-batches/{front['id']}/merge",
        json={
            "revision": front["revision"],
            "other_batch_id": back["id"],
            "other_revision": back["revision"],
            "back_reversed": True,
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    merged = await _detail(client, h, front["id"])
    f1, f2 = (p["id"] for p in front["pages"])
    b1, b2 = (p["id"] for p in back["pages"])
    assert [p["id"] for p in merged["pages"]] == [f1, b2, f2, b1]
    assert [p["source_seq"] for p in sorted(merged["pages"], key=lambda p: p["source_seq"])] == [0, 1, 2, 3]
    assert (await client.get(f"{API}/capture-batches/{back['id']}", headers=h)).status_code == 404

    # 同一份 PDF 再收一次追加给同一名学生,不撞唯一约束。
    merged = await _arrange(client, h, merged, starts=(0,), owners={0: first})
    r = await _confirm(client, h, merged, [0, 1, 2, 3])
    assert r.status_code == 200, r.text
    again = (await client.post(base, files={"file": ("f.pdf", _pdf(2), "application/pdf")}, headers=h)).json()
    while await capture_split.run_once(sessions):
        pass
    again = await _arrange(client, h, await _detail(client, h, again["id"]), starts=(0,), owners={0: first})
    r = await _confirm(client, h, again, [0, 1], modes={first: "append"})
    assert r.status_code == 200, r.text
    assert len(await _pages_of(db_session, first)) == 6


async def test_discarded_stack_stops_splitting(client, ctx, db_session, sessions):
    h, session, _attempts = await _setup(client, ctx, db_session)
    r = await client.post(
        f"{API}/assessment-sessions/{session['id']}/capture-batches/pdf",
        files={"file": ("a.pdf", _pdf(3), "application/pdf")},
        headers=h,
    )
    batch_id = r.json()["id"]
    claim = await capture_split._claim(sessions)
    assert claim is not None and await capture_split._claim(sessions) is None
    assert (await client.delete(f"{API}/capture-batches/{batch_id}", headers=h)).status_code == 204
    await capture_split._split(sessions, claim)
    assert list(await db_session.scalars(select(CaptureBatchPage.id))) == []


async def test_reassign_and_shift_sheets(client, ctx, db_session):
    h, session, (first, second, third) = await _setup(client, ctx, db_session)
    ticket = await _ticket(client, h, session["id"])
    for index, attempt_id in enumerate((first, second)):
        r = await _capture(client, ticket, attempt_id, upload_id=f"upload-{index:05d}", data=_photo(index))
        assert r.status_code == 201
    one, two = (await _pages_of(db_session, first))[0].id, (await _pages_of(db_session, second))[0].id

    async def owners():
        return {a: [p.id for p in await _pages_of(db_session, a)] for a in (first, second, third)}

    shift = f"{API}/assessment-sessions/{session['id']}/submissions/shift"
    r = await client.post(shift, json={"attempt_id": second, "direction": "backward"}, headers=h)
    assert r.status_code == 409 and r.json()["code"] == "capture.shift_blocked"
    preview = (await client.post(shift, json={"attempt_id": first, "direction": "forward"}, headers=h)).json()
    assert preview["applied"] is False and len(preview["moves"]) == 2
    assert await owners() == {first: [one], second: [two], third: []}
    r = await client.post(shift, json={"attempt_id": first, "direction": "forward", "token": preview["token"]}, headers=h)
    assert r.status_code == 200 and r.json()["applied"] is True, r.text
    assert await owners() == {first: [], second: [one], third: [two]}

    reassign = f"{API}/assessment-sessions/{session['id']}/submissions/reassign"
    body = {"from_attempt_id": second, "to_attempt_id": third, "expected_from": [one], "expected_to": [two]}
    r = await client.post(reassign, json={**body, "mode": "move"}, headers=h)
    assert r.status_code == 409 and r.json()["code"] == "capture.target_occupied"
    r = await client.post(reassign, json={**body, "mode": "swap"}, headers=h)
    assert r.status_code == 204, r.text
    assert await owners() == {first: [], second: [two], third: [one]}


def test_name_matching_and_split_are_conservative():
    from types import SimpleNamespace

    def entry(attempt_id, name, number, attendance="present"):
        participation = SimpleNamespace(display_name=name, identifier=number, attendance_status=attendance)
        return SimpleNamespace(participation=participation, attempt=SimpleNamespace(id=attempt_id))

    roster = [entry(1, "张伟", "01"), entry(2, "张伟", "02"), entry(3, "李 华", "03"), entry(4, "王芳", "04", "absent")]
    assert capture_naming.match_attempt("张伟", None, roster) is None
    assert capture_naming.match_attempt("张伟", "０２", roster) == 2
    assert capture_naming.match_attempt("李华", None, roster) == 3
    assert capture_naming.match_attempt("王芳", "04", roster) is None

    names = [None, "张伟", None, "张伟", "李华"]
    pages = [SimpleNamespace(id=i, ai_name=name, ai_student_no=None) for i, name in enumerate(names)]
    assert capture_naming.split_by_name(pages) == [0, 4]


class _NameReader:
    def __init__(self, names):
        self.names, self.requests = list(names), []

    async def read_images(self, *, system, prompt, images, response_model, config):
        self.requests.append(system + prompt)
        name = self.names.pop(0)
        if isinstance(name, Exception):
            raise name
        return response_model.model_validate({"name": name, "student_no": None, "is_first_page": True})


async def test_ai_reads_only_first_pages_and_fills_unassigned_sheets(client, ctx, db_session, sessions, monkeypatch):
    h, session, (first, second, _third) = await _setup(client, ctx, db_session)
    batch = await _batch(client, h, session["id"], 4)
    batch = await _arrange(client, h, batch, starts=(0, 2), owners={0: second})
    url = f"{API}/capture-batches/{batch['id']}/naming"
    r = await client.post(url, headers=h)
    assert r.status_code == 400 and r.json()["code"] == "ai_grading.no_model"
    await _add_model(db_session)
    preview = (await client.get(url, headers=h)).json()
    assert preview["configured"] and preview["page_count"] == 1

    fake = _NameReader(["学生0"])
    monkeypatch.setattr(capture_naming, "get_ai_provider", lambda _name: fake)
    assert (await client.post(url, headers=h)).status_code == 204
    assert await capture_naming.run_once(sessions, ProviderBreaker())
    assert len(fake.requests) == 1 and "学生" not in fake.requests[0].replace("考生", "")
    batch = await _detail(client, h, batch["id"])
    assert batch["naming_status"] == "completed"
    heads = [(p["attempt_id"], p["assigned_by"]) for p in batch["pages"] if p["starts_sheet"]]
    assert heads == [(second, "teacher"), (first, "ai")]


async def test_ai_splits_an_unsplit_stack_and_pauses_on_provider_failure(client, ctx, db_session, sessions, monkeypatch):
    import httpx
    from openai import AuthenticationError

    h, session, (first, second, _third) = await _setup(client, ctx, db_session)
    await _add_model(db_session)
    batch = await _batch(client, h, session["id"], 3)
    url = f"{API}/capture-batches/{batch['id']}/naming"
    failure = AuthenticationError(
        "bad key", response=httpx.Response(401, request=httpx.Request("POST", "http://x")), body=None
    )
    fake = _NameReader([failure, "学生0", None, "学生1"])
    monkeypatch.setattr(capture_naming, "get_ai_provider", lambda _name: fake)
    assert (await client.post(url, headers=h)).status_code == 204
    assert await capture_naming.run_once(sessions, ProviderBreaker())
    assert (await _detail(client, h, batch["id"]))["naming_status"] == "paused"

    assert (await client.post(url, headers=h)).status_code == 204
    assert await capture_naming.run_once(sessions, ProviderBreaker())
    batch = await _detail(client, h, batch["id"])
    assert [(p["starts_sheet"], p["attempt_id"]) for p in batch["pages"]] == [
        (True, first), (False, None), (True, second),
    ]
