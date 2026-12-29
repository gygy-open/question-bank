"""AI 阅卷:规则判分、提示词边界、识别队列与一键确认(docs/specs/assessment-grading.md §3.6)。"""
import json
from datetime import datetime, timedelta
from decimal import Decimal

import httpx
import openai
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.secrets import encrypt_secret
from app.models.ai_config import AIModel, AIProvider
from app.models.assessment import AssessmentParticipation, ResponseGrade
from app.models.question import Question, QuestionType
from app.models.submission import GradeSuggestion, RecognitionTask
from app.models.system_setting import SystemSetting
from app.schemas.submission import AnswerReading, SubmissionReading
from app.services import recognition_runner, recognition_service
from app.services.ai_provider import ResponseTruncatedError
from app.services.grading_prompt import GradingItem, build_prompt
from app.services.grading_rules import judge
from app.worker import ProviderBreaker
from tests.test_api_assessment_core import (  # noqa: F401  (ctx 为 fixture)
    API,
    _auth,
    _create_assessment,
    _finalized_version,
    _grade_attempt,
    _rich_doc,
    _seed_classroom,
    _seed_question,
    ctx,
)
from tests.test_api_submissions import (  # noqa: F401  (_tmp_storage 为 autouse fixture)
    _attempt_ids,
    _capture,
    _jpeg,
    _overview,
    _ticket,
    _tmp_storage,
)

OPTIONS = [{"id": f"o{i}", "label": label} for i, label in enumerate("ABCD")]


def _reading(**values) -> AnswerReading:
    return AnswerReading.model_validate({"ref": "Q1", "state": "answered", "confidence": "high", **values})


def _judge(answer, reading, **kwargs):
    verdict = judge(answer=answer, options=OPTIONS, max_score=Decimal("6"), reading=reading, **kwargs)
    return verdict.score, verdict.review_reason.value if verdict.review_reason else None


# region 规则判分

SINGLE = {"kind": "single_choice", "correct": "o1"}
MULTI = {"kind": "multiple_choice", "correct": ["o0", "o2"]}
MATCHING = {"kind": "option_matching", "slots": [{"id": "s1", "correct": "o0"}, {"id": "s2", "correct": "o1"}]}


@pytest.mark.parametrize(
    "answer,reading,expected",
    [
        (SINGLE, {"choices": ["b"]}, (6, None)),
        (SINGLE, {"choices": ["A"]}, (0, None)),
        (SINGLE, {"choices": ["A", "B"]}, (None, "unreadable")),
        (SINGLE, {"choices": ["E"]}, (None, "unreadable")),
        (SINGLE, {"choices": ["B"], "confidence": "low"}, (6, "low_confidence")),
        (SINGLE, {"state": "blank"}, (0, "blank")),
        (MULTI, {"choices": ["C", "A"]}, (6, None)),
        (MULTI, {"choices": ["A"]}, (0, None)),
        ({**MULTI, "grading": "partial"}, {"choices": ["A"]}, (3, None)),
        ({**MULTI, "grading": "partial"}, {"choices": ["A", "B"]}, (0, None)),
        ({"kind": "true_false", "correct": False}, {"choices": ["×"]}, (6, None)),
        ({"kind": "true_false", "correct": False}, {"choices": ["?"]}, (None, "unreadable")),
        (MATCHING, {"parts": ["A", "C"]}, (3, None)),
        (MATCHING, {"parts": ["A", ""]}, (3, "blank")),
        (MATCHING, {"parts": ["A"]}, (None, "unreadable")),
        ({"kind": "legacy_unresolved"}, {"answer": "x"}, (None, "no_answer")),
        (None, {"choices": ["A"]}, (None, "no_answer")),
    ],
)
def test_objective_rules(answer, reading, expected):
    assert _judge(answer, _reading(**reading)) == expected


def _blanks(*accepts, match=None):
    return {
        "kind": "fill_in_the_blank",
        "blanks": [{"id": f"b{i}", "accept": [_rich_doc(a)], "match": match} for i, a in enumerate(accepts)],
    }


