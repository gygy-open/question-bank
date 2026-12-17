"""桌面端自动更新服务单元测试。

覆盖：资产匹配、SHA-256 校验、通道/降级防护、测试版只取预发布版本、
取消后旧下载线程不能覆盖新状态、Windows 以普通权限启动安装器并按退出码恢复、
macOS 打开安装包后退出应用，以及 API 的本机访问与活跃导入任务拦截。
"""
from __future__ import annotations

import hashlib
import io
import time
from pathlib import Path
from typing import Any, Dict, List

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.api_errors import ErrorCode
from app.core.config import settings
from app.core.security import get_password_hash
from app.models.import_task import ImportTask, ImportTaskStatus
from app.models.user import User
from app.services import desktop_updater

_RELEASE_BASE = "https://github.com/gygy-open/question-bank/releases/download"


@pytest.fixture(autouse=True)
def _stable_channel(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """默认固定为正式版 1.0.0，数据目录指向临时目录。

    先导入 app.main：它在导入时按 DATA_DIR 挂载静态目录，必须在改 DATA_DIR 之前完成初始化。
    """
    import app.main  # noqa: F401

    monkeypatch.setattr(desktop_updater, "__version__", "1.0.0")
    monkeypatch.setattr(desktop_updater.channel, "PREVIEW", False)
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)


def _release(tag: str, installer: str) -> Dict[str, Any]:
    """构造一个含 Windows 安装包与 SHA256SUMS.txt 的 GitHub Release 元数据。"""
    return {
        "tag_name": tag,
        "html_url": f"https://github.com/gygy-open/question-bank/releases/tag/{tag}",
        "assets": [
            {"name": installer, "size": 0, "browser_download_url": f"{_RELEASE_BASE}/{tag}/{installer}"},
            {"name": "SHA256SUMS.txt", "size": 100, "browser_download_url": f"{_RELEASE_BASE}/{tag}/SHA256SUMS.txt"},
        ],
    }


def _fake_download(monkeypatch: pytest.MonkeyPatch, tag: str, payload: bytes, digest: str) -> str:
    """把 GitHub 请求与下载流替换为内存数据，返回安装包文件名。"""
    installer = f"QuestionBank-Setup-{tag.lstrip('v')}.exe"
    monkeypatch.setattr(desktop_updater, "current_platform", lambda: "windows")
    monkeypatch.setattr(desktop_updater, "_fetch_release", lambda *_a, **_kw: _release(tag, installer))
    monkeypatch.setattr(desktop_updater, "_fetch_text", lambda _url: f"{digest}  {installer}\n")

    class _FakeResp(io.BytesIO):
        headers = {"Content-Length": str(len(payload))}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.close()

    monkeypatch.setattr(desktop_updater.urllib.request, "urlopen", lambda *_a, **_kw: _FakeResp(payload))
    return installer


def _wait_terminal(upd: desktop_updater.DesktopUpdater, timeout: float = 5.0) -> Dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = upd.get_status()
        if st["state"] in {"ready", "error", "idle"}:
            return st
        time.sleep(0.02)
    return upd.get_status()


def _ready_updater(monkeypatch: pytest.MonkeyPatch) -> desktop_updater.DesktopUpdater:
    """下载并校验通过一个 2.0.0 安装包，返回处于 ready 状态的更新器。"""
    payload = b"installer" * 50
    _fake_download(monkeypatch, "v2.0.0", payload, hashlib.sha256(payload).hexdigest())
    upd = desktop_updater.DesktopUpdater()
    upd.start_download("2.0.0")
    assert _wait_terminal(upd)["state"] == "ready"
    return upd


# region 纯函数


def test_select_asset_matches_windows_and_macos_architectures() -> None:
    """按操作系统与 CPU 架构精准匹配对应的桌面安装包（DMG 命名见 deploy/macos/package.sh）。"""
    assets = [
        {"name": "QuestionBank-Setup-1.6.0.exe"},
        {"name": "QuestionBank-1.6.0-macos-arm64.dmg"},
        {"name": "QuestionBank-1.6.0-macos-x86_64.dmg"},
        {"name": "SHA256SUMS.txt"},
    ]
    assert desktop_updater.select_asset(assets, platform_name="windows")["name"] == "QuestionBank-Setup-1.6.0.exe"
    assert desktop_updater.select_asset(assets, platform_name="macos", machine="arm64")["name"].endswith("arm64.dmg")
    assert desktop_updater.select_asset(assets, platform_name="macos", machine="x86_64")["name"].endswith("x86_64.dmg")
    assert desktop_updater.select_asset(assets, platform_name="unsupported") is None


