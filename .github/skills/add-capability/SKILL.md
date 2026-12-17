---
name: add-capability
description: Add or modify a QuestionBank backend capability, its authorization gate, MCP tool mapping, and tests. Use when exposing a new backend action across API, AI tools, worker, or MCP.
---
# Add a Backend Capability

Follow these steps in order when adding or updating a capability in `backend/app/capabilities/`:

1. **Implement & register the capability**:
   - Subclass `Capability` (`app/capabilities/base.py`) in the appropriate domain module under `backend/app/capabilities/` (e.g., `questions.py`, `compositions.py`, `library.py`, `paper_imports.py`) and decorate with `@register` from [registry.py](../../../backend/app/capabilities/registry.py).
   - Ensure the module is imported in `backend/app/capabilities/__init__.py` so registration runs on startup.
2. **Enforce authorization**:
   - Implement `load(ctx, inp)` and `authorize(ctx, inp, target)` with proper subject/user permission checks.
   - `UNGATED_ALLOWLIST` in [registry.py](../../../backend/app/capabilities/registry.py) is empty and asserted by [test_capability_registry.py](../../../backend/tests/test_capability_registry.py).
3. **Wire MCP tool exposure**:
   - Every capability is auto-mapped to an MCP tool (e.g. `question.create` -> `question_create`).
   - Either register its output type in `CAPABILITY_OUTPUT_TYPES` or add its name to `EXCLUDED_CAPABILITIES` in [tools.py](../../../backend/app/mcp_server/tools.py).
   - Keep all model-facing tool descriptions, schemas, and instructions in English.
4. **Wire API / AI callers**:
   - Call `await registry.run(name, ctx, inp)` from FastAPI endpoints (`app/api/v1/endpoints/`) or AI tools rather than duplicating business logic.
5. **Verify**:
   - Run from `backend/`:
     ```bash
     uv run pytest tests/test_capability_registry.py tests/test_capability_permissions.py
     ```
   - Also run the targeted test file for the new or modified capability.