@pytest.mark.parametrize(
    "answer,parts,expected",
    [
        (_blanks("（1，2）"), ["$(1, 2)$"], (6, None)),
        (_blanks("1/2"), ["\\dfrac{1}{2}"], (6, None)),
        (_blanks("0.5", match="numeric"), ["1/2"], (6, None)),
        (_blanks("Apple", match="ignore_case"), ["apple"], (6, None)),
        # 对不上可能是等价写法:给出按空均分的参考分,但必须由老师看。
        (_blanks("0.5"), ["1/2"], (0, "mismatch")),
        (_blanks("Apple", "3"), ["apple", "3"], (3, "mismatch")),
        (_blanks("a", "b"), ["a"], (None, "unreadable")),
    ],
)
def test_fill_blank_rules(answer, parts, expected):
    assert _judge(answer, _reading(parts=parts)) == expected


def test_matching_uses_slot_scores_when_complete():
    reading = _reading(parts=["A", "C"])
    assert _judge(MATCHING, reading, slot_scores={"s1": 4, "s2": 2}) == (4, None)
    assert _judge(MATCHING, reading, slot_scores={"s1": 4}) == (3, None)


@pytest.mark.parametrize(
    "score,has_reference,expected",
    [(4.5, True, (Decimal("4.5"), None)), (7, True, (None, "no_score")), (-1, True, (None, "no_score")),
     (None, True, (None, "no_score")), (4, False, (None, "no_answer"))],
)
def test_free_response_rejects_invalid_model_scores(score, has_reference, expected):
    answer = {"kind": "free_response"}
    assert _judge(answer, _reading(score=score), has_reference=has_reference) == expected


def test_reading_tolerates_sloppy_model_output():
    row = AnswerReading.model_validate({"ref": 1, "state": "ok", "choices": "A", "score": "5", "confidence": None})
    assert (row.ref, row.state, row.choices, row.score, row.confidence) == ("1", "unreadable", ["A"], None, "low")

# endregion


def test_prompt_hides_objective_answers_and_shares_stimulus():
    stimulus = {"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": "共享材料"}]},
        {"type": "image", "attrs": {"assetId": 7}},
    ]}
    items = [
        GradingItem(1, "Q1", "fill_in_the_blank", Decimal("2"), _rich_doc("首都是"), answer=_blanks("机密答案"), stimulus=stimulus),
        GradingItem(2, "Q2", "free_response", Decimal("8"), _rich_doc("简述"), analysis=_rich_doc("评分步骤"),
                    answer={"kind": "free_response", "reference": _rich_doc("参考要点")}, stimulus=stimulus),
    ]
    prompt = build_prompt(items, page_count=2, locale="en-US")
    assert "机密答案" not in prompt.user and "空数：1" in prompt.user
    assert "参考要点" in prompt.user and "评分步骤" in prompt.user
    assert prompt.user.count("共享材料") == 1 and prompt.user.count("所属材料：M1") == 2
    assert "[题图 1]" in prompt.user and [f["assetId"] for f in prompt.figures] == [7]


# region 队列与确认

class FakeProvider:
    """按脚本返回识别结果或抛错,并记录请求。"""

    def __init__(self):
        self.outcomes, self.requests, self.before_return = [], [], None

    async def read_images(self, *, system, prompt, images, response_model, config):
        self.requests.append({"prompt": prompt, "images": images})
        if self.before_return:
            await self.before_return()
        outcome = self.outcomes.pop(0) if self.outcomes else {}
        if isinstance(outcome, Exception):
            raise outcome
        rows = {
            "Q1": {"choices": ["A"]},
            "Q2": {"answer": "过程", "score": 7, "reason": "少一步"},
            **outcome,
        }
        return SubmissionReading.model_validate(
            {"items": [{"ref": r, "state": "answered", "confidence": "high", **v} for r, v in rows.items() if v is not None]}
        )


@pytest.fixture
def ai(monkeypatch):
    fake = FakeProvider()
    monkeypatch.setattr(recognition_runner, "get_ai_provider", lambda _name: fake)

    async def no_wait(call, **_kwargs):
        return await call()

    monkeypatch.setattr(recognition_runner, "with_ai_retry", no_wait)
    return fake


