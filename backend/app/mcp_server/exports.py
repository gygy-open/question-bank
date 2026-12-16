"""MCP 定稿导出:预签名下载链接。

镜像 `uploads.py` 的短时令牌模式:模型无法拿到 API Key,由 MCP 工具签发 10 分钟有效
的下载链接,模型在本地执行 `curl -fsSL -o ...` 保存导出文件(DOCX 或 LaTeX ZIP),
二进制文件不经过模型上下文。

每次下载都重新校验 MCP 开启、Key 未撤销、用户有效、稿件可读以及导出权限
(`ensure_export_allowed`),签名密钥由 SECRET_KEY 独立派生,与登录 JWT 及上传令牌隔离。
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import FileResponse
from jose import JWTError, jwt
from starlette.background import BackgroundTask

from app.api import deps
from app.core.api_errors import ApiError, ErrorCode
from app.core.config import settings
from app.crud import crud_composition
from app.crud.crud_api_key import api_key as crud_api_key
from app.crud.crud_user import user as crud_user
from app.schemas.export import OutputFormat
from app.services import composition_authz, media_service
from app.services.activity_logger import log_activity
from app.services.exporting.composition_assemble import CompositionAssembler, CompositionExportError
from app.services.exporting.composition_registry import composition_renderer_for
from app.services.exporting.images import ImageResolver
from app.services.mcp_settings import is_mcp_enabled

logger = logging.getLogger(__name__)

EXPORT_TTL = timedelta(minutes=10)
_ALGORITHM = "HS256"
_TOKEN_TYPE = "mcp_export"

router = APIRouter()


def _signing_key() -> str:
    return hmac.new(settings.SECRET_KEY.encode(), b"qb-mcp-export", hashlib.sha256).hexdigest()


def create_export_token(
    *,
    user_id: int,
    key_id: int,
    composition_id: int,
    version_no: int,
    fmt: OutputFormat,
    title: Optional[str] = None,
    now: Optional[datetime] = None,
) -> tuple[str, datetime]:
    expires = (now or datetime.now(timezone.utc)) + EXPORT_TTL
    claims: Dict[str, Any] = {
        "typ": _TOKEN_TYPE,
        "uid": user_id,
        "kid": key_id,
        "cid": composition_id,
        "vno": version_no,
        "fmt": fmt.value,
        "exp": expires,
    }
    if title:
        claims["ttl"] = title
    return jwt.encode(claims, _signing_key(), algorithm=_ALGORITHM), expires


def _decode(token: str) -> Dict[str, Any]:
    try:
        claims = jwt.decode(token, _signing_key(), algorithms=[_ALGORITHM])
    except JWTError:
        claims = {}
    valid_ints = all(isinstance(claims.get(k), int) for k in ("uid", "kid", "cid", "vno"))
    valid_fmt = claims.get("fmt") in {f.value for f in OutputFormat}
    if claims.get("typ") != _TOKEN_TYPE or not valid_ints or not valid_fmt:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            ErrorCode.AUTH_TOKEN_INVALID,
            "Export URL is invalid or expired",
        )
    return claims


def export_filename(title: str, version_no: int, fmt: OutputFormat) -> str:
    suffix = "-latex.zip" if fmt == OutputFormat.LATEX else f".{fmt.value}"
    return f"{title}-v{version_no}{suffix}"


@router.get("/{token}")
async def download_export_via_token(
    token: str,
    request: Request,
    db: deps.SessionDep,
) -> FileResponse:
    claims = _decode(token)
    if not await is_mcp_enabled(db):
        raise ApiError(status.HTTP_403_FORBIDDEN, ErrorCode.AUTH_FORBIDDEN, "MCP service is disabled")
    key = await crud_api_key.get(db, id=claims["kid"])
    if key is None or key.user_id != claims["uid"]:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            ErrorCode.AUTH_TOKEN_INVALID,
            "Export URL is invalid or expired",
        )
    user = await crud_user.get_with_memberships(db, id=claims["uid"])
    if user is None or not user.is_active:
        raise ApiError(status.HTTP_403_FORBIDDEN, ErrorCode.AUTH_INACTIVE_USER, "Inactive user")

    composition_id: int = claims["cid"]
    version_no: int = claims["vno"]
    fmt = OutputFormat(claims["fmt"])
    custom_title: Optional[str] = claims.get("ttl") if isinstance(claims.get("ttl"), str) else None

    comp = await crud_composition.composition.get_by_id(
        db, composition_id=composition_id, include_deleted=True
    )
    if comp is None:
        raise ApiError(404, ErrorCode.COMPOSITION_NOT_FOUND, "Composition not found")
    role = await composition_authz.composition_role(db, user, comp)
    if role is None:
        raise ApiError(404, ErrorCode.COMPOSITION_NOT_FOUND, "Composition not found")

    version = await crud_composition.composition.get_version(
        db, composition_id=composition_id, version_no=version_no
    )
    if version is None:
        raise ApiError(404, ErrorCode.COMPOSITION_VERSION_NOT_FOUND, "Version not found")

    await composition_authz.ensure_export_allowed(
        db, user, composition_id, version_id=version.id
    )

    try:
        export_doc = CompositionAssembler().assemble(version.snapshot)
    except CompositionExportError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "detail": exc.detail,
                "node_id": exc.node_id,
                "node_type": exc.node_type,
                "version_no": version_no,
            },
        ) from exc

    if custom_title:
        export_doc.title = custom_title

    images = ImageResolver(
        await media_service.load_content_images(
            db, media_service.collect_asset_ids(version.snapshot), subject_id=None
        ),
        legacy=await media_service.resolve_legacy_images(
            db, media_service.collect_legacy_paths(version.snapshot)
        ),
    )
    file_path = composition_renderer_for(fmt, images).render(export_doc)
    filename = export_filename(export_doc.title, version_no, fmt)

    await log_activity(
        db,
        user.id,
        "mcp_call",
        "mcp_tool",
        details={
            "tool": "export_composition_download",
            "key": key.prefix,
            "ok": True,
            "composition_id": composition_id,
            "version_no": version_no,
            "format": fmt.value,
        },
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()

    def cleanup() -> None:
        if os.path.exists(file_path):
            os.remove(file_path)

    return FileResponse(path=file_path, filename=filename, background=BackgroundTask(cleanup))
