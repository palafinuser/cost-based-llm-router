# Cost-Aware Model Router

A FastAPI middleware gateway that routes LLM requests across registered models using cost, quality, and latency constraints, reuses compatible responses via a PostgreSQL-backed exact cache, enforces global spending budgets, and exposes usage/cost analytics.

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
uv run pytest -p no:cacheprovider
```

## Endpoints

### Core & Registry
- `GET /health` — process health; never checks the database.
- `GET /ready` — returns 200 only when PostgreSQL is reachable.
- `POST /chat` — validates, routes, checks cache/budget, invokes provider (with fallback), and records usage.
- `GET /models` — returns models from the persistent registry.
- `POST /models` — registers or updates a model in `model_configurations` (e.g., local Ollama models).
- `GET /providers` — returns availability for registered providers (`mock`, `ollama`).
- `GET /providers/ollama/models` — discovers locally installed Ollama models (`GET /api/tags`) and shows registration/enabled status.

### Caching
- `POST /cache/cleanup` — deletes expired entries from `cache_entries` and returns `{"deleted_entries": N}`.

### Budget Management
- `GET /budgets` — returns the global budget configuration and current period spending/remaining balance.
- `PUT /budgets` — creates or updates the global budget (`limit`, `period`: `"daily"` | `"monthly"`, `enabled`).
- `GET /budgets/usage` — returns configured budget, current spending, reserved amount, remaining budget, percentage consumed, processed request count, and rejected request count.

### Analytics
- `GET /analytics/overview` — totals for requests, successes, failures, rejections, cache hits/rate, tokens, recorded cost, estimated cache savings, average latency, and fallbacks.
- `GET /analytics/models` — per-model request count, token usage, recorded cost, average latency, and failure count.
- `GET /analytics/usage` — daily aggregated request count, token usage, recorded cost, and cache hits.
- `GET /analytics/recent-requests?limit=20&offset=0` — paginated request metadata (no prompt text or secrets).

## Request Execution Flow

1. Validate the incoming `ChatRequest`.
2. Run `RoutingEngine` to select an eligible model (`model: "auto"` or explicit model override).
3. Check the exact-match response cache for the selected model and request parameters. On a hit, increment `hit_count`, record `avoided_cost` with `recorded_cost = 0` and `usage_source = "cache"`, and return without invoking a provider or reserving budget.
4. On a cache miss, check and reserve the pre-call `estimated_cost` against the active global budget (`BudgetExceededError` returns HTTP 429 and logs `status="rejected"` without calling any provider).
5. Invoke the selected provider. On retryable failures, release the failed reservation, select the next eligible fallback model, and re-verify the budget before invoking the fallback provider.
6. Calculate `recorded_cost` from reported token usage and model pricing, settle the reservation, store successful responses in `cache_entries`, and persist the `request_logs` and `request_attempts` records.

## Exact Response Caching

- **Cache Key:** Deterministic SHA-256 hash of normalized `prompt`, `model_identifier`, `model_name`, `provider`, `quality_requirement`, sorted `required_capabilities`, `temperature`, and `max_tokens`.
- **TTL Configuration:** Controlled via `CACHE_ENABLED` (default `true`) and `CACHE_TTL_SECONDS` (default `3600` seconds) in `.env` / `Settings`.
- **Correctness:** Expired entries are never returned; failed or empty responses are never cached; cache hits do not create `request_attempts` rows.

## Cost Accounting & Simulated Usage

- **Pre-call `estimated_cost`:** Computed from whitespace token approximation and `DEFAULT_OUTPUT_TOKENS` (default `32`) for routing and budget reservation.
- **Post-call `recorded_cost`:** Computed from provider-reported `input_tokens` and `output_tokens` using the model registry's per-million-token pricing.
- **Simulated vs. Local vs. Actual:** Mock provider usage is explicitly labeled `usage_source: "simulated"`. Local Ollama inference is labeled `usage_source: "local"` with `$0` API pricing by default. If a provider omits token counts, `recorded_cost` falls back to `estimated_cost` with `usage_source: "estimated"`. Cache hits record `recorded_cost: 0` and track savings separately in `avoided_cost` (`usage_source: "cache"`).

## Database Migrations

- `0001_phase1` — `model_configurations` and `request_logs`.
- `0002_registry` — model pricing/capabilities, routing metadata, `request_attempts`, and mock model seed data.
- `0003_response_cache` — `cache_entries` table with unique `cache_key` and expiration index.
- `0004_budgets_and_accounting` — `budget_configurations`, `budget_reservations`, and accounting columns on `request_logs`.
- `0005_semantic_cache` — enables PostgreSQL `pgvector` extension (`CREATE EXTENSION IF NOT EXISTS vector`), adds `semantic_cache_entries` with `Vector(768)` + HNSW cosine index, and adds `request_logs.cache_type`.
- `0006_intelligence_adaptive` — adds `task_scores`, `profile_source`, and `last_evaluated_at` to `model_configurations`; adds `task_category`, `task_complexity`, and `exploration_used` to `request_logs`; creates `benchmark_results`, `model_performance_stats`, and `request_feedback`.

## Model Intelligence & Adaptive Routing

- **Task Classification (`RuleBasedTaskClassifier`):** Classifies incoming prompts into `general`, `coding`, `reasoning`, `mathematics`, `summarization`, `creative`, or `extraction` with complexity (`low`/`medium`/`high`) in `< 1 ms` without modifying the original prompt or calling an LLM.
- **Benchmark Profiling (`POST /models/{id}/benchmark`):** Evaluates a registered model on a deterministic 7-category task suite, stores normalized `task_scores` (`0.0–1.0`), records `benchmark_results`, and optionally updates `quality_tier`.
- **Adaptive Policy (`policy: "adaptive"`):** Applies all hard constraints first, then uses an Upper Confidence Bound (UCB) bandit over observed EMA performance (`model_performance_stats`), task-specific `task_scores`, normalized cost/latency, and bounded user feedback (`POST /feedback`).
- **Explainability & Analytics:** `POST /chat` returns `routing.task_classification`, `routing.exploration_used`, and `routing.adaptive_scores`. `GET /analytics/performance` exposes per-model, per-task statistics.

```powershell
# Measure routing overhead
uv run python scripts/benchmark_adaptive_overhead.py
```

## Semantic Caching (pgvector + Ollama Embeddings)

Semantic caching is an optional layer **behind** exact-match caching (disabled by default):

1. **Exact Cache First:** `CacheService` checks `cache_entries` using the SHA-256 key. Exact hits return immediately (`cache_type="exact"`) without calling Ollama's embedding endpoint.
2. **Embedding Generation:** If enabled (`SEMANTIC_CACHE_ENABLED=true`), `OllamaEmbeddingProvider` calls `POST /api/embed` with `OLLAMA_EMBEDDING_MODEL` (default `nomic-embed-text`).
3. **Vector Similarity + Compatibility:** `SemanticCacheRepository` queries `semantic_cache_entries` using `pgvector` cosine distance (`<=>`), where `cosine_similarity = 1 - cosine_distance`. Candidate entries must satisfy `cosine_similarity >= SEMANTIC_CACHE_SIMILARITY_THRESHOLD` (default `0.95`), unexpired TTL (`SEMANTIC_CACHE_TTL_SECONDS`), and matching `model_identifier`, `model_name`, `provider`, `embedding_model`, `quality_requirement`, `required_capabilities`, `temperature`, and `max_tokens`.
4. **Graceful Degradation:** If Ollama is offline, `nomic-embed-text` is missing, or `pgvector` is unavailable, semantic lookup logs a warning, falls back to a cache miss, and continues normal routing and provider execution.

### Setup & Configuration

```powershell
# 1. Start pgvector-enabled PostgreSQL (compose.yaml uses pgvector/pgvector:pg17)
docker compose up -d db
uv run alembic upgrade head

