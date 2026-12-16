"""Backup and restore API endpoints (superuser only)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal, Optional
import uuid

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.api import deps
from app.core.api_errors import ApiError, ErrorCode
from app.core.config import settings
from app.services import backup_service

logger = logging.getLogger(__name__)

router = APIRouter()

_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_UPLOAD_CHUNK = 1024 * 1024


def _safe_unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("Failed to remove temporary backup file: %s", path)


async def save_upload_to_tmp(upload: UploadFile) -> Path:
    """Stream an uploaded backup archive to ``TMP_DIR`` in bounded chunks."""
    settings.TMP_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = settings.TMP_DIR / f"backup-upload-{uuid.uuid4().hex[:10]}.zip"
    try:
        with open(tmp_path, "wb") as out:
            while True:
                chunk = await upload.read(_UPLOAD_CHUNK)
                if not chunk:
                    break
                out.write(chunk)
    except Exception:
        _safe_unlink(tmp_path)
        raise
    return tmp_path


@router.get("/info")
async def get_backup_info(
    request: Request,
    _superuser=Depends(deps.get_current_active_superuser),
) -> dict:
    overview = await run_in_threadpool(backup_service.get_backup_overview)
    client_host: Optional[str] = request.client.host if request.client else None
    overview["can_open_folder"] = client_host in _LOOPBACK
    return overview


@router.post("/export")
async def export_full_backup(
    _superuser=Depends(deps.get_current_active_superuser),
) -> FileResponse:
    try:
        zip_path, filename = await run_in_threadpool(backup_service.export_full_backup_zip)
    except backup_service.BackupError as exc:
        raise ApiError(400, ErrorCode.BACKUP_UNSUPPORTED, str(exc)) from exc

    return FileResponse(
        path=zip_path,
        media_type="application/zip",
        filename=filename,
        background=BackgroundTask(_safe_unlink, zip_path),
    )


@router.post("/inspect")
async def inspect_backup(
    file: UploadFile = File(...),
    _superuser=Depends(deps.get_current_active_superuser),
) -> dict:
    tmp_path = await save_upload_to_tmp(file)
    try:
        return await run_in_threadpool(backup_service.inspect_backup_archive, tmp_path)
    except backup_service.BackupError as exc:
        raise ApiError(400, ErrorCode.BACKUP_INVALID_ARCHIVE, str(exc)) from exc
    finally:
        _safe_unlink(tmp_path)


@router.post("/restore")
async def restore_full_backup(
    file: UploadFile = File(...),
    _superuser=Depends(deps.get_current_active_superuser),
) -> dict:
    tmp_path = await save_upload_to_tmp(file)
    try:
        return await backup_service.restore_full_backup_zip(tmp_path, allow_unconfigured=False)
    except backup_service.BackupError as exc:
        msg = str(exc)
        code = ErrorCode.BACKUP_INCOMPATIBLE if "newer" in msg.lower() else ErrorCode.BACKUP_INVALID_ARCHIVE
        raise ApiError(400, code, msg) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("Full backup restore failed")
        raise ApiError(500, ErrorCode.BACKUP_RESTORE_FAILED, f"Restore failed: {exc}") from exc
    finally:
        _safe_unlink(tmp_path)


@router.get("/snapshots/{name}/download")
async def download_snapshot(
    name: str,
    _superuser=Depends(deps.get_current_active_superuser),
) -> FileResponse:
    try:
        path = backup_service.resolve_snapshot_path(name)
    except (backup_service.BackupError, FileNotFoundError) as exc:
        raise ApiError(404, ErrorCode.BACKUP_SNAPSHOT_NOT_FOUND, str(exc)) from exc
    return FileResponse(path=path, filename=path.name, media_type="application/octet-stream")


@router.post("/snapshots/{name}/restore")
async def restore_snapshot(
    name: str,
    _superuser=Depends(deps.get_current_active_superuser),
) -> dict:
    try:
        return await backup_service.restore_snapshot(name)
    except FileNotFoundError as exc:
        raise ApiError(404, ErrorCode.BACKUP_SNAPSHOT_NOT_FOUND, str(exc)) from exc
    except backup_service.BackupError as exc:
        raise ApiError(400, ErrorCode.BACKUP_INVALID_ARCHIVE, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("Snapshot restore failed")
        raise ApiError(500, ErrorCode.BACKUP_RESTORE_FAILED, f"Restore failed: {exc}") from exc


@router.delete("/snapshots/{name}")
async def delete_snapshot(
    name: str,
    _superuser=Depends(deps.get_current_active_superuser),
) -> dict:
    try:
        backup_service.delete_snapshot(name)
    except (backup_service.BackupError, FileNotFoundError) as exc:
        raise ApiError(404, ErrorCode.BACKUP_SNAPSHOT_NOT_FOUND, str(exc)) from exc
    return {"ok": True}


class OpenFolderIn(BaseModel):
    subdir: Optional[Literal["backups"]] = None


@router.post("/open-folder")
async def open_backup_folder(
    request: Request,
    body: Optional[OpenFolderIn] = None,
    _superuser=Depends(deps.get_current_active_superuser),
) -> dict:
    from app import tray

    client_host: Optional[str] = request.client.host if request.client else None
    if client_host not in _LOOPBACK:
        raise ApiError(403, ErrorCode.BACKUP_LOCAL_ONLY, "Opening folders is only available on the host machine.")
    subdir = body.subdir if body else None
    opened = tray.open_data_folder(subdir)
    return {"opened": opened}
