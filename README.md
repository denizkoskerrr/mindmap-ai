# MindMap AI

MindMap AI is an adaptive learning platform and research project. Its long-term goals include estimating student knowledge, representing topic relationships, predicting learning performance, and creating personalized study plans. Phase 0 established independent web and API applications. Phase 1 adds a normalized data model, PostgreSQL migration setup, provenance-aware ingestion, synthetic fixtures, and descriptive analysis. It does not implement knowledge tracing or claim model results.

## Architecture

- `backend/` contains a Python 3.12 FastAPI REST API. Versioned routes live in `app/api`, schemas in `app/schemas`, SQLAlchemy models in `app/models`, and database session setup in `app/db`. Alembic migrations are in `backend/alembic`.
- `backend/app/data/` contains event validation, reproducible synthetic generation, CSV ingestion, and descriptive analysis. `datasets/raw/` and `datasets/processed/` are local-only artifact locations.
- `frontend/` contains a React, TypeScript, and Vite web app. API calls are isolated in `src/api` and use `VITE_API_BASE_URL`, so another client can use the same REST API without depending on the web app.
- `datasets/`, `experiments/`, `knowledge_graph/`, `optimization/`, and `ai_engine/` are reserved for later, separate project modules.

## Requirements

- Python 3.12
- Node.js 20.19+ or 22.12+ and pnpm (through Corepack or a direct installation)

## Run the backend

From the repository root, create and activate a virtual environment, then install the backend and development dependencies:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
uvicorn app.main:app --reload --app-dir backend
```

The health check is available at `http://localhost:8000/api/v1/health`. Interactive API documentation is at `http://localhost:8000/docs`.

## Database and data tools

Set a private `DATABASE_URL` in `.env` before applying migrations. The example file contains placeholders only. Apply the initial schema to a reachable PostgreSQL instance with:

```powershell
alembic -c backend/alembic.ini upgrade head
```

Generate synthetic events (all rows are explicitly marked synthetic):

```powershell
python -m app.data.synthetic --students 20 --topics 8 --questions-per-topic 5 --sessions-per-student 2 --interactions-per-session 10 --seed 42
```

Validate and process a CSV with its provenance sidecar:

```powershell
python -m app.data.ingest datasets/raw/synthetic_interactions.csv --manifest datasets/raw/synthetic_interactions.manifest.json
```

Print descriptive counts and distributions for a validated event CSV:

```powershell
python -m app.data.analysis datasets/raw/synthetic_interactions.csv
```

Data schema, provenance, and license guidance are documented under `docs/architecture/` and `docs/research/`. Dataset files are excluded from Git.

Backend checks, from the repository root:

```powershell
python -m pytest
python -m ruff check backend tests
```

## Run the frontend

In a separate terminal:

```powershell
cd frontend
corepack pnpm install
corepack pnpm run dev
```

Open the Vite URL printed in the terminal (normally `http://localhost:5173`). The page checks the backend health endpoint. To change the API origin, set `VITE_API_BASE_URL` in `frontend/.env.local` (for example, `VITE_API_BASE_URL=http://localhost:8000`). Frontend checks are `corepack pnpm run lint`, `corepack pnpm run typecheck`, and `corepack pnpm test`.

## Configuration and scope

`.env.example` contains placeholders only. The SQLAlchemy engine is created lazily; API startup does not require a database. No mobile screens, knowledge tracing models, recommendations, or fabricated experimental results are included.
