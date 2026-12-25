# Local Development

How contributors set up a local development environment.

## Prerequisites

- Python 3.13+ (managed with [uv](https://github.com/astral-sh/uv))
- Node.js 20+ and [pnpm](https://pnpm.io/)
- MySQL 8.0 (or run it with Docker)
- Docker & Docker Compose (optional, to start dependencies in one step)

## Backend

```bash
cd backend

# Install dependencies
uv sync

# Prepare a development database in one step: erase → migrate → seed sample data (see "Development data" below)
uv run python -m scripts.reset_dev_db

# Start the dev server (hot reload)
uv run fastapi dev app/main.py
```

The backend listens on `http://localhost:8000` by default, with API docs at `/docs`. Sign in as `admin` / `password`.

If you want an empty database instead, run `uv run alembic upgrade head`, create the administrator in the `/setup` wizard when you first open the frontend, and then create your first subject on the onboarding page.

### Development Data

`backend/scripts/seed/` provides repeatable development data. Records that already exist are skipped:

| Command | What it does |
|------|------|
| `uv run python -m scripts.seed` | Adds any missing sample data; never deletes anything |
| `uv run python -m scripts.seed --only questions` | Seeds one section plus its prerequisites. Sections: `admin`, `subjects`, `users`, `ai`, `taxonomy`, `questions`, `compositions`, `assessments` |
| `uv run python -m scripts.reset_dev_db` | **Development only**: erases the database, vector store, media and uploads, migrates, then seeds. `--yes` skips the confirmation, `--no-seed` leaves an empty database, `--keep-files` keeps files |

The sample data includes:

- A superuser `admin`, plus four test accounts `teacher`, `editor`, `viewer` and `outsider` (subject manager, editor, viewer, and a user with no subjects), all with the password `password`
- Three subjects (Math, Chinese, English), each with a knowledge point tree, tags, and sample questions of every type, including formulas and passage-based question groups
- One sample composition per subject
- Two classes and 12 students in the Math team, plus an exam (grading finished), class homework (grading in progress) and individual homework (not graded) assigned from the sample math paper; there is also workbook homework for trying out marking mistakes. Mistake books and learning profiles are derived from the sample scores

AI providers are skipped by default. Set `SEED_OPENAI_API_KEY` (any OpenAI-compatible API; see also `SEED_OPENAI_BASE_URL` and `SEED_OPENAI_MODELS`) or `SEED_GEMINI_API_KEY` in `backend/.env`, and the seed creates global providers and models and sets the default text, vision and embedding models if they aren't configured yet. All variables are listed in `.env.example`.

`reset-db` only accepts SQLite, or MySQL on the local machine or the Docker `mysql` service. If no database is configured, it uses SQLite in the data directory. Restart a running backend afterwards.

## Frontend

```bash
cd frontend

# Install dependencies
pnpm install

# Start the dev server (proxies /api to the backend)
pnpm dev
```

The frontend dev server proxies `/api` to the backend, so no extra CORS configuration is needed.

## Docs Site (This Repository)

```bash
cd docs
pnpm install
pnpm docs:dev
```

## Common Commands

| Task | Command |
|------|------|
| Add a backend dependency | `uv add <package>` |
| Generate a migration | `uv run alembic revision --autogenerate -m "msg"` |
| Apply migrations | `uv run alembic upgrade head` |
| Run a script | `uv run python scripts/<script>.py` |
| Seed / top up development data | `uv run python -m scripts.seed` |
| Reset the development database | `uv run python -m scripts.reset_dev_db` |
| Build the frontend (for desktop packaging) | `pnpm generate` |

For more conventions, see [Backend Conventions](/en/development/backend) and [Frontend Conventions](/en/development/frontend).
