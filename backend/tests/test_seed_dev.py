from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.models.ai_config import AIModel, AIProvider
from app.models.composition import Composition, CompositionNode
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
    counts = {m: await _count(db_session, m) for m in (Question, Composition, CompositionNode, AIProvider, AIModel)}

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


def test_resolve_sections_adds_prerequisites():
    assert resolve_sections(["compositions"]) == ["subjects", "taxonomy", "questions", "compositions"]
    assert resolve_sections(["admin"]) == ["admin"]
