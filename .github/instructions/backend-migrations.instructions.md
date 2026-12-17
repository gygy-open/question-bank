---
name: 'Alembic Migrations'
description: 'Use when creating, editing, or reviewing Alembic database migrations in backend/alembic/.'
applyTo: 'backend/alembic/**/*.py'
---
# Alembic Migrations

- **Commands** (run from `backend/`):
  - Generate: `uv run alembic revision --autogenerate -m "message"`
  - Apply: `uv run alembic upgrade head`
- **Dual-dialect compatibility**: Every migration must succeed on both SQLite (desktop app and unit tests) and MySQL 8.0 (`mysql+aiomysql` in Docker/CI). Avoid MySQL-only or SQLite-only DDL without dialect guards.
- **Drift check**: Any SQLAlchemy model change under `app/models/` requires a matching migration so `test_no_model_migration_drift` in [test_migrations.py](../../backend/tests/test_migrations.py) passes.
- **Archive & special tables**: Archived MySQL history lives in `backend/alembic/versions_archive_mysql/`. Migration-only tables ignored by autogenerate are listed in `_MIGRATION_ONLY_TABLES` in [env.py](../../backend/alembic/env.py).
