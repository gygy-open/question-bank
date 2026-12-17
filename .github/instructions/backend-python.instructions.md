---
name: 'Backend Python'
description: 'Conventions for FastAPI, async SQLAlchemy, capabilities, AI providers, dedup, import queue, MCP server, and desktop packaging.'
applyTo: 'backend/app/**/*.py, backend/scripts/**/*.py, backend/run.py'
---
# Backend Python Conventions

- **Type hints & style**: Use explicit type hints (`typing.List`, `typing.Optional`, or `| None` consistently with surrounding code). Manage dependencies only with `uv` (`uv add <pkg>` from `backend/`).
- **Async SQLAlchemy 2.0**: Always use `AsyncSession` with `await` and 2.0 query syntax (`select(Model).where(Model.field == value)`).
- **CRUD & API**: Inherit CRUD repositories from `CRUDBase` in [base.py](../../backend/app/crud/base.py). Register v1 routes in [api.py](../../backend/app/api/v1/api.py) under `app/api/v1/endpoints/` and reuse auth/DB dependencies from [deps.py](../../backend/app/api/deps.py).
- **Capabilities**: Business operations shared by API endpoints, AI tools, and workers live in `app/capabilities/` and register via `@register` in [registry.py](../../backend/app/capabilities/registry.py). Every capability must enforce authorization (`UNGATED_ALLOWLIST` is empty and enforced by `tests/test_capability_registry.py`).
- **AI providers & errors**: Implement new providers against `AIProvider` in [ai_provider.py](../../backend/app/services/ai_provider.py); config is DB-backed (`ai_providers`, `ai_models`), not env vars. Route worker AI errors through [ai_errors.py](../../backend/app/services/ai_errors.py) so the worker retries transient failures, pauses provider-wide failures, and never crashes.
- **Question dedup**: Flush hooks maintain `questions.dedup_*` and `question_dedup_bands`. `question.create/update/derived.create/batch_create` raise `409` (`question.duplicate_suspected`) unless `allow_duplicate=True` (`exclude=True`); paper import uses `allow_duplicate_temp_ids`. Bump `DEDUP_VERSION` when normalization changes. See [question-dedup.md](../../docs/specs/question-dedup.md).
- **Import queue**: Every import (file, image, pasted text) creates an `ImportTask` processed by [worker.py](../../backend/app/worker.py) into `review_ready` JSON (`result_sha256`), then commits via `paper-imports` with `import_task_id` (unless `auto_commit=True`). Do not add new `/upload/*` sync endpoints.
- **MCP server**: Mounted at `/api/mcp`, gated by `mcp.enabled` and `qb_` API keys. Every exposed capability auto-maps to an MCP tool; register its output type in `CAPABILITY_OUTPUT_TYPES` in [tools.py](../../backend/app/mcp_server/tools.py) or add it to `EXCLUDED_CAPABILITIES`. Model-facing tool descriptions, schemas, and instructions must be English-only.
- **Desktop launcher**: [run.py](../../backend/run.py) supports `--tray` (system tray + `pywebview`) and `--server` (migrations + worker + uvicorn) roles (`QB_ROLE=tray|server`). Keep web and packaged PyInstaller (`run.spec`) behavior aligned.
