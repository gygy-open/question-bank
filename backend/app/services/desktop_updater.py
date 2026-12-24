"""桌面端自动下载、SHA-256 校验与一键安装更新服务。

安全与行为边界：
* 仅在打包后的桌面客户端（``sys.frozen``）且为 Windows / macOS 平台时启用；
* 由 API 层强制限制仅本机回环地址（``127.0.0.1`` / ``::1``）且为超级管理员才可调用；
* 下载源仅允许 GitHub Releases HTTPS 域名，下载完成后必须通过 Release 附带的
  ``SHA256SUMS.txt`` 校验，校验不通过立即删除临时文件，绝不执行未校验安装包；
* 目标版本必须严格新于当前版本且与当前发布通道一致（正式版只装正式版、测试版只装预发布版），
  防止降级（数据库已迁移，旧版无法运行）或误装/误升级另一个并存的通道；
* Windows 以**普通权限**启动 Inno Setup（``/VERYSILENT ...``），由安装器自己弹 UAC 提权。
  这样安装器才能记住"提权前的原始用户"，``[Run]`` 里 ``runasoriginaluser`` 重启的新版程序
  才会以当前登录用户、非管理员身份运行（否则会读错 %APPDATA%、并阻断资源管理器拖拽）。
  后台线程等待安装器退出：退出码非 0（取消 UAC / 安装失败）时恢复为 ready 并记录错误码；
  安装成功时安装器会先结束本进程，等待线程随之消失；
* macOS 打开校验通过的 ``.dmg`` 后自动退出本程序（运行中的 .app 无法被 Finder 覆盖），
  由用户拖入"应用程序"覆盖后重新打开。

所有面向用户的失败原因都以错误码（``ErrorCode.UPDATE_*``）返回，由前端按 ``apiErrors.*`` 翻译，
``error_detail`` 只放英文技术细节，便于排查。
"""
from __future__ import annotations

import hashlib
import json
import platform
import shutil
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

import certifi

from app import channel
from app._version import __version__
from app.core.api_errors import ErrorCode
from app.core.config import settings

GITHUB_REPO = "gygy-open/question-bank"
# 只放行 GitHub API 与 Release 资产的固定域名；不用 *.githubusercontent.com 通配，
# 以免把任何人都能托管内容的 raw.githubusercontent.com 等子域也放进来。
_ALLOWED_DOWNLOAD_HOSTS = frozenset(
    {
        "github.com",
        "api.github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
        "github-releases.githubusercontent.com",
    }
)
_CHUNK_SIZE = 64 * 1024
_HTTP_TIMEOUT = 30
_USER_AGENT = "QuestionBank-Desktop-Updater"
# Inno Setup 静默覆盖安装参数（安装器自身会弹 UAC 提权，见模块说明）。
_INNO_SILENT_ARGS = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
# macOS 打开 DMG 后延迟退出，给 Finder 挂载并弹出窗口、给前端收到响应留出时间。
_MAC_QUIT_DELAY_SECONDS = 1.5


class UpdateError(Exception):
    """更新流程中可预期的失败，``code`` 为 ``ErrorCode.UPDATE_*``，``detail`` 为英文技术说明。"""

    def __init__(self, code: ErrorCode, detail: str = "") -> None:
        super().__init__(detail or str(code))
        self.code = code
        self.detail = detail or str(code)


@dataclass
class UpdateState:
    """桌面更新器内存状态快照（供前端轮询渲染进度与恢复状态）。"""

    state: str = "idle"  # idle | downloading | verifying | ready | applying | error
    version: Optional[str] = None
    asset_name: Optional[str] = None
    downloaded_bytes: int = 0
    total_bytes: int = 0
    percent: float = 0.0
    speed_bps: int = 0
    sha256_verified: bool = False
    # 面向用户的失败原因错误码（前端按 apiErrors.<code> 翻译）；ready 状态下也可能带值，
    # 表示"上一次安装没有完成（如取消了 UAC），可以再次点击安装"。
    error_code: Optional[str] = None
    # 英文技术细节（异常信息、安装器退出码等），仅用于排查，不直接作为界面文案。
    error_detail: Optional[str] = None
    release_url: Optional[str] = None
    platform: str = "unsupported"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def current_platform() -> str:
    """返回规范化平台标识：windows / macos / unsupported。"""
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "unsupported"


