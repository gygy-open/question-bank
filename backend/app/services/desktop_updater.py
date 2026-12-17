"""桌面端自动下载、SHA-256 校验与一键安装更新服务。

安全与行为边界：
* 仅在打包后的桌面客户端（``sys.frozen``）且为 Windows / macOS 平台时启用；
* 由 API 层强制限制仅本机回环地址（``127.0.0.1`` / ``::1``）且为超级管理员才可调用；
* 下载源仅允许 GitHub Releases HTTPS 域名，下载完成后必须通过 Release 附带的
  ``SHA256SUMS.txt`` 校验，校验不通过立即删除临时文件，绝不执行未校验安装包；
* Windows 通过 Inno Setup ``/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-`` 静默覆盖安装并自动重启；
  macOS 自动打开校验通过的 ``.dmg`` 镜像供用户拖入覆盖。
"""
from __future__ import annotations

import hashlib
import json
import platform
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from app import channel
from app._version import __version__
from app.core.config import settings

GITHUB_REPO = "gygy-open/question-bank"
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
    error: Optional[str] = None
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
    host = parsed.hostname.lower()
    return host in _ALLOWED_DOWNLOAD_HOSTS or host.endswith(".githubusercontent.com")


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


def _fetch_json(url: str) -> Any:
    if not _is_allowed_url(url):
        raise ValueError(f"Disallowed update URL: {url}")
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": _USER_AGENT,
        },
    )
    with urllib.request.urlopen(req, timeout=_HTTP_TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _fetch_text(url: str) -> str:
    if not _is_allowed_url(url):
        raise ValueError(f"Disallowed checksum URL: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=_HTTP_TIMEOUT) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _fetch_release(repo: str, *, include_prerelease: bool, target_version: Optional[str] = None) -> Dict[str, Any]:
    """获取目标 Release 元数据；正式版走 latest，测试版或指定版本从列表/tag 中获取。"""
    if target_version:
        tag = target_version if target_version.startswith("v") else f"v{target_version}"
        return _fetch_json(f"https://api.github.com/repos/{repo}/releases/tags/{tag}")
    if not include_prerelease:
        return _fetch_json(f"https://api.github.com/repos/{repo}/releases/latest")
    releases = _fetch_json(f"https://api.github.com/repos/{repo}/releases")
    for rel in releases:
        if not rel.get("draft"):
            return rel
    raise RuntimeError("No published release found")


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
            diff = -1
        elif pb.isdigit():
            diff = 1
        else:
            diff = -1 if pa < pb else (1 if pa > pb else 0)
        if diff != 0:
            return diff > 0
    return False


def check_latest_release(repo: str = GITHUB_REPO, current_version: str = __version__) -> Optional[Dict[str, Any]]:
    """静默检查 GitHub 最新 Release（供托盘后台定时轮询使用），网络异常时返回 None。"""
    try:
        release = _fetch_release(repo, include_prerelease=channel.PREVIEW)
    except Exception:  # noqa: BLE001
        return None
    tag = str(release.get("tag_name", "")).lstrip("v")
    if not tag:
        return None
    return {
        "version": tag,
        "release_url": str(release.get("html_url", "")),
        "has_update": is_newer_version(tag, current_version),
    }


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK_SIZE), b""):
            hasher.update(chunk)
    return hasher.hexdigest().lower()


