# QuestionBank Project Instructions

## Project Context
- **Backend**: Python 3.13+, FastAPI, SQLAlchemy (Async), Alembic, Pydantic.
- **Frontend**: Nuxt 4 (SPA mode), Vue 3.5+, TypeScript, Tailwind CSS v4, Shadcn UI.
- **AI**: Multi-provider (Gemini via `google-genai`, OpenAI) through the `AIProvider` interface.
- **Vector DB**: ChromaDB (embeddings via `app/services/embedding.py`).
- **Infra**: Docker, MySQL 8.0 (`mysql+aiomysql`).
- **Delivery**: Runs both as a web app (Docker) AND as a packaged single-file **desktop app** (PyInstaller + system tray).

## Architecture & Patterns

### Backend (`backend/`)
- **Async First**: ALWAYS use `AsyncSession` and `await` for DB operations.
- **CRUD Pattern**: Inherit from `CRUDBase` in `app/crud/base.py`.
  - *Example*: `class CRUDQuestion(CRUDBase[Question, QuestionCreate, QuestionUpdate])`
- **API Layer**: Versioned under `app/api/v1/`.
  - Router aggregated in `app/api/v1/api.py`; route modules in `app/api/v1/endpoints/` (e.g. `questions`, `chat`, `import_tasks`, `papers`, `knowledge_points`, `ai_config`, `subjects`, `tags`, `users`, `login`, `setup`, `upload`, `system`, `dashboard`, `api_keys`).
  - Shared dependencies (auth, DB session) in `app/api/deps.py`.
- **Models**: SQLAlchemy models in `app/models/` (`question`, `subject`, `tag`, `tag_category`, `knowledge_point`, `chat`, `import_task`, `ai_config`, `activity_log`, `prompt`, `system_setting`, `user`); shared base in `app/models/base.py`.
- **Services** (`app/services/`):
  - `ai_provider.py`: Implement the `AIProvider` interface here for new AI providers. Config is DB-backed (`ai_providers`, `ai_models` tables), NOT env vars.
  - `doc_processor.py`: Document parsing/extraction. `structured_parser.py`: structured content parsing. `pandoc.py`: document conversion.
  - `embedding.py`: Vector embeddings (ChromaDB). `question_service.py`: question domain logic. `paper_generator.py`: paper generation.
  - `activity_logger.py`: activity logging. `dashboard_service.py`: dashboard aggregate stats (reuse `visible_questions_filter`). `tools.py`: shared utilities.
- **Question dedup** (`app/services/question_dedup*.py`, spec `docs/specs/question-dedup.md`): signatures (`questions.dedup_*`, `question_dedup_bands`) are maintained by SQLAlchemy flush hooks, so every write path is covered. `question.create/update/derived.create/batch_create` raise 409 `question.duplicate_suspected` unless `allow_duplicate=True` (field is `exclude=True`, never persisted); paper import uses `allow_duplicate_temp_ids`. Bump `DEDUP_VERSION` when normalization changes (triggers backfill).
- **Import queue** (`app/services/import_task_service.py`, `app/worker.py`, UI `/imports`): every import (file, image, pasted text) is an `ImportTask` recognized by the worker, stored as JSON (`result_sha256`) and left in `review_ready`; the review UI commits via `paper-imports` with `import_task_id` (no new task). `auto_commit` tasks save directly. AI errors go through `app/services/ai_errors.py` (transient → retry; provider → pause same-provider tasks as `paused`; document → fail); the worker must never exit on AI errors. The `/upload/*` sync endpoints are deprecated.
- **MCP** (`app/mcp_server/`): MCP server mounted at `/api/mcp` (same port as the API; nginx proxies it in Docker). Auth via per-user API keys (`qb_` prefix, `api_keys` table, managed in Settings → MCP access); keys inherit the owner's permissions and are MCP-only. Every exposed capability is auto-mapped to a tool (`question.create` → `question_create`) — register its output type in `CAPABILITY_OUTPUT_TYPES` (`tools.py`) or add it to `EXCLUDED_CAPABILITIES`. Master switch: system setting `mcp.enabled`. Media uploads use presigned URLs (`create_media_upload_url` tool → `POST /api/mcp/uploads/{token}`, `app/mcp_server/uploads.py`) because the model running curl cannot see the API key. Model-facing text (tool descriptions, schemas, instructions) is English-only and not translated.
- **Settings**: Static config in `app/core/config.py`. Dynamic business config in the `system_setting` table.