def is_supported() -> bool:
    """当前运行环境是否支持桌面端自动下载与安装更新。"""
    return bool(getattr(sys, "frozen", False)) and current_platform() in {"windows", "macos"}


def _is_allowed_url(url: str) -> bool:
    """校验下载链接必须为 HTTPS 且属于允许的 GitHub 域名，防止 SSRF 或任意 URL 下载。"""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    return parsed.hostname.lower() in _ALLOWED_DOWNLOAD_HOSTS


def select_asset(
    assets: List[Dict[str, Any]],
    *,
    platform_name: Optional[str] = None,
    machine: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """从 GitHub Release 资产列表中挑出匹配当前操作系统与 CPU 架构的安装包。"""
    plat = platform_name or current_platform()
    arch = (machine or platform.machine() or "").lower()

    if plat == "windows":
        for asset in assets:
            name = str(asset.get("name", ""))
            lower = name.lower()
            if lower.endswith(".exe") and "setup" in lower:
                return asset
        return None

    if plat == "macos":
        want_arm = arch in {"arm64", "aarch64"}
        arch_tokens = ("arm64", "aarch64") if want_arm else ("x86_64", "amd64", "intel")
        dmgs = [a for a in assets if str(a.get("name", "")).lower().endswith(".dmg")]
        for asset in dmgs:
            lower = str(asset.get("name", "")).lower()
            if any(tok in lower for tok in arch_tokens):
                return asset
        # 若只有一个通用 DMG 则兜底返回。
        return dmgs[0] if len(dmgs) == 1 else None

    return None


def parse_sha256sums(content: str) -> Dict[str, str]:
    """解析标准 ``SHA256SUMS.txt``（``<64位hex>  <文件名>``），返回 ``{filename: sha256_lower}``。"""
    result: Dict[str, str] = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        digest, filename = parts[0].lower(), parts[1].strip().lstrip("*")
        if len(digest) == 64 and all(c in "0123456789abcdef" for c in digest):
            result[Path(filename).name] = digest
    return result


# region 网络请求

# 打包后的 OpenSSL 找不到系统根证书（CERTIFICATE_VERIFY_FAILED），统一改用随包附带的 certifi 证书。
_SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())


def _urlopen(req: urllib.request.Request):
    return urllib.request.urlopen(req, timeout=_HTTP_TIMEOUT, context=_SSL_CONTEXT)


