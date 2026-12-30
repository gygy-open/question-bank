"""整叠收卷:暂存批次、分份与认人、确认入库(设计见 docs/specs/assessment-grading.md §6)。

暂存页确认前不计入收卷进度,也不识别。版面修改与确认都带 revision,用条件更新发现并发。
"""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, BinaryIO, Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import Conflict, Invalid, NotFound
from app.core import storage
from app.core.api_errors import ErrorCode
from app.models.assessment import (
    AssessmentAttempt,
    AssessmentEvent,
    AssessmentParticipation,
    AssessmentSession,
    AttendanceStatus,
    GradingStatus,
    ParticipationStatus,
)
from app.models.submission import (
    AssignedBy,
    BatchStatus,
    CaptureBatch,
    CaptureBatchPage,
    SubmissionPage,
    SubmissionSource,
)
from app.models.user import User
from app.services import (
    answer_images,
    assessment_common,
    media_service,
    recognition_service,
)

MAX_BATCH_PAGES = 600
# 与前端 nginx 的 100 MB 请求体上限留出余量。
MAX_PDF_BYTES = 95 * 1024 * 1024
MAX_PAGES_PER_ATTEMPT = 12
# 每份作业暂存的上限:收卷凭证能新建批次和上传,没有总量限制会被用来占满磁盘。
MAX_PENDING_BATCHES = 10
MAX_STAGED_BYTES = 2 * 1024 * 1024 * 1024

_UNAVAILABLE_ATTENDANCE = (AttendanceStatus.ABSENT.value, AttendanceStatus.EXCUSED.value)


@dataclass(frozen=True)
class RosterEntry:
    participation: AssessmentParticipation
    attempt: AssessmentAttempt
    page_ids: List[int]


@dataclass(frozen=True)
class PageLayout:
    """版面中的一页,列表顺序即页序。"""

    id: int
    starts_sheet: bool
    attempt_id: Optional[int]
    assigned_by: Optional[str]
    excluded: bool
    rotation: int


# region 名单

def _natural_key(value: str) -> List[Any]:
    return [(0, int(part)) if part.isdigit() else (1, part) for part in re.split(r"(\d+)", value) if part]


def roster_sort_key(participation: AssessmentParticipation) -> Tuple[Any, ...]:
    """名单顺序:按班级、班内学号;没有学号的按加入顺序排在后面。"""
    group = participation.group_label or ""
    number = (participation.identifier or "").strip()
    return (group == "", group, number == "", _natural_key(number), participation.id)


async def roster(db: AsyncSession, session_id: int) -> List[RosterEntry]:
    rows = (
        await db.execute(
            select(AssessmentParticipation, AssessmentAttempt)
            .join(AssessmentAttempt, AssessmentAttempt.participation_id == AssessmentParticipation.id)
            .where(
                AssessmentParticipation.session_id == session_id,
                AssessmentParticipation.status != ParticipationStatus.WITHDRAWN.value,
            )
            .order_by(AssessmentParticipation.id, AssessmentAttempt.attempt_no)
        )
    ).all()
    latest = {participation.id: (participation, attempt) for participation, attempt in rows}
    page_ids: Dict[int, List[int]] = {}
    attempt_ids = [attempt.id for _p, attempt in latest.values()]
    if attempt_ids:
        for page_id, attempt_id in (
            await db.execute(
                select(SubmissionPage.id, SubmissionPage.attempt_id)
                .where(SubmissionPage.attempt_id.in_(attempt_ids))
                .order_by(SubmissionPage.position, SubmissionPage.id)
            )
        ).all():
            page_ids.setdefault(attempt_id, []).append(page_id)
    return [
        RosterEntry(participation, attempt, page_ids.get(attempt.id, []))
        for participation, attempt in sorted(latest.values(), key=lambda row: roster_sort_key(row[0]))
    ]

# endregion


# region 读取

