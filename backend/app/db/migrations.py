"""Programmatic Alembic runner with pre-migration backup and SQLite auto-rollback.

Used by the desktop launcher, Docker ``migrate`` service, and first-run setup
wizard to apply migrations. Resolves the alembic config in a way that also works
from a frozen (PyInstaller) desktop build where files live under ``sys._MEIPASS``.
"""

from datetime import datetime
import gzip
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from typing import Optional

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from app._version import __version__

logger = logging.getLogger(__name__)

# 迁移前自动备份保留份数（SQLite 与 MySQL 各自按前缀独立轮转）。
_MAX_AUTO_BACKUPS = 5
_SAFE_TAG_RE = re.compile(r"[^0-9A-Za-z._-]+")


def _sanitize_tag(value: str) -> str:
    cleaned = _SAFE_TAG_RE.sub("_", value.strip())
    return cleaned or "unknown"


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


def _resolve_url(url: Optional[str]) -> str:
    if url:
        return url
    from app.core.config import get_db_url, settings

    return get_db_url() or settings.DB_URL


def _resolve_sqlite_file(url: Optional[str]) -> Optional[Path]:
    """解析文件型 SQLite 数据库路径；内存库或非 SQLite 返回 None。"""
    resolved = _resolve_url(url)
    if not resolved:
        return None
    parsed = make_url(resolved)
    if not parsed.drivername.startswith("sqlite"):
        return None
    db_path = parsed.database
    if not db_path or db_path == ":memory:":
        return None
    return Path(db_path)


def _is_mysql_url(url: Optional[str]) -> bool:
    resolved = _resolve_url(url)
    if not resolved:
        return False
    return make_url(resolved).drivername.startswith("mysql")