class DesktopUpdater:
    """线程安全的桌面更新状态机（单例使用）。"""

    def __init__(self, repo: str = GITHUB_REPO) -> None:
        self._repo = repo
        self._lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._state = UpdateState(platform=current_platform())
        self._downloaded_path: Optional[Path] = None
        self._worker: Optional[threading.Thread] = None

    def _updates_dir(self) -> Path:
        target = settings.DATA_DIR / "tmp" / "updates"
        target.mkdir(parents=True, exist_ok=True)
        return target

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            self._state.platform = current_platform()
            return self._state.to_dict()

    def start_download(self, target_version: Optional[str] = None) -> Dict[str, Any]:
        """启动后台下载任务；若已在下载中则直接返回当前状态。"""
        with self._lock:
            if self._state.state in {"downloading", "verifying", "applying"}:
                return self._state.to_dict()
            # 若目标版本已下载且文件完好，直接复用，避免重复消耗流量。
            clean_target = target_version.lstrip("v") if target_version else None
            if (
                self._state.state == "ready"
                and self._downloaded_path is not None
                and self._downloaded_path.is_file()
                and (clean_target is None or self._state.version == clean_target)
            ):
                return self._state.to_dict()

            self._cancel_event.clear()
            self._downloaded_path = None
            self._state = UpdateState(
                state="downloading",
                version=clean_target,
                platform=current_platform(),
            )

        thread = threading.Thread(
            target=self._download_worker,
            args=(target_version,),
            daemon=True,
        )
        self._worker = thread
        thread.start()
        return self.get_status()

    def cancel_download(self) -> Dict[str, Any]:
        """取消正在进行的下载任务并复位为 idle。"""
        self._cancel_event.set()
        with self._lock:
            if self._state.state in {"downloading", "verifying"}:
                self._state = UpdateState(state="idle", platform=current_platform())
                self._downloaded_path = None
            return self._state.to_dict()

    def _set_error(self, message: str, release_url: Optional[str] = None) -> None:
        with self._lock:
            self._state.state = "error"
            self._state.error = message
            self._state.speed_bps = 0
            if release_url:
                self._state.release_url = release_url

    def _download_worker(self, target_version: Optional[str]) -> None:
        part_path: Optional[Path] = None
        release_url: Optional[str] = None
        try:
            release = _fetch_release(
                self._repo,
                include_prerelease=channel.PREVIEW,
                target_version=target_version,
            )
            tag = str(release.get("tag_name", "")).lstrip("v")
            release_url = str(release.get("html_url", "")) or None
            assets = list(release.get("assets") or [])

            asset = select_asset(assets)
            if not asset:
                self._set_error("当前系统未找到匹配的安装包，请前往发布页手动下载。", release_url)
                return

            checksum_asset = next(
                (a for a in assets if str(a.get("name", "")).upper() == "SHA256SUMS.TXT"),
                None,
            )
            if not checksum_asset:
                self._set_error("该版本缺少 SHA-256 校验文件，为保障安全请前往发布页手动下载。", release_url)
                return

            asset_name = Path(str(asset["name"])).name
            download_url = str(asset.get("browser_download_url", ""))
            checksum_url = str(checksum_asset.get("browser_download_url", ""))
            total_bytes = int(asset.get("size") or 0)

            if not _is_allowed_url(download_url) or not _is_allowed_url(checksum_url):
                self._set_error("更新包下载地址不受信任，已中止下载。", release_url)
                return

            with self._lock:
                self._state.version = tag
                self._state.asset_name = asset_name
                self._state.total_bytes = total_bytes
                self._state.release_url = release_url

            # 清理历史遗留的旧版本安装包，节省磁盘空间。
            updates_dir = self._updates_dir()
            final_path = updates_dir / asset_name
            part_path = updates_dir / f"{asset_name}.part"
            if part_path.exists():
                part_path.unlink(missing_ok=True)

            req = urllib.request.Request(download_url, headers={"User-Agent": _USER_AGENT})
            started_at = time.monotonic()
            downloaded = 0

            with urllib.request.urlopen(req, timeout=_HTTP_TIMEOUT) as resp, open(part_path, "wb") as out:
                header_len = resp.headers.get("Content-Length")
                if header_len and header_len.isdigit():
                    total_bytes = int(header_len)
                    with self._lock:
                        self._state.total_bytes = total_bytes

                while True:
                    if self._cancel_event.is_set():
                        return
                    chunk = resp.read(_CHUNK_SIZE)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    elapsed = max(time.monotonic() - started_at, 0.05)
                    percent = min(round(downloaded * 100.0 / total_bytes, 1), 100.0) if total_bytes > 0 else 0.0
                    with self._lock:
                        self._state.downloaded_bytes = downloaded
                        self._state.percent = percent
                        self._state.speed_bps = int(downloaded / elapsed)

            if self._cancel_event.is_set():
                return

            # 进入校验阶段：拉取 SHA256SUMS.txt 并逐字节核对哈希。
            with self._lock:
                self._state.state = "verifying"
                self._state.percent = 100.0
                self._state.speed_bps = 0

            sums = parse_sha256sums(_fetch_text(checksum_url))
            expected_hash = sums.get(asset_name)
            if not expected_hash:
                self._set_error("校验清单中未包含该安装包，已中止安装。", release_url)
                return

            actual_hash = _sha256_file(part_path)
            if actual_hash != expected_hash:
                self._set_error("安装包校验失败（文件可能已损坏），请重试下载。", release_url)
                return

            if final_path.exists():
                final_path.unlink(missing_ok=True)
            shutil.move(str(part_path), str(final_path))
            part_path = None

            with self._lock:
                self._downloaded_path = final_path
                self._state.state = "ready"
                self._state.sha256_verified = True
                self._state.error = None
        except urllib.error.URLError as exc:
            self._set_error(f"网络连接失败，请检查网络后重试：{exc.reason}", release_url)
        except Exception as exc:  # noqa: BLE001
            self._set_error(f"下载更新失败：{exc}", release_url)
        finally:
            if part_path is not None and part_path.exists():
                part_path.unlink(missing_ok=True)

    def apply_update(self) -> Dict[str, Any]:
        """拉起已校验通过的安装包执行更新。"""
        with self._lock:
            if self._state.state != "ready" or not self._downloaded_path or not self._downloaded_path.is_file():
                raise RuntimeError("没有已就绪的更新包可供安装")
            installer_path = self._downloaded_path
            plat = current_platform()
            self._state.state = "applying"

        if plat == "windows":
            try:
                import ctypes

                # /VERYSILENT 静默覆盖安装；安装器的 [Run] 会在结束后以 --silent 重启新版服务。
                params = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-"
                ret = ctypes.windll.shell32.ShellExecuteW(
                    None, "runas", str(installer_path), params, None, 1
                )
                if ret <= 32:
                    # 用户在 UAC 弹窗点击了“否”或系统拒绝提权：恢复 ready 状态，不打断当前运行。
                    with self._lock:
                        self._state.state = "ready"
                    return {"accepted": False, "cancelled": True, "mode": "auto_restart"}
                return {"accepted": True, "cancelled": False, "mode": "auto_restart"}
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self._state.state = "ready"
                raise RuntimeError(f"无法启动安装程序：{exc}") from exc

        if plat == "macos":
            try:
                subprocess.Popen(
                    ["open", str(installer_path)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                # macOS 打开 DMG 后由用户拖入覆盖，将状态恢复为 ready 方便再次打开。
                with self._lock:
                    self._state.state = "ready"
                return {"accepted": True, "cancelled": False, "mode": "open_installer"}
            except OSError as exc:
                with self._lock:
                    self._state.state = "ready"
                raise RuntimeError(f"无法打开安装包：{exc}") from exc

        with self._lock:
            self._state.state = "ready"
        raise RuntimeError("当前平台不支持自动安装更新")


updater = DesktopUpdater()
