"""AI 阅卷:识别任务的入队 / 作废 / 暂停恢复、建议分查询与一键确认。

建议分不是成绩:确认时才经 assessment_service 的写分路径追加 ResponseGrade,
并跳过已有成绩、需要单独处理以及老师尚未看到的建议(docs/specs/assessment-grading.md §3.6、§4.1)。
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sqlalchemy import ColumnElement, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import Conflict, Invalid, NotFound
from app.core.api_errors import ErrorCode
from app.core.locale import get_locale
from app.crud import crud_assessment
from app.models.assessment import (
    AssessmentAttempt,
    AssessmentParticipation,
    AssessmentResponse,
    AssessmentSession,
    AttendanceStatus,
    GradingMethod,
    GradingStatus,
    OwnerRef,
    ParticipationStatus,
    ResponseGrade,
)
from app.models.import_task import ImportPauseReason
from app.models.submission import (
    GradeSuggestion,
    RecognitionStatus,
    RecognitionTask,
    SubmissionPage,
    SuggestionStatus,
)
from app.models.user import User
from app.services import assessment_common, grading_service
from app.services.ai_resolver import resolve_provider_id

# 服务不可达而暂停的任务,隔这么久自动放回队列试探一次(与导入队列一致)。
UNAVAILABLE_RETRY_AFTER = timedelta(minutes=5)
# 处理中超过这么久视为进程已中断;需大于单次识别含重试的最长耗时。
STALE_PROCESSING_AFTER = timedelta(minutes=30)
# 有任务排队、却这么久没有任何处理动静,就认为识别服务没有运行。
STALLED_AFTER = timedelta(seconds=60)



# region 入队与作废

async def enqueue(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    attempt_ids: Sequence[int],
    actor: User,
    force: bool = False,
) -> int:
    """为有答卷页的作答建立识别任务,返回入队数量。调用方负责 commit。

    默认跳过答卷页没有变化且已识别(或正在识别)的作答;force 用于老师主动重新识别。
    """
    hashes = await _pages_hashes(db, attempt_ids)
    current = await current_tasks(db, attempt_ids)
    targets = []
    for attempt_id, pages_hash in hashes.items():
        task = current.get(attempt_id)
        settled = task is not None and task.status in (
            RecognitionStatus.PENDING.value,
            RecognitionStatus.PROCESSING.value,
            RecognitionStatus.COMPLETED.value,
        )
        if not force and settled and task.pages_hash == pages_hash:
            continue
        targets.append(attempt_id)
    if not targets:
        return 0
    await invalidate(db, targets)
    for attempt_id in targets:
        db.add(
            RecognitionTask(
                session_id=session.id,
                attempt_id=attempt_id,
                pages_hash=hashes[attempt_id],
                requested_by=actor.id,
                locale=get_locale(),
            )
        )
    await db.flush()
    return len(targets)


async def request_recognition(
    db: AsyncSession, *, session: AssessmentSession, attempt_id: Optional[int], actor: User
) -> int:
    """老师主动发起识别:指定一份则强制重新识别,否则补齐全班已收但未识别的答卷。"""
    if session.grading_status == GradingStatus.FINALIZED.value:
        raise Conflict("已完成批改,不能再识别答卷", ErrorCode.CAPTURE_GRADING_FINALIZED)
    if not assessment_common.settings_for(session).ai_grading:
        raise Conflict("请先开启 AI 阅卷")
    if await resolve_provider_id(db, user_id=actor.id, purpose="vision") is None:
        raise Invalid("还没有配置支持图片的 AI 模型", ErrorCode.AI_GRADING_NO_MODEL)
    if attempt_id is not None:
        queued = await enqueue(
            db, session=session, attempt_ids=[attempt_id], actor=actor, force=True
        )
        if queued == 0:
            raise Invalid("还没有答卷照片,无法识别", ErrorCode.CAPTURE_NO_PAGES)
    else:
        detail = await crud_assessment.assessment.get_session_detail(
            db, session_id=session.id, owner=OwnerRef.of(session)
        )
        assert detail is not None
        submitted = [
            p.attempts[-1].id
            for p in detail.participations
            if p.attempts and p.attempts[-1].submitted_at is not None and _is_gradable(p)
        ]
        queued = await enqueue(db, session=session, attempt_ids=submitted, actor=actor)
    await db.commit()
    return queued


async def stop_queued(db: AsyncSession, *, session: AssessmentSession) -> int:
    """停止排队:取消该作业尚未开始的识别任务,返回取消数量。

    正在识别的照片已经发出,让它完成;已有的建议分保留。之后可再次发起识别继续。
    """
    result = await db.execute(
        update(RecognitionTask)
        .where(
            RecognitionTask.session_id == session.id,
            RecognitionTask.status.in_(
                [RecognitionStatus.PENDING.value, RecognitionStatus.PAUSED.value]
            ),
        )
        .values(status=RecognitionStatus.CANCELLED.value, updated_at=_utcnow())
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    return int(result.rowcount or 0)


async def invalidate(db: AsyncSession, attempt_ids: Iterable[int]) -> None:
    """答卷页变动或重新识别:作废相关任务与未处理的建议,已确认的成绩不动。不 commit。

    正在处理的任务不必中断:worker 写结果前会检查任务状态,已取消的直接丢弃。
    """
    ids = list(attempt_ids)
    if not ids:
        return
    await db.execute(
        update(RecognitionTask)
        .where(
            RecognitionTask.attempt_id.in_(ids),
            RecognitionTask.status != RecognitionStatus.CANCELLED.value,
        )
        .values(status=RecognitionStatus.CANCELLED.value, updated_at=_utcnow())
        .execution_options(synchronize_session=False)
    )
    await db.execute(
        update(GradeSuggestion)
        .where(
            GradeSuggestion.attempt_id.in_(ids),
            GradeSuggestion.status == SuggestionStatus.PENDING.value,
        )
        .values(status=SuggestionStatus.SUPERSEDED.value)
        .execution_options(synchronize_session=False)
    )

# endregion


# region 查询

async def current_tasks(db: AsyncSession, attempt_ids: Sequence[int]) -> Dict[int, RecognitionTask]:
    """各作答当前有效(最近且未取消)的识别任务。"""
    if not attempt_ids:
        return {}
    rows = await db.scalars(
        select(RecognitionTask)
        .where(
            RecognitionTask.attempt_id.in_(attempt_ids),
            RecognitionTask.status != RecognitionStatus.CANCELLED.value,
        )
        .order_by(RecognitionTask.id)
        .execution_options(populate_existing=True)
    )
    return {task.attempt_id: task for task in rows}


async def queue_state(db: AsyncSession, session_id: int) -> Dict[str, Any]:
    """该作业的排队情况:前面还有多少份其他作业的答卷,以及队列是否像是没有在处理。"""
    pending = RecognitionTask.status == RecognitionStatus.PENDING.value
    first = (
        await db.execute(
            select(RecognitionTask.id, RecognitionTask.created_at, RecognitionTask.updated_at)
            .where(RecognitionTask.session_id == session_id, pending)
            .order_by(RecognitionTask.created_at, RecognitionTask.id)
            .limit(1)
        )
    ).first()
    if first is None:
        return {"queued_ahead": 0, "queue_stalled": False}
    ahead = await db.scalar(
        select(func.count(RecognitionTask.id)).where(
            pending,
            RecognitionTask.session_id != session_id,
            or_(
                RecognitionTask.created_at < first.created_at,
                and_(
                    RecognitionTask.created_at == first.created_at, RecognitionTask.id < first.id
                ),
            ),
        )
    )
    return {
        "queued_ahead": int(ahead or 0),
        "queue_stalled": first.updated_at < _utcnow() - STALLED_AFTER
        and not await _worker_active(db),
    }


async def session_progress(
    db: AsyncSession, session_ids: Sequence[int]
) -> Dict[int, Dict[str, Any]]:
    """各作业的识别进度与待处理题数,供作业列表显示;口径与批改页一致。"""
    if not session_ids:
        return {}
    progress: Dict[int, Dict[str, Any]] = {
        session_id: {"queued": 0, "processing": 0, "paused": 0, "failed": 0,
                     "confirmable_count": 0, "review_count": 0}
        for session_id in session_ids
    }
    keys = {
        RecognitionStatus.PENDING.value: "queued",
        RecognitionStatus.PROCESSING.value: "processing",
        RecognitionStatus.PAUSED.value: "paused",
        RecognitionStatus.FAILED.value: "failed",
    }
    gradable = (
        AssessmentParticipation.attendance_status == AttendanceStatus.PRESENT.value,
        AssessmentParticipation.status != ParticipationStatus.WITHDRAWN.value,
    )
    counts = await db.execute(
        select(RecognitionTask.session_id, RecognitionTask.status, func.count(RecognitionTask.id))
        .join(AssessmentAttempt, AssessmentAttempt.id == RecognitionTask.attempt_id)
        .join(
            AssessmentParticipation,
            AssessmentParticipation.id == AssessmentAttempt.participation_id,
        )
        .where(
            RecognitionTask.session_id.in_(session_ids),
            RecognitionTask.status.in_(keys),
            *gradable,
        )
        .group_by(RecognitionTask.session_id, RecognitionTask.status)
    )
    for session_id, status, count in counts.all():
        progress[session_id][keys[status]] = int(count)

    owners = {
        attempt_id: session_id
        for attempt_id, session_id in (
            await db.execute(
                select(AssessmentAttempt.id, AssessmentParticipation.session_id)
                .join(
                    AssessmentParticipation,
                    AssessmentParticipation.id == AssessmentAttempt.participation_id,
                )
                .where(
                    AssessmentParticipation.session_id.in_(session_ids),
                    *gradable,
                    AssessmentAttempt.id.in_(
                        select(GradeSuggestion.attempt_id).where(
                            GradeSuggestion.status == SuggestionStatus.PENDING.value
                        )
                    ),
                )
            )
        ).all()
    }
    stats, _latest = await suggestion_stats(db, list(owners))
    for attempt_id, values in stats.items():
        for key, value in values.items():
            progress[owners[attempt_id]][key] += value
    return progress


async def suggestion_stats(
    db: AsyncSession, attempt_ids: Sequence[int]
) -> Tuple[Dict[int, Dict[str, int]], int]:
    """各作答未打分题目里可确认 / 需处理的建议数,以及目前最大的建议 id。"""
    rows = await _open_suggestions(db, attempt_ids)
    stats: Dict[int, Dict[str, int]] = defaultdict(lambda: {"confirmable_count": 0, "review_count": 0})
    latest = 0
    for suggestion in rows:
        latest = max(latest, suggestion.id)
        key = "confirmable_count" if _is_confirmable(suggestion) else "review_count"
        stats[suggestion.attempt_id][key] += 1
    return dict(stats), latest


async def pending_suggestions(db: AsyncSession, attempt_id: int) -> List[GradeSuggestion]:
    """一份作答未处理的建议;已有成绩的题也返回,供老师对照。"""
    return list(
        await db.scalars(
            select(GradeSuggestion)
            .where(
                GradeSuggestion.attempt_id == attempt_id,
                GradeSuggestion.status == SuggestionStatus.PENDING.value,
            )
            .order_by(GradeSuggestion.id)
        )
    )


async def latest_suggestions(db: AsyncSession, attempt_id: int) -> Dict[int, GradeSuggestion]:
    """各题最近一条未作废的建议(含已确认的),按条目 id 索引;用于显示识别出的作答。"""
    rows = await db.scalars(
        select(GradeSuggestion)
        .where(
            GradeSuggestion.attempt_id == attempt_id,
            GradeSuggestion.status != SuggestionStatus.SUPERSEDED.value,
        )
        .order_by(GradeSuggestion.id)
    )
    return {row.item_id: row for row in rows}


async def reopen_suggestions(db: AsyncSession, *, grade_id: int) -> None:
    """撤销某次给分时,把它了结的建议恢复为待处理。不 commit。"""
    await db.execute(
        update(GradeSuggestion)
        .where(
            GradeSuggestion.grade_id == grade_id,
            GradeSuggestion.status.in_(
                [SuggestionStatus.ACCEPTED.value, SuggestionStatus.MODIFIED.value]
            ),
        )
        .values(
            status=SuggestionStatus.PENDING.value,
            grade_id=None,
            resolved_by=None,
            resolved_at=None,
        )
        .execution_options(synchronize_session=False)
    )

# endregion


# region 一键确认

async def confirm(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    attempt_id: Optional[int],
    through_id: int,
    actor: User,
) -> Dict[str, int]:
    """把可确认的建议写成正式成绩;全部在一个事务内完成。

    跳过:需要单独处理的、已有成绩的、缺考 / 已退出学生的,以及 id 大于 through_id 的
    (老师点确认时还没显示出来)。天然幂等:确认过的题已有成绩,重复点击不会再写。
    """
    loaded = await crud_assessment.assessment.get_gradebook_session(
        db, session_id=session.id, owner=OwnerRef.of(session)
    )
    if loaded is None:
        raise NotFound("Assessment session not found")
    if loaded.grading_status == GradingStatus.FINALIZED.value:
        raise Conflict("已完成批改,不能再修改成绩")

    attempts = {
        p.attempts[-1].id: p.attempts[-1]
        for p in loaded.participations
        if p.attempts and _is_gradable(p)
    }
    ids = list(attempts) if attempt_id is None else [attempt_id] if attempt_id in attempts else []
    by_attempt: Dict[int, List[GradeSuggestion]] = defaultdict(list)
    for suggestion in await _open_suggestions(db, ids):
        if suggestion.id <= through_id and _is_confirmable(suggestion):
            by_attempt[suggestion.attempt_id].append(suggestion)
    if not by_attempt:
        return {"attempts": 0, "items": 0}

    changes: Dict[str, Any] = {}
    try:
        if loaded.grading_status == GradingStatus.NOT_STARTED.value:
            await grading_service.ensure_grading_started(
                db, session=loaded, actor=actor, reason="suggestions"
            )
        for target_id, suggestions in by_attempt.items():
            attempt = attempts[target_id]
            normalized = [
                (
                    s.item_id,
                    Decimal(s.score),
                    assessment_common.default_outcome(Decimal(s.score), Decimal(s.max_score)),
                    None,
                    # 成绩由老师确认并负责;建议来源经 grade_suggestions.grade_id 追溯。
                    GradingMethod.MANUAL.value,
                )
                for s in suggestions
            ]
            changes[str(target_id)] = await grading_service.apply_grades(
                db,
                attempt=attempt,
                version=loaded.version,
                expected_revision=attempt.revision,
                normalized=normalized,
                actor=actor,
            )
        items = sum(len(rows) for rows in by_attempt.values())
        await assessment_common.write_event(
            db,
            session_id=loaded.id,
            actor_id=actor.id,
            event_type="suggestions_confirmed",
            summary=f"Confirmed {items} suggested grades ({len(by_attempt)} attempts)",
            payload={"through_id": through_id, "changes": changes},
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return {"attempts": len(by_attempt), "items": items}

# endregion


# region 队列(供 worker 使用)

async def claim_next(db: AsyncSession) -> Optional[int]:
    """领取最早的待处理任务并置为处理中。

    用条件更新而非行锁:SQLite 与 MySQL 通用,多个循环 / 多个 worker 同时领取时只有一个成功。
    """
    while True:
        task_id = await db.scalar(
            select(RecognitionTask.id)
            .where(RecognitionTask.status == RecognitionStatus.PENDING.value)
            .order_by(RecognitionTask.created_at, RecognitionTask.id)
            .limit(1)
        )
        if task_id is None:
            await db.rollback()
            return None
        claimed = await db.execute(
            update(RecognitionTask)
            .where(
                RecognitionTask.id == task_id,
                RecognitionTask.status == RecognitionStatus.PENDING.value,
            )
            .values(
                status=RecognitionStatus.PROCESSING.value,
                paused_reason=None,
                error_code=None,
                error_message=None,
                updated_at=_utcnow(),
            )
            .execution_options(synchronize_session=False)
        )
        await db.commit()
        if claimed.rowcount:
            return task_id


async def finish(db: AsyncSession, task_id: int, status: RecognitionStatus, **values: Any) -> bool:
    """结束处理中的任务;任务已被取消时返回 False,调用方应丢弃结果。不 commit。"""
    result = await db.execute(
        update(RecognitionTask)
        .where(
            RecognitionTask.id == task_id,
            RecognitionTask.status == RecognitionStatus.PROCESSING.value,
        )
        .values(status=status.value, updated_at=_utcnow(), **values)
        .execution_options(synchronize_session=False)
    )
    return bool(result.rowcount)


async def pause_for_provider(
    db: AsyncSession,
    *,
    task_id: int,
    reason: ImportPauseReason,
    provider_id: Optional[int],
    message: Optional[str],
) -> None:
    """暂停当前任务与会落到同一服务商的排队任务,避免逐个失败。不 commit。"""
    await finish(
        db,
        task_id,
        RecognitionStatus.PAUSED,
        paused_reason=reason.value,
        provider_id=provider_id,
        error_message=message,
    )
    requesters = await db.scalars(
        select(RecognitionTask.requested_by)
        .where(RecognitionTask.status == RecognitionStatus.PENDING.value)
        .distinct()
    )
    for user_id in requesters.all():
        if await resolve_provider_id(db, user_id=user_id, purpose="vision") != provider_id:
            continue
        owned = (
            RecognitionTask.requested_by.is_(None)
            if user_id is None
            else RecognitionTask.requested_by == user_id
        )
        await db.execute(
            update(RecognitionTask)
            .where(RecognitionTask.status == RecognitionStatus.PENDING.value, owned)
            .values(
                status=RecognitionStatus.PAUSED.value,
                paused_reason=reason.value,
                provider_id=provider_id,
                updated_at=_utcnow(),
            )
            .execution_options(synchronize_session=False)
        )


async def resume_provider(db: AsyncSession, provider_id: int) -> int:
    """服务商恢复可用:放回因它暂停的任务。不 commit。"""
    return await _requeue(
        db,
        RecognitionTask.status == RecognitionStatus.PAUSED.value,
        RecognitionTask.provider_id == provider_id,
    )


async def resume_after_ai_config_change(db: AsyncSession) -> int:
    """AI 设置改动后,放回因 Key / 模型问题暂停的任务;仍不可用会再次暂停。不 commit。"""
    return await _requeue(
        db,
        RecognitionTask.status == RecognitionStatus.PAUSED.value,
        RecognitionTask.paused_reason.in_(
            [ImportPauseReason.AUTH.value, ImportPauseReason.MODEL.value]
        ),
    )


async def recover(db: AsyncSession, *, restarted: bool = False) -> int:
    """放回可以重试的任务:服务曾不可达的隔一段时间再试;进程中断遗留的重新处理。不 commit。

    restarted 仅用于单 worker(SQLite)启动时:此时处理中的任务必然已中断。
    """
    now = _utcnow()
    count = await _requeue(
        db,
        RecognitionTask.status == RecognitionStatus.PAUSED.value,
        RecognitionTask.paused_reason == ImportPauseReason.UNAVAILABLE.value,
        RecognitionTask.updated_at < now - UNAVAILABLE_RETRY_AFTER,
    )
    interrupted = [RecognitionTask.status == RecognitionStatus.PROCESSING.value]
    if not restarted:
        interrupted.append(RecognitionTask.updated_at < now - STALE_PROCESSING_AFTER)
    return count + await _requeue(db, *interrupted)

# endregion


# region 私有方法

def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _worker_active(db: AsyncSession) -> bool:
    """识别服务近期是否有动静:有任务正在处理,或刚结束 / 暂停过任务。

    worker 正常时只要有任务排队就总会有任务在处理,因此不需要额外的心跳表。
    """
    now = _utcnow()
    return bool(
        await db.scalar(
            select(RecognitionTask.id)
            .where(
                or_(
                    and_(
                        RecognitionTask.status == RecognitionStatus.PROCESSING.value,
                        RecognitionTask.updated_at >= now - STALE_PROCESSING_AFTER,
                    ),
                    and_(
                        RecognitionTask.status.in_(
                            [
                                RecognitionStatus.COMPLETED.value,
                                RecognitionStatus.FAILED.value,
                                RecognitionStatus.PAUSED.value,
                            ]
                        ),
                        RecognitionTask.updated_at >= now - STALLED_AFTER,
                    ),
                )
            )
            .limit(1)
        )
    )


def _is_gradable(participation: AssessmentParticipation) -> bool:
    return (
        participation.attendance_status == AttendanceStatus.PRESENT.value
        and participation.status != ParticipationStatus.WITHDRAWN.value
    )


def _is_confirmable(suggestion: GradeSuggestion) -> bool:
    return suggestion.review_reason is None and suggestion.score is not None


async def _pages_hashes(db: AsyncSession, attempt_ids: Sequence[int]) -> Dict[int, str]:
    """各作答的答卷页指纹;与页序无关,只调整顺序不需要重新识别。没有页面的作答不返回。"""
    if not attempt_ids:
        return {}
    pages: Dict[int, List[str]] = defaultdict(list)
    for attempt_id, sha256 in (
        await db.execute(
            select(SubmissionPage.attempt_id, SubmissionPage.sha256).where(
                SubmissionPage.attempt_id.in_(attempt_ids)
            )
        )
    ).all():
        pages[attempt_id].append(sha256)
    return {
        attempt_id: hashlib.sha256("\n".join(sorted(hashes)).encode()).hexdigest()
        for attempt_id, hashes in pages.items()
    }


async def _open_suggestions(
    db: AsyncSession, attempt_ids: Sequence[int]
) -> List[GradeSuggestion]:
    """未处理且题目还没有成绩的建议。"""
    if not attempt_ids:
        return []
    suggestions = list(
        await db.scalars(
            select(GradeSuggestion)
            .where(
                GradeSuggestion.attempt_id.in_(attempt_ids),
                GradeSuggestion.status == SuggestionStatus.PENDING.value,
            )
            .order_by(GradeSuggestion.id)
        )
    )
    if not suggestions:
        return []
    graded = await _graded_items(db, {s.attempt_id for s in suggestions})
    return [s for s in suggestions if (s.attempt_id, s.item_id) not in graded]


async def _graded_items(db: AsyncSession, attempt_ids: Set[int]) -> Set[Tuple[int, int]]:
    """最新一版成绩有分数的 (attempt_id, item_id)。"""
    latest = (
        select(ResponseGrade.response_id, func.max(ResponseGrade.revision).label("revision"))
        .join(AssessmentResponse, AssessmentResponse.id == ResponseGrade.response_id)
        .where(AssessmentResponse.attempt_id.in_(attempt_ids))
        .group_by(ResponseGrade.response_id)
        .subquery()
    )
    rows = await db.execute(
        select(AssessmentResponse.attempt_id, AssessmentResponse.item_id)
        .join(ResponseGrade, ResponseGrade.response_id == AssessmentResponse.id)
        .join(
            latest,
            and_(
                latest.c.response_id == ResponseGrade.response_id,
                latest.c.revision == ResponseGrade.revision,
            ),
        )
        .where(ResponseGrade.score.is_not(None))
    )
    return {(attempt_id, item_id) for attempt_id, item_id in rows.all()}


async def _requeue(db: AsyncSession, *conditions: ColumnElement[bool]) -> int:
    result = await db.execute(
        update(RecognitionTask)
        .where(*conditions)
        .values(
            status=RecognitionStatus.PENDING.value,
            paused_reason=None,
            error_message=None,
            updated_at=_utcnow(),
        )
        .execution_options(synchronize_session=False)
    )
    return int(result.rowcount or 0)

# endregion