### Desktop App (`backend/`)
- **Launcher**: `run.py` is the unified entrypoint with two roles:
  - `tray` (default for packaged builds): runs everything in-process behind a notification-area icon (`app/tray.py`); opens a native window via `pywebview`, falling back to the default browser.
  - `server`: runs migrations + background worker + uvicorn in the foreground (dev and Docker).
  - Force a role with `--tray` / `--server` or `QB_ROLE=tray|server`.
- **Worker**: `app/worker.py` runs background jobs (e.g. imports).
- **Packaging**: `run.spec` builds with PyInstaller (bundles the generated SPA; runs migrations + API + worker): a single-file `.exe` on Windows (Inno Setup installer in `deploy/windows/`), a `.app` bundle on macOS (signed/DMG via `deploy/macos/package.sh`; Dock integration in `app/macos_dock.py`). Must be built on the target OS.

### Frontend (`frontend/`)
- **SPA Mode**: `ssr: false` is set in `nuxt.config.ts`. Static output via `pnpm generate` (bundled into the desktop build).
- **API Layer**:
  - Use the `useAPI` composable: `const { data } = await useAPI('/endpoint')`.
  - Auth headers are auto-injected by `app/plugins/api.ts`.
- **Composables** (`app/composables/`): `useAPI`, `useAuth`, `useChatState`, `usePaperBasket`, `useUpdateCheck`.
- **App structure** (`app/`): `pages/` (Nuxt file-based routing), `layouts/`, `middleware/`, `components/`, `composables/`, `plugins/`, `extensions/` (tiptap), `lib/`, `assets/`, `types/` (shared TS types).
- **Components**: `app/components/ui/` (Shadcn primitives), `app/components/manager/` (domain/admin components) and shared shell pieces in `app/components/` (`PageHeader`, `Inspector`, `FilterBar`, `FilterPill`, `SearchField`, `SelectionBar`, `StatusGlyph`, `DifficultyBars`). Use `@lucide/vue` for icons.
- **Rich Text/Math**: `tiptap` for editing, `katex` for rendering, `mathlive` for input.

## Critical Workflows

### Development
- **Frontend**: `pnpm dev` (proxies `/api` to backend).
- **Backend (web/dev)**: `uv run fastapi dev app/main.py`.
- **Backend (desktop/dev)**: `uv run python run.py` (migrations + worker + API + opens UI).
- **Database Migrations** (run from `backend/`):
  - Create: `uv run alembic revision --autogenerate -m "message"`
  - Apply: `uv run alembic upgrade head`
  - Archived MySQL migration history lives in `alembic/versions_archive_mysql/`.
- **Scripts**: Run utility scripts with `uv run python scripts/<script_name>.py`.
- **Dev data** (`scripts/seed/`, run from `backend/`): `uv run python -m scripts.seed` (idempotent; `--only <section>`, `--skip-ai`) and `uv run python -m scripts.reset_dev_db` (DEV ONLY: erase local DB + vectors/media → migrate → seed). Seed writes go through capabilities/services, and seeded rows are matched by `source = "seed:<key>"` / names. Add new sample data to `scripts/seed/data.py`. AI providers come from `SEED_*` vars in `backend/.env`. Accounts: `admin`/`teacher`/`editor`/`viewer`/`outsider`, password `password`.

### Build & Package
- **Frontend SPA**: run `pnpm install` and `pnpm generate` in `frontend/`.
- **Desktop executable**: build the frontend SPA, then run `uv run --with pyinstaller pyinstaller run.spec --clean --noconfirm` in `backend/`. For a macOS DMG, follow `backend/deploy/macos/README.md`. CI: `.github/workflows/desktop-build.yml` (Windows + macOS arm64/x86_64).

