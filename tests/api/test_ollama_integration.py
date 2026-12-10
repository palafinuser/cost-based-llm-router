import os
from decimal import Decimal

import httpx
import pytest

from llm_router.api.routes import get_provider_registry
from llm_router.main import app
from llm_router.providers.mock import MockProvider
from llm_router.providers.ollama import OllamaProvider
from llm_router.providers.registry import ProviderRegistry


def _override_providers(handler):
    ollama = OllamaProvider(
        base_url="http://localhost:11434",
        timeout_ms=5000,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    registry = ProviderRegistry([MockProvider(), ollama])
    app.dependency_overrides[get_provider_registry] = lambda: registry


def test_providers_and_ollama_discovery_when_available(client):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(
            200, json={"models": [{"name": "llama3.2:1b"}, {"name": "qwen2.5:3b"}]}
        )

    _override_providers(handler)
    try:
        providers_resp = client.get("/providers")
        assert providers_resp.status_code == 200
        by_name = {p["name"]: p for p in providers_resp.json()["providers"]}
        assert by_name["mock"]["available"] is True
        assert by_name["ollama"]["available"] is True
        assert by_name["ollama"]["models_available"] == 2

        # Before registration, discovered models are not registered
        disc1 = client.get("/providers/ollama/models").json()
        assert disc1["available"] is True
        assert disc1["models"][0]["registered"] is False

        # Register one Ollama model
        reg = client.post(
            "/models",
            json={
                "model_identifier": "ollama-llama3.2-1b",
                "provider_name": "ollama",
                "model_name": "llama3.2:1b",
                "quality_tier": "medium",
                "expected_latency_ms": 500,
                "capabilities": ["chat"],
            },
        )
        assert reg.status_code == 201
        assert Decimal(reg.json()["input_price_per_million"]) == Decimal("0")

        disc2 = client.get("/providers/ollama/models").json()
        by_model = {m["model_name"]: m for m in disc2["models"]}
        assert by_model["llama3.2:1b"]["registered"] is True
        assert by_model["llama3.2:1b"]["enabled"] is True
        assert by_model["llama3.2:1b"]["model_identifiers"] == ["ollama-llama3.2-1b"]
        assert by_model["qwen2.5:3b"]["registered"] is False
    finally:
        app.dependency_overrides.pop(get_provider_registry, None)


def test_unavailable_ollama_does_not_break_health_or_mock_chat(client):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    _override_providers(handler)
    try:
        assert client.get("/health").status_code == 200
        providers_resp = client.get("/providers")
        assert providers_resp.status_code == 200
        by_name = {p["name"]: p for p in providers_resp.json()["providers"]}
        assert by_name["mock"]["available"] is True
        assert by_name["ollama"]["available"] is False

        disc = client.get("/providers/ollama/models")
        assert disc.status_code == 200
        assert disc.json() == {"available": False, "models": []}

        chat_resp = client.post("/chat", json={"prompt": "Hello mock", "model": "mock-small"})
        assert chat_resp.status_code == 200
        assert chat_resp.json()["usage_source"] == "simulated"
    finally:
        app.dependency_overrides.pop(get_provider_registry, None)


def test_ollama_chat_cache_budget_and_fallback_integration(client):
    chat_calls = 0
    fail_ollama = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal chat_calls
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "llama3.2:1b"}]})
        chat_calls += 1
        if fail_ollama:
            raise httpx.ConnectError("connection refused", request=request)
        return httpx.Response(
            200,
            json={
                "model": "llama3.2:1b",
                "message": {"role": "assistant", "content": "Local Ollama answer."},
                "done": True,
                "done_reason": "stop",
                "total_duration": 80_000_000,
                "prompt_eval_count": 7,
                "eval_count": 11,
            },
        )

    _override_providers(handler)
    try:
        client.post(
            "/models",
            json={
                "model_identifier": "ollama-local",
                "provider_name": "ollama",
                "model_name": "llama3.2:1b",
                "quality_tier": "medium",
                "expected_latency_ms": 400,
                "capabilities": ["chat"],
            },
        )

        # 1. Cache miss -> invokes Ollama, usage_source="local", recorded_cost=0
        r1 = client.post("/chat", json={"prompt": "What is a hash table?", "model": "ollama-local"})
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["response"] == "Local Ollama answer."
        assert b1["cache_hit"] is False
        assert b1["usage_source"] == "local"
        assert Decimal(b1["recorded_cost"]) == Decimal("0")
        assert b1["usage"] == {"input_tokens": 7, "output_tokens": 11, "total_tokens": 18}
        assert chat_calls == 1

        # 2. Repeated compatible request -> cache hit, no second provider call
        r2 = client.post("/chat", json={"prompt": "What is a hash table?", "model": "ollama-local"})
        assert r2.status_code == 200
        assert r2.json()["cache_hit"] is True
        assert chat_calls == 1

        # 3. Budget rejection prevents provider invocation on mock-large
        client.put("/budgets", json={"limit": 0.0001, "period": "daily", "enabled": True})
        r_rej = client.post("/chat", json={"prompt": "Expensive call", "model": "mock-large"})
        assert r_rej.status_code == 429
        assert chat_calls == 1

        # 4. Ollama failure falls back to next eligible model (mock-small) while respecting constraints
        client.put("/budgets", json={"limit": 10.0, "period": "daily", "enabled": True})
        fail_ollama = True
        r_fb = client.post(
            "/chat",
            json={
                "prompt": "Fallback from local",
                "policy": "cost_first",
                "quality_requirement": "basic",
            },
        )
        assert r_fb.status_code == 200
        assert r_fb.json()["routing"]["fallback_used"] is True
        assert r_fb.json()["routing"]["selected_model"] == "mock-small"
        assert r_fb.json()["usage_source"] == "simulated"
        assert chat_calls == 2

        # 5. Disable and re-enable registered model via PATCH /models/{model_identifier}
        disabled = client.patch("/models/ollama-local", json={"enabled": False})
        assert disabled.status_code == 200
        assert disabled.json()["enabled"] is False

        reenabled = client.patch("/models/ollama-local", json={"enabled": True})
        assert reenabled.status_code == 200
        assert reenabled.json()["enabled"] is True

        missing = client.patch("/models/non-existent", json={"enabled": False})
        assert missing.status_code == 404
    finally:
        app.dependency_overrides.pop(get_provider_registry, None)


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_OLLAMA") != "1",
    reason="Set RUN_LIVE_OLLAMA=1 to run against a live local Ollama server.",
)
def test_live_ollama_optional():
    provider = OllamaProvider()
    models = provider.list_local_models()
    assert len(models) >= 1
    from llm_router.schemas.requests import ChatRequest

    result = provider.generate(ChatRequest(prompt="Reply with OK."), models[0])
    assert result.content.strip()