async def get_batch(db: AsyncSession, batch_id: int) -> CaptureBatch:
    batch = await db.get(CaptureBatch, batch_id)
    if batch is None:
        raise NotFound("Capture batch not found")
    return batch


async def get_page(db: AsyncSession, page_id: int) -> Tuple[CaptureBatchPage, CaptureBatch]:
    page = await db.get(CaptureBatchPage, page_id)
    if page is None:
        raise NotFound("Capture page not found")
    return page, await get_batch(db, page.batch_id)


async def batch_pages(db: AsyncSession, batch_id: int, *, pending_only: bool = True) -> List[CaptureBatchPage]:
    query = select(CaptureBatchPage).where(CaptureBatchPage.batch_id == batch_id)
    if pending_only:
        query = query.where(CaptureBatchPage.confirmed_at.is_(None))
    return list(
        await db.scalars(
            query.order_by(CaptureBatchPage.position, CaptureBatchPage.id).execution_options(
                populate_existing=True
            )
        )
    )


async def list_batches(db: AsyncSession, session_id: int) -> List[Dict[str, Any]]:
    """未处理完的批次,按建立时间。"""
    batches = list(
        await db.scalars(
            select(CaptureBatch)
            .where(
                CaptureBatch.session_id == session_id,
                CaptureBatch.status != BatchStatus.COMPLETED.value,
            )
            .order_by(CaptureBatch.id)
        )
    )
    counts = await _page_stats(db, [batch.id for batch in batches])
    return [_summary(batch, counts.get(batch.id, (0, 0))) for batch in batches]


async def pending_summaries(db: AsyncSession, session_ids: Sequence[int]) -> Dict[int, Dict[str, int]]:
    """各作业未处理完的批次数与页数,供列表与提示使用。"""
    if not session_ids:
        return {}
    batches = list(
        await db.scalars(
            select(CaptureBatch).where(
                CaptureBatch.session_id.in_(session_ids),
                CaptureBatch.status != BatchStatus.COMPLETED.value,
            )
        )
    )
    counts = await _page_stats(db, [batch.id for batch in batches])
    result: Dict[int, Dict[str, int]] = {}
    for batch in batches:
        row = result.setdefault(batch.session_id, {"batches": 0, "pages": 0})
        total, pending = counts.get(batch.id, (0, 0))
        row["batches"] += 1
        row["pages"] += pending if batch.status != BatchStatus.PROCESSING.value else (batch.source_page_count or total)
    return result


async def get_detail(db: AsyncSession, batch: CaptureBatch) -> Dict[str, Any]:
    counts = await _page_stats(db, [batch.id])
    pages = await batch_pages(db, batch.id)
    return {
        **_summary(batch, counts.get(batch.id, (0, 0))),
        "max_pages": MAX_PAGES_PER_ATTEMPT,
        "pages": [_page_read(page) for page in pages],
        "roster": [_roster_read(entry) for entry in await roster(db, batch.session_id)],
    }

# endregion


# region 建立与上传

async def create_image_batch(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    expected_pages: int,
    source: SubmissionSource,
    ticket_id: Optional[int],
    actor: User,
) -> Dict[str, Any]:
    ensure_editable(session)
    if not 1 <= expected_pages <= MAX_BATCH_PAGES:
        raise Invalid(
            f"一叠最多 {MAX_BATCH_PAGES} 页", ErrorCode.CAPTURE_BATCH_TOO_LARGE, {"limit": MAX_BATCH_PAGES}
        )
    await _ensure_batch_slot(db, session.id)
    batch = CaptureBatch(
        session_id=session.id,
        source=source.value,
        status=BatchStatus.DRAFT.value,
        expected_pages=expected_pages,
        capture_ticket_id=ticket_id,
        created_by=actor.id,
    )
    db.add(batch)
    await db.commit()
    return _summary(batch, (0, 0))


