"""Programmatic Alembic runner with pre-migration SQLite online backup.

Used by the desktop launcher and first-run setup wizard to apply migrations,
and resolves the alembic config in a way that also works from a frozen
(PyInstaller) desktop build where files live under ``sys._MEIPASS``.
"""

from datetime import datetime
import logging
from pathlib import Path
import sqlite3
import sys
from typing import Optional

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

# 桌面端 SQLite 迁移前备份保留份数。
_MAX_SQLITE_BACKUPS = 3


def _base_dir() -> Path:
    """Directory that contains ``alembic.ini`` and the ``alembic/`` folder."""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    # migrations.py -> app/db/migrations.py, parents[2] == backend/
    return Path(__file__).resolve().parents[2]


def _alembic_config(url: Optional[str] = None) -> Config:
    base = _base_dir()
    cfg = Config(str(base / "alembic.ini"))
    cfg.set_main_option("script_location", str(base / "alembic"))
    if url:
        cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def _resolve_sqlite_file(url: Optional[str]) -> Optional[Path]:
    """解析文件型 SQLite 数据库路径；内存库或非 SQLite 返回 None。"""
    if not url:
        from app.core.config import settings

        url = settings.DB_URL
    parsed = make_url(url)
    if not parsed.drivername.startswith("sqlite"):
        return None
    db_path = parsed.database
    if not db_path or db_path == ":memory:":
        return None
    return Path(db_path)


def _current_revision(url: Optional[str]) -> Optional[str]:
    """读取数据库当前已应用的 Alembic revision（未初始化返回 None）。"""
    if not url:
        from app.core.config import settings

        url = settings.DB_URL
    sync_url = url.replace("+aiosqlite", "").replace("+aiomysql", "+pymysql")
    engine = create_engine(sync_url)
    try:
        with engine.connect() as conn:
            ctx = MigrationContext.configure(conn)
            return ctx.get_current_revision()
    finally:
        engine.dispose()


def backup_sqlite_before_migration(
    db_file: Path,
    *,
    current_rev: Optional[str],
    keep: int = _MAX_SQLITE_BACKUPS,
) -> Path:
    """使用 sqlite3.Connection.backup() 生成一致性在线快照并轮转旧备份。

    不直接拷贝主文件与 -wal/-shm，避免写入或 checkpoint 导致快照损坏。
    """
    rev_tag = current_rev or "initial"
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    backup_path = db_file.parent / f"{db_file.name}.bak-{rev_tag}-{ts}"

    src = sqlite3.connect(str(db_file))
    dst = sqlite3.connect(str(backup_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    pattern = f"{db_file.name}.bak-*"
    backups = sorted(
        db_file.parent.glob(pattern),
        key=lambda p: (p.stat().st_mtime, p.name),
        reverse=True,
    )
    for stale in backups[keep:]:
        try:
            stale.unlink()
        except OSError:
            logger.warning("Failed to remove old SQLite backup: %s", stale)

    return backup_path


def run_migrations(url: Optional[str] = None) -> None:
    """Upgrade the database to ``head`` with automatic pre-migration backup.

    Runs synchronously; call it from a worker thread when inside an event loop
    (e.g. ``await run_in_threadpool(run_migrations, url)``).
    """
    cfg = _alembic_config(url)
    script = ScriptDirectory.from_config(cfg)
    heads = set(script.get_heads())

    backup_path: Optional[Path] = None
    sqlite_file = _resolve_sqlite_file(url)
    if sqlite_file is not None and sqlite_file.exists() and sqlite_file.stat().st_size > 0:
        cur_rev = _current_revision(url)
        if cur_rev not in heads:
            backup_path = backup_sqlite_before_migration(sqlite_file, current_rev=cur_rev)
            logger.info("Created SQLite pre-migration backup: %s", backup_path)
    elif sqlite_file is None:
        logger.info(
            "Running database migrations. For MySQL production deployments, ensure you have "
            "taken a mysqldump backup before upgrading."
        )

    try:
        command.upgrade(cfg, "head")
    except Exception:
        if backup_path is not None:
            logger.error(
                "Database migration failed! A consistent backup was saved at '%s'. "
                "To restore, stop the application and replace '%s' with the backup file.",
                backup_path,
                sqlite_file,
            )
        raise
