"""API tests for /api/v1/backups and /api/v1/setup/*-backup endpoints."""

from __future__ import annotations

import io
import zipfile

import pytest

import app.api.v1.endpoints.setup as setup_endpoints
from app.core.security import get_password_hash
from app.models.user import User

API = "/api/v1"


async def _login_headers(client, db_session, *, username: str, is_superuser: bool) -> dict:
    user = User(
        username=username,
        full_name=username,
        hashed_password=get_password_hash("password"),
        is_active=True,
        is_superuser=is_superuser,
    )
    db_session.add(user)
    await db_session.commit()
    resp = await client.post(
        f"{API}/login/access-token",
        data={"username": username, "password": "password"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _dummy_zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", "not a backup")
    return buf.getvalue()


async def test_backup_info_requires_superuser(client, db_session) -> None:
    user_headers = await _login_headers(client, db_session, username="regular", is_superuser=False)
    admin_headers = await _login_headers(client, db_session, username="boss", is_superuser=True)

    r_unauth = await client.get(f"{API}/backups/info")
    assert r_unauth.status_code == 401

    r_user = await client.get(f"{API}/backups/info", headers=user_headers)
    assert r_user.status_code in (400, 403)
    assert r_user.json()["code"] == "auth.forbidden"

    r_admin = await client.get(f"{API}/backups/info", headers=admin_headers)
    assert r_admin.status_code == 200
    body = r_admin.json()
    assert "db_type" in body
    assert "snapshots" in body


async def test_setup_restore_endpoints_reject_when_configured(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(setup_endpoints, "is_configured", lambda: True)
    files = {"file": ("backup.zip", _dummy_zip_bytes(), "application/zip")}

    r_inspect = await client.post(f"{API}/setup/inspect-backup", files=files)
    assert r_inspect.status_code == 400
    assert r_inspect.json()["code"] == "setup.db_already_configured"

    r_restore = await client.post(f"{API}/setup/restore-backup", files=files)
    assert r_restore.status_code == 400
    assert r_restore.json()["code"] == "setup.db_already_configured"


async def test_setup_inspect_rejects_invalid_archive_when_unconfigured(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(setup_endpoints, "is_configured", lambda: False)
    files = {"file": ("bad.zip", _dummy_zip_bytes(), "application/zip")}

    r = await client.post(f"{API}/setup/inspect-backup", files=files)
    assert r.status_code == 400
    assert r.json()["code"] == "backup.invalid_archive"
