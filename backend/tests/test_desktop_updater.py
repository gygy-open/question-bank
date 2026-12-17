"""桌面端自动更新服务单元测试：资产匹配、SHA-256 校验、安全边界与活动导入任务拦截。"""
from __future__ import annotations

import hashlib
import io
import time
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.security import get_password_hash
from app.models.import_task import ImportTask, ImportTaskStatus
from app.models.user import User
from app.services import desktop_updater


def test_select_asset_matches_windows_and_macos_architectures() -> None:
    """按操作系统与 CPU 架构精准匹配对应的桌面安装包。"""
    assets = [
        {"name": "QuestionBank-Setup-1.6.0.exe", "browser_download_url": "https://github.com/a.exe"},
        {"name": "QuestionBank-1.6.0-arm64.dmg", "browser_download_url": "https://github.com/arm.dmg"},
        {"name": "QuestionBank-1.6.0-x86_64.dmg", "browser_download_url": "https://github.com/x64.dmg"},
        {"name": "SHA256SUMS.txt", "browser_download_url": "https://github.com/SHA256SUMS.txt"},
    ]

    assert desktop_updater.select_asset(assets, platform_name="windows")["name"] == "QuestionBank-Setup-1.6.0.exe"
    assert desktop_updater.select_asset(assets, platform_name="macos", machine="arm64")["name"] == "QuestionBank-1.6.0-arm64.dmg"
    assert desktop_updater.select_asset(assets, platform_name="macos", machine="x86_64")["name"] == "QuestionBank-1.6.0-x86_64.dmg"
    assert desktop_updater.select_asset(assets, platform_name="unsupported") is None


def test_parse_sha256sums_handles_standard_and_binary_formats() -> None:
    """解析标准 sha256sum 输出（含双空格、星号与注释行）。"""
    h1 = "a" * 64
    h2 = "B" * 64
    content = f"""
    # comment line
    {h1}  QuestionBank-Setup-1.6.0.exe
    {h2} *dir/QuestionBank-1.6.0-arm64.dmg
    invalid-line
    """
    parsed = desktop_updater.parse_sha256sums(content)
    assert parsed == {
        "QuestionBank-Setup-1.6.0.exe": h1,
        "QuestionBank-1.6.0-arm64.dmg": h2.lower(),
    }


def test_is_newer_version_follows_semver_rules() -> None:
    """版本号比较应与前端一致：支持主版本、预发布版本比较且正式版高于同号预发布版。"""
    assert desktop_updater.is_newer_version("1.6.0", "1.5.9") is True
    assert desktop_updater.is_newer_version("1.5.0", "1.5.0-beta.2") is True
    assert desktop_updater.is_newer_version("1.5.0-beta.10", "1.5.0-beta.2") is True
    assert desktop_updater.is_newer_version("1.5.0-beta.1", "1.5.0") is False
    assert desktop_updater.is_newer_version("1.5.0", "1.5.0") is False


def test_is_allowed_url_restricts_to_github_https() -> None:
    """仅放行 GitHub HTTPS 域名，拦截 HTTP 与非受信任域名。"""
    assert desktop_updater._is_allowed_url("https://github.com/gygy-open/question-bank/releases/download/v1.0.0/a.exe")
    assert desktop_updater._is_allowed_url("https://objects.githubusercontent.com/some/file")
    assert not desktop_updater._is_allowed_url("http://github.com/gygy-open/question-bank/a.exe")
    assert not desktop_updater._is_allowed_url("https://evil.example.com/a.exe")


