from typing import Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import channel
from app._version import __version__
from app.api import deps
from app.core.api_errors import ApiError, ErrorCode
from app.models.import_task import ImportTask, ImportTaskStatus
from app.services import desktop_updater

router = APIRouter()

# GitHub repository the desktop releases are published to. The frontend uses
# this to query the latest release and prompt the user to update.
GITHUB_REPO = "gygy-open/question-bank"
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def _is_loopback(request: Request) -> bool:
    """判断请求是否来自本机回环地址（局域网同事或反向代理请求返回 False）。"""
    host = request.client.host if request.client else ""
    return host in _LOOPBACK


@router.get("/version")
async def get_version(request: Request) -> dict:
    """Return the running application version and its release repository.

    Public (no auth): the frontend compares this against the latest GitHub
    release tag to decide whether to show an "update available" prompt.
    """
    return {
        "version": __version__,
        "repo": GITHUB_REPO,
        "releases_url": f"https://github.com/{GITHUB_REPO}/releases/latest",
        "platform": desktop_updater.current_platform(),
        # 发布通道：桌面测试版与正式版是并存的两个应用，前端据此只提示本通道的新版本。
        "channel": "preview" if channel.PREVIEW else "stable",
        "desktop_updater_supported": desktop_updater.is_supported() and _is_loopback(request),
    }


def _lan_ip() -> str:
    """Best-effort primary LAN IPv4 address (no packets are actually sent)."""
    import socket

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        finally:
            s.close()
    except OSError:
        return "127.0.0.1"


@router.get("/network")
async def get_network_info(
    current_user=Depends(deps.get_current_active_user),
) -> dict:
    """Return LAN-sharing status and the address colleagues can use.

    Lets non-technical desktop users read the access URL directly in the UI
    instead of running ``ipconfig``. When sharing is off, no address is
    returned (the app is bound to 127.0.0.1 and only reachable locally).
    """
    import os

    from app.channel import DEFAULT_PORT
    from app.core.config import get_lan_share
    from app.services import mdns

    lan_share = get_lan_share()
    port = int(os.getenv("PORT", str(DEFAULT_PORT)))
    ip = _lan_ip() if lan_share else None
    hostname = mdns.current_hostname() if lan_share else None
    return {
        "lan_share": lan_share,
        "port": port,
        "host_ip": ip,
        "lan_url": f"http://{ip}:{port}/" if ip else None,
        "lan_hostname": hostname,
        "lan_hostname_url": f"http://{hostname}:{port}/" if hostname else None,
    }


class DesktopLocaleIn(BaseModel):
    locale: str


@router.put("/desktop-locale")
async def set_desktop_locale(body: DesktopLocaleIn, request: Request) -> dict:
    """Let the desktop shell (tray menu, dialogs) follow the language chosen in the UI.

    Public, because the language can be switched on the login / setup pages too.
    Only requests from this machine are applied: with LAN sharing on, colleagues
    switching their own UI language must not change the host's tray language.
    Behind a reverse proxy (docker) the client is never loopback, so it is a no-op.
    """
    from app.desktop_i18n import save_preference

    if not _is_loopback(request):
        return {"applied": False, "locale": None}
    locale = save_preference(body.locale)
    return {"applied": locale is not None, "locale": locale}


def _require_local_desktop_updater(request: Request) -> None:
    """校验桌面端自动更新权限边界：必须是本机回环请求且处于 Windows/macOS 打包桌面版。"""
    if not _is_loopback(request):
        raise ApiError(403, ErrorCode.UPDATE_LOCAL_ONLY, "Desktop updates can only be triggered from localhost")
    if not desktop_updater.is_supported():
        raise ApiError(400, ErrorCode.UPDATE_UNSUPPORTED, "Desktop auto-update is only available in packaged desktop builds")


def _update_error(exc: desktop_updater.UpdateError) -> ApiError:
    """把服务层的 UpdateError 转成带错误码的 400 响应，由前端按 apiErrors.<code> 翻译。"""
    return ApiError(400, exc.code, exc.detail)


async def _count_active_import_tasks(db: AsyncSession) -> int:
    """统计正在排队或识别中的 AI 导入任务数量，用于在重启安装前提醒用户。"""
    stmt = select(func.count(ImportTask.id)).where(
        ImportTask.status.in_([ImportTaskStatus.PENDING, ImportTaskStatus.PROCESSING])
    )
    return int((await db.execute(stmt)).scalar_one() or 0)


class UpdateDownloadIn(BaseModel):
    version: Optional[str] = None


class UpdateApplyIn(BaseModel):
    force: bool = False


@router.get("/update/status")
async def get_desktop_update_status(
    request: Request,
    db: AsyncSession = Depends(deps.get_db),
    current_user=Depends(deps.get_current_active_superuser),
) -> dict:
    """查询当前桌面更新器下载/校验/安装状态及进行中的导入任务数。"""
    _require_local_desktop_updater(request)
    status = desktop_updater.updater.get_status()
    status["active_import_tasks"] = await _count_active_import_tasks(db)
    return status


@router.post("/update/download")
async def start_desktop_update_download(
    request: Request,
    body: UpdateDownloadIn = UpdateDownloadIn(),
    db: AsyncSession = Depends(deps.get_db),
    current_user=Depends(deps.get_current_active_superuser),
) -> dict:
    """开始后台下载对应平台的最新安装包并执行 SHA-256 校验。

    ``version`` 必须属于当前发布通道且新于当前版本，否则返回 400（防止降级与跨通道安装）。
    """
    _require_local_desktop_updater(request)
    try:
        status = desktop_updater.updater.start_download(target_version=body.version)
    except desktop_updater.UpdateError as exc:
        raise _update_error(exc) from exc
    status["active_import_tasks"] = await _count_active_import_tasks(db)
    return status


@router.post("/update/cancel")
async def cancel_desktop_update_download(
    request: Request,
    current_user=Depends(deps.get_current_active_superuser),
) -> dict:
    """取消正在进行的更新下载。"""
    _require_local_desktop_updater(request)
    return desktop_updater.updater.cancel_download()


@router.post("/update/apply")
async def apply_desktop_update(
    request: Request,
    body: UpdateApplyIn = UpdateApplyIn(),
    db: AsyncSession = Depends(deps.get_db),
    current_user=Depends(deps.get_current_active_superuser),
) -> dict:
    """启动已校验通过的安装包执行静默更新（或打开 macOS DMG 并退出本程序）。

    若当前有正在进行的 AI 导入任务且未传 ``force=True``，返回 409（``update.active_import_tasks``，
    ``params.count`` 为任务数）提醒前端二次确认。
    """
    _require_local_desktop_updater(request)
    active_tasks = await _count_active_import_tasks(db)
    if active_tasks > 0 and not body.force:
        raise ApiError(
            409,
            ErrorCode.UPDATE_ACTIVE_IMPORT_TASKS,
            f"{active_tasks} import task(s) are still running",
            params={"count": active_tasks},
        )
    try:
        return desktop_updater.updater.apply_update()
    except desktop_updater.UpdateError as exc:
        raise _update_error(exc) from exc