async def _add_model(db_session):
    provider = AIProvider(name="global", interface_type="openai", api_key=encrypt_secret("sk"))
    model = AIModel(provider=provider, name="vision", is_vision_capable=True)
    db_session.add_all([provider, model])
    await db_session.flush()
    db_session.add(SystemSetting(key="AI_VISION_MODEL_ID", value=str(model.id)))
    await db_session.commit()


@pytest.fixture
async def drain(engine):
    maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    breaker = ProviderBreaker()

    async def _drain() -> int:
        count = 0
        while await recognition_runner.run_once(maker, breaker):
            count += 1
        return count

    return _drain


@pytest.fixture
async def paper(client, ctx, db_session):  # noqa: F811
    """两名学生的作业:一道单选(3 分)+ 一道解答(10 分),已开启 AI 阅卷。"""
    h = _auth(ctx["manager"])
    sid = ctx["subject"].id
    choice = await _seed_question(db_session, subject_id=sid)
    essay = Question(
        content=json.dumps(_rich_doc("证明")), q_type=QuestionType.FREE_RESPONSE, subject_id=sid, difficulty=3,
        answer=json.dumps({"kind": "free_response", "reference": _rich_doc("证明要点")}), content_revision=1,
    )
    db_session.add(essay)
    await db_session.commit()
    classroom = await _seed_classroom(db_session, owner_id=ctx["manager"].id, students=2)
    version = await _finalized_version(client, h, q_ids=[choice.id, essay.id], scores=[3, 10])
    r = await _create_assessment(client, sid, h, version_id=version["id"], classroom_id=classroom.id)
    session = r.json()
    r = await client.patch(
        f"{API}/assessment-sessions/{session['id']}/settings", json={"settings": {"ai_grading": True}}, headers=h
    )
    assert r.status_code == 200 and r.json()["settings"]["ai_grading"] is True
    ticket = await _ticket(client, h, session["id"])

    async def collect(attempt_id, upload_id="upload-0001"):
        assert (await _capture(client, ticket, attempt_id, upload_id=upload_id)).status_code == 201
        assert (await client.post(f"{API}/capture/attempts/{attempt_id}/submit", headers=ticket)).status_code == 200

    return {"h": h, "session": session, "attempts": _attempt_ids(session), "collect": collect,
            "items": [i["id"] for i in session["items"]]}


async def _submission(client, paper, attempt_id) -> dict:
    r = await client.get(f"{API}/assessment-attempts/{attempt_id}/submission", headers=paper["h"])
    assert r.status_code == 200, r.text
    return r.json()


async def _confirm(client, paper, through_id=10**6, attempt_id=None):
    return await client.post(
        f"{API}/assessment-sessions/{paper['session']['id']}/suggestions/confirm",
        json={"through_id": through_id, "attempt_id": attempt_id}, headers=paper["h"],
    )


async def test_photo_to_confirmed_grades(client, paper, ai, drain, db_session):
    """手机点完成即自动识别;确认前不产生成绩,确认只写入没有疑点的题。"""
    await _add_model(db_session)
    first, second = paper["attempts"]
    ai.outcomes = [{}, {"Q1": None, "Q9": {"choices": ["A"]}}]
    await paper["collect"](first)
    await paper["collect"](second)
    assert await drain() == 2
    assert ai.requests[0]["images"] == [_jpeg()]

    rows = await _overview(client, paper["h"], paper["session"]["id"])
    assert [(rows[a]["confirmable_count"], rows[a]["review_count"]) for a in (first, second)] == [(2, 0), (1, 1)]
    assert rows[first]["recognition"]["status"] == "completed" and rows[first]["graded_count"] == 0
    assert await db_session.scalar(select(ResponseGrade.id)) is None
    detail = await _submission(client, paper, second)
    assert [(s["score"], s["review_reason"]) for s in detail["suggestions"]] == [(None, "unreadable"), ("7.00", None)]
    assert detail["suggestions"][1]["rationale"] == "少一步"

    r = await _confirm(client, paper)
    assert r.status_code == 200 and r.json() == {"attempts": 2, "items": 3}
    rows = await _overview(client, paper["h"], paper["session"]["id"])
    assert [Decimal(rows[a]["total_score"]) for a in (first, second)] == [10, 7]
    assert (await _confirm(client, paper)).json() == {"attempts": 0, "items": 0}
    grades = list(await db_session.scalars(select(ResponseGrade)))
    assert {g.grading_method for g in grades} == {"manual"} and all(g.grader_id for g in grades)


