"""媒体回收:删除没有任何记录引用的对象文件,以及已软删除且不再被引用的资产行。

对象先写盘、后提交数据库(上传、同步导入等待用户确认),因此只回收超过宽限期的对象。
服务启动后会自动执行一次(run_startup_gc);也可用 scripts/media_gc.py 手动执行或预览。
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.models.assessment import AssessmentAttachment
from app.models.import_task import ImportTask
from app.models.media_asset import LegacyMediaPath, MediaAsset, MediaReference
from app.models.submission import BatchStatus, CaptureBatch, CaptureBatchPage, SubmissionPage

DEFAULT_GRACE_DAYS = 7
# 启动后稍等再回收,避开迁移与首批请求。
STARTUP_DELAY_SECONDS = 60

logger = logging.getLogger(__name__)


@dataclass
class GcReport:
    orphan_objects: list[Path] = field(default_factory=list)
    orphan_bytes: int = 0
    deleted_assets: list[int] = field(default_factory=list)
    stale_tmp_removed: int = 0

    def lines(self) -> list[str]:
        return [
            f"无引用的对象文件: {len(self.orphan_objects)}（{self.orphan_bytes / 1024 / 1024:.1f} MB）",
            f"已软删除且无引用的资产行: {len(self.deleted_assets)}",
            f"清理的临时目录/暂存文件: {self.stale_tmp_removed}",
        ]


async def _referenced_hashes(db: AsyncSession) -> set[str]:
    hashes: set[str] = set()
    hashes.update(await db.scalars(select(MediaAsset.sha256)))
    hashes.update(await db.scalars(select(LegacyMediaPath.sha256)))
    hashes.update(await db.scalars(select(ImportTask.source_sha256).where(ImportTask.source_sha256.is_not(None))))
    hashes.update(await db.scalars(select(ImportTask.result_sha256).where(ImportTask.result_sha256.is_not(None))))
    # 答卷照片与题目原件不登记为 MediaAsset,必须在这里声明引用,否则会被当作孤儿对象删除。
    hashes.update(await db.scalars(select(SubmissionPage.sha256)))
    hashes.update(await db.scalars(select(AssessmentAttachment.sha256)))
    # 整叠收卷的暂存页(确认后由 submission_pages 持有)与尚未拆完的原文件。
    hashes.update(
        await db.scalars(
            select(CaptureBatchPage.sha256)
            .join(CaptureBatch, CaptureBatchPage.batch_id == CaptureBatch.id)
            .where(
                CaptureBatch.status != BatchStatus.COMPLETED.value,
                CaptureBatchPage.confirmed_at.is_(None),
                CaptureBatchPage.sha256.is_not(None),
            )
        )
    )
    hashes.update(
        await db.scalars(
            select(CaptureBatch.source_sha256).where(
                CaptureBatch.status == BatchStatus.PROCESSING.value,
                CaptureBatch.source_sha256.is_not(None),
            )
        )
    )
    return hashes


async def collect_garbage(db: AsyncSession, *, apply: bool, grace_days: int = DEFAULT_GRACE_DAYS) -> GcReport:
    """dry-run 同样在事务内删资产行以得到准确的对象回收量,最后回滚且不删任何文件。"""
    report = GcReport()

    # 先处理资产行:删掉的行不再持有对象,本轮即可一并回收对象。
    cutoff = datetime.utcnow() - timedelta(days=grace_days)
    referenced = exists().where(MediaReference.asset_id == MediaAsset.id)
    report.deleted_assets = list(
        await db.scalars(
            select(MediaAsset.id).where(
                MediaAsset.deleted_at.is_not(None),
                MediaAsset.deleted_at < cutoff,
                ~referenced,
            )
        )
    )
    if report.deleted_assets:
        await db.execute(delete(MediaAsset).where(MediaAsset.id.in_(report.deleted_assets)))
        await db.flush()

    keep = await _referenced_hashes(db)
    mtime_cutoff = time.time() - grace_days * 86400
    # 文件系统扫描与删除放到线程里,在服务运行中执行时不阻塞事件循环。
    report.orphan_objects, report.orphan_bytes = await asyncio.to_thread(
        _find_orphans, keep, mtime_cutoff
    )

    if not apply:
        await db.rollback()
        return report
    await db.commit()
    await asyncio.to_thread(_unlink_all, report.orphan_objects)
    report.stale_tmp_removed = await asyncio.to_thread(storage.cleanup_stale_tmp)
    return report


def _find_orphans(keep: set[str], mtime_cutoff: float) -> tuple[list[Path], int]:
    orphans: list[Path] = []
    total = 0
    for sha, path in storage.iter_objects():
        if sha in keep:
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_mtime >= mtime_cutoff:
            continue
        orphans.append(path)
        total += stat.st_size
    return orphans, total


def _unlink_all(paths: list[Path]) -> None:
    for path in paths:
        path.unlink(missing_ok=True)


async def run_startup_gc(delay_seconds: float = STARTUP_DELAY_SECONDS) -> None:
    """启动后延迟执行一次回收;失败只记日志,不影响服务。"""
    from app.db.session import get_sessionmaker

    await asyncio.sleep(delay_seconds)
    try:
        async with get_sessionmaker()() as db:
            report = await collect_garbage(db, apply=True)
    except Exception:  # noqa: BLE001 - 回收失败不能影响服务
        logger.exception("Startup media GC failed")
        return
    if report.orphan_objects or report.deleted_assets or report.stale_tmp_removed:
        logger.info("Startup media GC: %s", "; ".join(report.lines()))
