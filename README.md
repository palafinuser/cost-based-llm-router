# Cost-Aware Model Router

Phase 1 is a local FastAPI foundation for a future cost-aware LLM router. It validates chat requests, invokes a deterministic mock provider, records request metadata, and returns a normalized response. It deliberately does **not** implement intelligent routing, real LLM APIs, caching, cost optimization, or budgets.

## Stack

Python 3.12+, uv, FastAPI, Pydantic Settings, SQLAlchemy 2, PostgreSQL 17, Alembic, pytest, HTTPX, and Ruff.

## Local setup

```powershell
Copy-Item .env.example .env
# Replace change_me in .env with a local password.
docker compose up -d db
uv sync
uv run alembic upgrade head
uv run uvicorn llm_router.main:app --reload
```

The API is available at `http://127.0.0.1:8000/docs`. Run checks with:

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

## Endpoints

- `GET /health` — process health; it never checks the database.
- `GET /ready` — returns 200 only when PostgreSQL is reachable.
- `POST /chat` — validates and processes a mock chat request.

Example:

```json
POST /chat
{"prompt":"Explain binary search.","policy":"balanced"}
```

The response includes a UUID request id, simulated content, mock provider/model, simulated token usage, zero simulated cost, routing explanation, and latency. Provider failures return a 503 error document with a stable code. See [contracts](docs/contracts.md) for the precise API and database contracts.

## Layout

`src/llm_router/api` contains HTTP routes, `schemas` contains Pydantic contracts, `providers` holds the provider abstraction and mock implementation, `services` orchestrates requests, and `db` owns SQLAlchemy models/sessions/repositories. Alembic migrations are in `alembic/versions`.
