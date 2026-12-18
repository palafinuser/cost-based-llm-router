# CENTSIBLE — Cost-Aware LLM Router (v2)

<p align="center">
  <strong>An intelligent, provider-agnostic LLM routing gateway with two-tier caching, atomic budget governance, adaptive UCB selection, and a React observability dashboard.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/PostgreSQL-17%20%2B%20pgvector-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL 17 + pgvector" />
  <img src="https://img.shields.io/badge/React-19%20%2B%20TypeScript-61DAFB?style=flat-square&logo=react&logoColor=black" alt="React 19 + TypeScript" />
  <img src="https://img.shields.io/badge/Ollama-Local%20Inference-111111?style=flat-square" alt="Ollama" />
  <img src="https://img.shields.io/badge/Tests-71%20Passed%20%7C%202%20Skipped-2EA44F?style=flat-square&logo=pytest&logoColor=white" alt="Pytest" />
  <img src="https://img.shields.io/badge/Lint-Ruff%20Clean-D7FF64?style=flat-square&logo=ruff&logoColor=black" alt="Ruff" />
</p>

---

## Why CENTSIBLE?

Calling a single flagship LLM for every prompt wastes budget on routine queries, leaves applications exposed to provider outages, and obscures real spend. **CENTSIBLE** sits between your applications and heterogeneous LLM providers as a deterministic, auditable middleware gateway:

- **Constrained Policy & Adaptive Routing:** Filter models by quality tier, latency, capabilities, context length, and `max_cost`, then rank with `cost_first`, `balanced`, `quality_first`, or `adaptive` (Upper Confidence Bound).
- **Two-Tier Response Caching:** Serve identical prompts in milliseconds via **SHA-256 exact caching**, and optionally reuse semantically equivalent responses via **PostgreSQL `pgvector` HNSW** + Ollama embeddings.
- **Atomic Budget Governance:** Enforce global daily/monthly spending caps with PostgreSQL row-level locks (`SELECT ... FOR UPDATE`), rejecting over-budget calls (`HTTP 429`) before any provider is invoked.
- **Local + Cloud Provider Abstraction:** Route seamlessly across `MockProvider`, local **Ollama**, **OpenAI-compatible** endpoints (OpenAI, OpenRouter, Groq, DeepSeek, Mistral, Custom), **Anthropic**, and **Google Gemini**—with Fernet-encrypted API keys at rest.
- **Transparent Accounting & Dashboard:** Separate `estimated_cost`, `recorded_cost`, and `avoided_cost` (`simulated`, `local`, `provider`, `estimated`, `cache`) in real time through an 8-page React + TypeScript dashboard.

---

## Architecture at a Glance

```text
React 19 + Vite UI (:5173)  ──HTTP/JSON──▶  FastAPI Gateway (:8000)
                                                   │
                                                   ▼
                                         ChatService Orchestrator
        ┌──────────────────┬───────────────────────┼──────────────────────┐
        ▼                  ▼                       ▼                      ▼
 RuleBasedClassifier  RoutingEngine          CacheService           BudgetService
   (<1 ms, 7 tasks)   (Rules + UCB)      (Exact SHA-256 + HNSW)   (FOR UPDATE locks)
                                                   │                      │
                                                   ▼                      ▼
                                           ProviderRegistry      PostgreSQL 17 + pgvector
                                    (Mock | Ollama | Cloud APIs)     (11 ORM Tables)
```

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend Gateway** | Python 3.12+, FastAPI, Pydantic v2, Pydantic Settings, Uvicorn, HTTPX, Cryptography (Fernet) |
| **Database & Vector** | PostgreSQL 17 (`pgvector/pgvector:pg17`), SQLAlchemy 2.x, `psycopg`, `pgvector`, Alembic (`0001`–`0007`) |
| **Inference & Embeddings** | Ollama (`/api/chat`, `/api/tags`, `/api/embed` with `nomic-embed-text`), OpenAI-compatible, Anthropic, Gemini |
| **Frontend Dashboard** | React 19, TypeScript, Vite 6, TailwindCSS 4, TanStack Query, React Router, Recharts, Lucide |
| **Tooling & QA** | `uv`, Docker Compose, `pytest`, `vitest`, `ruff` |

---

## Quick Start

### 1. Environment & Database

```powershell
Copy-Item .env.example .env
# Update POSTGRES_PASSWORD, DATABASE_URL, and optional PROVIDER_ENCRYPTION_KEY in .env

docker compose up -d db
uv sync
uv run alembic upgrade head
```

### 2. Local Inference (Optional — Ollama)

```powershell
ollama serve
ollama pull llama3.2:latest
ollama pull nomic-embed-text   # Required only if SEMANTIC_CACHE_ENABLED=true
```

### 3. Run Backend & Frontend

```powershell
# Terminal 1 — FastAPI Backend (Swagger UI at http://127.0.0.1:8000/docs)
uv run uvicorn llm_router.main:app --reload

# Terminal 2 — React + Vite Dashboard (http://127.0.0.1:5173)
cd frontend
npm install
npm run dev
```

---

## Core Modules

### Routing Policies & Adaptive UCB
1. **Eligibility Filtering (`RoutingEngine`):** Excludes disabled models/providers, models below `quality_requirement` (`basic`/`standard`/`high`), models exceeding `max_latency_ms` or `max_cost`, models missing `required_capabilities`, or prompts exceeding `max_context_tokens`.
2. **Deterministic Policies:**
   - `cost_first`: Lowest `estimated_cost` among eligible models.
   - `quality_first`: Highest `quality_tier` (ties broken by lowest cost).
   - `balanced`: Minimizes `0.65 * norm_cost + 0.35 * norm_latency`.