async def create_pdf_batch(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    stream: BinaryIO,
    name: str,
    actor: User,
) -> Dict[str, Any]:
    """原文件入库后交给 worker 拆页。"""
    ensure_editable(session)
    await _ensure_batch_slot(db, session.id)
    head = stream.read(1024)
    stream.seek(0)
    if b"%PDF-" not in head:
        raise Invalid("这不是 PDF 文件", ErrorCode.CAPTURE_PDF_INVALID)
    sha256, size = await asyncio.to_thread(storage.put_stream, stream)
    if size > MAX_PDF_BYTES:
        limit = MAX_PDF_BYTES // (1024 * 1024)
        raise Invalid(f"文件过大（上限 {limit} MB）", ErrorCode.MEDIA_FILE_TOO_LARGE, {"limit_mb": limit})
    batch = CaptureBatch(
        session_id=session.id,
        source=SubmissionSource.UPLOAD.value,
        status=BatchStatus.PROCESSING.value,
        source_sha256=sha256,
        source_name=name[:255],
        created_by=actor.id,
    )
    db.add(batch)
    await db.commit()
    return _summary(batch, (0, 0))


async def add_batch_page(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    batch: CaptureBatch,
    data: bytes,
    client_upload_id: str,
    source_seq: int,
) -> Dict[str, Any]:
    """向图片批次追加一页;页数到齐后批次才可分份和确认。"""
    ensure_editable(session)
    batch_id = batch.id
    existing = await _page_by_upload(db, batch_id, client_upload_id)
    if existing is not None:
        return _page_read(existing)
    if batch.status != BatchStatus.DRAFT.value or batch.finished_at is not None or batch.expected_pages is None:
        raise Conflict("这一叠已经传完,不能再添加", ErrorCode.CAPTURE_BATCH_NOT_READY)
    if not 0 <= source_seq < batch.expected_pages:
        raise Invalid("页序号超出范围", ErrorCode.CAPTURE_BATCH_TOO_LARGE, {"limit": batch.expected_pages})

    info = media_service.sniff(data)
    answer_images.ensure_decodable(info.width, info.height)
    await _ensure_staging_room(db, session.id, len(data))
    blank = await answer_images.decode(answer_images.looks_blank, data)
    sha256 = await asyncio.to_thread(storage.put_bytes, data)
    page = CaptureBatchPage(
        batch_id=batch_id,
        position=source_seq,
        source_seq=source_seq,
        sha256=sha256,
        mime=info.mime,
        byte_size=len(data),
        width=info.width,
        height=info.height,
        is_blank=blank,
        client_upload_id=client_upload_id,
    )
    db.add(page)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        existing = await _page_by_upload(db, batch_id, client_upload_id)
        if existing is None:
            raise
        return _page_read(existing)
    result = _page_read(page)
    await _finish_if_complete(db, batch_id)
    return result


async def finish_upload(db: AsyncSession, *, session: AssessmentSession, batch: CaptureBatch) -> None:
    """页数未齐时由老师选择按现有页面继续;此后拒绝新页面。"""
    ensure_editable(session)
    if batch.status != BatchStatus.DRAFT.value:
        raise Conflict("这一叠现在不能继续", ErrorCode.CAPTURE_BATCH_NOT_READY)
    if batch.finished_at is not None:
        return
    if not await batch_pages(db, batch.id):
        raise Invalid("还没有任何页面", ErrorCode.CAPTURE_NO_PAGES)
    batch.finished_at = _utcnow()
    batch.revision += 1
    await db.commit()

# endregion


# region 版面

