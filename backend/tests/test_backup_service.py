"""Tests for full backup export, archive validation, restore, and setup restore."""

from __future__ import annotations

import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from app.core.config import settings
from app.services import backup_service


def _init_sqlite_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    db_file = data_dir / "app.db"
    conn = sqlite3.connect(str(db_file))
    try:
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("INSERT INTO items (name) VALUES ('math-q1')")
        conn.commit()
    finally:
        conn.close()

    url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    (data_dir / "config.json").write_text(
        json.dumps({"db_url": url, "db_type": "sqlite", "secret_key": "k1", "lan_share": True}),
        encoding="utf-8",
    )

    # Create sample media and excluded directories.
    obj = data_dir / "storage" / "objects" / "ab" / "cd" / ("a" * 64)
    obj.parent.mkdir(parents=True, exist_ok=True)
    obj.write_bytes(b"fake-image-bytes")

    (data_dir / "logs").mkdir(exist_ok=True)
    (data_dir / "logs" / "app.log").write_text("log line", encoding="utf-8")
    (data_dir / "backups").mkdir(exist_ok=True)
    (data_dir / "backups" / "pre-upgrade-old.db").write_bytes(b"old")

    monkeypatch.setattr(settings, "DATA_DIR", data_dir)
    monkeypatch.setattr(backup_service, "get_db_url", lambda: url)
    monkeypatch.setattr(backup_service, "default_sqlite_url", lambda: url)
    monkeypatch.setattr(backup_service, "is_configured", lambda: True)
    return data_dir


def test_export_and_inspect_full_backup_zip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _init_sqlite_env(tmp_path, monkeypatch)

    zip_path, filename = backup_service.export_full_backup_zip()
    try:
        assert filename.startswith("QuestionBank-backup-")
        assert filename.endswith(".zip")
        assert zip_path.is_file()

        with zipfile.ZipFile(zip_path, "r") as zf:
            names = set(zf.namelist())
            assert "manifest.json" in names
            assert "app.db" in names
            assert "config.json" in names
            assert f"storage/objects/ab/cd/{'a' * 64}" in names
            # Logs, backups, and tmp must never be packed into the archive.
            assert not any(n.startswith("logs/") for n in names)
            assert not any(n.startswith("backups/") for n in names)

        info = backup_service.inspect_backup_archive(zip_path)
        assert info["valid"] is True
        assert info["compatible"] is True
        assert info["media_file_count"] == 1
        assert info["media_size_bytes"] == len(b"fake-image-bytes")
    finally:
        zip_path.unlink(missing_ok=True)


def test_inspect_rejects_zip_slip_and_corrupt_sqlite(tmp_path: Path) -> None:
    bad_zip = tmp_path / "slip.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../evil.txt", "nope")
        zf.writestr("app.db", "not-sqlite")
    with pytest.raises(backup_service.BackupError, match="Path traversal"):
        backup_service.inspect_backup_archive(bad_zip)

    corrupt_zip = tmp_path / "corrupt.zip"
    with zipfile.ZipFile(corrupt_zip, "w") as zf:
        zf.writestr("app.db", b"definitely not a sqlite database")
    with pytest.raises(backup_service.BackupError, match="SQLite"):
        backup_service.inspect_backup_archive(corrupt_zip)


def test_inspect_marks_unknown_future_revision_incompatible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _init_sqlite_env(tmp_path, monkeypatch)
    zip_path, _ = backup_service.export_full_backup_zip()
    try:
        monkeypatch.setattr(backup_service, "_sqlite_revision", lambda _p: "future_rev_999999")
        info = backup_service.inspect_backup_archive(zip_path)
        assert info["compatible"] is False
        assert "newer" in (info["incompatible_reason"] or "").lower()
    finally:
        zip_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_restore_full_backup_creates_pre_restore_snapshot_and_rewrites_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = _init_sqlite_env(tmp_path, monkeypatch)
    zip_path, _ = backup_service.export_full_backup_zip()

    # Mutate current DB and delete media file to verify restore brings them back.
    db_file = data_dir / "app.db"
    conn = sqlite3.connect(str(db_file))
    try:
        conn.execute("UPDATE items SET name = 'mutated-after-backup'")
        conn.commit()
    finally:
        conn.close()
    media_obj = data_dir / "storage" / "objects" / "ab" / "cd" / ("a" * 64)
    media_obj.unlink()

    migrated_urls: list[str] = []
    monkeypatch.setattr(backup_service, "run_migrations", lambda url: migrated_urls.append(url))
    monkeypatch.setattr(backup_service, "dispose_engine", _async_noop)
    monkeypatch.setattr(backup_service, "reset_engine", _async_noop)

    try:
        res = await backup_service.restore_full_backup_zip(zip_path, allow_unconfigured=False)
        assert res["ok"] is True
        assert res["pre_restore_snapshot"] is not None
        assert res["pre_restore_snapshot"].startswith("pre-restore-")
        assert len(migrated_urls) == 1

        # DB and media file are restored.
        conn = sqlite3.connect(str(db_file))
        try:
            assert conn.execute("SELECT name FROM items").fetchone()[0] == "math-q1"
        finally:
            conn.close()
        assert media_obj.read_bytes() == b"fake-image-bytes"

        # config.json preserves secret_key, rewrites db_url, and resets lan_share to False.
        cfg = json.loads((data_dir / "config.json").read_text(encoding="utf-8"))
        assert cfg["secret_key"] == "k1"
        assert cfg["db_type"] == "sqlite"
        assert cfg["lan_share"] is False
    finally:
        zip_path.unlink(missing_ok=True)


async def _async_noop(*_args, **_kwargs) -> None:
    return None
