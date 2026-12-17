---
name: 'Backend Tests'
description: 'Use when writing or running pytest tests under backend/tests/.'
applyTo: 'backend/tests/**/*.py'
---
# Backend Tests

- **Run command**: Execute `uv run pytest <test-file>` from `backend/` for targeted changes, or `uv run pytest` for the full suite.
- **Database & client fixtures**: Reuse `engine`, `db_session`, `client`, `grant_role`, and `setup_sessionmaker` from [conftest.py](../../backend/tests/conftest.py). Tests run on in-memory SQLite (`StaticPool`) with `PRAGMA foreign_keys=ON` and `setup_state.mark_admin_ready()` enabled by default.
- **Permission & registry invariants**:
  - When testing subject-scoped endpoints (questions, compositions, library), grant membership with the `grant_role(user, subject, SubjectRole.EDITOR)` fixture.
  - Adding or modifying capabilities must keep [test_capability_registry.py](../../backend/tests/test_capability_registry.py) and [test_capability_permissions.py](../../backend/tests/test_capability_permissions.py) passing.
- **Migrations**: [test_migrations.py](../../backend/tests/test_migrations.py) runs the full Alembic chain on SQLite and checks for model/migration drift (`command.check`). Set `MYSQL_TEST_URL` to test against MySQL 8.0 locally (covered by CI).
