import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.models.ai_config import AIModel, AIProvider
from app.models.assessment import (
    AssessmentAttempt,
    AssessmentParticipation,
    AssessmentSession,
    LearningRecord,
    ResponseGrade,
    StudentMistake,
    assessment_item_knowledge_points,
)
from app.models.composition import Composition, CompositionNode, CompositionVersion
from app.models.question import Question
from app.models.submission import RecognitionTask
from app.models.system_setting import SystemSetting
from app.services import assessment_common, submission_service
from scripts.seed import SeedAIEnv, data, resolve_sections, seed


@pytest.fixture(autouse=True)
def _tmp_storage(tmp_path, monkeypatch):
    # AI 阅卷示例会写入答卷照片。先导入 app.main:它在导入时按 DATA_DIR 挂载静态目录。
    import app.main  # noqa: F401

    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)


def _ai_env() -> SeedAIEnv:
    return SeedAIEnv(
        _env_file=None,
        openai_api_key="sk-test",
        openai_models="gpt-4o-mini,text-embedding-3-small",
        gemini_api_key="",
    )


async def _count(db, model) -> int:
    return int(await db.scalar(select(func.count()).select_from(model)))


async def test_seed_is_idempotent(db_session):
    first = await seed(db_session, ai_env=_ai_env(), reload_embeddings=False)
    assert first.created["subject"] == 4
    assert first.created["composition"] == 4
    assert first.created["ai_active_model"] == 3  # gpt-4o-mini fills text + vision, plus embedding
    counts = {
        m: await _count(db_session, m)
        for m in (
            Question, Composition, CompositionNode, CompositionVersion, AIProvider, AIModel,
            AssessmentSession, ResponseGrade, StudentMistake,
        )
    }

    question = await db_session.scalar(
        select(Question)
        .options(selectinload(Question.tags), selectinload(Question.knowledge_points))
        .where(Question.source == "seed:math-quadratic-roots")
    )
    assert sorted(t.name for t in question.tags) == ["九年级", "期中考试"]
    assert [kp.name for kp in question.knowledge_points] == ["一元二次方程"]

    second = await seed(db_session, ai_env=_ai_env(), reload_embeddings=False)
    assert second.created == {}
    assert {m: await _count(db_session, m) for m in counts} == counts


async def test_seed_skips_ai_without_key(db_session):
    report = await seed(
        db_session, only=["ai"], ai_env=SeedAIEnv(_env_file=None, openai_api_key="", gemini_api_key="")
    )
    assert await _count(db_session, AIProvider) == 0
    assert await _count(db_session, SystemSetting) == 0
    assert any("ai skipped" in note for note in report.notes)


async def test_seed_assessments_cover_each_grading_state(db_session):
    report = await seed(db_session, only=["assessments"])
    assert report.notes == []

    # 从稿件布置的三个任务:考试已完成批改,班级作业批改中,个别辅导尚未录分
    paper_names = [item["name"] for item in data.SESSIONS]
    sessions = {
        s.grading_status: s
        for s in await db_session.scalars(
            select(AssessmentSession).where(AssessmentSession.name.in_(paper_names))
        )
    }
    assert {status: s.purpose for status, s in sessions.items()} == {
        "finalized": "exam",
        "in_progress": "homework",
        "not_started": "homework",
    }
    # 三个任务复用同一份定稿
    assert len({s.version_id for s in sessions.values()}) == 1

    async def groups(status: str) -> dict:
        rows = await db_session.execute(
            select(AssessmentParticipation.group_label, func.count())
            .where(AssessmentParticipation.session_id == sessions[status].id)
            .group_by(AssessmentParticipation.group_label)
        )
        return dict(rows.tuples().all())

    # 同时在两个班的学生只计入第一个班;仅指定学生时没有班级归属
    assert await groups("finalized") == {"【示例】九年级(1)班": 6, "【示例】九年级(2)班": 5}
    assert await groups("not_started") == {None: 3}
    assert await _count(db_session, StudentMistake) > 0