async def test_confirm_skips_graded_unseen_and_absent(client, paper, ai, drain, db_session):
    await _add_model(db_session)
    first, second = paper["attempts"]
    await paper["collect"](first)
    # 老师先给了分,识别后到:老师的分数不变,也不会被确认覆盖。
    attempt = (await _submission(client, paper, first))["attempt"]
    assert (await _grade_attempt(client, None, paper["h"], attempt, [(paper["items"][1], 2)])).status_code == 200
    await drain()
    r = await client.get(f"{API}/assessment-sessions/{paper['session']['id']}/submissions", headers=paper["h"])
    seen = r.json()["latest_suggestion_id"]
    await paper["collect"](second)
    await drain()
    assert (await _confirm(client, paper, through_id=seen)).json() == {"attempts": 1, "items": 1}
    assert Decimal((await _submission(client, paper, first))["attempt"]["total_score"]) == 5

    participation = paper["session"]["participants"][1]["id"]
    await db_session.execute(
        update(AssessmentParticipation).where(AssessmentParticipation.id == participation).values(attendance_status="absent")
    )
    await db_session.commit()
    assert (await _confirm(client, paper)).json() == {"attempts": 0, "items": 0}


async def test_manual_grade_records_adoption(client, paper, ai, drain, db_session):
    await _add_model(db_session)
    first = paper["attempts"][0]
    await paper["collect"](first)
    await drain()
    attempt = (await _submission(client, paper, first))["attempt"]
    r = await _grade_attempt(client, None, paper["h"], attempt, [(paper["items"][0], 3), (paper["items"][1], 9)])
    assert r.status_code == 200
    rows = (await db_session.execute(select(GradeSuggestion.status, GradeSuggestion.grade_id).order_by(GradeSuggestion.id))).all()
    assert [status for status, _ in rows] == ["accepted", "modified"] and all(grade for _, grade in rows)


async def _set_answer(client, paper, attempt, item_id, **body):
    return await client.put(
        f"{API}/assessment-attempts/{attempt['attempt_id']}/answers/{item_id}",
        json={"expected_revision": attempt["revision"], **body}, headers=paper["h"],
    )


def _answer(detail, item_id):
    return next((a for a in detail["answers"] if a["item_id"] == item_id), None)


def _score(attempt, item_id):
    return next(g["score"] for g in attempt["grades"] if g["item_id"] == item_id)