## Coding Conventions

### Python
- **Type Hints**: MANDATORY (`typing.List`, `typing.Optional`).
- **SQLAlchemy**: Use 2.0 syntax: `select(Model).where(Model.field == value)`.
- **Dependencies**: Manage with `uv` (`uv add package`).

### Vue/TypeScript
- **Components**: Use `<script setup lang="ts">`.
- **State**: Prefer `ref` over `reactive`.
- **Validation**: Use `zod` schemas with `vee-validate`.
- **Styling**: Utility-first Tailwind v4. Avoid scoped CSS where possible.
- **Imports**: Use `@/` alias for `app/` root in frontend.
- **i18n** (`@nuxtjs/i18n`, `no_prefix` strategy):
  - Locale files: `frontend/i18n/locales/{zh-CN,en-US}.json`. `zh-CN` is the single source of truth and fallback. **Only edit `zh-CN.json` by hand**; other locales are maintained by the translation workflow below.
  - Translation workflow (run in `frontend/`):
    1. Add/change keys in `zh-CN.json`, then `pnpm i18n:sync` — rebuilds other locales in zh-CN key order, prunes removed keys, and exports missing/stale entries to `i18n/.pending/<locale>.json` (staleness is tracked by source hashes in `i18n/.translation-lock.json`, which must be committed).
    2. Delegate to the `翻译` agent (`.github/agents/translator.agent.md`) per locale; it only writes `i18n/.pending/<locale>.out.json`, following `i18n/glossary.json`.
    3. `pnpm i18n:apply` — validates (keys, `{placeholders}`, vue-i18n syntax, no leftover Chinese) and merges; rejected entries stay pending for another round.
    4. `pnpm i18n:check` must pass (also enforced by `app/lib/__tests__/i18n.test.ts`).
    - Parallel batches: each worker writes new zh-CN keys to its own `i18n/.fragments/<batch>.json` instead of editing `zh-CN.json`; then `pnpm i18n:merge` merges them (aborts without writing on conflicting values) before step 1's sync.
  - New UI text MUST NOT be hardcoded: use `const { t } = useI18n()` / `t('ns.key')` (or `$t` in templates). Group keys by feature (`nav.*`, `auth.login.*`, ...).
  - Because pages are kept alive, never cache translated strings in module scope or plain `const`; use `t()` in templates or inside `computed` (e.g. zod schemas: `computed(() => toTypedSchema(...))`; option lists: `computed(() => [{ label: t('...'), value }])`).
  - Outside component setup (composables after `await`, `lib/` helpers) use `translate(key, params)` from `@/lib/locale`.
  - Rich text with inline markup: use `<i18n-t keypath="...">` with named slots (see `LanShareDialog.vue`).
  - Counts: no vue-i18n plural syntax; phrase messages so they read correctly for any number (e.g. `已选 {count} 个` → `Selected: {count}`).
  - Never translate "content language" (values sent to the backend, enum values, text that ends up in exported papers/question data, parser constants) — only display labels.
  - Dates/numbers: use `formatRelativeTime` (`@/lib/utils`) and `formatDateTime` / `formatDate` / `formatNumber` (`@/lib/locale`) instead of bare `toLocaleString()`.
  - Escape `@` and `|` in messages as `{'@'}` / `{'|'}` (vue-i18n syntax).