# 2. Pull the local embedding model in Ollama
ollama pull nomic-embed-text
```

Environment variables in `.env`:

- `SEMANTIC_CACHE_ENABLED=false` (set `true` to enable)
- `SEMANTIC_CACHE_SIMILARITY_THRESHOLD=0.95`
- `SEMANTIC_CACHE_TTL_SECONDS=3600`
- `OLLAMA_EMBEDDING_MODEL=nomic-embed-text`
- `OLLAMA_EMBEDDING_TIMEOUT_MS=10000`
- `SEMANTIC_CACHE_EMBEDDING_DIMENSIONS=768`

### Semantic Cache Benchmark & Threshold Tuning

```powershell
uv run python scripts/benchmark_semantic_cache.py --threshold 0.95
```

- Raise `SEMANTIC_CACHE_SIMILARITY_THRESHOLD` (e.g., `0.96–0.98`) if `false_positives > 0` on related-but-different prompts.
- Lower it slightly (e.g., `0.90–0.93`) if paraphrased prompts miss too often.
- Automated PostgreSQL `pgvector` integration tests can be run by setting `TEST_POSTGRES_URL` to a `pgvector`-enabled PostgreSQL connection string.

## Example `curl` Commands

```bash
# 1. Configure a monthly global budget
curl -X PUT http://127.0.0.1:8000/budgets \
  -H "Content-Type: application/json" \
  -d '{"limit": 10.0, "period": "monthly", "enabled": true}'