async def update_layout(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    batch: CaptureBatch,
    revision: int,
    layout: Sequence[PageLayout],
) -> int:
    """一次提交全部待处理页的顺序、分份、归属、排除与旋转;返回新的版本号。"""
    ensure_editable(session)
    _ensure_arrangeable(batch)
    await _bump(db, batch.id, revision)
    pages = {page.id: page for page in await batch_pages(db, batch.id)}
    if len(layout) != len(pages) or {entry.id for entry in layout} != set(pages):
        await db.rollback()
        raise Conflict("这一叠刚刚有改动,请刷新后重试", ErrorCode.CAPTURE_BATCH_CHANGED)
    allowed = {entry.attempt.id for entry in await roster(db, session.id)}
    if any(entry.attempt_id is not None and entry.attempt_id not in allowed for entry in layout):
        await db.rollback()
        raise NotFound("Assessment attempt not found")
    split = any(entry.starts_sheet for entry in layout)
    for position, entry in enumerate(layout):
        page = pages[entry.id]
        page.position = position
        page.starts_sheet = entry.starts_sheet or (split and position == 0)
        page.attempt_id = entry.attempt_id if page.starts_sheet else None
        page.assigned_by = (entry.assigned_by or AssignedBy.TEACHER.value) if page.attempt_id else None
        page.excluded = entry.excluded
        page.rotation = entry.rotation
    await db.commit()
    return revision + 1


async def merge_duplex(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    batch: CaptureBatch,
    revision: int,
    other_batch_id: Optional[int],
    other_revision: Optional[int],
    back_reversed: bool,
) -> int:
    """正反面合并:正面在本批次(或本批次前半),背面在另一批次(或后半),交叉排列。"""
    ensure_editable(session)
    _ensure_arrangeable(batch)
    other: Optional[CaptureBatch] = None
    if other_batch_id is not None and other_batch_id != batch.id:
        other = await get_batch(db, other_batch_id)
        if other.session_id != session.id:
            raise NotFound("Capture batch not found")
        _ensure_arrangeable(other)
    await _bump(db, batch.id, revision)
    if other is not None:
        await _bump(db, other.id, other_revision if other_revision is not None else other.revision)

    pages = await batch_pages(db, batch.id, pending_only=False)
    others = await batch_pages(db, other.id, pending_only=False) if other else []
    if any(page.confirmed_at for page in [*pages, *others]):
        await db.rollback()
        raise Conflict("已经有确认过的页面,不能再合并", ErrorCode.CAPTURE_BATCH_NOT_READY)
    if other is None:
        half = len(pages) // 2
        front, back = pages[:half], pages[half:]
        offset = 0
    else:
        front, back = pages, others
        offset = max((page.source_seq for page in front), default=-1) + 1
    if not front or len(front) != len(back):
        await db.rollback()
        raise Conflict(
            f"正面 {len(front)} 页,背面 {len(back)} 页,页数不一致",
            ErrorCode.CAPTURE_MERGE_MISMATCH,
            {"front": len(front), "back": len(back)},
        )
    if back_reversed:
        back = list(reversed(back))
    for index, page in enumerate(p for pair in zip(front, back) for p in pair):
        if other is not None and page.batch_id == other.id:
            page.batch_id = batch.id
            page.source_seq += offset
            # 两个批次可能来自同一份 PDF,重新生成避免撞唯一约束。
            page.client_upload_id = f"merged-{page.id}"
        page.position = index
        page.starts_sheet = False
        page.attempt_id = None
        page.assigned_by = None
    if other is not None:
        await db.flush()
        await db.execute(delete(CaptureBatch).where(CaptureBatch.id == other.id))
    await db.commit()
    return revision + 1


async def complete_batch(
    db: AsyncSession, *, session: AssessmentSession, batch: CaptureBatch, revision: int
) -> None:
    """剩下的页面都不收时,由老师结束这一叠。"""
    ensure_editable(session)
    _ensure_arrangeable(batch)
    await _bump(db, batch.id, revision)
    if any(not page.excluded for page in await batch_pages(db, batch.id)):
        await db.rollback()
        raise Conflict("还有没处理的页面", ErrorCode.CAPTURE_BATCH_NOT_READY)
    await db.execute(
        update(CaptureBatch).where(CaptureBatch.id == batch.id).values(status=BatchStatus.COMPLETED.value)
    )
    await db.commit()