def test_parse_sha256sums_handles_standard_and_binary_formats() -> None:
    """解析标准 sha256sum 输出（含双空格、星号与注释行）。"""
    h1, h2 = "a" * 64, "B" * 64
    content = f"# comment\n{h1}  QuestionBank-Setup-1.6.0.exe\n{h2} *dir/QB-arm64.dmg\ninvalid-line\n"
    assert desktop_updater.parse_sha256sums(content) == {
        "QuestionBank-Setup-1.6.0.exe": h1,
        "QB-arm64.dmg": h2.lower(),
    }


def test_is_newer_version_follows_semver_rules() -> None:
    """版本号比较与前端一致：正式版高于同号预发布版，预发布数字段按数值比较。"""
    assert desktop_updater.is_newer_version("1.6.0", "1.5.9") is True
    assert desktop_updater.is_newer_version("1.5.0", "1.5.0-beta.2") is True
    assert desktop_updater.is_newer_version("1.5.0-beta.10", "1.5.0-beta.2") is True
    assert desktop_updater.is_newer_version("1.5.0-beta.1", "1.5.0") is False
    assert desktop_updater.is_newer_version("1.5.0", "1.5.0") is False


def test_is_allowed_url_only_allows_github_release_hosts() -> None:
    """只放行 GitHub 固定域名的 HTTPS 地址；raw.githubusercontent.com 等任意托管域名不放行。"""
    assert desktop_updater._is_allowed_url(f"{_RELEASE_BASE}/v1.0.0/a.exe")
    assert desktop_updater._is_allowed_url("https://objects.githubusercontent.com/some/file")
    assert not desktop_updater._is_allowed_url("http://github.com/gygy-open/question-bank/a.exe")
    assert not desktop_updater._is_allowed_url("https://raw.githubusercontent.com/someone/repo/main/a.exe")
    assert not desktop_updater._is_allowed_url("https://evil.example.com/a.exe")


@pytest.mark.parametrize(
    ("version", "preview", "code"),
    [
        ("0.9.0", False, ErrorCode.UPDATE_NOT_NEWER),  # 降级
        ("1.0.0", False, ErrorCode.UPDATE_NOT_NEWER),  # 同版本
        ("2.0.0-beta.1", False, ErrorCode.UPDATE_INVALID_TARGET),  # 正式版不能装测试版
        ("2.0.0", True, ErrorCode.UPDATE_INVALID_TARGET),  # 测试版不能装正式版
    ],
)
def test_validate_target_version_rejects_downgrade_and_cross_channel(
    version: str, preview: bool, code: ErrorCode
) -> None:
    with pytest.raises(desktop_updater.UpdateError) as exc:
        desktop_updater.validate_target_version(version, current="1.0.0", preview=preview)
    assert exc.value.code == code


def test_validate_target_version_accepts_newer_same_channel() -> None:
    assert desktop_updater.validate_target_version("v2.0.0", current="1.0.0", preview=False) == "2.0.0"
    assert desktop_updater.validate_target_version("1.0.0-beta.3", current="1.0.0-beta.2", preview=True) == "1.0.0-beta.3"


def test_fetch_release_for_preview_skips_stable_and_draft_releases(monkeypatch: pytest.MonkeyPatch) -> None:
    """测试版只取最新的非草稿预发布版本，即便列表最前面是正式版。"""
    releases = [
        {"tag_name": "v1.7.0-alpha.1", "draft": True},
        {"tag_name": "v1.6.0", "draft": False},
        {"tag_name": "v1.6.0-beta.3", "draft": False},
    ]
    monkeypatch.setattr(desktop_updater, "_fetch_json", lambda _url: releases)
    assert desktop_updater._fetch_release("x/y", preview=True)["tag_name"] == "v1.6.0-beta.3"