### UI Design Rules
Full rationale and component list: `docs/development/ui-guidelines.md` — read it before adding or reshaping a page.
- **Templates**: every page is one of A Collection (toolbar → filters → list → `SelectionBar` → optional `Inspector`), B Split view (list/tree + detail), C Document (full-width canvas, `definePageMeta({ documentLayout: true })` collapses the sidebar, at most one primary action), D Focus (`empty` layout). Don't invent layouts.
- **Toolbar**: start every page with `PageHeader` (`title`, `breadcrumbs`, `#actions`, `#leading`); at most one default-variant (primary) button per toolbar; when "New" has several kinds use a split button (`ButtonGroup`: main part = most common kind, ▾ = the rest).
- **Navigation**: destinations live only in `lib/appNav.ts`; no in-page tabs to sibling pages. The subject ("题库" / question bank in the UI) is a section context, not a global one: its selector is the header of the 题库 nav group and only scopes that group's pages (questions, materials, media, knowledge points, tags) — never repeat the subject name or add subject tabs in those pages. Compositions, imports and the dashboard are cross-bank and must not depend on the current subject (see `docs/specs/question-bank-and-composition-ownership.md`).
- **Inspector vs. AI**: the Inspector is a page-owned column beside the content, under the page toolbar that spans both (`<Inspector>`; no toolbar toggle, only ⌥⌘I; sheet on narrow screens); the AI assistant is a separate global panel at the window edge (toolbar button, ⌘J). Never tabs of one pane; `useRightPane` folds the Inspector while AI is open if both don't fit. Quick property edits go in an `<Inspector>` and save immediately; rich-text editing uses a full page, not a large dialog (questions: one `QuestionEditor` — `/questions/new`, `/questions/[id]`, embedded in import review). No dialog inside a dialog (confirmations excepted). In document pages, blocks (questions, material questions, answer keys) carry no toolbars: their properties go in the Inspector's "所选" segment when selected ("文稿" = document settings), actions in `BlockMenu` (⋯ + identical right-click menu), status as persistent glyphs.
- **Filtering**: frequent filters as `SearchField` + `FilterPill`, the rest in a Filter popover, active ones as `FilterBar` chips; keep filter state in the URL.
- **Delete & confirm**: delete immediately with `undoToast()`; confirm only irreversible actions via `confirmAction()` (never `window.confirm`/`alert`).
- **Color & type**: semantic tokens only (`tint`, `tint-soft`, `success`/`warning`/`info`/`destructive` and their `-soft` pairs, `muted-foreground`); no palette classes (`text-blue-500`) or raw RGB. Status always has a shape (`StatusGlyph`, `DifficultyBars`), loading uses `Spinner`. Text styles: `text-title`, `text-headline`, `text-body`, `text-callout`, `text-footnote`, `text-caption`. Buttons are capsules; use `shape="rect"` for full-width ones. No shadowed list cards.
- **Accessibility**: icon-only buttons need `aria-label`; hit targets ≥ 28px (`icon-sm` or `size-7`, not `icon-xs`); keep focus rings. New color tokens must pass `lib/__tests__/colorContrast.test.ts` (WCAG AA in light and dark).
- **List rows**: content first, metadata as one line of secondary text (no badge rows); trailing edge = one or two quiet marks; no in-row button groups — actions go in a hover/focus "⋯" menu plus an identical right-click menu; checked = `bg-selection` fill, focused = gray fill + tinted leading bar; details go in the Inspector "Content" segment or Space Quick Look. Render questions with `QuestionSummary` / `QuestionDetails`. List keys via `matchListKey()` + `isListKeyTarget()` (`lib/shortcuts.ts`).
- **Shortcuts**: register globals in `lib/shortcuts.ts`, a page's "New" via `useNewShortcut()`; show hints with `modKey()`/`altModKey()`; never take editor keys (⌘B, ⌘I…) or act while a rich editor has focus.
- **Copy & delight**: empty states say what to do and offer a button; errors don't blame and say whether data is safe; key moments use `useMoments()` (rate-limited) and respect `useReduceEffects()` / `prefers-reduced-motion`.

## Key Files
- `backend/run.py`: Unified desktop/server launcher (tray/server roles).
- `backend/app/worker.py`: Background job worker.
- `backend/app/tray.py`: System-tray desktop shell.
- `backend/run.spec`: PyInstaller desktop packaging spec.
- `backend/deploy/macos/README.md`: Desktop packaging steps for macOS.
- `backend/app/services/ai_provider.py`: AI Provider interface.
- `backend/app/services/doc_processor.py`: Document processing logic.
- `backend/app/crud/base.py`: Generic CRUD repository.
- `backend/app/api/deps.py`: Shared API dependencies (auth, DB session).
- `frontend/app/plugins/api.ts`: API client config.
- `frontend/app/composables/useAPI.ts`: API hook.