# 2. Send a chat request (cache miss)
curl -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Explain binary search.", "policy": "cost_first"}'

# 3. Repeat the same request (cache hit)
curl -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Explain binary search.", "policy": "cost_first"}'

# 4. Inspect budget usage and analytics
curl http://127.0.0.1:8000/budgets/usage
curl http://127.0.0.1:8000/analytics/overview
curl http://127.0.0.1:8000/analytics/models
curl http://127.0.0.1:8000/analytics/usage
curl "http://127.0.0.1:8000/analytics/recent-requests?limit=10&offset=0"

# 5. Clean up expired cache entries
curl -X POST http://127.0.0.1:8000/cache/cleanup
```

## Ollama Local Inference Setup

1. **Install Ollama:** Download from [ollama.com](https://ollama.com) (or `winget install Ollama.Ollama` on Windows).
2. **Start Ollama & pull a model:**
   ```powershell
   ollama serve
   ollama pull llama3.2:1b
   ollama list
   ```
3. **Check provider availability & discover local models:**
   ```bash
   curl http://127.0.0.1:8000/providers
   curl http://127.0.0.1:8000/providers/ollama/models
   ```
4. **Register a local Ollama model with the router:**
   ```bash
   curl -X POST http://127.0.0.1:8000/models \
     -H "Content-Type: application/json" \
     -d '{
       "model_identifier": "ollama-llama3.2-1b",
       "provider_name": "ollama",
       "model_name": "llama3.2:1b",
       "quality_tier": "medium",
       "expected_latency_ms": 800,
       "max_context_tokens": 8192,
       "capabilities": ["chat"],
       "enabled": true
     }'
   ```
5. **Submit a prompt to the local model:**
   ```bash
   curl -X POST http://127.0.0.1:8000/chat \
     -H "Content-Type: application/json" \
     -d '{"prompt": "Explain binary search in two sentences.", "model": "ollama-llama3.2-1b"}'
   ```

## Streamlit Testing Interface

Install frontend dependencies and launch Streamlit (while FastAPI is running on `http://127.0.0.1:8000`):

```powershell
uv pip install -r frontend/requirements.txt
uv run streamlit run frontend/app.py
```

Pages included: **Playground**, **Analytics**, **History**, **Budget and Cache**, and **Models**.

## Local Benchmark Script

Compare `mock-small`, `mock-large`, registered Ollama models, and `auto` routing policies on a fixed 5-prompt set:

```powershell
uv run python scripts/benchmark_local.py --output benchmark_results.csv
```

## Troubleshooting

- **Ollama shows `available: false`:** Ensure `ollama serve` is running on `http://localhost:11434` (or update `OLLAMA_BASE_URL` in `.env`). Mock routing continues to work even when Ollama is offline.
- **Ollama request times out:** Increase `OLLAMA_TIMEOUT_MS` in `.env` (default `30000`) for larger models or cold model loads.
- **Database connection errors on `/ready`:** Ensure PostgreSQL is running (`docker compose up -d db`) and `uv run alembic upgrade head` has been applied.
