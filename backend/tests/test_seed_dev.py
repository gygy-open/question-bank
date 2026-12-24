from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.models.ai_config import AIModel, AIProvider
from app.models.assessment import AssessmentParticipation, AssessmentSession, ResponseGrade, StudentMistake
from app.models.composition import Composition, CompositionNode, CompositionVersion
from app.models.question import Question
from app.models.system_setting import SystemSetting
from scripts.seed import SeedAIEnv, resolve_sections, seed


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
    assert first.created["subject"] == 3
    assert first.created["composition"] == 3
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

    sessions = {s.purpose: s for s in await db_session.scalars(select(AssessmentSession))}
    assert {purpose: s.grading_status for purpose, s in sessions.items()} == {
        "exam": "finalized",
        "homework": "in_progress",
        "practice": "not_started",
    }
    # 三个任务复用同一份定稿
    assert len({s.version_id for s in sessions.values()}) == 1

    async def groups(purpose: str) -> dict:
        rows = await db_session.execute(
            select(AssessmentParticipation.group_label, func.count())
            .where(AssessmentParticipation.session_id == sessions[purpose].id)
            .group_by(AssessmentParticipation.group_label)
        )
        return dict(rows.tuples().all())

    # 同时在两个班的学生只计入第一个班;仅指定学生时没有班级归属
    assert await groups("exam") == {"【示例】九年级(1)班": 6, "【示例】九年级(2)班": 5}
    assert await groups("practice") == {None: 3}
    assert await _count(db_session, StudentMistake) > 0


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
    assert await _count(db_session, AssessmentSession) == 0


def test_resolve_sections_adds_prerequisites():
    assert resolve_sections(["compositions"]) == ["subjects", "taxonomy", "questions", "compositions"]
    assert resolve_sections(["assessments"]) == [
        "subjects", "users", "taxonomy", "questions", "compositions", "assessments",
    ]
    assert resolve_sections(["admin"]) == ["admin"]