async def test_seed_homework_covers_marked_not_submitted_and_ungraded(db_session):
    """平时作业:已批、未交、还没批三种学生都有,且带知识点,能直接看到统计与学情。"""
    await seed(db_session, only=["assessments"])
    item = data.HOMEWORK[0]
    session = await db_session.scalar(select(AssessmentSession).where(AssessmentSession.name == item["name"]))
    rows = await db_session.execute(
        select(AssessmentParticipation.attendance_status, func.count(LearningRecord.id.distinct()))
        .outerjoin(
            LearningRecord,
            (LearningRecord.session_id == AssessmentParticipation.session_id)
            & (LearningRecord.student_id == AssessmentParticipation.student_id),
        )
        .where(AssessmentParticipation.session_id == session.id)
        .group_by(AssessmentParticipation.id)
    )
    full = len(item["labels"])
    assert sorted(rows.tuples().all()) == sorted(
        [("present", full)] * 4 + [("not_submitted", 0), ("present", 0)]
    )
    tagged = await db_session.scalar(select(func.count()).select_from(assessment_item_knowledge_points))
    assert tagged == full


async def test_seed_ai_grading_covers_each_answer_state(db_session):
    """AI 阅卷示例:未确认、已确认、老师更正、改分未改作答、需处理、识别失败各一名,且不会被 worker 重新识别。"""
    await seed(db_session, only=["assessments"])
    session = await db_session.scalar(
        select(AssessmentSession).where(AssessmentSession.name == data.AI_GRADING["name"])
    )
    assert assessment_common.settings_for(session).ai_grading
    attempts = dict(
        (
            await db_session.execute(
                select(AssessmentParticipation.identifier, AssessmentAttempt.id)
                .join(AssessmentAttempt, AssessmentAttempt.participation_id == AssessmentParticipation.id)
                .where(AssessmentParticipation.session_id == session.id)
            )
        ).tuples().all()
    )

    async def detail(student_no):
        return await submission_service.get_submission(db_session, session=session, attempt_id=attempts[student_no])

    def by_ref(rows, key="item_id"):
        refs = {item_id: f"Q{i}" for i, item_id in enumerate(sorted(r[key] for r in rows), start=1)}
        return {refs[r[key]]: r for r in rows}

    pending = await detail("S2026001")
    assert len(pending["suggestions"]) == 6 and pending["attempt"]["graded_count"] == 0

    confirmed = await detail("S2026002")
    assert confirmed["suggestions"] == [] and len(confirmed["answers"]) == 6
    assert {a["source"] for a in confirmed["answers"]} == {"recognition"}

    corrected = await detail("S2026003")
    answers, grades = by_ref(corrected["answers"]), by_ref(corrected["attempt"]["grades"])
    assert (answers["Q1"]["source"], answers["Q1"]["choices"], answers["Q1"]["original"]["choices"]) == (
        "teacher", ["A"], ["D"],
    )
    assert answers["Q5"]["parts"] == ["(2,-1)"] and grades["Q1"]["score"] == 3 and grades["Q5"]["score"] == 3

    regraded = await detail("S2026004")
    answers, grades = by_ref(regraded["answers"]), by_ref(regraded["attempt"]["grades"])
    assert (answers["Q3"]["choices"], answers["Q3"]["expected_score"], grades["Q3"]["score"]) == (["B"], 0, 3)

    review = await detail("S2026005")
    assert sorted(s.review_reason for s in review["suggestions"] if s.review_reason) == [
        "blank", "low_confidence", "unreadable",
    ]

    failed = await detail("S2026006")
    assert failed["recognition"]["error_code"] == "bad_output" and failed["suggestions"] == []
    statuses = set(await db_session.scalars(select(RecognitionTask.status).where(RecognitionTask.session_id == session.id)))
    assert statuses == {"completed", "failed"}


async def test_seed_assessments_skips_modified_composition(db_session):
    await seed(db_session, only=["compositions"])
    node = await db_session.scalar(
        select(CompositionNode)
        .join(Composition, Composition.id == CompositionNode.composition_id)
        .where(Composition.title == "【示例】九年级数学单元测试", CompositionNode.node_type == "question")
        .limit(1)
    )
    node.props = {**node.props, "score": 1}
    await db_session.commit()

    report = await seed(db_session, only=["assessments"])
    assert any("sample composition was modified" in note for note in report.notes)
    # 平时作业不依赖稿件,仍然写入
    assert [s.name for s in await db_session.scalars(select(AssessmentSession))] == [data.HOMEWORK[0]["name"]]


def test_resolve_sections_adds_prerequisites():
    assert resolve_sections(["compositions"]) == ["subjects", "taxonomy", "questions", "compositions"]
    assert resolve_sections(["assessments"]) == [
        "subjects", "users", "taxonomy", "questions", "compositions", "assessments",
    ]
    assert resolve_sections(["admin"]) == ["admin"]
