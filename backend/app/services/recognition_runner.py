"""AI 阅卷队列的执行:由 worker 进程启动,与导入队列各自独立循环,互不阻塞。

每个任务分三段,调用模型期间不持有数据库会话(SQLite 只允许一个写入者):
读取答卷与题目 → 调用视觉模型 → 判分并写入建议。
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import storage
from app.core.locale import set_locale
from app.models.assessment import (
    AssessmentAttempt,
    AssessmentItem,
    AssessmentParticipation,
    AssessmentSession,
    AssessmentVersion,
)
from app.models.composition import CompositionVersion
from app.models.import_task import ImportPauseReason
from app.models.submission import (
    GradeSuggestion,
    RecognitionError,
    RecognitionStatus,
    RecognitionTask,
    ReviewReason,
    SubmissionPage,
)
from app.schemas.submission import AnswerReading, SubmissionReading
from app.services import grading_rules, media_service, recognition_service
from app.services.ai_errors import classify_ai_error, with_ai_retry
from app.services.ai_provider import ResponseTruncatedError, get_ai_provider
from app.services.ai_resolver import ResolvedModel, resolve_model
from app.services.assessment_service import _settings_for, grading_context_of
from app.services.grading_prompt import GradingItem, GradingPrompt, build_prompt, figure_sources

logger = logging.getLogger(__name__)

IDLE_POLL_SECONDS = 3.0
# 同时识别的答卷数:识别耗时主要在等待模型,适度并行可明显缩短全班用时,又不易触发限流。
CONCURRENCY = 2
# 单次模型调用的上限;超时按服务暂时不可用处理。
CALL_TIMEOUT_SECONDS = 300
# 题面配图过多时只附前若干张,避免超出模型的图片数量限制。
MAX_FIGURES = 20

SessionFactory = Callable[[], Any]


class Breaker(Protocol):
    """连续未知错误的熔断计数,实现见 worker.ProviderBreaker。"""

    def failure(self, provider_id: Optional[int]) -> bool: ...
    def success(self, provider_id: Optional[int]) -> None: ...


class SubmissionUnavailable(Exception):
    """答卷页或照片文件已不存在,无法识别。"""


@dataclass
class _Job:
    attempt_id: int
    items: List[GradingItem]
    prompt: GradingPrompt
    images: List[bytes]
    model: ResolvedModel


# region 公共方法

async def run_forever(session_factory: SessionFactory, breaker: Breaker, *, single_worker: bool) -> None:
    """常驻循环。单 worker(SQLite)启动时先放回上次中断的任务。"""
    restarted = single_worker
    while True:
        try:
            async with session_factory() as db:
                await recognition_service.recover(db, restarted=restarted)
                await db.commit()
            break
        except Exception:  # noqa: BLE001 - 新表可能仍在另一个进程中迁移
            logger.info("AI grading: waiting for database schema...")
            await asyncio.sleep(5)
    await asyncio.gather(*(_loop(session_factory, breaker) for _ in range(CONCURRENCY)))


async def run_once(session_factory: SessionFactory, breaker: Breaker) -> bool:
    """处理一个任务;队列为空时返回 False。"""
    async with session_factory() as db:
        task_id = await recognition_service.claim_next(db)
    if task_id is None:
        return False
    try:
        await _process(session_factory, task_id, breaker)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - 单份答卷的意外错误不能让队列停下
        logger.exception("AI grading task %s crashed", task_id)
        await _fail(session_factory, task_id, RecognitionError.UNKNOWN, str(exc) or exc.__class__.__name__)
    return True

# endregion


# region 私有方法

async def _loop(session_factory: SessionFactory, breaker: Breaker) -> None:
    while True:
        try:
            async with session_factory() as db:
                await recognition_service.recover(db)
                await db.commit()
            if not await run_once(session_factory, breaker):
                await asyncio.sleep(IDLE_POLL_SECONDS)
        except Exception:  # noqa: BLE001 - 数据库短暂不可用等,稍后继续
            logger.exception("AI grading loop error")
            await asyncio.sleep(5)


async def _process(session_factory: SessionFactory, task_id: int, breaker: Breaker) -> None:
    provider_id: Optional[int] = None
    try:
        async with session_factory() as db:
            task = await db.get(RecognitionTask, task_id)
            if task is None:
                return
            set_locale(task.locale)
            session = await db.get(AssessmentSession, task.session_id)
            if session is None or not _settings_for(session).ai_grading:
                # 排队期间老师关闭了 AI 阅卷:照片不再外发
                await recognition_service.finish(db, task_id, RecognitionStatus.CANCELLED)
                await db.commit()
                return
            model = await resolve_model(db, user_id=task.requested_by, purpose="vision")
            if model is None:
                await _pause(session_factory, task_id, ImportPauseReason.MODEL, None, "No vision model is configured")
                return
            provider_id = model.provider.id
            job = await _load_job(db, task, model)
        reading = await with_ai_retry(lambda: _call_model(job))
    except asyncio.CancelledError:
        raise
    except SubmissionUnavailable as exc:
        await _fail(session_factory, task_id, RecognitionError.PHOTO_MISSING, str(exc))
        return
    except Exception as exc:  # noqa: BLE001 - 统一按 AI 错误分类处理
        await _handle_error(session_factory, task_id, exc, provider_id, breaker)
        return

    breaker.success(provider_id)
    async with session_factory() as db:
        # 识别期间答卷被重拍或改归属时任务已取消,结果直接丢弃。
        done = await recognition_service.finish(
            db, task_id, RecognitionStatus.COMPLETED,
            provider_id=provider_id, model_name=job.model.model.name[:100],
        )
        if done:
            db.add_all(_suggestions(task_id, job, reading))
        assert provider_id is not None
        await recognition_service.resume_provider(db, provider_id)
        await db.commit()
    logger.info("AI grading task %s %s", task_id, "completed" if done else "discarded (answer sheet changed)")


async def _load_job(db: AsyncSession, task: RecognitionTask, model: ResolvedModel) -> _Job:
    attempt = await db.scalar(
        select(AssessmentAttempt)
        .where(AssessmentAttempt.id == task.attempt_id)
        .options(
            selectinload(AssessmentAttempt.participation)
            .selectinload(AssessmentParticipation.session)
            .selectinload(AssessmentSession.version)
            .selectinload(AssessmentVersion.items)
        )
    )
    pages = list(
        await db.scalars(
            select(SubmissionPage)
            .where(SubmissionPage.attempt_id == task.attempt_id)
            .order_by(SubmissionPage.position, SubmissionPage.id)
        )
    )
    if attempt is None or not pages:
        raise SubmissionUnavailable("The answer sheet has no pages")
    version = attempt.participation.session.version
    contexts = await _contexts(db, version)
    items = [_grading_item(item, index, contexts) for index, item in enumerate(version.items, start=1)]
    prompt = build_prompt(items, page_count=len(pages), locale=task.locale)
    try:
        images = [await asyncio.to_thread(storage.read_bytes, page.sha256) for page in pages]
    except storage.StorageError as exc:
        raise SubmissionUnavailable("An answer sheet photo is missing from storage") from exc
    images += await _figure_images(db, prompt)
    return _Job(attempt_id=task.attempt_id, items=items, prompt=prompt, images=images, model=model)


async def _contexts(db: AsyncSession, version: AssessmentVersion) -> Dict[str, Dict[str, Any]]:
    """早期布置的作业没有冻结共享材料与小题分,从所引用的稿件定稿中补取;稿件已删除则缺省。"""
    if any(item.metadata_snapshot for item in version.items) or version.composition_version_id is None:
        return {}
    composition = await db.get(CompositionVersion, version.composition_version_id)
    nodes = (composition.snapshot or {}).get("nodes") if composition is not None else None
    if not isinstance(nodes, list):
        return {}
    stimuli = {
        n.get("id"): n.get("content")
        for n in nodes
        if isinstance(n, dict) and n.get("node_type") == "question_group"
    }
    return {
        str(n.get("id")): grading_context_of(n, stimuli) or {}
        for n in nodes
        if isinstance(n, dict) and n.get("node_type") == "question"
    }


def _grading_item(
    item: AssessmentItem, index: int, contexts: Dict[str, Dict[str, Any]]
) -> GradingItem:
    prompt = item.prompt_snapshot or {}
    scoring = item.scoring_spec or {}
    context = item.metadata_snapshot or contexts.get(item.source_node_id or "") or {}
    return GradingItem(
        item_id=item.id,
        ref=f"Q{index}",
        q_type=item.item_type,
        max_score=Decimal(item.max_score),
        content=prompt.get("content"),
        options=prompt.get("options"),
        answer=scoring.get("answer"),
        analysis=scoring.get("analysis"),
        slot_scores=context.get("slot_scores") or {},
        stimulus=context.get("stimulus"),
    )


async def _figure_images(db: AsyncSession, prompt: GradingPrompt) -> List[bytes]:
    """按编号取题面配图。取不到的图会让后续编号错位,因此从第一张缺图起不再附图并说明。"""
    if not prompt.figures:
        return []
    asset_ids, legacy_paths = figure_sources(prompt.figures)
    stored = await media_service.load_content_images(db, asset_ids)
    legacy = await media_service.resolve_legacy_images(db, legacy_paths)
    images: List[bytes] = []
    for attrs in prompt.figures[:MAX_FIGURES]:
        path = media_service.normalize_legacy_path(attrs.get("src"))
        image = stored.get(attrs.get("assetId")) or (legacy.get(path) if path else None)
        if image is None or not media_service.is_displayable(image.mime):
            break
        images.append(await asyncio.to_thread(image.path.read_bytes))
    if len(images) < len(prompt.figures):
        prompt.user += f"\n注意：实际只附上了前 {len(images)} 张题图，其余题图缺失；依赖缺失题图才能判断的题，confidence 填 low。"
    return images


async def _call_model(job: _Job) -> SubmissionReading:
    provider = get_ai_provider(job.model.interface_type)
    return await asyncio.wait_for(
        provider.read_images(
            system=job.prompt.system,
            prompt=job.prompt.user,
            images=job.images,
            response_model=SubmissionReading,
            config=job.model.config,
        ),
        timeout=CALL_TIMEOUT_SECONDS,
    )


def _suggestions(task_id: int, job: _Job, reading: SubmissionReading) -> List[GradeSuggestion]:
    """每道题恰好一条建议:清单外的结果忽略,漏掉的题按无法辨认处理。"""
    by_ref: Dict[str, AnswerReading] = {}
    for row in reading.items:
        by_ref.setdefault(row.ref.strip().upper(), row)
    rows: List[GradeSuggestion] = []
    for item in job.items:
        found = by_ref.get(item.ref)
        if found is None:
            verdict = grading_rules.Verdict(
                None, grading_rules.SuggestionMethod.RULE, ReviewReason.UNREADABLE
            )
        else:
            verdict = grading_rules.judge(
                answer=item.answer,
                options=item.options,
                max_score=item.max_score,
                reading=found,
                slot_scores=item.slot_scores,
                has_reference=item.has_reference,
            )
        rows.append(
            GradeSuggestion(
                task_id=task_id,
                attempt_id=job.attempt_id,
                item_id=item.item_id,
                recognized_answer=_recognized(found),
                method=verdict.method.value,
                score=verdict.score,
                max_score=item.max_score,
                rationale=(found.reason or None) if found else None,
                confidence=found.confidence if found else "low",
                review_reason=verdict.review_reason.value if verdict.review_reason else None,
            )
        )
    return rows


def _recognized(reading: Optional[AnswerReading]) -> Optional[str]:
    """给老师核对的识别文本:客观题显示实际参与比对的内容。"""
    if reading is None or reading.state == "blank":
        return None
    if reading.choices:
        return "、".join(reading.choices)
    if reading.parts:
        return "；".join(part or "—" for part in reading.parts)
    return reading.answer or None


async def _handle_error(
    session_factory: SessionFactory,
    task_id: int,
    exc: Exception,
    provider_id: Optional[int],
    breaker: Breaker,
) -> None:
    kind = classify_ai_error(exc)
    message = str(exc) or exc.__class__.__name__
    if kind.category in ("provider", "transient"):
        reason = kind.reason or ImportPauseReason.UNAVAILABLE
        await _pause(session_factory, task_id, reason, provider_id, message)
        return
    logger.warning("AI grading task %s failed (%s)", task_id, kind.category, exc_info=exc)
    if kind.category == "document":
        breaker.success(provider_id)
    elif breaker.failure(provider_id):
        await _pause(session_factory, task_id, ImportPauseReason.UNAVAILABLE, provider_id, message)
        return
    await _fail(session_factory, task_id, _error_code(exc, kind.category), message)


def _error_code(exc: Exception, category: str) -> RecognitionError:
    if isinstance(exc, ResponseTruncatedError):
        return RecognitionError.TOO_LONG
    # 没有 HTTP 状态的 ValueError 是解析失败;其余 document 类为服务端拒绝。
    if isinstance(exc, ValueError):
        return RecognitionError.BAD_OUTPUT
    return RecognitionError.REJECTED if category == "document" else RecognitionError.UNKNOWN


async def _pause(
    session_factory: SessionFactory,
    task_id: int,
    reason: ImportPauseReason,
    provider_id: Optional[int],
    message: str,
) -> None:
    async with session_factory() as db:
        await recognition_service.pause_for_provider(
            db, task_id=task_id, reason=reason, provider_id=provider_id, message=message[:4000]
        )
        await db.commit()
    logger.warning("AI grading paused for provider %s (%s): %s", provider_id, reason.value, message)


async def _fail(
    session_factory: SessionFactory, task_id: int, code: RecognitionError, message: str
) -> None:
    async with session_factory() as db:
        await recognition_service.finish(
            db, task_id, RecognitionStatus.FAILED, error_code=code.value, error_message=message[:4000]
        )
        await db.commit()

# endregion