def _wait_terminal(upd: desktop_updater.DesktopUpdater, timeout: float = 5.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = upd.get_status()
        if st["state"] in {"ready", "error", "idle"}:
            return st
        time.sleep(0.02)
    return upd.get_status()


def test_download_verifies_sha256_and_reaches_ready(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟完整下载与 SHA-256 校验通过后，状态应切换为 ready 且落盘文件完整。"""
    payload = b"fake-installer-binary-content" * 100
    digest = hashlib.sha256(payload).hexdigest()

    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    monkeypatch.setattr(desktop_updater, "current_platform", lambda: "windows")
    monkeypatch.setattr(
        desktop_updater,
        "_fetch_release",
        lambda *_a, **_kw: {
            "tag_name": "v2.0.0",
            "html_url": "https://github.com/gygy-open/question-bank/releases/tag/v2.0.0",
            "assets": [
                {
                    "name": "QuestionBank-Setup-2.0.0.exe",
                    "size": len(payload),
                    "browser_download_url": "https://github.com/gygy-open/question-bank/releases/download/v2.0.0/QuestionBank-Setup-2.0.0.exe",
                },
                {
                    "name": "SHA256SUMS.txt",
                    "size": 100,
                    "browser_download_url": "https://github.com/gygy-open/question-bank/releases/download/v2.0.0/SHA256SUMS.txt",
                },
            ],
        },
    )
    monkeypatch.setattr(desktop_updater, "_fetch_text", lambda _url: f"{digest}  QuestionBank-Setup-2.0.0.exe\n")

    class _FakeResp(io.BytesIO):
        headers = {"Content-Length": str(len(payload))}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.close()

    monkeypatch.setattr(desktop_updater.urllib.request, "urlopen", lambda *_a, **_kw: _FakeResp(payload))

    upd = desktop_updater.DesktopUpdater()
    upd.start_download("2.0.0")
    st = _wait_terminal(upd)

    assert st["state"] == "ready"
    assert st["version"] == "2.0.0"
    assert st["sha256_verified"] is True
    assert (tmp_path / "tmp" / "updates" / "QuestionBank-Setup-2.0.0.exe").read_bytes() == payload


def test_download_rejects_corrupted_sha256_and_cleans_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SHA-256 不匹配时必须报错并删除临时文件，绝不进入 ready 状态。"""
    payload = b"corrupted-installer"
    wrong_digest = "0" * 64

    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    monkeypatch.setattr(desktop_updater, "current_platform", lambda: "windows")
    monkeypatch.setattr(
        desktop_updater,
        "_fetch_release",
        lambda *_a, **_kw: {
            "tag_name": "v2.0.1",
            "html_url": "https://github.com/gygy-open/question-bank/releases/tag/v2.0.1",
            "assets": [
                {
                    "name": "QuestionBank-Setup-2.0.1.exe",
                    "size": len(payload),
                    "browser_download_url": "https://github.com/gygy-open/question-bank/releases/download/v2.0.1/QuestionBank-Setup-2.0.1.exe",
                },
                {
                    "name": "SHA256SUMS.txt",
                    "size": 100,
                    "browser_download_url": "https://github.com/gygy-open/question-bank/releases/download/v2.0.1/SHA256SUMS.txt",
                },
            ],
        },
    )
    monkeypatch.setattr(desktop_updater, "_fetch_text", lambda _url: f"{wrong_digest}  QuestionBank-Setup-2.0.1.exe\n")

    class _FakeResp(io.BytesIO):
        headers = {"Content-Length": str(len(payload))}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.close()

    monkeypatch.setattr(desktop_updater.urllib.request, "urlopen", lambda *_a, **_kw: _FakeResp(payload))

    upd = desktop_updater.DesktopUpdater()
    upd.start_download("2.0.1")
    st = _wait_terminal(upd)

    assert st["state"] == "error"
    assert st["sha256_verified"] is False
    assert not (tmp_path / "tmp" / "updates" / "QuestionBank-Setup-2.0.1.exe").exists()
    assert not (tmp_path / "tmp" / "updates" / "QuestionBank-Setup-2.0.1.exe.part").exists()


@pytest.mark.asyncio
async def test_update_endpoints_enforce_loopback_and_active_import_guard(
    client, db_session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """API 必须拒绝局域网非回环请求，并在有活跃导入任务时返回 409 提醒。"""
    from app.main import app

    admin = User(
        username="updater_admin",
        full_name="Updater Admin",
        hashed_password=get_password_hash("password"),
        is_active=True,
        is_superuser=True,
    )
    db_session.add(admin)
    await db_session.commit()
    login_resp = await client.post(
        "/api/v1/login/access-token",
        data={"username": "updater_admin", "password": "password"},
    )
    assert login_resp.status_code == 200
    admin_headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    monkeypatch.setattr(desktop_updater, "is_supported", lambda: True)

    # 非回环（局域网同事）访问 /version 应返回 desktop_updater_supported=False，访问 /update/status 返回 403。
    lan_transport = ASGITransport(app=app, client=("192.168.1.50", 51000))
    async with AsyncClient(transport=lan_transport, base_url="http://test") as lan_client:
        v_resp = await lan_client.get("/api/v1/system/version")
        assert v_resp.status_code == 200
        assert v_resp.json()["desktop_updater_supported"] is False

        st_resp = await lan_client.get("/api/v1/system/update/status", headers=admin_headers)
        assert st_resp.status_code == 403

    # 本机回环请求 /version 应返回 desktop_updater_supported=True。
    local_v = await client.get("/api/v1/system/version")
    assert local_v.status_code == 200
    assert local_v.json()["desktop_updater_supported"] is True

    # 存在进行中的导入任务时，未传 force=True 应返回 409。
    task = ImportTask(
        file_path="tmp/test.pdf",
        original_filename="test.pdf",
        file_type="pdf",
        status=ImportTaskStatus.PROCESSING,
    )
    db_session.add(task)
    await db_session.commit()

    apply_resp = await client.post("/api/v1/system/update/apply", json={"force": False}, headers=admin_headers)
    assert apply_resp.status_code == 409
    assert apply_resp.json()["detail"]["code"] == "active_import_tasks"
    assert apply_resp.json()["detail"]["active_import_tasks"] == 1