3. **Adaptive Routing (`policy="adaptive"`):** Combines `RuleBasedTaskClassifier` (`general`, `coding`, `reasoning`, `mathematics`, `summarization`, `creative`, `extraction`) with an **Upper Confidence Bound (UCB)** bandit over observed EMA rewards (`model_performance_stats`), task priors, and user ratings (`request_feedback`).

### Two-Tier Response Caching
- **Tier 1 — Exact Cache (`cache_entries`):** Hashes normalized `prompt`, `model_identifier`, `model_name`, `provider`, `quality_requirement`, sorted `required_capabilities`, `temperature`, and `max_tokens` with SHA-256.
- **Tier 2 — Semantic Cache (`semantic_cache_entries`):** Optional (`SEMANTIC_CACHE_ENABLED=true`). Embeds prompts with `nomic-embed-text` (768-d) and queries a `pgvector` HNSW cosine index (`similarity >= 0.95` default), strictly enforcing identical model and generation parameters. Degrades gracefully to a cache miss if Ollama or `pgvector` is unavailable.

### Multi-Provider & Encrypted Key Management
- **Local & Mock:** `MockProvider` (deterministic testing) and `OllamaProvider` (local HTTP inference + model discovery).
- **Cloud Presets:** `OpenAICompatibleProvider` (OpenAI, OpenRouter, Groq, DeepSeek, Mistral, Custom), `AnthropicProvider` (Messages API), and `GeminiProvider` (Google Gemini API).
- **At-Rest Security:** API keys are encrypted via `SecretEncryptor` (Fernet AES-128-CBC + HMAC-SHA256) using `PROVIDER_ENCRYPTION_KEY` and masked in all API responses.

### Atomic Budget Governance & Accounting
- **Pre-Call Reservation:** `BudgetService` acquires a `FOR UPDATE` row lock on `budget_configurations`, rolls over expired daily/monthly windows, and reserves `estimated_cost` (or returns `HTTP 429 BUDGET_EXCEEDED`).
- **Retryable Fallback:** On `ProviderUnavailableError`, `ProviderTimeoutError`, or `ProviderRateLimitError`, the reservation is released, the attempt is logged in `request_attempts`, and the next eligible candidate is tried.
- **Honest Usage Labels:** Every request records `usage_source` as `"simulated"`, `"local"`, `"provider"`, `"estimated"`, or `"cache"` (`recorded_cost = 0`, savings tracked in `avoided_cost`).

---

## API Reference

| Group | Endpoints |
| :--- | :--- |
| **Health & Chat** | `GET /health`, `GET /ready`, `POST /chat`, `GET /requests/{request_id}`, `POST /feedback` |
| **Models & Benchmarks** | `GET /models`, `POST /models`, `PATCH /models/{id}`, `POST /models/{id}/benchmark`, `GET /models/{id}/benchmarks` |
| **Providers** | `GET /providers`, `GET /providers/ollama/models`, `GET /providers/presets`, `GET/POST /providers/configs`, `PATCH/DELETE /providers/configs/{id}`, `POST /providers/configs/{id}/test`, `GET /providers/configs/{id}/models` |
| **Cache & Budgets** | `POST /cache/cleanup`, `GET /budgets`, `PUT /budgets`, `GET /budgets/usage` |
| **Analytics & Settings** | `GET /analytics/overview`, `GET /analytics/models`, `GET /analytics/usage`, `GET /analytics/recent-requests`, `GET /analytics/performance`, `GET/PATCH /settings` |

---

## Web Dashboard (`frontend/`)

The React 19 + TypeScript + Vite SPA provides 8 dedicated views:
`Overview` (`/`) · `Playground` (`/playground`) · `Models` (`/models`) · `Analytics` (`/analytics`) · `Costs` (`/costs`) · `Budgets` (`/budgets`) · `Activity` (`/activity`) · `Settings` (`/settings`)

---

## Database Migrations

Managed via Alembic (`alembic/versions/`):
- `0001_phase1_foundation` — `model_configurations` and `request_logs`
- `0002_registry_routing` — pricing/capabilities, `request_attempts`, mock model seeds
- `0003_response_cache` — `cache_entries` with unique SHA-256 `cache_key`
- `0004_budgets_and_accounting` — `budget_configurations`, `budget_reservations`, accounting fields
- `0005_semantic_cache` — `pgvector` extension, `semantic_cache_entries` (`Vector(768)` + HNSW index)
- `0006_intelligence_adaptive` — `benchmark_results`, `model_performance_stats`, `request_feedback`, task metadata
- `0007_cloud_providers` — `provider_configurations` (encrypted API keys) and model pricing metadata

---

## Verification & Benchmarks

```powershell
# Backend lint, format check, and unit/API tests
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync pytest -p no:cacheprovider   # 71 passed, 2 skipped (live Ollama / PG gated)

# Frontend unit/UI tests
cd frontend && npm run test                   # 4 passed (Vitest)

# Reproducible benchmark scripts
uv run python scripts/benchmark_local.py --output benchmark_results.csv
uv run python scripts/benchmark_semantic_cache.py --threshold 0.95
uv run python scripts/benchmark_adaptive_overhead.py
```

---

## Troubleshooting

- **Ollama shows `available: false`:** Ensure `ollama serve` is running at `http://localhost:11434` (or update `OLLAMA_BASE_URL`). `MockProvider` and cloud providers remain operational when Ollama is offline.
- **Database `/ready` returns 503:** Verify Docker PostgreSQL is running (`docker compose up -d db`) and migrations are applied (`uv run alembic upgrade head`).
- **Cloud API key encryption error:** Set `PROVIDER_ENCRYPTION_KEY` in `.env` before saving cloud provider credentials.
