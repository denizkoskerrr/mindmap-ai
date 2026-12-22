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

### Local PostgreSQL

Docker Compose runs only PostgreSQL 16. Copy the example to the root `.env` and replace the placeholder password. The same values configure the container and `DATABASE_URL` for SQLAlchemy/Alembic:

```powershell
Copy-Item .env.example .env
docker compose up -d postgres
```

Check container health and view logs with `docker compose ps` and `docker compose logs -f postgres`. Stop PostgreSQL while preserving its data with `docker compose stop postgres`; `docker compose down` also removes the container but preserves the named `postgres_data` volume. `docker compose down -v` removes that volume and permanently deletes the local database contents.

Once the database is running, apply the initial schema to it with:

```powershell
alembic -c backend/alembic.ini upgrade head
```

The `DATABASE_URL` should match `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD` in `.env`. `.env` is ignored by Git; do not commit real credentials.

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

Import an already processed CSV with its provenance manifest into PostgreSQL:

```powershell
.\.venv\Scripts\python.exe -m app.data.importers.cli datasets/processed/synthetic-student-interactions-393b6017bf2b.csv datasets/processed/synthetic-student-interactions-393b6017bf2b.manifest.json
```

The command does not regenerate or preprocess the files. It commits a newly prepared import and reports an existing matching import without writing duplicate rows.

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
