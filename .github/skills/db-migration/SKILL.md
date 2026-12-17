---
name: db-migration
description: Create and verify Alembic database migrations when SQLAlchemy models change in QuestionBank. Ensures SQLite and MySQL 8.0 dual-dialect compatibility and zero model drift.
---
# Database Migration Workflow

All commands run from `backend/`.

1. **Generate the migration**:
   - Ensure all new/updated SQLAlchemy models are imported via `app/models/__init__.py`.
   - Run:
     ```bash
     uv run alembic revision --autogenerate -m "<concise_message>"
     ```
2. **Review the generated script**:
   - Check the new file in `backend/alembic/versions/` for **both** SQLite (desktop app & unit tests) and MySQL 8.0 (`mysql+aiomysql` in Docker/CI) compatibility (e.g., avoid dialect-specific column types or `ALTER` operations without guards).
   - Verify `upgrade()` and `downgrade()` are both accurate.
3. **Apply and check for drift**:
   ```bash
   uv run alembic upgrade head
   uv run pytest tests/test_migrations.py
   ```
   - `test_no_model_migration_drift` fails if ORM models diverge from migration `head`.
   - If you have a local MySQL 8.0 test database, also verify with:
     ```bash
     MYSQL_TEST_URL=mysql+aiomysql://root:root@127.0.0.1:3306/question_bank_test uv run pytest tests/test_migrations.py
     ```