async def discard_batch(
    db: AsyncSession, *, session: AssessmentSession, batch: CaptureBatch, actor: User
) -> None:
    """丢弃尚未确认的页面;已确认收下的答卷不受影响。"""
    pending = len(await batch_pages(db, batch.id))
    await delete_batches(db, [batch.id])
    _add_event(
        db,
        session_id=session.id,
        actor=actor,
        event_type="capture_batch_discarded",
        summary="Discarded an answer sheet stack",
        payload={"batch_id": batch.id, "pages": pending},
    )
    await db.commit()


async def delete_batches(db: AsyncSession, batch_ids: Iterable[int]) -> None:
    ids = list(batch_ids)
    if not ids:
        return
    await db.execute(
        delete(CaptureBatchPage)
        .where(CaptureBatchPage.batch_id.in_(ids))
        .execution_options(synchronize_session=False)
    )
    await db.execute(
        delete(CaptureBatch).where(CaptureBatch.id.in_(ids)).execution_options(synchronize_session=False)
    )

# endregion


# region 确认入库

def group_sheets(pages: Sequence[CaptureBatchPage]) -> List[List[CaptureBatchPage]]:
    """按分隔页切成份;尚未分开时返回空列表。"""
    if not any(page.starts_sheet for page in pages):
        return []
    sheets: List[List[CaptureBatchPage]] = []
    for page in pages:
        if page.starts_sheet or not sheets:
            sheets.append([])
        sheets[-1].append(page)
    return sheets


