# Phase 2 contracts

`POST /chat` accepts a non-blank `prompt`, optional `model` (`auto` by default), a policy (`cost_first`, `balanced`, or `quality_first`), quality requirement, non-negative `max_cost`, positive `max_latency_ms`, and optional `required_capabilities`. Unknown fields are rejected. `auto` delegates selection to the router; a named model is an explicit override and is still eligibility-checked.

The successful response contains a UUID `request_id`, simulated response content, nested routing and usage data, estimated cost, actual latency, `cache_hit: false`, and `status: completed`. Routing reports selected model/provider, expected latency, candidates, excluded models/reasons, and whether fallback was used.

Providers implement `generate(ChatRequest, model) -> ProviderResult`. `MockProvider` supports `mock-small` and `mock-large`; `simulate_failure` and `simulate_failure_models` are deterministic test-only options. Retryable unavailable/timeout/rate-limit errors fall back to the next eligible model. Authentication errors do not.

Errors are shaped as `{ "error": { "code": "...", "message": "...", "request_id": "..." } }`. Validation errors use `VALIDATION_ERROR`; provider availability errors use `PROVIDER_UNAVAILABLE`.

`model_configurations` is the model registry. It stores stable model ID, provider/model names, enabled state, configured quality tier (`low`, `medium`, `high`), mock per-million token prices, expected latency, context limit, and capabilities. These are configured estimates, not measured provider guarantees.

`request_logs` stores the final outcome plus routing policy/reason and expected latency. `request_attempts` records every selected provider/model attempt so a failed primary and successful fallback remain visible.