def _fetch_json(url: str) -> Any:
    """请求 GitHub API 并解析 JSON；只允许白名单域名，防止被引导去请求任意地址。"""
    if not _is_allowed_url(url):
        raise UpdateError(ErrorCode.UPDATE_UNTRUSTED_URL, f"Disallowed update URL: {url}")
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": _USER_AGENT,
        },
    )
    with _urlopen(req) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _fetch_text(url: str) -> str:
    """下载小文本文件（SHA256SUMS.txt）。"""
    if not _is_allowed_url(url):
        raise UpdateError(ErrorCode.UPDATE_UNTRUSTED_URL, f"Disallowed checksum URL: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with _urlopen(req) as resp:
        return resp.read().decode("utf-8", errors="replace")

# endregion


# region 版本与通道

def _parse_version(v: str) -> tuple[list[int], Optional[list[str]]]:
    """按 semver 规则解析版本号（如 ``v1.2.3-beta.1``），与前端 useUpdateCheck 保持一致。"""
    stripped = v.strip().lstrip("v").split("+", 1)[0]
    parts = stripped.split("-", 1)
    core = [int(n) if n.isdigit() else 0 for n in parts[0].split(".")]
    prerelease = parts[1].split(".") if len(parts) > 1 and parts[1] else None
    return core, prerelease


def is_newer_version(latest: str, current: str) -> bool:
    """当 ``latest`` 严格新于 ``current`` 时返回 True。"""
    if not latest or not current:
        return False
    a_core, a_pre = _parse_version(latest)
    b_core, b_pre = _parse_version(current)
    for i in range(max(len(a_core), len(b_core))):
        diff = (a_core[i] if i < len(a_core) else 0) - (b_core[i] if i < len(b_core) else 0)
        if diff != 0:
            return diff > 0
    # 主版本号相同：正式版（无预发布后缀）高于任何预发布版。
    if a_pre is None and b_pre is None:
        return False
    if a_pre is None:
        return True
    if b_pre is None:
        return False
    for i in range(max(len(a_pre), len(b_pre))):
        if i >= len(a_pre):
            return False
        if i >= len(b_pre):
            return True
        pa, pb = a_pre[i], b_pre[i]
        if pa.isdigit() and pb.isdigit():
            diff = int(pa) - int(pb)
        elif pa.isdigit():
            diff = -1  # 纯数字标识符排在字母标识符之前（semver 规则）
        elif pb.isdigit():
            diff = 1
        else:
            diff = -1 if pa < pb else (1 if pa > pb else 0)
        if diff != 0:
            return diff > 0
    return False


def is_prerelease_version(version: str) -> bool:
    """带预发布后缀（如 ``1.6.0-beta.1``）即为测试版通道，与 ``app.channel.is_preview`` 的判定一致。"""
    return _parse_version(version)[1] is not None


def matches_channel(version: str, preview: Optional[bool] = None) -> bool:
    """目标版本是否属于当前发布通道：正式版只认正式版，测试版只认预发布版。

    两个通道是并存安装的两个应用（AppId / exe 名 / 数据目录都不同），
    用另一个通道的安装包"升级"只会去装/升级另一个应用，当前应用仍停在旧版本。
    """
    if preview is None:
        preview = channel.PREVIEW
    return is_prerelease_version(version) == preview


def validate_target_version(
    version: str,
    *,
    current: Optional[str] = None,
    preview: Optional[bool] = None,
) -> str:
    """校验目标版本：必须属于当前通道且严格新于当前版本，返回去掉 ``v`` 前缀的版本号。"""
    current = current or __version__
    clean = version.strip().lstrip("v")
    if not clean or not matches_channel(clean, preview):
        raise UpdateError(
            ErrorCode.UPDATE_INVALID_TARGET,
            f"Version {version!r} does not belong to the current release channel",
        )
    if not is_newer_version(clean, current):
        raise UpdateError(
            ErrorCode.UPDATE_NOT_NEWER,
            f"Version {clean} is not newer than the running version {current}",
        )
    return clean


def _fetch_release(repo: str, *, preview: bool, target_version: Optional[str] = None) -> Dict[str, Any]:
    """获取目标 Release 元数据。

    * 指定版本：按 tag 精确获取；
    * 正式版：``/releases/latest``（GitHub 已排除草稿与预发布）；
    * 测试版：从列表中取第一个非草稿的**预发布**版本，绝不返回正式版。
    """
    if target_version:
        tag = target_version if target_version.startswith("v") else f"v{target_version}"
        return _fetch_json(f"https://api.github.com/repos/{repo}/releases/tags/{tag}")
    if not preview:
        return _fetch_json(f"https://api.github.com/repos/{repo}/releases/latest")
    releases = _fetch_json(f"https://api.github.com/repos/{repo}/releases")
    for rel in releases:
        if rel.get("draft"):
            continue
        if is_prerelease_version(str(rel.get("tag_name", ""))):
            return rel
    raise UpdateError(ErrorCode.UPDATE_NOT_NEWER, "No published pre-release found")


def check_latest_release(repo: str = GITHUB_REPO, current_version: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """静默检查当前通道的最新 Release（供托盘后台定时轮询使用），网络异常时返回 None。"""
    current_version = current_version or __version__
    try:
        release = _fetch_release(repo, preview=channel.PREVIEW)
    except Exception:  # noqa: BLE001 - 后台检查失败只是这次不提醒
        return None
    tag = str(release.get("tag_name", "")).lstrip("v")
    if not tag:
        return None
    return {
        "version": tag,
        "release_url": str(release.get("html_url", "")),
        "has_update": matches_channel(tag) and is_newer_version(tag, current_version),
    }

# endregion


def _sha256_file(path: Path) -> str:
    """分块计算文件 SHA-256，避免大安装包一次性读入内存。"""
    hasher = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK_SIZE), b""):
            hasher.update(chunk)
    return hasher.hexdigest().lower()


# macOS 安装时需要退出本程序（运行中的 .app 无法被覆盖），由托盘注册真正的退出逻辑。
_quit_handler: Optional[Callable[[], None]] = None


def set_quit_handler(handler: Optional[Callable[[], None]]) -> None:
    """托盘启动时注册"退出整个应用"的回调；``run.py --server`` 等无托盘场景不注册。"""
    global _quit_handler
    _quit_handler = handler


