"""Seed development data (idempotent: existing rows are skipped).

Usage (from backend/):
    uv run python -m scripts.seed                       # everything
    uv run python -m scripts.seed --only questions      # a section (+ its prerequisites)
    uv run python -m scripts.seed --skip-ai
    python -m scripts.seed --only admin --username root --password '<pw>'   # just a superuser

AI providers are read from SEED_* variables in the environment or backend/.env
(see .env.example). Seeded users share the password "password" — development only.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from app.core.config import get_db_url
from app.db.session import dispose_engine, get_sessionmaker

from .runner import SECTIONS, seed

logger = logging.getLogger("seed")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m scripts.seed", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", action="append", choices=SECTIONS, metavar="SECTION",
                        help=f"seed only these sections (repeatable): {', '.join(SECTIONS)}")
    parser.add_argument("--skip-ai", action="store_true", help="do not create AI providers/models")
    parser.add_argument("--username", default="admin", help="superuser username (default: admin)")
    parser.add_argument("--password", default="password", help="superuser password, used only when creating it")
    return parser


async def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    # force + re-enable: alembic's fileConfig (when run first by reset_dev_db) disables existing loggers.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s", force=True)
    logger.disabled = False
    if not get_db_url():
        logger.error("Database is not configured (no DB_URL and no config.json). Run `uv run python -m scripts.reset_dev_db` first.")
        return 1
    if args.only != ["admin"]:
        logger.warning("Seeding development data — seeded accounts use weak passwords. Never run this in production.")
    try:
        async with get_sessionmaker()() as db:
            report = await seed(db, only=args.only, skip_ai=args.skip_ai,
                                admin_username=args.username, admin_password=args.password)
    finally:
        await dispose_engine()
    logger.info("Seed finished:\n%s", report.summary())
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
