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
- `GET /models` — returns models from the persistent registry.

Example:

```json
POST /chat
{"prompt":"Explain binary search.","policy":"balanced"}
```

The response includes a UUID request id, simulated content, actual selected mock provider/model, estimated cost, simulated token usage, routing explanation, and latency. `model: "auto"` enables routing; any other model ID is an explicit override which must still meet hard constraints.

## Routing and registry

Migration `0002_registry` seeds two simulated models: `mock-small` (medium quality, lower cost and latency) and `mock-large` (high quality, higher cost and latency). The engine reads this metadata from `model_configurations`; it does not hardcode it.

- `cost_first` selects the lowest estimated-cost eligible model.
- `balanced` minimizes a normalized cost/latency score (default weights: 0.65 cost, 0.35 latency).
- `quality_first` selects the highest configured quality, then uses cost as a tie-breaker.

Eligibility enforces enabled state, quality tier, max latency, estimated max cost, prompt context size, and requested capabilities. Routing uses whitespace token approximation plus a configurable output allowance; provider-returned tokens remain separate actual simulated usage. Retryable provider failures try the next eligible model once per candidate and write every attempt to `request_attempts`.

## Layout

`src/llm_router/api` contains HTTP routes, `schemas` contains Pydantic contracts, `providers` holds the provider abstraction and mock implementation, `services` orchestrates requests, and `db` owns SQLAlchemy models/sessions/repositories. Alembic migrations are in `alembic/versions`.
