"""Full backup export, archive inspection, and safe restore service.

Supports two complementary backup tiers:
1. Lightweight automatic snapshots in ``DATA_DIR/backups/`` created before
   database migrations or before an in-app restore (SQLite ``.db`` or MySQL
   ``.sql.gz``).
2. Full portable ``.zip`` archives for SQLite deployments (desktop / personal),
   containing ``manifest.json``, an online SQLite snapshot (``app.db``),
   ``config.json``, ``storage/objects/``, and any remaining ``static/media/``
   or ``uploads/`` files.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import tempfile
from typing import Any, Dict, List, Optional, Tuple
import uuid
import zipfile

from alembic.script import ScriptDirectory
from sqlalchemy.engine import make_url
from starlette.concurrency import run_in_threadpool

from app._version import __version__
from app.core.config import (
    default_sqlite_url,
    get_db_url,
    is_configured,
    settings,
)
from app.db.migrations import (
    _alembic_config,
    _current_revision,
    backup_sqlite_before_migration,
    restore_sqlite_from_backup,
    run_migrations,
)
from app.db.session import dispose_engine, reset_engine

logger = logging.getLogger(__name__)

BACKUP_FORMAT_VERSION = 1
MANIFEST_FILENAME = "manifest.json"
_MEDIA_PREFIXES = ("storage/objects", "static/media", "uploads")


class BackupError(Exception):
    """Domain error raised for invalid or unsupported backup operations."""


def backups_dir() -> Path:
    return settings.DATA_DIR / "backups"


def _db_type_and_sqlite_path() -> Tuple[str, Optional[Path]]:
    url = get_db_url()
    if not url:
        return "unconfigured", None
    parsed = make_url(url)
    if parsed.drivername.startswith("sqlite"):
        db_path = parsed.database
        if db_path and db_path != ":memory:":
            return "sqlite", Path(db_path)
        return "sqlite", None
    if parsed.drivername.startswith("mysql"):
        return "mysql", None
    return parsed.drivername, None


def _dir_stats(root: Path) -> Tuple[int, int]:
    """Return (file_count, total_bytes) recursively under ``root``."""
    if not root.is_dir():
        return 0, 0
    count = 0
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for fname in filenames:
            fpath = Path(dirpath) / fname
            try:
                st = fpath.stat()
            except OSError:
                continue
            count += 1
            total += st.st_size
    return count, total


def _media_stats() -> Tuple[int, int]:
    total_count = 0
    total_bytes = 0
    for rel in _MEDIA_PREFIXES:
        c, b = _dir_stats(settings.DATA_DIR / rel)
        total_count += c
        total_bytes += b
    return total_count, total_bytes


def _classify_snapshot(name: str) -> str:
    if name.startswith("pre-upgrade-mysql-"):
        return "pre-upgrade-mysql"
    if name.startswith("pre-upgrade-"):
        return "pre-upgrade"
    if name.startswith("pre-restore-"):
        return "pre-restore"
    if name.startswith("failed-"):
        return "failed"
    if ".bak-" in name:
        return "legacy"
    return "snapshot"


def list_snapshots() -> List[Dict[str, Any]]:
    db_type, _ = _db_type_and_sqlite_path()
    candidates: List[Path] = []
    bdir = backups_dir()
    if bdir.is_dir():
        for p in bdir.iterdir():
            if not p.is_file():
                continue
            if p.name.startswith("."):
                continue
            if p.name.endswith(".db") or p.name.endswith(".sql.gz"):
                candidates.append(p)

    # Also surface legacy pre-migration backups placed directly under DATA_DIR.
    if settings.DATA_DIR.is_dir():
        for p in settings.DATA_DIR.glob("*.db.bak-*"):
            if p.is_file():
                candidates.append(p)

    candidates.sort(key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
    result: List[Dict[str, Any]] = []
    for p in candidates:
        try:
            st = p.stat()
        except OSError:
            continue
        kind = _classify_snapshot(p.name)
        is_sqlite_snap = p.name.endswith(".db") or ".db.bak-" in p.name
        result.append(
            {
                "name": p.name,
                "kind": kind,
                "size_bytes": st.st_size,
                "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
                "restorable": db_type == "sqlite" and is_sqlite_snap and kind != "failed",
            }
        )
    return result


def resolve_snapshot_path(name: str) -> Path:
    """Resolve a snapshot filename safely without allowing path traversal."""
    if not name or "/" in name or "\\" in name or ".." in name or name.startswith("."):
        raise BackupError("Invalid snapshot filename")
    bdir = backups_dir()
    candidate = bdir / name
    if candidate.is_file() and (name.endswith(".db") or name.endswith(".sql.gz")):
        return candidate
    legacy = settings.DATA_DIR / name
    if legacy.is_file() and ".db.bak-" in name:
        return legacy
    raise FileNotFoundError(f"Snapshot not found: {name}")


def get_backup_overview() -> Dict[str, Any]:
    db_type, sqlite_file = _db_type_and_sqlite_path()
    db_size = sqlite_file.stat().st_size if (sqlite_file and sqlite_file.is_file()) else 0
    media_count, media_size = _media_stats()
    return {
        "db_type": db_type,
        "supports_full_backup": db_type == "sqlite" and sqlite_file is not None,
        "supports_restore": db_type == "sqlite" and sqlite_file is not None,
        "data_dir": str(settings.DATA_DIR),
        "backups_dir": str(backups_dir()),
        "db_size_bytes": db_size,
        "media_file_count": media_count,
        "media_size_bytes": media_size,
        "total_size_bytes": db_size + media_size,
        "snapshots": list_snapshots(),
    }


def _check_sqlite_integrity(db_path: Path) -> None:
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        row = conn.execute("PRAGMA integrity_check;").fetchone()
        if not row or row[0] != "ok":
            raise BackupError(f"SQLite integrity check failed: {row[0] if row else 'unknown'}")
    except sqlite3.DatabaseError as exc:
        raise BackupError(f"Not a valid SQLite database: {exc}") from exc
    finally:
        conn.close()


def _sqlite_revision(db_path: Path) -> Optional[str]:
    url = f"sqlite+aiosqlite:///{db_path.as_posix()}"
    try:
        return _current_revision(url)
    except Exception:  # noqa: BLE001
        return None


def _check_revision_compatibility(db_revision: Optional[str]) -> Tuple[bool, bool, Optional[str]]:
    """Return (compatible, needs_migration, reason)."""
    cfg = _alembic_config()
    script = ScriptDirectory.from_config(cfg)
    heads = set(script.get_heads())
    if db_revision is None:
        return True, True, None
    if db_revision in heads:
        return True, False, None
    try:
        script.get_revision(db_revision)
    except Exception:  # noqa: BLE001
        return (
            False,
            False,
            f"Backup database schema ({db_revision}) is newer than or unknown to this version ({__version__}).",
        )
    return True, True, None


def _validate_zip_member(member: str) -> PurePosixPath:
    if not member or member.startswith("/") or member.startswith("\\"):
        raise BackupError(f"Unsafe path in backup archive: {member!r}")
    if ":" in member.split("/", 1)[0]:
        raise BackupError(f"Unsafe drive path in backup archive: {member!r}")
    posix = PurePosixPath(member)
    if ".." in posix.parts:
        raise BackupError(f"Path traversal detected in backup archive: {member!r}")
    return posix


def export_full_backup_zip() -> Tuple[Path, str]:
    """Create a full portable ZIP backup in ``TMP_DIR`` and return ``(path, filename)``."""
    db_type, sqlite_file = _db_type_and_sqlite_path()
    if db_type != "sqlite" or sqlite_file is None or not sqlite_file.is_file():
        raise BackupError("Full in-app backup export is only supported for SQLite deployments.")

    settings.TMP_DIR.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex[:10]
    staging_dir = settings.TMP_DIR / f"backup-staging-{run_id}"
    staging_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    download_name = f"QuestionBank-backup-v{__version__}-{ts}.zip"
    zip_path = settings.TMP_DIR / f"backup-export-{run_id}.zip"

    try:
        # Online consistent SQLite snapshot (safe while app & worker are running).
        snapshot_db = staging_dir / "app.db"
        src = sqlite3.connect(str(sqlite_file))
        dst = sqlite3.connect(str(snapshot_db))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

        db_rev = _sqlite_revision(snapshot_db)
        media_count, media_bytes = _media_stats()
        manifest = {
            "format_version": BACKUP_FORMAT_VERSION,
            "app_version": __version__,
            "db_type": "sqlite",
            "db_revision": db_rev,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "db_size_bytes": snapshot_db.stat().st_size,
            "media_file_count": media_count,
            "media_size_bytes": media_bytes,
        }

        with zipfile.ZipFile(zip_path, "w", allowZip64=True) as zf:
            zf.writestr(
                MANIFEST_FILENAME,
                json.dumps(manifest, indent=2, ensure_ascii=False),
                compress_type=zipfile.ZIP_DEFLATED,
            )
            zf.write(snapshot_db, "app.db", compress_type=zipfile.ZIP_DEFLATED)

            config_file = settings.DATA_DIR / "config.json"
            if config_file.is_file():
                zf.write(config_file, "config.json", compress_type=zipfile.ZIP_DEFLATED)

            # Media files are typically already compressed (images/PDF/DOCX): ZIP_STORED is fast & low-CPU.
            for rel_prefix in _MEDIA_PREFIXES:
                root = settings.DATA_DIR / rel_prefix
                if not root.is_dir():
                    continue
                for dirpath, _dirnames, filenames in os.walk(root):
                    for fname in filenames:
                        fpath = Path(dirpath) / fname
                        arcname = fpath.relative_to(settings.DATA_DIR).as_posix()
                        zf.write(fpath, arcname, compress_type=zipfile.ZIP_STORED)

        return zip_path, download_name
    except Exception:
        zip_path.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)


def inspect_backup_archive(zip_path: Path) -> Dict[str, Any]:
    """Validate a backup ZIP archive and return metadata for user confirmation."""
    if not zipfile.is_zipfile(zip_path):
        raise BackupError("The uploaded file is not a valid ZIP archive.")

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        has_db = False
        has_config = False
        media_count = 0
        media_bytes = 0
        for info in zf.infolist():
            posix = _validate_zip_member(info.filename)
            if info.is_dir():
                continue
            rel = posix.as_posix()
            if rel == "app.db":
                has_db = True
            elif rel == "config.json":
                has_config = True
            elif any(rel.startswith(f"{p}/") for p in _MEDIA_PREFIXES):
                media_count += 1
                media_bytes += info.file_size

        if not has_db:
            raise BackupError("Backup archive does not contain app.db.")

        manifest: Dict[str, Any] = {}
        if MANIFEST_FILENAME in names:
            try:
                manifest = json.loads(zf.read(MANIFEST_FILENAME).decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                raise BackupError(f"Invalid manifest.json in backup archive: {exc}") from exc
            fmt_ver = manifest.get("format_version")
            if fmt_ver is not None and int(fmt_ver) > BACKUP_FORMAT_VERSION:
                raise BackupError(
                    f"Backup format version {fmt_ver} is newer than supported version {BACKUP_FORMAT_VERSION}."
                )

        # Extract app.db to a temporary file to check SQLite integrity and Alembic revision.
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = Path(tmpdir) / "app.db"
            with zf.open("app.db") as src, open(tmp_db, "wb") as dst:
                shutil.copyfileobj(src, dst)
            _check_sqlite_integrity(tmp_db)
            db_rev = _sqlite_revision(tmp_db)
            db_size = tmp_db.stat().st_size

    compatible, needs_migration, incompatible_reason = _check_revision_compatibility(db_rev)
    return {
        "valid": True,
        "compatible": compatible,
        "incompatible_reason": incompatible_reason,
        "needs_migration": needs_migration,
        "format_version": manifest.get("format_version", 1),
        "app_version": manifest.get("app_version"),
        "db_revision": db_rev,
        "created_at": manifest.get("created_at"),
        "has_config": has_config,
        "db_size_bytes": db_size,
        "media_file_count": media_count,
        "media_size_bytes": media_bytes,
    }


def _rewrite_restored_config(raw_config: Optional[Dict[str, Any]], target_url: str) -> Dict[str, Any]:
    """Preserve secret_key and locale while re-anchoring db_url to this machine."""
    cfg: Dict[str, Any] = dict(raw_config or {})
    cfg["db_url"] = target_url
    cfg["db_type"] = "sqlite"
    cfg["lan_share"] = False
    return cfg


def _apply_full_restore_sync(
    zip_path: Path,
    *,
    allow_unconfigured: bool,
) -> Dict[str, Any]:
    info = inspect_backup_archive(zip_path)
    if not info["compatible"]:
        raise BackupError(info["incompatible_reason"] or "Incompatible backup archive.")

    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    target_url = default_sqlite_url()
    _, current_sqlite = _db_type_and_sqlite_path()
    target_db = current_sqlite or (settings.DATA_DIR / "app.db")

    pre_restore_name: Optional[str] = None
    if is_configured():
        db_type, sqlite_file = _db_type_and_sqlite_path()
        if db_type != "sqlite" or sqlite_file is None:
            raise BackupError("In-app restore is only supported for SQLite deployments.")
        if sqlite_file.is_file() and sqlite_file.stat().st_size > 0:
            cur_rev = _current_revision(get_db_url())
            snap = backup_sqlite_before_migration(
                sqlite_file,
                current_rev=cur_rev,
                tag_prefix="pre-restore",
            )
            pre_restore_name = snap.name
    elif not allow_unconfigured:
        raise BackupError("Database is not configured.")

    data_root_resolved = settings.DATA_DIR.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        # 1. Remove stale WAL/SHM and atomically replace app.db.
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(f"{target_db}{suffix}")
            sidecar.unlink(missing_ok=True)

        tmp_db = target_db.parent / f".{target_db.name}.restore-{uuid.uuid4().hex[:8]}.tmp"
        try:
            with zf.open("app.db") as src, open(tmp_db, "wb") as dst:
                shutil.copyfileobj(src, dst)
            os.replace(tmp_db, target_db)
        except Exception:
            tmp_db.unlink(missing_ok=True)
            raise

        # 2. Merge media files safely (content-addressed objects skip existing files).
        for member in zf.infolist():
            if member.is_dir():
                continue
            posix = _validate_zip_member(member.filename)
            rel = posix.as_posix()
            if not any(rel.startswith(f"{p}/") for p in _MEDIA_PREFIXES):
                continue
            dest = (settings.DATA_DIR / Path(*posix.parts)).resolve()
            if data_root_resolved not in dest.parents:
                raise BackupError(f"Refusing to write outside DATA_DIR: {rel}")
            if rel.startswith("storage/objects/") and dest.is_file():
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp_media = dest.parent / f".{dest.name}.tmp-{uuid.uuid4().hex[:6]}"
            try:
                with zf.open(member) as src, open(tmp_media, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                os.replace(tmp_media, dest)
            except Exception:
                tmp_media.unlink(missing_ok=True)
                raise

        # 3. Write rewritten config.json anchored to this machine.
        raw_cfg: Optional[Dict[str, Any]] = None
        if "config.json" in zf.namelist():
            try:
                raw_cfg = json.loads(zf.read("config.json").decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raw_cfg = None
        final_cfg = _rewrite_restored_config(raw_cfg, target_url)
        cfg_path = settings.DATA_DIR / "config.json"
        cfg_path.write_text(json.dumps(final_cfg, indent=2, ensure_ascii=False), encoding="utf-8")

    # 4. Upgrade older backups seamlessly to current head.
    run_migrations(target_url)

    return {
        "ok": True,
        "app_version": info["app_version"],
        "db_revision": info["db_revision"],
        "needs_migration": info["needs_migration"],
        "media_file_count": info["media_file_count"],
        "pre_restore_snapshot": pre_restore_name,
    }


async def restore_full_backup_zip(
    zip_path: Path,
    *,
    allow_unconfigured: bool = False,
) -> Dict[str, Any]:
    """Restore a full ZIP backup safely with engine disposal and worker coordination."""
    from app import tray

    tray.pause_worker_for_restore()
    try:
        await dispose_engine()
        result = await run_in_threadpool(
            _apply_full_restore_sync,
            zip_path,
            allow_unconfigured=allow_unconfigured,
        )
        await reset_engine(default_sqlite_url())
        return result
    finally:
        tray.resume_worker_after_restore()


def _apply_snapshot_restore_sync(snapshot_path: Path) -> Dict[str, Any]:
    db_type, sqlite_file = _db_type_and_sqlite_path()
    if db_type != "sqlite" or sqlite_file is None:
        raise BackupError("Snapshot restore is only supported for SQLite deployments.")

    _check_sqlite_integrity(snapshot_path)
    snap_rev = _sqlite_revision(snapshot_path)
    compatible, needs_migration, reason = _check_revision_compatibility(snap_rev)
    if not compatible:
        raise BackupError(reason or "Incompatible snapshot.")

    pre_restore_name: Optional[str] = None
    if sqlite_file.is_file() and sqlite_file.stat().st_size > 0:
        cur_rev = _current_revision(get_db_url())
        pre = backup_sqlite_before_migration(
            sqlite_file,
            current_rev=cur_rev,
            tag_prefix="pre-restore",
        )
        pre_restore_name = pre.name

    restore_sqlite_from_backup(sqlite_file, snapshot_path, save_failed_copy=False)
    target_url = get_db_url() or default_sqlite_url()
    run_migrations(target_url)

    return {
        "ok": True,
        "restored_from": snapshot_path.name,
        "db_revision": snap_rev,
        "needs_migration": needs_migration,
        "pre_restore_snapshot": pre_restore_name,
    }


async def restore_snapshot(name: str) -> Dict[str, Any]:
    """Restore a local SQLite snapshot from ``DATA_DIR/backups/``."""
    from app import tray

    snapshot_path = resolve_snapshot_path(name)
    if not (snapshot_path.name.endswith(".db") or ".db.bak-" in snapshot_path.name):
        raise BackupError("Only SQLite .db snapshots can be restored in-app.")

    tray.pause_worker_for_restore()
    try:
        await dispose_engine()
        result = await run_in_threadpool(_apply_snapshot_restore_sync, snapshot_path)
        await reset_engine(get_db_url() or default_sqlite_url())
        return result
    finally:
        tray.resume_worker_after_restore()


def delete_snapshot(name: str) -> None:
    path = resolve_snapshot_path(name)
    path.unlink()
    companion = path.with_suffix(".config.json")
    if companion.is_file():
        companion.unlink(missing_ok=True)
