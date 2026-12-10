"""Reset the development database: drop everything, migrate to head, then seed.

Usage (from backend/):
    uv run python -m scripts.reset_dev_db            # asks for confirmation
    uv run python -m scripts.reset_dev_db --yes --skip-ai

Only local databases are accepted (SQLite, or MySQL on localhost / the docker
`mysql` service) unless --allow-remote is given. When no database is configured
yet, a SQLite database under the data directory is configured automatically.
Restart a running backend afterwards so it reconnects to the fresh database.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import shutil
import sys
from pathlib import Path
from typing import List

from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import (
    chroma_path,
    default_sqlite_url,
    get_db_url,
    legacy_chroma_path,
    save_runtime_config,
    settings,
)
from app.db.migrations import run_migrations

logger = logging.getLogger("reset_dev_db")

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "mysql", "host.docker.internal"}


def _describe(url: URL) -> str:
    return url.render_as_string(hide_password=True)


def _is_local(url: URL) -> bool:
    return url.get_backend_name() == "sqlite" or (url.host or "localhost") in LOCAL_HOSTS


def _sqlite_files(url: URL) -> List[Path]:
    database = url.database or ""
    if not database or database == ":memory:":
        return []
    path = Path(database)
    return [path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")]


async def _drop_mysql_tables(url: str) -> None:
    """清空库内所有表/视图;不 DROP DATABASE,因此只需该库自身的权限。"""
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            rows = (await conn.execute(text(
                "SELECT table_name, table_type FROM information_schema.tables WHERE table_schema = DATABASE()"
            ))).all()
            await conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            for name, table_type in rows:
                kind = "VIEW" if table_type == "VIEW" else "TABLE"
                await conn.execute(text(f"DROP {kind} IF EXISTS `{name}`"))
            await conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        logger.info("Dropped %d tables/views", len(rows))
    finally:
        await engine.dispose()


def drop_database(url_str: str) -> None:
    url = make_url(url_str)
    backend = url.get_backend_name()
    if backend == "sqlite":
        for path in _sqlite_files(url):
            if path.exists():
                path.unlink()
                logger.info("Deleted %s", path)
    elif backend == "mysql":
        asyncio.run(_drop_mysql_tables(url_str))
    else:
        raise SystemExit(f"Unsupported database backend: {backend}")


def clear_files() -> None:
    """删除向量库与上传/媒体文件;它们引用的数据库记录已不存在。"""
    data_dir = settings.DATA_DIR.resolve()
    targets = [chroma_path(), legacy_chroma_path(), settings.MEDIA_DIR, settings.UPLOAD_DIR,
               settings.STORAGE_DIR, settings.TMP_DIR]
    for target in targets:
        target = target.resolve()
        if target == data_dir or data_dir not in target.parents:
            logger.warning("Skip %s: outside the data directory", target)
            continue
        if target.exists():
            shutil.rmtree(target)
            logger.info("Removed %s", target)


def clear_remote_vectors() -> None:
    from app.core.config import chroma_mode
    from app.core.vector_store import VectorStore

    if chroma_mode() != "http":
        return
    if VectorStore.is_reachable():
        VectorStore.reset_collection()
        logger.info("Reset ChromaDB collection on the http server")
    else:
        logger.warning("ChromaDB http server unreachable; its vectors were not cleared")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m scripts.reset_dev_db", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    parser.add_argument("--allow-remote", action="store_true", help="allow a non-local database host")
    parser.add_argument("--keep-files", action="store_true", help="keep vectors, media and uploads")
    parser.add_argument("--no-seed", action="store_true", help="only drop and migrate")
    parser.add_argument("--skip-ai", action="store_true", help="seed without AI providers")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    url_str = get_db_url()
    if not url_str:
        url_str = default_sqlite_url()
        save_runtime_config({"db_url": url_str, "db_type": "sqlite"})
        logger.info("No database configured; using SQLite at %s", url_str)
    url = make_url(url_str)

    if not _is_local(url) and not args.allow_remote:
        logger.error("Refusing to reset non-local database %s (use --allow-remote)", _describe(url))
        return 1
    if not args.yes:
        answer = input(f"This will ERASE all data in {_describe(url)}. Continue? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            logger.info("Aborted")
            return 1

    drop_database(url_str)
    if not args.keep_files:
        clear_files()
        clear_remote_vectors()
    logger.info("Running migrations ...")
    run_migrations(url_str)

    if args.no_seed:
        return 0
    from scripts.seed.__main__ import main as seed_main

    return asyncio.run(seed_main(["--skip-ai"] if args.skip_ai else []))


if __name__ == "__main__":
    sys.exit(main())