async def confirm(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    batch: CaptureBatch,
    revision: int,
    page_ids: Sequence[int],
    modes: Dict[int, str],
    existing: Dict[int, List[int]],
    actor: User,
) -> Dict[str, Any]:
    """把选中的整份写入正式答卷,一次事务完成。

    existing 是老师确认时看到的各学生原有页面;期间有变化则整次拒绝。
    """
    batch_id, session_id = batch.id, session.id
    wanted = set(page_ids)
    requested = list(
        await db.scalars(
            select(CaptureBatchPage).where(
                CaptureBatchPage.batch_id == batch_id, CaptureBatchPage.id.in_(wanted)
            )
        )
    )
    if not wanted or len(requested) != len(wanted):
        raise Conflict("这一叠刚刚有改动,请刷新后重试", ErrorCode.CAPTURE_BATCH_CHANGED)
    confirmed = sum(page.confirmed_at is not None for page in requested)
    if confirmed == len(requested):
        # 上次确认已成功、只是响应丢失。
        return {"confirmed": 0, "attempt_ids": [], "completed": batch.status == BatchStatus.COMPLETED.value}
    if confirmed:
        raise Conflict("部分页面已经收下,请刷新后重试", ErrorCode.CAPTURE_BATCH_CHANGED)

    ensure_editable(session)
    _ensure_arrangeable(batch)
    await _bump(db, batch_id, revision)
    try:
        sheets = _select_sheets(await batch_pages(db, batch_id), wanted)
        entries = {entry.attempt.id: entry for entry in await roster(db, session_id)}
        now = _utcnow()
        attempt_ids: List[int] = []
        for head, pages in sheets:
            entry = _validate_sheet(head, pages, entries)
            await _store_sheet(
                db,
                batch=batch,
                entry=entry,
                pages=[page for page in pages if not page.excluded],
                mode=modes.get(entry.attempt.id),
                expected=existing.get(entry.attempt.id, []),
                actor=actor,
            )
            entry.attempt.submitted_at = now
            for page in pages:
                page.confirmed_at = now
            attempt_ids.append(entry.attempt.id)
        await db.flush()
        await recognition_service.invalidate(db, attempt_ids)
        for attempt_id in attempt_ids:
            await _restore_attendance(db, attempt_id)
        if assessment_common.settings_for(session).ai_grading:
            await recognition_service.enqueue(db, session=session, attempt_ids=attempt_ids, actor=actor)
        completed = not await batch_pages(db, batch_id)
        if completed:
            await db.execute(
                update(CaptureBatch)
                .where(CaptureBatch.id == batch_id)
                .values(status=BatchStatus.COMPLETED.value)
            )
        _add_event(
            db,
            session_id=session_id,
            actor=actor,
            event_type="capture_batch_confirmed",
            summary="Collected answer sheets from a stack",
            payload={"batch_id": batch_id, "attempt_ids": attempt_ids},
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return {"confirmed": len(attempt_ids), "attempt_ids": attempt_ids, "completed": completed}


def _select_sheets(
    pages: Sequence[CaptureBatchPage], wanted: set[int]
) -> List[Tuple[CaptureBatchPage, List[CaptureBatchPage]]]:
    sheets = group_sheets(pages)
    owners = [sheet[0].attempt_id for sheet in sheets if sheet[0].attempt_id and not _all_excluded(sheet)]
    selected: List[Tuple[CaptureBatchPage, List[CaptureBatchPage]]] = []
    covered: set[int] = set()
    for sheet in sheets:
        ids = {page.id for page in sheet}
        if not ids & wanted:
            continue
        if not ids <= wanted:
            raise Conflict("只能整份确认", ErrorCode.CAPTURE_BATCH_CHANGED)
        if sheet[0].attempt_id and owners.count(sheet[0].attempt_id) > 1:
            raise Conflict("同一名学生有两份,请先合并或改选", ErrorCode.CAPTURE_SHEET_DUPLICATE)
        covered |= ids
        selected.append((sheet[0], sheet))
    if covered != wanted:
        raise Conflict("这一叠还没分开", ErrorCode.CAPTURE_SHEET_UNASSIGNED)
    return selected


def _all_excluded(pages: Sequence[CaptureBatchPage]) -> bool:
    return all(page.excluded for page in pages)


def _validate_sheet(
    head: CaptureBatchPage,
    pages: Sequence[CaptureBatchPage],
    entries: Dict[int, RosterEntry],
) -> RosterEntry:
    if head.attempt_id is None:
        raise Conflict("还有没选学生的份", ErrorCode.CAPTURE_SHEET_UNASSIGNED)
    entry = entries.get(head.attempt_id)
    if entry is None:
        raise NotFound("Assessment attempt not found")
    if entry.participation.attendance_status in _UNAVAILABLE_ATTENDANCE:
        raise Conflict(
            f"{entry.participation.display_name} 已标为缺席或请假,请先改回出席",
            ErrorCode.CAPTURE_SHEET_ABSENT,
            {"name": entry.participation.display_name},
        )
    included = [page for page in pages if not page.excluded]
    if not included:
        raise Conflict("有一份的页面全部被排除", ErrorCode.CAPTURE_NO_PAGES)
    if any(page.sha256 is None for page in included):
        raise Conflict("有打不开的页面,请先排除", ErrorCode.CAPTURE_SHEET_UNREADABLE)
    return entry


async def _store_sheet(
    db: AsyncSession,
    *,
    batch: CaptureBatch,
    entry: RosterEntry,
    pages: Sequence[CaptureBatchPage],
    mode: Optional[str],
    expected: Sequence[int],
    actor: User,
) -> None:
    attempt_id = entry.attempt.id
    # 加锁做当前读:MySQL 可重复读下普通查询可能看不到手机刚传上来的页面。
    current = list(
        await db.scalars(
            select(SubmissionPage)
            .where(SubmissionPage.attempt_id == attempt_id)
            .order_by(SubmissionPage.position, SubmissionPage.id)
            .with_for_update()
        )
    )
    if {page.id for page in current} != set(expected):
        raise Conflict("学生原有的照片有变化,请重新核对", ErrorCode.CAPTURE_BATCH_CHANGED)
    if current and mode not in ("append", "replace"):
        raise Invalid("请选择追加还是换掉原有照片", ErrorCode.CAPTURE_MODE_REQUIRED)
    kept = current if mode == "append" else []
    if len(kept) + len(pages) > MAX_PAGES_PER_ATTEMPT:
        raise Conflict(
            f"每名学生最多 {MAX_PAGES_PER_ATTEMPT} 页",
            ErrorCode.CAPTURE_TOO_MANY_PAGES,
            {"limit": MAX_PAGES_PER_ATTEMPT},
        )
    if current and not kept:
        await db.execute(delete(SubmissionPage).where(SubmissionPage.attempt_id == attempt_id))
    start = kept[-1].position + 1 if kept else 0
    for offset, page in enumerate(pages):
        db.add(
            SubmissionPage(
                attempt_id=attempt_id,
                position=start + offset,
                source=batch.source,
                sha256=page.sha256,
                mime=page.mime,
                byte_size=page.byte_size,
                width=page.width,
                height=page.height,
                rotation=page.rotation,
                client_upload_id=f"batch-{batch.id}-{page.id}",
                capture_ticket_id=batch.capture_ticket_id,
                uploaded_by=actor.id,
            )
        )


async def _restore_attendance(db: AsyncSession, attempt_id: int) -> None:
    # 延迟导入:submission_service 依赖本模块清理暂存页。
    from app.services.submission_service import _clear_not_submitted

    await _clear_not_submitted(db, attempt_id)

# endregion


# region 私有方法

def ensure_editable(session: AssessmentSession) -> None:
    if session.grading_status == GradingStatus.FINALIZED.value:
        raise Conflict("已完成批改,不能再修改答卷", ErrorCode.CAPTURE_GRADING_FINALIZED)


def _ensure_arrangeable(batch: CaptureBatch) -> None:
    """拆页中或页数未齐时整批只读。"""
    if batch.status != BatchStatus.DRAFT.value or batch.finished_at is None:
        raise Conflict("这一叠还没传完或已处理完", ErrorCode.CAPTURE_BATCH_NOT_READY)


async def _bump(db: AsyncSession, batch_id: int, revision: int) -> None:
    result = await db.execute(
        update(CaptureBatch)
        .where(
            CaptureBatch.id == batch_id,
            CaptureBatch.revision == revision,
            CaptureBatch.status == BatchStatus.DRAFT.value,
        )
        .values(revision=revision + 1, updated_at=_utcnow())
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        await db.rollback()
        raise Conflict("这一叠刚刚有改动,请刷新后重试", ErrorCode.CAPTURE_BATCH_CHANGED)


async def _ensure_batch_slot(db: AsyncSession, session_id: int) -> None:
    pending = await db.scalar(
        select(func.count(CaptureBatch.id)).where(
            CaptureBatch.session_id == session_id,
            CaptureBatch.status != BatchStatus.COMPLETED.value,
        )
    )
    if int(pending or 0) >= MAX_PENDING_BATCHES:
        raise _staging_full()


async def _ensure_staging_room(db: AsyncSession, session_id: int, size: int) -> None:
    staged = await db.scalar(
        select(func.coalesce(func.sum(CaptureBatchPage.byte_size), 0))
        .join(CaptureBatch, CaptureBatchPage.batch_id == CaptureBatch.id)
        .where(
            CaptureBatch.session_id == session_id,
            CaptureBatch.status != BatchStatus.COMPLETED.value,
            CaptureBatchPage.confirmed_at.is_(None),
        )
    )
    if int(staged or 0) + size > MAX_STAGED_BYTES:
        raise _staging_full()


def _staging_full() -> Conflict:
    return Conflict("还没核对的整叠答卷太多,请先确认或丢弃", ErrorCode.CAPTURE_STAGING_FULL)


async def _finish_if_complete(db: AsyncSession, batch_id: int) -> None:
    count = await db.scalar(
        select(func.count(CaptureBatchPage.id)).where(CaptureBatchPage.batch_id == batch_id)
    )
    await db.execute(
        update(CaptureBatch)
        .where(
            CaptureBatch.id == batch_id,
            CaptureBatch.finished_at.is_(None),
            CaptureBatch.expected_pages <= int(count or 0),
        )
        .values(finished_at=_utcnow(), revision=CaptureBatch.revision + 1)
        .execution_options(synchronize_session=False)
    )
    await db.commit()


async def _page_by_upload(db: AsyncSession, batch_id: int, client_upload_id: str) -> Optional[CaptureBatchPage]:
    return await db.scalar(
        select(CaptureBatchPage).where(
            CaptureBatchPage.batch_id == batch_id,
            CaptureBatchPage.client_upload_id == client_upload_id,
        )
    )


async def _page_stats(db: AsyncSession, batch_ids: Sequence[int]) -> Dict[int, Tuple[int, int]]:
    """各批次的 (总页数, 待处理页数)。"""
    if not batch_ids:
        return {}
    rows = await db.execute(
        select(
            CaptureBatchPage.batch_id,
            func.count(CaptureBatchPage.id),
            func.count(CaptureBatchPage.id) - func.count(CaptureBatchPage.confirmed_at),
        )
        .where(CaptureBatchPage.batch_id.in_(batch_ids))
        .group_by(CaptureBatchPage.batch_id)
    )
    return {batch_id: (int(total), int(pending)) for batch_id, total, pending in rows.all()}


def _summary(batch: CaptureBatch, stats: Tuple[int, int]) -> Dict[str, Any]:
    total, pending = stats
    return {
        "id": batch.id,
        "session_id": batch.session_id,
        "source": batch.source,
        "status": batch.status,
        "name": batch.source_name,
        "revision": batch.revision,
        "expected_pages": batch.expected_pages,
        "uploaded_pages": total,
        "pending_pages": pending,
        "source_page_count": batch.source_page_count,
        "source_done_pages": batch.source_done_pages or 0,
        "finished": batch.finished_at is not None,
        "error_code": batch.error_code,
        "naming_status": batch.naming_status,
        "naming_paused_reason": batch.naming_paused_reason,
        "naming_error_code": batch.naming_error_code,
        "created_at": batch.created_at,
    }


def _page_read(page: CaptureBatchPage) -> Dict[str, Any]:
    return {
        "id": page.id,
        "position": page.position,
        "source_seq": page.source_seq,
        "starts_sheet": bool(page.starts_sheet),
        "attempt_id": page.attempt_id,
        "assigned_by": page.assigned_by,
        "is_blank": bool(page.is_blank),
        "excluded": bool(page.excluded),
        "rotation": page.rotation or 0,
        "width": page.width,
        "height": page.height,
        "has_image": page.sha256 is not None,
        "error_code": page.error_code,
        "ai_name": page.ai_name,
    }


def _roster_read(entry: RosterEntry) -> Dict[str, Any]:
    participation = entry.participation
    return {
        "attempt_id": entry.attempt.id,
        "display_name": participation.display_name,
        "group_label": participation.group_label,
        "identifier": participation.identifier,
        "attendance_status": participation.attendance_status,
        "page_ids": entry.page_ids,
        "submitted_at": entry.attempt.submitted_at,
    }


def _add_event(
    db: AsyncSession,
    *,
    session_id: int,
    actor: User,
    event_type: str,
    summary: str,
    payload: Dict[str, Any],
) -> None:
    db.add(
        AssessmentEvent(
            session_id=session_id,
            event_type=event_type,
            target_type="assessment_session",
            target_id=str(session_id),
            summary=summary,
            payload=payload,
            actor_id=actor.id,
        )
    )


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)

# endregion