async def test_answers_survive_confirmation_and_teacher_corrections(client, paper, ai, drain, db_session):
    """作答随成绩确认成为正式作答;老师更正后客观题自动改分,之后识别不再覆盖,撤销恢复原样。"""
    await _add_model(db_session)
    first = paper["attempts"][0]
    choice, essay = paper["items"]
    await paper["collect"](first)
    await drain()
    assert (await _confirm(client, paper, attempt_id=first)).json() == {"attempts": 1, "items": 2}

    detail = await _submission(client, paper, first)
    assert detail["suggestions"] == []
    assert {k: _answer(detail, choice)[k] for k in ("choices", "source", "expected_score")} == {
        "choices": ["A"], "source": "recognition", "expected_score": "3.00",
    }
    assert _answer(detail, essay)["text"] == "过程" and _answer(detail, essay)["expected_score"] is None

    r = await _set_answer(client, paper, detail["attempt"], choice, answer={"choices": ["B"]})
    assert r.status_code == 200, r.text
    corrected = r.json()
    assert _score(corrected["attempt"], choice) == "0.00"
    assert corrected["answer"]["source"] == "teacher" and corrected["answer"]["original"]["choices"] == ["A"]
    stale = await _set_answer(client, paper, detail["attempt"], essay, answer={"text": "改"})
    assert stale.status_code == 409
    r = await _set_answer(client, paper, corrected["attempt"], essay, answer={"text": "完整过程"})
    assert _score(r.json()["attempt"], essay) == "7.00"

    # 重新识别后老师再打分:新的识别结果不会盖住老师更正过的作答。
    assert (await client.post(f"{API}/assessment-attempts/{first}/recognition", headers=paper["h"])).status_code == 200
    await drain()
    attempt = (await _submission(client, paper, first))["attempt"]
    assert (await _grade_attempt(client, None, paper["h"], attempt, [(choice, 1)])).status_code == 200
    detail = await _submission(client, paper, first)
    assert _answer(detail, choice)["choices"] == ["B"] and _answer(detail, choice)["source"] == "teacher"

    # 恢复识别结果:按恢复后的作答重新判分。
    r = await _set_answer(client, paper, detail["attempt"], choice, answer=None)
    assert r.status_code == 200, r.text
    assert _score(r.json()["attempt"], choice) == "3.00"
    assert r.json()["answer"]["source"] == "recognition" and r.json()["answer"]["choices"] == ["A"]

    # 还没确认的题:更正会了结建议,撤销(写回空分数)后建议重新待处理。
    second = paper["attempts"][1]
    await paper["collect"](second)
    await drain()
    attempt = (await _submission(client, paper, second))["attempt"]
    corrected = (await _set_answer(client, paper, attempt, choice, answer={"choices": ["B"]})).json()
    assert _score(corrected["attempt"], choice) == "0.00"
    assert [s["item_id"] for s in (await _submission(client, paper, second))["suggestions"]] == [essay]
    r = await _set_answer(client, paper, corrected["attempt"], choice, answer=None, score=None)
    assert r.status_code == 200, r.text
    assert _score(r.json()["attempt"], choice) is None
    assert [s["item_id"] for s in (await _submission(client, paper, second))["suggestions"]] == [choice, essay]


async def test_retake_during_recognition_discards_result(client, paper, ai, drain, db_session):
    await _add_model(db_session)
    first = paper["attempts"][0]
    await paper["collect"](first)

    async def retake():
        ai.before_return = None
        await paper["collect"](first, upload_id="upload-0002")

    ai.before_return = retake
    ai.outcomes = [{"Q2": {"score": 1}}, {"Q2": {"score": 8}}]
    assert await drain() == 2
    detail = await _submission(client, paper, first)
    assert [Decimal(s["score"]) for s in detail["suggestions"]] == [3, 8]

    # 没有变化时重复提交不再识别;删页后建议作废。
    await client.post(f"{API}/assessment-sessions/{paper['session']['id']}/recognition", headers=paper["h"])
    assert await drain() == 0
    await client.delete(f"{API}/submission-pages/{detail['pages'][0]['id']}", headers=paper["h"])
    detail = await _submission(client, paper, first)
    assert detail["suggestions"] == [] and detail["recognition"] is None


async def test_provider_failure_pauses_and_resumes(client, paper, ai, drain, db_session):
    """服务商故障时整队暂停、仍可人工打分;恢复后自动继续。单份解析失败只影响自己。"""
    await _add_model(db_session)
    first, second = paper["attempts"]
    response = httpx.Response(401, request=httpx.Request("POST", "https://ai.test"))
    ai.outcomes = [openai.AuthenticationError("bad key", response=response, body=None)]
    await paper["collect"](first)
    await paper["collect"](second)
    assert await drain() == 1
    rows = await _overview(client, paper["h"], paper["session"]["id"])
    assert all(rows[a]["recognition"]["paused_reason"] == "auth" for a in (first, second))
    assert all(rows[a]["recognition"]["status"] == "paused" for a in (first, second))
    attempt = (await _submission(client, paper, first))["attempt"]
    assert (await _grade_attempt(client, None, paper["h"], attempt, [(paper["items"][0], 3)])).status_code == 200

    assert await recognition_service.resume_after_ai_config_change(db_session) == 2
    await db_session.commit()
    ai.outcomes = [ValueError("not json")]
    assert await drain() == 2
    rows = await _overview(client, paper["h"], paper["session"]["id"])
    assert [rows[a]["recognition"]["status"] for a in (first, second)] == ["failed", "completed"]
    assert rows[first]["recognition"]["error_code"] == "bad_output"


