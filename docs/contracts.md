# Phase 1 contracts

`POST /chat` accepts a non-blank `prompt`, optional `model` (`auto` by default), a policy (`cost_first`, `balanced`, or `quality_first`), quality requirement, non-negative `max_cost`, and positive `max_latency_ms`. Unknown fields are rejected.

The successful response contains a UUID `request_id`, simulated response content, nested routing and usage data, zero simulated cost, latency, `cache_hit: false`, and `status: completed`. Routing explanation explicitly notes that routing is not yet implemented.

Providers implement `generate(ChatRequest, model) -> ProviderResult`. Phase 1 ships `MockProvider`, which supports `mock-small` and `mock-large`; `simulate_failure` is a test-only request option.

Errors are shaped as `{ "error": { "code": "...", "message": "...", "request_id": "..." } }`. Validation errors use `VALIDATION_ERROR`; provider availability errors use `PROVIDER_UNAVAILABLE`.

`model_configurations` stores enabled provider/model metadata. `request_logs` stores an idempotent request UUID, provider/model, lifecycle status, simulated usage/cost, latency, error code, and timestamp.