class DesktopUpdater:
    """线程安全的桌面更新状态机（单例使用）。

    每次下载/安装都会递增 ``_generation`` 并使用独立的取消事件：取消后立刻重新下载时，
    旧的后台线程即便还没退出，也只能写自己那一代的状态（会被直接丢弃），
    且使用带代号的临时文件名，不会和新下载争抢同一个 ``.part`` 文件。
    """

    # region 公共方法

    def __init__(self, repo: str = GITHUB_REPO) -> None:
        self._repo = repo
        self._lock = threading.Lock()
        self._generation = 0
        self._cancel_event = threading.Event()
        self._state = UpdateState(platform=current_platform())
        self._downloaded_path: Optional[Path] = None

    def get_status(self) -> Dict[str, Any]:
        """返回当前状态快照（线程安全）。"""
        with self._lock:
            self._state.platform = current_platform()
            return self._state.to_dict()

    def start_download(self, target_version: Optional[str] = None) -> Dict[str, Any]:
        """启动后台下载任务；若已在下载/安装中则直接返回当前状态。

        ``target_version`` 来自前端，必须先通过通道与"更新于当前版本"校验，
        校验失败抛 ``UpdateError``（由 API 层转为 400）。
        """
        clean_target = validate_target_version(target_version) if target_version else None
        with self._lock:
            if self._state.state in {"downloading", "verifying", "applying"}:
                return self._state.to_dict()
            # 目标版本已下载且文件仍在：直接复用，避免重复消耗流量。
            if (
                self._state.state == "ready"
                and self._downloaded_path is not None
                and self._downloaded_path.is_file()
                and (clean_target is None or self._state.version == clean_target)
            ):
                return self._state.to_dict()

            # 新的一代：独立取消事件，旧线程拿着旧事件与旧代号，写入会被丢弃。
            self._generation += 1
            generation = self._generation
            cancel_event = threading.Event()
            self._cancel_event = cancel_event
            self._downloaded_path = None
            self._state = UpdateState(
                state="downloading",
                version=clean_target,
                platform=current_platform(),
            )

        threading.Thread(
            target=self._download_worker,
            args=(generation, cancel_event, clean_target),
            daemon=True,
        ).start()
        return self.get_status()

    def cancel_download(self) -> Dict[str, Any]:
        """取消正在进行的下载任务并复位为 idle。"""
        with self._lock:
            if self._state.state in {"downloading", "verifying"}:
                self._cancel_event.set()
                # 递增代号，让旧线程后续的任何状态写入都失效。
                self._generation += 1
                self._state = UpdateState(state="idle", platform=current_platform())
                self._downloaded_path = None
            return self._state.to_dict()

    def apply_update(self) -> Dict[str, Any]:
        """启动已校验通过的安装包执行更新。

        返回 ``{"accepted": True, "mode": "auto_restart" | "open_installer", "quitting": bool}``；
        没有就绪的安装包或启动失败时抛 ``UpdateError``。
        """
        with self._lock:
            if self._state.state != "ready" or not self._downloaded_path or not self._downloaded_path.is_file():
                raise UpdateError(ErrorCode.UPDATE_NOT_READY, "No verified installer is ready")
            installer_path = self._downloaded_path
            plat = current_platform()
            generation = self._generation
            self._state.state = "applying"
            self._state.error_code = None
            self._state.error_detail = None

        if plat == "windows":
            return self._apply_windows(installer_path, generation)
        if plat == "macos":
            return self._apply_macos(installer_path, generation)

        self._restore_ready(generation)
        raise UpdateError(ErrorCode.UPDATE_UNSUPPORTED, "Auto-install is not supported on this platform")

    # endregion

    # region 私有方法：状态写入

    def _updates_dir(self) -> Path:
        target = settings.DATA_DIR / "tmp" / "updates"
        target.mkdir(parents=True, exist_ok=True)
        return target

    def _update_if_current(self, generation: int, **fields: Any) -> bool:
        """仅当仍是同一代任务时写入状态字段；已被取消/替换则丢弃并返回 False。"""
        with self._lock:
            if generation != self._generation:
                return False
            for key, value in fields.items():
                setattr(self._state, key, value)
            return True

    def _set_error(
        self,
        generation: int,
        code: ErrorCode,
        detail: str,
        release_url: Optional[str] = None,
    ) -> None:
        fields: Dict[str, Any] = {
            "state": "error",
            "error_code": str(code),
            "error_detail": detail,
            "speed_bps": 0,
        }
        if release_url:
            fields["release_url"] = release_url
        self._update_if_current(generation, **fields)

    def _restore_ready(
        self,
        generation: int,
        code: Optional[ErrorCode] = None,
        detail: Optional[str] = None,
    ) -> None:
        """安装没有完成时回到 ready（安装包仍在），允许用户再次点击安装。"""
        self._update_if_current(
            generation,
            state="ready",
            error_code=str(code) if code else None,
            error_detail=detail,
        )

    # endregion

    # region 私有方法：下载与校验

    def _download_worker(
        self,
        generation: int,
        cancel_event: threading.Event,
        target_version: Optional[str],
    ) -> None:
        part_path: Optional[Path] = None
        release_url: Optional[str] = None
        try:
            release = _fetch_release(self._repo, preview=channel.PREVIEW, target_version=target_version)
            release_url = str(release.get("html_url", "")) or None
            # 不论是按 tag 指定还是取"最新"，都再校验一次通道与版本新旧，防止降级或跨通道安装。
            tag = validate_target_version(str(release.get("tag_name", "")))
            assets = list(release.get("assets") or [])

            asset = select_asset(assets)
            if not asset:
                self._set_error(generation, ErrorCode.UPDATE_ASSET_NOT_FOUND, "No installer asset for this platform", release_url)
                return

            checksum_asset = next(
                (a for a in assets if str(a.get("name", "")).upper() == "SHA256SUMS.TXT"),
                None,
            )
            if not checksum_asset:
                self._set_error(generation, ErrorCode.UPDATE_CHECKSUM_MISSING, "SHA256SUMS.txt is missing", release_url)
                return

            asset_name = Path(str(asset["name"])).name
            download_url = str(asset.get("browser_download_url", ""))
            checksum_url = str(checksum_asset.get("browser_download_url", ""))
            total_bytes = int(asset.get("size") or 0)

            if not _is_allowed_url(download_url) or not _is_allowed_url(checksum_url):
                self._set_error(generation, ErrorCode.UPDATE_UNTRUSTED_URL, "Untrusted asset URL", release_url)
                return

            if not self._update_if_current(
                generation,
                version=tag,
                asset_name=asset_name,
                total_bytes=total_bytes,
                release_url=release_url,
            ):
                return

            updates_dir = self._updates_dir()
            final_path = updates_dir / asset_name
            # 临时文件名带上代号：即使旧线程还在写，也不会与新下载争用同一文件。
            part_path = updates_dir / f"{asset_name}.{generation}.part"

            req = urllib.request.Request(download_url, headers={"User-Agent": _USER_AGENT})
            started_at = time.monotonic()
            downloaded = 0

            with _urlopen(req) as resp, open(part_path, "wb") as out:
                header_len = resp.headers.get("Content-Length")
                if header_len and header_len.isdigit():
                    total_bytes = int(header_len)
                    self._update_if_current(generation, total_bytes=total_bytes)

                while True:
                    if cancel_event.is_set():
                        return
                    chunk = resp.read(_CHUNK_SIZE)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    elapsed = max(time.monotonic() - started_at, 0.05)
                    percent = min(round(downloaded * 100.0 / total_bytes, 1), 100.0) if total_bytes > 0 else 0.0
                    if not self._update_if_current(
                        generation,
                        downloaded_bytes=downloaded,
                        percent=percent,
                        speed_bps=int(downloaded / elapsed),
                    ):
                        return

            if cancel_event.is_set():
                return

            # 进入校验阶段：拉取 SHA256SUMS.txt 并核对哈希。
            if not self._update_if_current(generation, state="verifying", percent=100.0, speed_bps=0):
                return

            sums = parse_sha256sums(_fetch_text(checksum_url))
            expected_hash = sums.get(asset_name)
            if not expected_hash:
                self._set_error(generation, ErrorCode.UPDATE_CHECKSUM_MISSING, f"{asset_name} not listed in SHA256SUMS.txt", release_url)
                return

            actual_hash = _sha256_file(part_path)
            if actual_hash != expected_hash:
                self._set_error(
                    generation,
                    ErrorCode.UPDATE_CHECKSUM_MISMATCH,
                    f"expected {expected_hash}, got {actual_hash}",
                    release_url,
                )
                return

            with self._lock:
                # 原子地确认仍是当前代，再落盘与切换状态，避免被取消后又"复活"成 ready。
                if generation != self._generation:
                    return
                if final_path.exists():
                    final_path.unlink(missing_ok=True)
                shutil.move(str(part_path), str(final_path))
                part_path = None
                self._downloaded_path = final_path
                self._state.state = "ready"
                self._state.sha256_verified = True
                self._state.error_code = None
                self._state.error_detail = None

            self._cleanup_stale_installers(keep=final_path)
        except UpdateError as exc:
            self._set_error(generation, exc.code, exc.detail, release_url)
        except urllib.error.URLError as exc:
            self._set_error(generation, ErrorCode.UPDATE_NETWORK_FAILED, str(exc.reason), release_url)
        except Exception as exc:  # noqa: BLE001
            self._set_error(generation, ErrorCode.UPDATE_DOWNLOAD_FAILED, repr(exc), release_url)
        finally:
            if part_path is not None and part_path.exists():
                part_path.unlink(missing_ok=True)

    def _cleanup_stale_installers(self, keep: Path) -> None:
        """删除更新目录里旧版本的安装包与旧代残留的 ``.part`` 临时文件（每个都上百 MB）。

        只在当前代下载成功后调用：此时不会有更新一代的下载在写文件，其余文件都可以删。
        """
        try:
            for item in self._updates_dir().iterdir():
                if item.is_file() and item != keep:
                    item.unlink(missing_ok=True)
        except OSError:
            pass

    # endregion

    # region 私有方法：安装

    def _apply_windows(self, installer_path: Path, generation: int) -> Dict[str, Any]:
        """以普通权限启动 Inno Setup 静默安装，并在后台等待其退出码。"""
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200) | getattr(
            subprocess, "DETACHED_PROCESS", 0x00000008
        )
        try:
            # 刻意不用 ShellExecute "runas"：从已提权进程启动的安装器无法回到原始用户，
            # [Run] 重启的新版程序就会以管理员（甚至另一个账号）身份运行。
            proc = subprocess.Popen(
                [str(installer_path), *_INNO_SILENT_ARGS],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=flags,
            )
        except OSError as exc:
            self._restore_ready(generation, ErrorCode.UPDATE_LAUNCH_FAILED, repr(exc))
            raise UpdateError(ErrorCode.UPDATE_LAUNCH_FAILED, repr(exc)) from exc

        threading.Thread(
            target=self._watch_installer,
            args=(proc, generation),
            daemon=True,
        ).start()
        return {"accepted": True, "mode": "auto_restart", "quitting": False}

    def _watch_installer(self, proc: "subprocess.Popen[bytes]", generation: int) -> None:
        """等待安装器退出。

        安装成功时安装器会先结束本进程（PrepareToInstall 的 taskkill），本线程随之消失；
        能走到这里说明安装器退出时本进程还活着，即安装没有完成（取消了 UAC、安装失败等）。
        """
        try:
            code = proc.wait()
        except Exception as exc:  # noqa: BLE001
            self._restore_ready(generation, ErrorCode.UPDATE_INSTALL_NOT_COMPLETED, repr(exc))
            return
        if code == 0:
            # 理论上不会发生（成功安装会结束本进程）；恢复 ready 让用户可以重试。
            self._restore_ready(generation)
        else:
            self._restore_ready(generation, ErrorCode.UPDATE_INSTALL_NOT_COMPLETED, f"installer exit code {code}")

    def _apply_macos(self, installer_path: Path, generation: int) -> Dict[str, Any]:
        """打开 DMG，然后退出本程序，让用户把新版拖入"应用程序"覆盖。"""
        try:
            subprocess.Popen(
                ["open", str(installer_path)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            self._restore_ready(generation, ErrorCode.UPDATE_LAUNCH_FAILED, repr(exc))
            raise UpdateError(ErrorCode.UPDATE_LAUNCH_FAILED, repr(exc)) from exc

        # 状态回到 ready：若用户没有覆盖安装就重新打开了旧版，仍可再次打开安装包。
        self._restore_ready(generation)
        handler = _quit_handler
        if handler is not None:
            timer = threading.Timer(_MAC_QUIT_DELAY_SECONDS, handler)
            timer.daemon = True
            timer.start()
        return {"accepted": True, "mode": "open_installer", "quitting": handler is not None}

    # endregion


updater = DesktopUpdater()
