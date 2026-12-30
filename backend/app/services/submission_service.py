"""答卷采集:收卷凭证、答卷页与收卷进度(设计见 docs/specs/assessment-grading.md §3)。

答卷页只记录“谁的哪几页照片”,不产生成绩;成绩仍只经 grading_service.append_grades 写入。
判权在 capability 层按作业所属空间完成;手机端凭证由 resolve_ticket 还原为创建者身份后走同一套能力。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import Conflict, Invalid, NotFound
from app.core import storage
from app.core.api_errors import ErrorCode
from app.core.security import hash_api_key
from app.crud import crud_assessment, crud_user
from app.models.assessment import (
    AssessmentAttempt,
    AssessmentEvent,
    AssessmentParticipation,
    AssessmentResponse,
    AssessmentSession,
    AssessmentVersion,
    GradingMethod,
    GradingStatus,
    OwnerRef,
    ParticipationStatus,
    AttendanceStatus,
    ResponseStatus,
)
from app.models.submission import (
    CaptureBatch,
    CaptureTicket,
    RecognitionTask,
    SubmissionPage,
    SubmissionSource,
)
from app.models.user import User
from app.services import (
    answer_images,
    assessment_authz,
    assessment_common,
    assessment_service,
    capture_batch_service,
    grading_service,
    learning_record_service,
    media_service,
    recognition_service,
    student_answers,
)
from app.services.assessment_authz import AssessmentAccess

# 凭证默认有效期:覆盖一个工作日的收卷,隔天自动失效。
TICKET_TTL = timedelta(hours=12)
# 单名学生的页数上限,防止误操作连续上传。
MAX_PAGES_PER_ATTEMPT = 12


@dataclass(frozen=True)
class TicketGrant:
    """校验通过的收卷凭证:可操作的作业与操作身份。"""

    ticket: CaptureTicket
    session: AssessmentSession
    actor: User


# region 收卷凭证

async def create_ticket(
    db: AsyncSession, *, session: AssessmentSession, actor: User
) -> Dict[str, Any]:
    """签发一张收卷凭证;明文只在此处返回,库内只留哈希。"""
    _ensure_editable(session)
    token = secrets.token_urlsafe(32)
    ticket = CaptureTicket(
        session_id=session.id,
        token_hash=hash_api_key(token),
        created_by=actor.id,
        expires_at=_utcnow() + TICKET_TTL,
    )
    db.add(ticket)
    await db.commit()
    return {"token": token, "expires_at": ticket.expires_at}


async def revoke_tickets(db: AsyncSession, *, session: AssessmentSession) -> int:
    """停止收卷:撤销该作业全部仍有效的凭证。"""
    result = await db.execute(
        update(CaptureTicket)
        .where(CaptureTicket.session_id == session.id, CaptureTicket.revoked_at.is_(None))
        .values(revoked_at=_utcnow())
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    return int(result.rowcount or 0)


async def resolve_ticket(db: AsyncSession, token: str) -> Optional[TicketGrant]:
    """还原凭证。每次请求都重查创建者状态与空间权限,老师离开团队后凭证随即失效。"""
    if not token:
        return None
    ticket = await db.scalar(
        select(CaptureTicket).where(
            CaptureTicket.token_hash == hash_api_key(token),
            CaptureTicket.revoked_at.is_(None),
            CaptureTicket.expires_at > _utcnow(),
        )
    )
    if ticket is None:
        return None
    actor = await crud_user.user.get_with_memberships(db, id=ticket.created_by)
    session = await crud_assessment.assessment.get_session_unscoped(db, session_id=ticket.session_id)
    if actor is None or not actor.is_active or session is None:
        return None
    access = await assessment_authz.owner_access(db, actor, OwnerRef.of(session))
    if not assessment_authz.at_least(access, AssessmentAccess.EDIT):
        return None
    return TicketGrant(ticket=ticket, session=session, actor=actor)

# endregion


# region 收卷进度

async def get_overview(db: AsyncSession, *, session: AssessmentSession) -> Dict[str, Any]:
    """老师端:每名学生的收卷与批改进度。"""
    rows = await _participants(db, session.id)
    attempt_ids = [attempt.id for _p, attempt in rows]
    counts = await _page_counts(db, attempt_ids)
    tasks = await recognition_service.current_tasks(db, attempt_ids)
    stats, latest_suggestion_id = await recognition_service.suggestion_stats(db, attempt_ids)
    item_count = await _item_count(db, session)
    active_tickets = await db.scalar(
        select(func.count(CaptureTicket.id)).where(
            CaptureTicket.session_id == session.id,
            CaptureTicket.revoked_at.is_(None),
            CaptureTicket.expires_at > _utcnow(),
        )
    )
    pending = await capture_batch_service.pending_summaries(db, [session.id])
    return {
        "session_id": session.id,
        "pending_stacks": pending.get(session.id, {"batches": 0, "pages": 0}),
        "session_name": session.name,
        "grading_status": session.grading_status,
        "item_count": item_count,
        "active_ticket_count": int(active_tickets or 0),
        "ai_grading": assessment_common.settings_for(session).ai_grading,
        "latest_suggestion_id": latest_suggestion_id,
        **await recognition_service.queue_state(db, session.id),
        "participants": [
            {
                **_participant_read(participation, attempt, counts),
                "participation_id": participation.id,
                "identifier": participation.identifier,
                "graded_count": attempt.graded_count,
                "total_score": attempt.total_score,
                "recognition": _recognition_read(tasks.get(attempt.id)),
                **stats.get(attempt.id, {}),
            }
            for participation, attempt in rows
        ],
    }


async def get_capture_view(db: AsyncSession, *, grant: TicketGrant) -> Dict[str, Any]:
    """手机端:名单与收卷状态。不含成绩;学号仅在重名时给出后四位用于区分。"""
    rows = await _participants(db, grant.session.id)
    counts = await _page_counts(db, [attempt.id for _p, attempt in rows])
    names = Counter(participation.display_name for participation, _a in rows)
    # 本凭证上传的页面可在手机上删除重拍,刷新页面后仍需知道它们的 id。
    own_pages: Dict[int, List[int]] = {}
    for page_id, attempt_id in (
        await db.execute(
            select(SubmissionPage.id, SubmissionPage.attempt_id)
            .where(SubmissionPage.capture_ticket_id == grant.ticket.id)
            .order_by(SubmissionPage.position, SubmissionPage.id)
        )
    ).all():
        own_pages.setdefault(attempt_id, []).append(page_id)
    return {
        "session_name": grant.session.name,
        "expires_at": grant.ticket.expires_at,
        "finalized": grant.session.grading_status == GradingStatus.FINALIZED.value,
        "max_pages": MAX_PAGES_PER_ATTEMPT,
        "participants": [
            {
                **_participant_read(participation, attempt, counts),
                "identifier_hint": (participation.identifier or "")[-4:] or None
                if names[participation.display_name] > 1
                else None,
                "own_page_ids": own_pages.get(attempt.id, []),
            }
            for participation, attempt in rows
        ],
    }


async def get_submission(
    db: AsyncSession, *, session: AssessmentSession, attempt_id: int
) -> Dict[str, Any]:
    """一名学生的答卷页与当前成绩,供批改页使用。"""
    attempt = await crud_assessment.assessment.get_attempt_for_grading(
        db, attempt_id=attempt_id, owner=OwnerRef.of(session)
    )
    if attempt is None:
        raise NotFound("Assessment attempt not found")
    pages = await _pages(db, attempt_id)
    tasks = await recognition_service.current_tasks(db, [attempt_id])
    return {
        "attempt": assessment_common.attempt_read(attempt, attempt.participation.session.version.items),
        "submitted_at": attempt.submitted_at,
        "pages": pages,
        "recognition": _recognition_read(tasks.get(attempt_id)),
        "suggestions": await recognition_service.pending_suggestions(db, attempt_id),
        "answers": list((await _answers(db, attempt)).values()),
    }

# endregion


# region 学生作答

async def set_answer(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    attempt_id: int,
    item_id: int,
    expected_revision: int,
    answer: Optional[Dict[str, Any]],
    set_score: bool,
    score: Optional[Decimal],
    actor: User,
) -> Dict[str, Any]:
    """老师更正一道题的作答;answer 为空表示撤销更正,恢复识别结果。

    不指定分数时,能按规则判分的题按新作答自动改分;指定分数(撤销时传回原分)则按它写分。
    作答与分数在同一事务内写入,经 attempt.revision 乐观锁防止覆盖他人的改动。
    """
    if session.grading_status == GradingStatus.FINALIZED.value:
        raise Conflict("已完成批改,不能再修改成绩")
    attempt = await crud_assessment.assessment.get_attempt_for_grading(
        db, attempt_id=attempt_id, owner=OwnerRef.of(session)
    )
    if attempt is None:
        raise NotFound("Assessment attempt not found")
    loaded = attempt.participation.session
    version = loaded.version
    item = next((i for i in version.items if i.id == item_id), None)
    if item is None:
        raise NotFound("Assessment item not found")
    contexts = await assessment_service.grading_contexts(db, version)

    response = next((r for r in attempt.responses if r.item_id == item_id), None)
    current = student_answers.formal(response.answer_payload) if response is not None else None
    # 更正前的识别结果:多次更正始终指向最初的识别,撤销时据此恢复。
    if current is not None and current["source"] == student_answers.SOURCE_TEACHER:
        original = current["original"]
    elif current is not None:
        original = current
    else:
        suggestion = (await recognition_service.latest_suggestions(db, attempt_id)).get(item_id)
        original = student_answers.suggestion_content(suggestion, item) if suggestion else None
    if answer is None:
        payload = student_answers.recognized(original) if original is not None else None
    else:
        payload = student_answers.corrected(answer, original)

    grade = assessment_common.latest_grade(response) if response is not None else None
    old_score = grade.score if grade is not None else None
    if set_score:
        new_score = (
            assessment_common.validate_score(score, item.max_score) if score is not None else None
        )
        rescore = new_score != old_score
    else:
        # 恢复识别结果也是改了作答,同样按恢复后的作答重新判分。
        target_answer = answer if answer is not None else original
        new_score = (
            student_answers.expected_score(item, target_answer, contexts.get(item.id))
            if target_answer is not None
            else None
        )
        rescore = new_score is not None and new_score != old_score

    try:
        if rescore:
            if loaded.grading_status == GradingStatus.NOT_STARTED.value:
                await grading_service.ensure_grading_started(
                    db, session=loaded, actor=actor, reason="answer"
                )
            if new_score is None and grade is not None:
                # 撤销时清除分数:这一分数了结的建议重新待处理,可再采纳或一键确认。
                await recognition_service.reopen_suggestions(db, grade_id=grade.id)
            await grading_service.apply_grades(
                db,
                attempt=attempt,
                version=version,
                expected_revision=expected_revision,
                normalized=[
                    (
                        item.id,
                        new_score,
                        assessment_common.default_outcome(new_score, item.max_score),
                        None,
                        GradingMethod.MANUAL.value,
                    )
                ],
                actor=actor,
            )
        elif attempt.revision != expected_revision:
            raise Conflict("成绩版本冲突,请刷新后重试")

        # 改分时可能刚建出 Response,重新取一次。
        target = await db.scalar(
            select(AssessmentResponse).where(
                AssessmentResponse.attempt_id == attempt.id,
                AssessmentResponse.item_id == item.id,
            )
        )
        if target is None and payload is not None:
            target = AssessmentResponse(
                attempt_id=attempt.id,
                item_id=item.id,
                status=ResponseStatus.ANSWERED.value,
                revision=1,
            )
            db.add(target)
        if target is not None:
            target.answer_payload = payload
        await assessment_common.write_event(
            db,
            session_id=loaded.id,
            actor_id=actor.id,
            event_type="answer_corrected" if answer is not None else "answer_restored",
            summary=f"Set the answer of item {item.id} for attempt {attempt.id}",
            payload={
                "item_id": item.id,
                "answer": payload,
                "score": str(new_score) if rescore and new_score is not None else None,
                "rescored": rescore,
            },
            target_type="assessment_attempt",
            target_id=str(attempt.id),
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    db.expunge_all()
    refreshed = await crud_assessment.assessment.get_attempt_for_grading(
        db, attempt_id=attempt_id, owner=OwnerRef.of(session)
    )
    assert refreshed is not None
    return {
        "attempt": assessment_common.attempt_read(
            refreshed, refreshed.participation.session.version.items
        ),
        "answer": (await _answers(db, refreshed)).get(item_id),
    }


async def _answers(db: AsyncSession, attempt: AssessmentAttempt) -> Dict[int, Dict[str, Any]]:
    """每题的作答:正式作答优先;成绩确认前显示最近一次识别的结果。认不出作答的题不返回。"""
    version = attempt.participation.session.version
    responses = {r.item_id: r for r in attempt.responses}
    suggestions = await recognition_service.latest_suggestions(db, attempt.id)
    contexts: Optional[Dict[int, Dict[str, Any]]] = None
    out: Dict[int, Dict[str, Any]] = {}
    for item in version.items:
        response = responses.get(item.id)
        found = student_answers.formal(response.answer_payload) if response is not None else None
        if found is None and item.id in suggestions:
            content = student_answers.suggestion_content(suggestions[item.id], item)
            found = (
                {**content, "source": student_answers.SOURCE_RECOGNITION}
                if content is not None
                else None
            )
        if found is None:
            continue
        if contexts is None:
            contexts = await assessment_service.grading_contexts(db, version)
        out[item.id] = student_answers.answer_read(item, found, contexts.get(item.id))
    return out

# endregion


# region 答卷页

async def add_page(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    attempt_id: int,
    data: bytes,
    client_upload_id: str,
    source: SubmissionSource,
    ticket_id: Optional[int],
    actor: User,
) -> SubmissionPage:
    """保存一页照片。同一 client_upload_id 重复提交返回已有页面。

    手机端由“完成，下一位”标记收卷完成;电脑补传没有这一步,上传即视为已收。
    """
    _ensure_editable(session)
    existing = await _page_by_upload(db, attempt_id, client_upload_id)
    if existing is not None:
        return existing

    info = media_service.sniff(data)
    answer_images.ensure_decodable(info.width, info.height)
    count, last = (
        await db.execute(
            select(func.count(SubmissionPage.id), func.max(SubmissionPage.position)).where(
                SubmissionPage.attempt_id == attempt_id
            )
        )
    ).one()
    if count >= MAX_PAGES_PER_ATTEMPT:
        raise Conflict(
            f"每名学生最多 {MAX_PAGES_PER_ATTEMPT} 页",
            ErrorCode.CAPTURE_TOO_MANY_PAGES,
            {"limit": MAX_PAGES_PER_ATTEMPT},
        )

    sha256 = await asyncio.to_thread(storage.put_bytes, data)
    page = SubmissionPage(
        attempt_id=attempt_id,
        position=0 if last is None else last + 1,
        source=source.value,
        sha256=sha256,
        mime=info.mime,
        byte_size=len(data),
        width=info.width,
        height=info.height,
        client_upload_id=client_upload_id,
        capture_ticket_id=ticket_id,
        uploaded_by=actor.id,
    )
    db.add(page)
    try:
        await db.flush()
        await recognition_service.invalidate(db, [attempt_id])
        await _clear_not_submitted(db, attempt_id)
        if source is SubmissionSource.UPLOAD:
            await db.execute(
                update(AssessmentAttempt)
                .where(AssessmentAttempt.id == attempt_id, AssessmentAttempt.submitted_at.is_(None))
                .values(submitted_at=_utcnow())
            )
        await db.commit()
    except IntegrityError:
        # 同一张照片的两次重试同时到达:后到者撞唯一约束,返回先写入的那页。
        await db.rollback()
        existing = await _page_by_upload(db, attempt_id, client_upload_id)
        if existing is None:
            raise
        return existing
    return page


async def update_page(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    page: SubmissionPage,
    attempt_id: Optional[int],
    position: Optional[int],
    actor: User,
    rotation: Optional[int] = None,
) -> SubmissionPage:
    """改归属(拍错学生)、调整页序或旋转。position 为目标序号,其余页面依次顺延。

    旋转只改变查看和识别时的方向,不作废已有建议。
    """
    _ensure_editable(session)
    if rotation is not None:
        page.rotation = rotation
    source_id = page.attempt_id
    target_id = attempt_id if attempt_id is not None else source_id
    if target_id != source_id:
        target = await _attempt_in_session(db, session.id, target_id)
        pages = await _pages(db, target_id)
        if len(pages) >= MAX_PAGES_PER_ATTEMPT:
            raise Conflict(
                f"每名学生最多 {MAX_PAGES_PER_ATTEMPT} 页",
                ErrorCode.CAPTURE_TOO_MANY_PAGES,
                {"limit": MAX_PAGES_PER_ATTEMPT},
            )
        origin = await _attempt_in_session(db, session.id, source_id)
        # 原学生已完成收卷时,接收方同样视为已完成,无需再到手机上点一次。
        if target.submitted_at is None and origin.submitted_at is not None:
            target.submitted_at = _utcnow()
        page.attempt_id = target_id
        page.position = pages[-1].position + 1 if pages else 0
        await db.flush()
        await _reset_if_empty(db, source_id)
        await _clear_not_submitted(db, target_id)
        await recognition_service.invalidate(db, [source_id, target_id])
        _add_event(
            db,
            session_id=session.id,
            actor=actor,
            event_type="submission_page_reassigned",
            summary="Reassigned an answer sheet page",
            page_id=page.id,
            payload={"from_attempt_id": source_id, "to_attempt_id": target_id},
        )
    if position is not None:
        ordered = [p for p in await _pages(db, target_id) if p.id != page.id]
        ordered.insert(min(position, len(ordered)), page)
        for index, item in enumerate(ordered):
            item.position = index
    await db.commit()
    return page


async def reassign_sheet(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    from_attempt_id: int,
    to_attempt_id: int,
    mode: str,
    expected_from: Sequence[int],
    expected_to: Sequence[int],
    actor: User,
) -> None:
    """把一名学生的整份照片改给另一名学生;成绩与正式作答不跟着移动。"""
    _ensure_editable(session)
    if from_attempt_id == to_attempt_id:
        raise Invalid("请选择另一名学生", ErrorCode.CAPTURE_TARGET_OCCUPIED)
    source = await _attempt_in_session(db, session.id, from_attempt_id)
    target = await _attempt_in_session(db, session.id, to_attempt_id)
    source_pages = await _pages(db, source.id)
    target_pages = await _pages(db, target.id)
    if (
        {page.id for page in source_pages} != set(expected_from)
        or {page.id for page in target_pages} != set(expected_to)
    ):
        raise Conflict("照片有变化,请刷新后重试", ErrorCode.CAPTURE_BATCH_CHANGED)
    if not source_pages:
        raise Invalid("这名学生还没有照片", ErrorCode.CAPTURE_NO_PAGES)
    if mode == "move" and target_pages:
        raise Conflict("对方已经有照片", ErrorCode.CAPTURE_TARGET_OCCUPIED)
    if mode == "append" and len(source_pages) + len(target_pages) > MAX_PAGES_PER_ATTEMPT:
        raise Conflict(
            f"每名学生最多 {MAX_PAGES_PER_ATTEMPT} 页",
            ErrorCode.CAPTURE_TOO_MANY_PAGES,
            {"limit": MAX_PAGES_PER_ATTEMPT},
        )

    source_submitted, target_submitted = source.submitted_at, target.submitted_at
    if mode == "swap":
        for page in source_pages:
            page.attempt_id = target.id
        for page in target_pages:
            page.attempt_id = source.id
        source.submitted_at, target.submitted_at = target_submitted, source_submitted
    else:
        start = target_pages[-1].position + 1 if target_pages else 0
        for offset, page in enumerate(source_pages):
            page.attempt_id = target.id
            page.position = start + offset
        target.submitted_at = target_submitted or source_submitted
        source.submitted_at = None
    await db.flush()
    receivers = [target.id] + ([source.id] if mode == "swap" and target_pages else [])
    for attempt_id in receivers:
        await _clear_not_submitted(db, attempt_id)
    await recognition_service.invalidate(db, [source.id, target.id])
    _add_event(
        db,
        session_id=session.id,
        actor=actor,
        event_type="submission_sheet_reassigned",
        summary="Reassigned a student's answer sheet",
        page_id=None,
        payload={"from_attempt_id": source.id, "to_attempt_id": target.id, "mode": mode},
    )
    await db.commit()


async def shift_sheets(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    attempt_id: int,
    direction: str,
    token: Optional[str],
    actor: User,
) -> Dict[str, Any]:
    """整体错位一人时把照片依次移进空位,从不覆盖。token 为空只返回预览。"""
    _ensure_editable(session)
    entries = [
        entry
        for entry in await capture_batch_service.roster(db, session.id)
        if entry.participation.attendance_status
        not in (AttendanceStatus.ABSENT.value, AttendanceStatus.EXCUSED.value)
        and not (
            entry.participation.attendance_status == AttendanceStatus.NOT_SUBMITTED.value
            and not entry.page_ids
        )
    ]
    index = next((i for i, entry in enumerate(entries) if entry.attempt.id == attempt_id), None)
    if index is None or not entries[index].page_ids:
        raise Invalid("这名学生没有可以移动的照片", ErrorCode.CAPTURE_NO_PAGES)

    end = index
    while end + 1 < len(entries) and entries[end + 1].page_ids:
        end += 1
    if direction == "forward":
        if end + 1 >= len(entries):
            raise Conflict("后面没有空位可以顺移", ErrorCode.CAPTURE_SHIFT_BLOCKED)
        # 从链尾开始移,接收方总是空的。
        pairs = [(entries[i], entries[i + 1]) for i in range(end, index - 1, -1)]
    else:
        if index == 0 or entries[index - 1].page_ids:
            raise Conflict("前一名学生已经有照片,无法往前顺移", ErrorCode.CAPTURE_SHIFT_BLOCKED)
        pairs = [(entries[i], entries[i - 1]) for i in range(index, end + 1)]

    moves = [
        {
            "from_attempt_id": source.attempt.id,
            "from_name": source.participation.display_name,
            "to_attempt_id": target.attempt.id,
            "to_name": target.participation.display_name,
            "page_count": len(source.page_ids),
            "graded": bool(source.attempt.graded_count or target.attempt.graded_count),
        }
        for source, target in pairs
    ]
    expected = hashlib.sha256(
        json.dumps(
            [(s.attempt.id, t.attempt.id, s.page_ids) for s, t in pairs], separators=(",", ":")
        ).encode()
    ).hexdigest()
    if token is None:
        return {"moves": moves, "token": expected, "applied": False}
    if token != expected:
        raise Conflict("照片有变化,请重新预览", ErrorCode.CAPTURE_BATCH_CHANGED)

    submitted = {entry.attempt.id: entry.attempt.submitted_at for entry in entries}
    touched: List[int] = []
    for source, target in pairs:
        await db.execute(
            update(SubmissionPage)
            .where(SubmissionPage.attempt_id == source.attempt.id)
            .values(attempt_id=target.attempt.id)
            .execution_options(synchronize_session=False)
        )
        target.attempt.submitted_at = submitted[source.attempt.id]
        touched += [source.attempt.id, target.attempt.id]
    for attempt in {entry.attempt.id: entry.attempt for pair in pairs for entry in pair}.values():
        if attempt.id not in {target.attempt.id for _s, target in pairs}:
            attempt.submitted_at = None
    await db.flush()
    for _source, target in pairs:
        await _clear_not_submitted(db, target.attempt.id)
    await recognition_service.invalidate(db, sorted(set(touched)))
    _add_event(
        db,
        session_id=session.id,
        actor=actor,
        event_type="submission_sheets_shifted",
        summary="Shifted answer sheets between students",
        page_id=None,
        payload={"direction": direction, "moves": [[s.attempt.id, t.attempt.id] for s, t in pairs]},
    )
    await db.commit()
    return {"moves": moves, "token": expected, "applied": True}


async def delete_page(
    db: AsyncSession, *, session: AssessmentSession, page: SubmissionPage, actor: User
) -> None:
    """删除一页;图片文件由存储回收任务在宽限期后清理。"""
    _ensure_editable(session)
    page_id, attempt_id = page.id, page.attempt_id
    await db.delete(page)
    await db.flush()
    await _reset_if_empty(db, attempt_id)
    await recognition_service.invalidate(db, [attempt_id])
    _add_event(
        db,
        session_id=session.id,
        actor=actor,
        event_type="submission_page_deleted",
        summary="Deleted an answer sheet page",
        page_id=page_id,
        payload={"attempt_id": attempt_id},
    )
    await db.commit()


async def submit(
    db: AsyncSession, *, session: AssessmentSession, attempt_id: int, actor: User
) -> AssessmentAttempt:
    """标记一名学生收卷完成;至少要有一页。开启了 AI 阅卷时随即排队识别。

    这里不检查是否配置了模型:收卷不应因此失败,任务会暂停并在配置后自动继续。
    """
    _ensure_editable(session)
    attempt = await _attempt_in_session(db, session.id, attempt_id)
    if not await _page_counts(db, [attempt_id]):
        raise Invalid("还没有拍照,不能完成收卷", ErrorCode.CAPTURE_NO_PAGES)
    attempt.submitted_at = _utcnow()
    if assessment_common.settings_for(session).ai_grading:
        await recognition_service.enqueue(
            db, session=session, attempt_ids=[attempt_id], actor=actor
        )
    await db.commit()
    return attempt


async def clear_pages(db: AsyncSession, *, session: AssessmentSession, actor: User) -> int:
    """清除本次作业的全部答卷照片,成绩不受影响。

    通常在批改完成后为保护学生隐私、释放空间而执行,因此不要求批改处于可修改状态。
    同时撤销收卷凭证,避免清除期间手机仍在上传。
    """
    attempt_ids = (
        select(AssessmentAttempt.id)
        .join(
            AssessmentParticipation,
            AssessmentAttempt.participation_id == AssessmentParticipation.id,
        )
        .where(AssessmentParticipation.session_id == session.id)
        .scalar_subquery()
    )
    await db.execute(
        update(CaptureTicket)
        .where(CaptureTicket.session_id == session.id, CaptureTicket.revoked_at.is_(None))
        .values(revoked_at=_utcnow())
        .execution_options(synchronize_session=False)
    )
    result = await db.execute(
        delete(SubmissionPage)
        .where(SubmissionPage.attempt_id.in_(attempt_ids))
        .execution_options(synchronize_session=False)
    )
    deleted = int(result.rowcount or 0)
    # 暂存的整叠答卷一并删除。
    await capture_batch_service.delete_batches(
        db,
        list(await db.scalars(select(CaptureBatch.id).where(CaptureBatch.session_id == session.id))),
    )
    await recognition_service.invalidate(
        db, [attempt.id for _p, attempt in await _participants(db, session.id)]
    )
    participation_ids = (
        select(AssessmentParticipation.id)
        .where(AssessmentParticipation.session_id == session.id)
        .scalar_subquery()
    )
    await db.execute(
        update(AssessmentAttempt)
        .where(AssessmentAttempt.participation_id.in_(participation_ids))
        .values(submitted_at=None)
        .execution_options(synchronize_session=False)
    )
    if deleted:
        _add_event(
            db,
            session_id=session.id,
            actor=actor,
            event_type="submission_pages_cleared",
            summary="Cleared all answer sheet photos",
            page_id=None,
            payload={"count": deleted},
        )
    await db.commit()
    return deleted


async def get_page_with_session(
    db: AsyncSession, page_id: int
) -> Optional[Tuple[SubmissionPage, AssessmentSession]]:
    """按页面 id 反查所属作业,供 capability 判权。"""
    row = (
        await db.execute(
            select(SubmissionPage, AssessmentSession)
            .join(AssessmentAttempt, SubmissionPage.attempt_id == AssessmentAttempt.id)
            .join(
                AssessmentParticipation,
                AssessmentAttempt.participation_id == AssessmentParticipation.id,
            )
            .join(AssessmentSession, AssessmentParticipation.session_id == AssessmentSession.id)
            .where(SubmissionPage.id == page_id)
        )
    ).first()
    return (row[0], row[1]) if row is not None else None

# endregion


# region 私有方法

def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _ensure_editable(session: AssessmentSession) -> None:
    """完成批改后答卷与成绩一同只读,需先重新打开批改。"""
    if session.grading_status == GradingStatus.FINALIZED.value:
        raise Conflict("已完成批改,不能再修改答卷", ErrorCode.CAPTURE_GRADING_FINALIZED)


async def _participants(
    db: AsyncSession, session_id: int
) -> List[Tuple[AssessmentParticipation, AssessmentAttempt]]:
    """未退出的参与者及其最近一次作答(与成绩册口径一致),按名单顺序。"""
    rows = (
        await db.execute(
            select(AssessmentParticipation, AssessmentAttempt)
            .join(
                AssessmentAttempt,
                AssessmentAttempt.participation_id == AssessmentParticipation.id,
            )
            .where(
                AssessmentParticipation.session_id == session_id,
                AssessmentParticipation.status != ParticipationStatus.WITHDRAWN.value,
            )
            .order_by(AssessmentParticipation.id, AssessmentAttempt.attempt_no)
        )
    ).all()
    latest: Dict[int, Tuple[AssessmentParticipation, AssessmentAttempt]] = {}
    for participation, attempt in rows:
        latest[participation.id] = (participation, attempt)
    return list(latest.values())


async def _item_count(db: AsyncSession, session: AssessmentSession) -> int:
    value = await db.scalar(
        select(AssessmentVersion.item_count).where(AssessmentVersion.id == session.version_id)
    )
    return int(value or 0)


async def _page_counts(db: AsyncSession, attempt_ids: Sequence[int]) -> Dict[int, int]:
    """各作答的页数;没有页面的作答不在结果中。"""
    if not attempt_ids:
        return {}
    rows = await db.execute(
        select(SubmissionPage.attempt_id, func.count(SubmissionPage.id))
        .where(SubmissionPage.attempt_id.in_(attempt_ids))
        .group_by(SubmissionPage.attempt_id)
    )
    return {attempt_id: int(count) for attempt_id, count in rows.all()}


def _participant_read(
    participation: AssessmentParticipation, attempt: AssessmentAttempt, counts: Dict[int, int]
) -> Dict[str, Any]:
    return {
        "attempt_id": attempt.id,
        "display_name": participation.display_name,
        "group_label": participation.group_label,
        "attendance_status": participation.attendance_status,
        "page_count": counts.get(attempt.id, 0),
        "submitted_at": attempt.submitted_at,
    }


def _recognition_read(task: Optional[RecognitionTask]) -> Optional[Dict[str, Any]]:
    # 原始错误信息可能包含服务商细节,只留在库中供排查,不返回给界面。
    if task is None:
        return None
    return {
        "status": task.status,
        "paused_reason": task.paused_reason,
        "error_code": task.error_code,
    }


async def _attempt_in_session(
    db: AsyncSession, session_id: int, attempt_id: int
) -> AssessmentAttempt:
    """取作答并确认属于该作业;跨作业一律 404。"""
    attempt = await db.scalar(
        select(AssessmentAttempt)
        .join(
            AssessmentParticipation,
            AssessmentAttempt.participation_id == AssessmentParticipation.id,
        )
        .where(
            AssessmentAttempt.id == attempt_id,
            AssessmentParticipation.session_id == session_id,
        )
    )
    if attempt is None:
        raise NotFound("Assessment attempt not found")
    return attempt


async def _pages(db: AsyncSession, attempt_id: int) -> List[SubmissionPage]:
    return list(
        await db.scalars(
            select(SubmissionPage)
            .where(SubmissionPage.attempt_id == attempt_id)
            .order_by(SubmissionPage.position, SubmissionPage.id)
        )
    )


async def _page_by_upload(
    db: AsyncSession, attempt_id: int, client_upload_id: str
) -> Optional[SubmissionPage]:
    return await db.scalar(
        select(SubmissionPage).where(
            SubmissionPage.attempt_id == attempt_id,
            SubmissionPage.client_upload_id == client_upload_id,
        )
    )


async def _clear_not_submitted(db: AsyncSession, attempt_id: int) -> None:
    """收到“未交”学生的答卷后改回出席,否则补交的答卷不会识别,也不能打分。缺席与请假不自动更改。"""
    participation = await db.scalar(
        select(AssessmentParticipation)
        .join(AssessmentAttempt, AssessmentAttempt.participation_id == AssessmentParticipation.id)
        .where(
            AssessmentAttempt.id == attempt_id,
            AssessmentParticipation.attendance_status == AttendanceStatus.NOT_SUBMITTED.value,
        )
    )
    if participation is None:
        return
    participation.attendance_status = AttendanceStatus.PRESENT.value
    await learning_record_service.sync_participation(db, participation.id)


async def _reset_if_empty(db: AsyncSession, attempt_id: int) -> None:
    """最后一页被删除或移走后,该学生回到“未拍”。"""
    if await _page_counts(db, [attempt_id]):
        return
    await db.execute(
        update(AssessmentAttempt)
        .where(AssessmentAttempt.id == attempt_id)
        .values(submitted_at=None)
    )


def _add_event(
    db: AsyncSession,
    *,
    session_id: int,
    actor: User,
    event_type: str,
    summary: str,
    page_id: Optional[int],
    payload: Dict[str, Any],
) -> None:
    db.add(
        AssessmentEvent(
            session_id=session_id,
            event_type=event_type,
            target_type="submission_page" if page_id is not None else "assessment_session",
            target_id=str(page_id if page_id is not None else session_id),
            summary=summary,
            payload=payload,
            actor_id=actor.id,
        )
    )

# endregion