async def _queue(client, paper) -> tuple:
    r = await client.get(f"{API}/assessment-sessions/{paper['session']['id']}/submissions", headers=paper["h"])
    return r.json()["queued_ahead"], r.json()["queue_stalled"]


async def _ai_progress(client, paper) -> dict:
    rows = (await client.get(f"{API}/assessment-sessions", headers=paper["h"])).json()
    return next(r for r in rows if r["id"] == paper["session"]["id"])["ai_progress"]


async def test_queue_position_and_stall_detection(client, paper, ai, drain, db_session):
    """前面的份数只算其他作业的;排队超过一分钟且没有任何处理动静才提示服务可能没运行。"""
    await _add_model(db_session)
    first = paper["attempts"][0]
    r = await client.post(
        f"{API}/assessments/{paper['session']['assessment_id']}/sessions",
        json={"student_ids": [p["student_id"] for p in paper["session"]["participants"]]}, headers=paper["h"],
    )
    other = r.json()
    db_session.add_all([
        RecognitionTask(session_id=other["id"], attempt_id=a, pages_hash="x", created_at=datetime(2020, 1, 1))
        for a in _attempt_ids(other)
    ])
    await db_session.commit()
    assert await _queue(client, paper) == (0, False)
    await paper["collect"](first)
    assert await _queue(client, paper) == (2, False)

    old = datetime.utcnow() - timedelta(minutes=2)
    await db_session.execute(update(RecognitionTask).values(updated_at=old))
    await db_session.commit()
    assert await _queue(client, paper) == (2, True)
    # 有任务正在处理,说明服务在运行,只是还没轮到。
    await db_session.execute(
        update(RecognitionTask).where(RecognitionTask.attempt_id == _attempt_ids(other)[0]).values(status="processing", updated_at=old)
    )
    await db_session.commit()
    assert await _queue(client, paper) == (1, False)


async def test_stop_keeps_finished_results_and_can_continue(client, paper, ai, drain, db_session):
    await _add_model(db_session)
    first, second = paper["attempts"]
    await paper["collect"](first)
    await drain()
    await paper["collect"](second)
    assert await _ai_progress(client, paper) == {
        "queued": 1, "processing": 0, "paused": 0, "failed": 0, "confirmable_count": 2, "review_count": 0,
    }
    url = f"{API}/assessment-sessions/{paper['session']['id']}/recognition"
    assert (await client.delete(url, headers=paper["h"])).json() == {"stopped": 1}
    assert await drain() == 0
    rows = await _overview(client, paper["h"], paper["session"]["id"])
    assert rows[first]["confirmable_count"] == 2 and rows[second]["recognition"] is None
    assert (await client.post(url, headers=paper["h"])).json() == {"queued": 1}
    assert await drain() == 1
    assert (await _ai_progress(client, paper))["confirmable_count"] == 4


async def test_list_progress_ignores_absent_and_sessions_without_ai(client, paper, ai, drain, db_session):
    await _add_model(db_session)
    await paper["collect"](paper["attempts"][0])
    await drain()
    await db_session.execute(update(AssessmentParticipation).values(attendance_status="absent"))
    await db_session.commit()
    assert set((await _ai_progress(client, paper)).values()) == {0}
    await client.patch(
        f"{API}/assessment-sessions/{paper['session']['id']}/settings", json={"settings": {"ai_grading": False}}, headers=paper["h"]
    )
    assert await _ai_progress(client, paper) is None


