"""Tests for pre-migration auto-backup, SQLite auto-rollback, and MySQL mysqldump."""

from __future__ import annotations

import gzip
import io
import sqlite3
from pathlib import Path

import pytest

from app.db import migrations


def _create_sqlite_db(path: Path, value: str = "before") -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE demo (id INTEGER PRIMARY KEY, val TEXT)")
        conn.execute("INSERT INTO demo (val) VALUES (?)", (value,))
        conn.commit()
    finally:
        conn.close()


def _read_demo_value(path: Path) -> str:
    conn = sqlite3.connect(str(path))
    try:
        return conn.execute("SELECT val FROM demo").fetchone()[0]
    finally:
        conn.close()


def test_sqlite_pre_migration_backup_stores_in_backups_dir_and_rotates(tmp_path: Path) -> None:
    db_file = tmp_path / "app.db"
    _create_sqlite_db(db_file, "v1")
    (tmp_path / "config.json").write_text('{"db_type": "sqlite"}', encoding="utf-8")

    created = []
    for i in range(4):
        snap = migrations.backup_sqlite_before_migration(
            db_file,
            current_rev=f"rev{i}",
            keep=2,
        )
        created.append(snap)

    bdir = tmp_path / "backups"
    assert bdir.is_dir()
    remaining = sorted(bdir.glob("pre-upgrade-*.db"))
    assert len(remaining) == 2
    assert created[-1].with_suffix(".config.json").is_file()
    assert _read_demo_value(created[-1]) == "v1"


def test_sqlite_migration_failure_auto_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "app.db"
    _create_sqlite_db(db_file, "original")
    url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    monkeypatch.setattr(migrations, "_current_revision", lambda _url: "old_rev")

    def failing_upgrade(_cfg, _rev) -> None:
        conn = sqlite3.connect(str(db_file))
        try:
            conn.execute("UPDATE demo SET val = 'corrupted_half_migrated'")
            conn.commit()
        finally:
            conn.close()
        raise RuntimeError("boom during migration")

    monkeypatch.setattr(migrations.command, "upgrade", failing_upgrade)

    with pytest.raises(RuntimeError, match="boom during migration") as exc_info:
        migrations.run_migrations(url)

    assert getattr(exc_info.value, "auto_rolled_back", False) is True
    assert _read_demo_value(db_file) == "original"
    failed_copies = list((tmp_path / "backups").glob("failed-*.db"))
    assert len(failed_copies) == 1
    assert _read_demo_value(failed_copies[0]) == "corrupted_half_migrated"


def test_mysql_pre_migration_backup_runs_mysqldump_and_gzips(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AUTO_BACKUP_BEFORE_MIGRATE", "1")
    monkeypatch.setattr(migrations.shutil, "which", lambda name: "/usr/bin/mysqldump" if name == "mysqldump" else None)

    captured: dict = {}

    class FakeProc:
        def __init__(self, cmd, stdout, stderr, env):
            captured["cmd"] = cmd
            captured["env"] = env
            self.stdout = io.BytesIO(b"-- MySQL dump\nSELECT 1;\n")
            self.stderr = io.BytesIO(b"")

        def wait(self) -> int:
            return 0

    monkeypatch.setattr(migrations.subprocess, "Popen", FakeProc)

    backup_path = migrations.backup_mysql_before_migration(
        "mysql+aiomysql://qb_user:s3cret@db.local:3307/question_bank",
        current_rev="abc123",
        target_dir=tmp_path / "backups",
    )

    assert backup_path is not None
    assert backup_path.is_file()
    assert backup_path.name.startswith("pre-upgrade-mysql-")
    assert backup_path.name.endswith(".sql.gz")
    with gzip.open(backup_path, "rt", encoding="utf-8") as gz:
        assert "SELECT 1;" in gz.read()
    # Password must go through MYSQL_PWD env var, never CLI args.
    assert "s3cret" not in " ".join(captured["cmd"])
    assert captured["env"]["MYSQL_PWD"] == "s3cret"


def test_mysql_backup_skips_when_disabled_or_missing_binary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AUTO_BACKUP_BEFORE_MIGRATE", "0")
    assert (
        migrations.backup_mysql_before_migration(
            "mysql+aiomysql://u:p@localhost:3306/db",
            current_rev="abc",
            target_dir=tmp_path,
        )
        is None
    )

    monkeypatch.setenv("AUTO_BACKUP_BEFORE_MIGRATE", "1")
    monkeypatch.setattr(migrations.shutil, "which", lambda _name: None)
    assert (
        migrations.backup_mysql_before_migration(
            "mysql+aiomysql://u:p@localhost:3306/db",
            current_rev="abc",
            target_dir=tmp_path,
        )
        is None
    )