def _auto_backup_enabled() -> bool:
    raw = os.getenv("AUTO_BACKUP_BEFORE_MIGRATE", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _backups_dir_for_sqlite(db_file: Path, target_dir: Optional[Path] = None) -> Path:
    if target_dir is not None:
        return target_dir
    return db_file.parent / "backups"


def _default_backups_dir(target_dir: Optional[Path] = None) -> Path:
    if target_dir is not None:
        return target_dir
    from app.core.config import settings

    return settings.DATA_DIR / "backups"


def _current_revision(url: Optional[str]) -> Optional[str]:
    """读取数据库当前已应用的 Alembic revision（未初始化返回 None）。"""
    resolved = _resolve_url(url)
    sync_url = resolved.replace("+aiosqlite", "").replace("+aiomysql", "+pymysql")
    engine = create_engine(sync_url)
    try:
        with engine.connect() as conn:
            ctx = MigrationContext.configure(conn)
            return ctx.get_current_revision()
    finally:
        engine.dispose()


def _rotate_files(directory: Path, pattern: str, keep: int) -> None:
    if keep < 0:
        return
    files = sorted(
        directory.glob(pattern),
        key=lambda p: (p.stat().st_mtime, p.name),
        reverse=True,
    )
    for stale in files[keep:]:
        try:
            stale.unlink()
        except OSError:
            logger.warning("Failed to remove old backup: %s", stale)
        companion = stale.with_suffix(".config.json")
        if companion.exists():
            try:
                companion.unlink()
            except OSError:
                logger.warning("Failed to remove old config backup: %s", companion)


def backup_sqlite_before_migration(
    db_file: Path,
    *,
    current_rev: Optional[str],
    keep: int = _MAX_AUTO_BACKUPS,
    target_dir: Optional[Path] = None,
    tag_prefix: str = "pre-upgrade",
) -> Path:
    """使用 sqlite3.Connection.backup() 生成一致性在线快照并轮转旧备份。

    不直接拷贝主文件与 -wal/-shm，避免写入或 checkpoint 导致快照损坏。
    同时顺带拷贝同目录下的 config.json（若存在）以便完整回滚。
    """
    backup_dir = _backups_dir_for_sqlite(db_file, target_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)

    ver_tag = _sanitize_tag(__version__)
    rev_tag = _sanitize_tag(current_rev or "initial")
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    backup_path = backup_dir / f"{tag_prefix}-v{ver_tag}-{rev_tag}-{ts}.db"

    src = sqlite3.connect(str(db_file))
    dst = sqlite3.connect(str(backup_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    config_src = db_file.parent / "config.json"
    if config_src.is_file():
        try:
            shutil.copy2(config_src, backup_path.with_suffix(".config.json"))
        except OSError:
            logger.warning("Failed to copy config.json alongside SQLite backup")

    _rotate_files(backup_dir, f"{tag_prefix}-*.db", keep)
    return backup_path


def restore_sqlite_from_backup(
    db_file: Path,
    backup_path: Path,
    *,
    save_failed_copy: bool = True,
) -> Optional[Path]:
    """将 SQLite 备份恢复回 db_file（清理残留 WAL/SHM，可选保留失败现场）。"""
    failed_copy: Optional[Path] = None
    if save_failed_copy and db_file.exists():
        ts = datetime.now().strftime("%Y%m%d%H%M%S")
        failed_dir = backup_path.parent
        failed_dir.mkdir(parents=True, exist_ok=True)
        failed_copy = failed_dir / f"failed-{ts}.db"
        try:
            shutil.copy2(db_file, failed_copy)
        except OSError:
            logger.warning("Failed to preserve broken SQLite copy before rollback")
            failed_copy = None

    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(f"{db_file}{suffix}")
        if sidecar.exists():
            try:
                sidecar.unlink()
            except OSError:
                logger.warning("Failed to remove SQLite sidecar file: %s", sidecar)

    tmp_target = db_file.parent / f".{db_file.name}.restore-{os.getpid()}.tmp"
    shutil.copy2(backup_path, tmp_target)
    os.replace(tmp_target, db_file)

    companion_cfg = backup_path.with_suffix(".config.json")
    if companion_cfg.is_file():
        try:
            shutil.copy2(companion_cfg, db_file.parent / "config.json")
        except OSError:
            logger.warning("Failed to restore companion config.json from backup")

    return failed_copy


def backup_mysql_before_migration(
    url: str,
    *,
    current_rev: Optional[str],
    keep: int = _MAX_AUTO_BACKUPS,
    target_dir: Optional[Path] = None,
) -> Optional[Path]:
    """在 MySQL 迁移前调用 mysqldump 生成 gzip 备份并轮转旧备份。

    若当前环境未安装 mysqldump（例如本地开发机），记录警告并跳过；
    若安装了 mysqldump 但执行失败，则抛出异常阻止在无备份情况下执行破坏性迁移。
    """
    if not _auto_backup_enabled():
        logger.info("AUTO_BACKUP_BEFORE_MIGRATE is disabled; skipping MySQL pre-migration backup.")
        return None

    mysqldump = shutil.which("mysqldump")
    if not mysqldump:
        logger.warning(
            "mysqldump not found in PATH; skipping automatic MySQL pre-migration backup. "
            "Ensure you have taken a manual backup before upgrading."
        )
        return None

    parsed = make_url(url)
    if not parsed.database:
        logger.warning("MySQL URL has no database name; skipping automatic pre-migration backup.")
        return None

    backup_dir = _default_backups_dir(target_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)

    ver_tag = _sanitize_tag(__version__)
    rev_tag = _sanitize_tag(current_rev or "initial")
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    backup_path = backup_dir / f"pre-upgrade-mysql-v{ver_tag}-{rev_tag}-{ts}.sql.gz"
    tmp_path = backup_dir / f".{backup_path.name}.tmp"

    cmd = [
        mysqldump,
        "--single-transaction",
        "--quick",
        "--routines",
        "--triggers",
        "-h",
        parsed.host or "127.0.0.1",
        "-P",
        str(parsed.port or 3306),
    ]
    if parsed.username:
        cmd.extend(["-u", parsed.username])
    cmd.append(parsed.database)

    env = os.environ.copy()
    if parsed.password is not None:
        env["MYSQL_PWD"] = parsed.password

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        assert proc.stdout is not None
        with gzip.open(tmp_path, "wb") as gz:
            shutil.copyfileobj(proc.stdout, gz)
        stderr_bytes = proc.stderr.read() if proc.stderr is not None else b""
        returncode = proc.wait()
        if returncode != 0:
            err_msg = stderr_bytes.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"mysqldump exited with code {returncode}: {err_msg}")
        os.replace(tmp_path, backup_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    _rotate_files(backup_dir, "pre-upgrade-mysql-*.sql.gz", keep)
    return backup_path


def run_migrations(url: Optional[str] = None) -> None:
    """Upgrade the database to ``head`` with automatic pre-migration backup.

    Runs synchronously; call it from a worker thread when inside an event loop
    (e.g. ``await run_in_threadpool(run_migrations, url)``).
    """
    resolved_url = _resolve_url(url)
    cfg = _alembic_config(resolved_url)
    script = ScriptDirectory.from_config(cfg)
    heads = set(script.get_heads())

    backup_path: Optional[Path] = None
    sqlite_file = _resolve_sqlite_file(resolved_url)
    if sqlite_file is not None and sqlite_file.exists() and sqlite_file.stat().st_size > 0:
        cur_rev = _current_revision(resolved_url)
        if cur_rev not in heads:
            backup_path = backup_sqlite_before_migration(sqlite_file, current_rev=cur_rev)
            logger.info("Created SQLite pre-migration backup: %s", backup_path)
    elif _is_mysql_url(resolved_url):
        cur_rev = _current_revision(resolved_url)
        if cur_rev is not None and cur_rev not in heads:
            mysql_backup = backup_mysql_before_migration(resolved_url, current_rev=cur_rev)
            if mysql_backup is not None:
                logger.info("Created MySQL pre-migration backup: %s", mysql_backup)
    elif sqlite_file is None:
        logger.info(
            "Running database migrations. Ensure you have taken a database backup before upgrading."
        )

    try:
        command.upgrade(cfg, "head")
    except Exception as exc:
        if backup_path is not None and sqlite_file is not None:
            try:
                failed_copy = restore_sqlite_from_backup(
                    sqlite_file, backup_path, save_failed_copy=True
                )
                setattr(exc, "auto_rolled_back", True)
                setattr(exc, "backup_path", str(backup_path))
                logger.error(
                    "Database migration failed and was automatically rolled back from '%s' "
                    "(broken snapshot saved at '%s').",
                    backup_path,
                    failed_copy,
                )
            except Exception:
                logger.exception(
                    "Database migration failed and automatic rollback also failed! "
                    "A consistent backup is still available at '%s'.",
                    backup_path,
                )
        raise


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    run_migrations()


if __name__ == "__main__":
    main()