@pytest.mark.parametrize(
    "error,code",
    [
        (ResponseTruncatedError("cut"), "too_long"),
        (openai.BadRequestError("bad image", response=httpx.Response(400, request=httpx.Request("POST", "https://ai.test")), body=None), "rejected"),
        (RuntimeError("?"), "unknown"),
    ],
)
async def test_failure_reason_is_reported(client, paper, ai, drain, db_session, error, code):
    await _add_model(db_session)
    ai.outcomes = [error]
    await paper["collect"](paper["attempts"][0])
    await drain()
    recognition = (await _submission(client, paper, paper["attempts"][0]))["recognition"]
    assert recognition == {"status": "failed", "paused_reason": None, "error_code": code}


async def test_missing_photo_is_reported_as_such(client, paper, ai, drain, db_session):
    from app.core import storage
    from app.models.submission import SubmissionPage

    await _add_model(db_session)
    await paper["collect"](paper["attempts"][0])
    storage.delete(await db_session.scalar(select(SubmissionPage.sha256)))
    await drain()
    recognition = (await _submission(client, paper, paper["attempts"][0]))["recognition"]
    assert recognition["error_code"] == "photo_missing" and ai.requests == []


async def test_without_model_collecting_still_works(client, paper, ai, drain, db_session):
    first = paper["attempts"][0]
    await paper["collect"](first)
    assert await drain() == 1
    rows = await _overview(client, paper["h"], paper["session"]["id"])
    assert (rows[first]["recognition"]["status"], rows[first]["recognition"]["paused_reason"]) == ("paused", "model")
    r = await client.post(f"{API}/assessment-attempts/{first}/recognition", headers=paper["h"])
    assert r.status_code == 400 and r.json()["code"] == "ai_grading.no_model"


async def test_switch_works_after_grading_started_and_off_means_no_ai(client, paper, ai, drain, db_session):
    await _add_model(db_session)
    first, second = paper["attempts"]
    await paper["collect"](second)
    attempt = (await _submission(client, paper, first))["attempt"]
    await _grade_attempt(client, None, paper["h"], attempt, [(paper["items"][0], 3)])
    url = f"{API}/assessment-sessions/{paper['session']['id']}/settings"
    r = await client.patch(url, json={"settings": {"ai_grading": False}}, headers=paper["h"])
    assert r.status_code == 200 and r.json()["settings"]["ai_grading"] is False
    r = await client.patch(url, json={"settings": {"ai_grading": True, "record_mistakes": False}}, headers=paper["h"])
    assert r.status_code == 409
    await paper["collect"](first)
    # 关闭后不再新建任务,已排队的也不会把照片发出去。
    await drain()
    assert ai.requests == []
    assert list(await db_session.scalars(select(RecognitionTask.status))) == ["cancelled"]
    r = await client.post(f"{API}/assessment-sessions/{paper['session']['id']}/recognition", headers=paper["h"])
    assert r.status_code == 409

# endregion


def test_assignment_freezes_stimulus_and_slot_scores():
    from app.services.assessment_service import _extract_items

    question = {"q_type": "option_matching", "content": _rich_doc("选词"), "answer": MATCHING}
    slots = {"s1": {"number": "1", "score": 4}, "s2": {"number": "2", "score": 2}}
    items, _total = _extract_items({"nodes": [
        {"id": "g", "node_type": "question_group", "content": _rich_doc("短文")},
        {"id": "a", "parent_id": "g", "node_type": "question", "props": {"score": 6, "slots": slots}, "question": question},
        {"id": "b", "parent_id": None, "node_type": "question", "props": {"score": 6}, "question": question},
    ]})
    assert items[0]["metadata_snapshot"] == {"slot_scores": {"s1": 4, "s2": 2}, "stimulus": _rich_doc("短文")}
    assert items[1]["metadata_snapshot"] is None


async def test_openai_read_images_unwraps_code_fence(monkeypatch):
    from app.services.ai_provider import OpenAIProvider
    from tests.test_ai_provider_openai import _install_fake_openai

    _install_fake_openai(monkeypatch, '```json\n{"items": [{"ref": "Q1", "state": "blank", "confidence": "high"}]}\n```')
    result = await OpenAIProvider().read_images(
        system="s", prompt="p", images=[_jpeg()], response_model=SubmissionReading,
        config={"API_KEY": "k", "MODEL_NAME": "m"},
    )
    assert result.items[0].state == "blank"