# endregion


# region 下载与校验


def test_download_verifies_sha256_and_reaches_ready(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """完整下载且 SHA-256 校验通过后进入 ready，落盘文件完整，旧安装包被清理。"""
    payload = b"fake-installer-binary-content" * 100
    updates_dir = tmp_path / "tmp" / "updates"
    updates_dir.mkdir(parents=True)
    (updates_dir / "QuestionBank-Setup-1.5.0.exe").write_bytes(b"old")
    (updates_dir / "QuestionBank-Setup-1.9.0.exe.3.part").write_bytes(b"stale")

    installer = _fake_download(monkeypatch, "v2.0.0", payload, hashlib.sha256(payload).hexdigest())
    upd = desktop_updater.DesktopUpdater()
    upd.start_download("2.0.0")
    st = _wait_terminal(upd)

    assert st["state"] == "ready"
    assert st["version"] == "2.0.0"
    assert st["sha256_verified"] is True
    assert sorted(p.name for p in updates_dir.iterdir()) == [installer]
    assert (updates_dir / installer).read_bytes() == payload


def test_download_rejects_corrupted_sha256_and_cleans_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SHA-256 不匹配时进入 error（带错误码），删除临时文件，绝不进入 ready。"""
    _fake_download(monkeypatch, "v2.0.1", b"corrupted-installer", "0" * 64)
    upd = desktop_updater.DesktopUpdater()
    upd.start_download("2.0.1")
    st = _wait_terminal(upd)

    assert st["state"] == "error"
    assert st["error_code"] == ErrorCode.UPDATE_CHECKSUM_MISMATCH
    assert st["sha256_verified"] is False
    assert list((tmp_path / "tmp" / "updates").iterdir()) == []


def test_download_rejects_latest_release_from_other_channel(monkeypatch: pytest.MonkeyPatch) -> None:
    """即使 GitHub 返回了另一个通道或更旧的版本，后台下载也必须拒绝。"""
    _fake_download(monkeypatch, "v2.0.0-beta.1", b"x", "0" * 64)
    upd = desktop_updater.DesktopUpdater()
    upd.start_download()
    st = _wait_terminal(upd)

    assert st["state"] == "error"
    assert st["error_code"] == ErrorCode.UPDATE_INVALID_TARGET


def test_stale_generation_cannot_overwrite_new_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """取消后再次下载：旧一代线程写入的错误/进度必须被丢弃，不能覆盖新任务的状态。"""
    upd = _ready_updater(monkeypatch)
    old_generation = upd._generation

    # 模拟"新一代"开始（取消并重新开始会递增代号）。
    with upd._lock:
        upd._generation += 1
        upd._state.state = "downloading"

    upd._set_error(old_generation, ErrorCode.UPDATE_NETWORK_FAILED, "late failure from old thread")
    assert upd._update_if_current(old_generation, percent=99.0) is False

    st = upd.get_status()
    assert st["state"] == "downloading"
    assert st["error_code"] is None


# endregion


# region 安装


class _FakeProc:
    def __init__(self, code: int) -> None:
        self._code = code

    def wait(self) -> int:
        return self._code


def test_windows_apply_launches_installer_unelevated_and_recovers_on_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Windows：以普通权限直接启动安装器（不走 runas），安装器非 0 退出时恢复为 ready 并带错误码。"""
    upd = _ready_updater(monkeypatch)
    launched: List[List[str]] = []

    def _fake_popen(cmd, **_kwargs):
        launched.append(list(cmd))
        return _FakeProc(2)  # 例如用户取消了 UAC

    monkeypatch.setattr(desktop_updater.subprocess, "Popen", _fake_popen)

    result = upd.apply_update()
    assert result == {"accepted": True, "mode": "auto_restart", "quitting": False}
    assert launched[0][1:] == ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
    assert launched[0][0].endswith("QuestionBank-Setup-2.0.0.exe")

    st = _wait_terminal(upd)
    assert st["state"] == "ready"
    assert st["error_code"] == ErrorCode.UPDATE_INSTALL_NOT_COMPLETED

    # 恢复后可以再次点击安装。
    assert upd.apply_update()["accepted"] is True


def test_macos_apply_opens_dmg_and_quits_app(monkeypatch: pytest.MonkeyPatch) -> None:
    """macOS：打开 DMG 后触发应用退出（运行中的 .app 无法被 Finder 覆盖）。"""
    upd = _ready_updater(monkeypatch)
    monkeypatch.setattr(desktop_updater, "current_platform", lambda: "macos")
    monkeypatch.setattr(desktop_updater, "_MAC_QUIT_DELAY_SECONDS", 0)
    opened: List[List[str]] = []
    monkeypatch.setattr(desktop_updater.subprocess, "Popen", lambda cmd, **_kw: opened.append(list(cmd)))

    quit_called: List[bool] = []
    monkeypatch.setattr(desktop_updater, "_quit_handler", lambda: quit_called.append(True))

    result = upd.apply_update()
    assert result == {"accepted": True, "mode": "open_installer", "quitting": True}
    assert opened[0][0] == "open"

    deadline = time.time() + 2
    while not quit_called and time.time() < deadline:
        time.sleep(0.01)
    assert quit_called == [True]


def test_apply_without_ready_installer_raises_not_ready() -> None:
    with pytest.raises(desktop_updater.UpdateError) as exc:
        desktop_updater.DesktopUpdater().apply_update()
    assert exc.value.code == ErrorCode.UPDATE_NOT_READY


# endregion


# region API


async def _admin_headers(client, db_session) -> Dict[str, str]:
    admin = User(
        username="updater_admin",
        full_name="Updater Admin",
        hashed_password=get_password_hash("password"),
        is_active=True,
        is_superuser=True,
    )
    db_session.add(admin)
    await db_session.commit()
    resp = await client.post(
        "/api/v1/login/access-token",
        data={"username": "updater_admin", "password": "password"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.mark.asyncio
async def test_update_endpoints_enforce_loopback_and_active_import_guard(
    client, db_session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """拒绝局域网请求；有活跃导入任务时 apply 返回 409 与任务数。"""
    from app.main import app

    admin_headers = await _admin_headers(client, db_session)
    monkeypatch.setattr(desktop_updater, "is_supported", lambda: True)

    lan_transport = ASGITransport(app=app, client=("192.168.1.50", 51000))
    async with AsyncClient(transport=lan_transport, base_url="http://test") as lan_client:
        v_resp = await lan_client.get("/api/v1/system/version")
        assert v_resp.status_code == 200
        assert v_resp.json()["desktop_updater_supported"] is False

        st_resp = await lan_client.get("/api/v1/system/update/status", headers=admin_headers)
        assert st_resp.status_code == 403
        assert st_resp.json()["code"] == ErrorCode.UPDATE_LOCAL_ONLY

    local_v = await client.get("/api/v1/system/version")
    assert local_v.json()["desktop_updater_supported"] is True
    assert local_v.json()["channel"] == "stable"

    db_session.add(
        ImportTask(
            file_path="tmp/test.pdf",
            original_filename="test.pdf",
            file_type="pdf",
            status=ImportTaskStatus.PROCESSING,
        )
    )
    await db_session.commit()

    apply_resp = await client.post("/api/v1/system/update/apply", json={"force": False}, headers=admin_headers)
    assert apply_resp.status_code == 409
    assert apply_resp.json()["code"] == ErrorCode.UPDATE_ACTIVE_IMPORT_TASKS
    assert apply_resp.json()["params"] == {"count": 1}


@pytest.mark.asyncio
async def test_download_endpoint_rejects_downgrade(client, db_session, monkeypatch: pytest.MonkeyPatch) -> None:
    """前端传入的目标版本不新于当前版本时返回 400 与错误码，不会开始下载。"""
    admin_headers = await _admin_headers(client, db_session)
    monkeypatch.setattr(desktop_updater, "is_supported", lambda: True)

    resp = await client.post("/api/v1/system/update/download", json={"version": "0.9.0"}, headers=admin_headers)
    assert resp.status_code == 400
    assert resp.json()["code"] == ErrorCode.UPDATE_NOT_NEWER
    assert desktop_updater.updater.get_status()["state"] == "idle"


# endregion
