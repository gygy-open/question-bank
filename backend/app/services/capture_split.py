"""整叠收卷的 PDF 拆页:由 worker 独立循环处理,逐页落盘,中断后从已拆页数继续。"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

import pymupdf
from sqlalchemy import or_, select, update

from app.core import storage
from app.models.submission import BatchError, BatchStatus, CaptureBatch, CaptureBatchPage
from app.services import answer_images
from app.services.capture_batch_service import MAX_BATCH_PAGES

logger = logging.getLogger(__name__)

# 超过这段时间没有进展视为中断,可被重新领取。
STALE_AFTER = timedelta(minutes=5)
RENDER_MAX_EDGE = 2400
RENDER_MAX_DPI = 200

SessionFactory = Callable[[], Any]


@dataclass(frozen=True)
class _Claim:
    batch_id: int
    claimed_at: datetime
    sha256: str
    done: int


@dataclass(frozen=True)
class _Rendered:
    data: bytes
    width: int
    height: int
    blank: bool


async def recover(session_factory: SessionFactory) -> None:
    """单 worker(SQLite)启动时放回上次中断的拆页。"""
    async with session_factory() as db:
        await db.execute(
            update(CaptureBatch)
            .where(CaptureBatch.status == BatchStatus.PROCESSING.value)
            .values(claimed_at=None)
        )
        await db.commit()


async def run_once(session_factory: SessionFactory) -> bool:
    """拆一个批次;没有待处理的返回 False。"""
    claim = await _claim(session_factory)
    if claim is None:
        return False
    try:
        await _split(session_factory, claim)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - 单个文件的意外错误不能让队列停下
        logger.exception("Splitting capture batch %s failed", claim.batch_id)
        await _fail(session_factory, claim, BatchError.DAMAGED, str(exc))
    return True


# region 私有方法

async def _claim(session_factory: SessionFactory) -> Optional[_Claim]:
    now = _utcnow()
    async with session_factory() as db:
        batch = await db.scalar(
            select(CaptureBatch)
            .where(
                CaptureBatch.status == BatchStatus.PROCESSING.value,
                or_(CaptureBatch.claimed_at.is_(None), CaptureBatch.updated_at < now - STALE_AFTER),
            )
            .order_by(CaptureBatch.id)
            .limit(1)
        )
        if batch is None:
            return None
        previous = batch.claimed_at
        result = await db.execute(
            update(CaptureBatch)
            .where(
                CaptureBatch.id == batch.id,
                CaptureBatch.status == BatchStatus.PROCESSING.value,
                CaptureBatch.claimed_at.is_(None) if previous is None else CaptureBatch.claimed_at == previous,
            )
            .values(claimed_at=now, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        await db.commit()
        if result.rowcount != 1:
            return None
        return _Claim(batch.id, now, batch.source_sha256, batch.source_done_pages or 0)


async def _split(session_factory: SessionFactory, claim: _Claim) -> None:
    path = storage.object_path(claim.sha256)
    if not path.is_file():
        await _fail(session_factory, claim, BatchError.DAMAGED, "source file missing")
        return
    try:
        doc = await asyncio.to_thread(pymupdf.open, path, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 - PyMuPDF 对损坏文件抛多种异常
        await _fail(session_factory, claim, BatchError.DAMAGED, str(exc))
        return
    try:
        if doc.needs_pass or doc.is_encrypted:
            await _fail(session_factory, claim, BatchError.ENCRYPTED, "encrypted pdf")
            return
        count = doc.page_count
        if count == 0:
            await _fail(session_factory, claim, BatchError.EMPTY, "no pages")
            return
        if count > MAX_BATCH_PAGES:
            await _fail(session_factory, claim, BatchError.TOO_MANY_PAGES, f"{count} pages")
            return
        if not await _progress(session_factory, claim, source_page_count=count):
            return
        for index in range(claim.done, count):
            rendered = await asyncio.to_thread(_render, doc, index)
            sha256 = await asyncio.to_thread(storage.put_bytes, rendered.data) if rendered else None
            page = CaptureBatchPage(
                batch_id=claim.batch_id,
                position=index,
                source_seq=index,
                sha256=sha256,
                mime="image/jpeg" if rendered else None,
                byte_size=len(rendered.data) if rendered else None,
                width=rendered.width if rendered else None,
                height=rendered.height if rendered else None,
                is_blank=rendered.blank if rendered else False,
                error_code=None if rendered else "render_failed",
                client_upload_id=hashlib.sha256(f"{claim.sha256}:{index}".encode()).hexdigest(),
            )
            if not await _progress(session_factory, claim, page=page, source_done_pages=index + 1):
                return
        await _progress(
            session_factory,
            claim,
            status=BatchStatus.DRAFT.value,
            finished_at=_utcnow(),
            revision=CaptureBatch.revision + 1,
        )
    finally:
        doc.close()


def _render(doc: Any, index: int) -> Optional[_Rendered]:
    try:
        page = doc[index]
        rect = page.rect
        zoom = min(RENDER_MAX_EDGE / max(rect.width, rect.height, 1), RENDER_MAX_DPI / 72)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, alpha=False)
        data = pix.tobytes("jpeg", jpg_quality=answer_images.JPEG_QUALITY)
        return _Rendered(data, pix.width, pix.height, answer_images.looks_blank(data))
    except Exception:  # noqa: BLE001 - 单页损坏时留占位,不让整份失败
        logger.warning("Failed to render PDF page %s", index, exc_info=True)
        return None


async def _progress(
    session_factory: SessionFactory,
    claim: _Claim,
    *,
    page: Optional[CaptureBatchPage] = None,
    **values: Any,
) -> bool:
    """仅当批次仍由本次领取持有时写入;丢弃、清除或被重新领取后丢掉结果。"""
    async with session_factory() as db:
        result = await db.execute(
            update(CaptureBatch)
            .where(
                CaptureBatch.id == claim.batch_id,
                CaptureBatch.status == BatchStatus.PROCESSING.value,
                CaptureBatch.claimed_at == claim.claimed_at,
            )
            .values(updated_at=_utcnow(), **values)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            await db.rollback()
            return False
        if page is not None:
            db.add(page)
        await db.commit()
    return True


async def _fail(session_factory: SessionFactory, claim: _Claim, code: BatchError, message: str) -> None:
    await _progress(
        session_factory,
        claim,
        status=BatchStatus.FAILED.value,
        error_code=code.value,
        error_message=message[:4000],
    )


def _utcnow() -> datetime:
    # MySQL DATETIME 默认不保留微秒,领取标记按秒比较。
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

# endregion
