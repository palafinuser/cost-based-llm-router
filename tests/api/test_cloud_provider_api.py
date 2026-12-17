from cryptography.fernet import Fernet

from llm_router.api import routes
from llm_router.config import Settings, get_settings
from llm_router.errors import ProviderUnavailableError
from llm_router.main import app
from llm_router.providers import registry as provider_registry
from llm_router.providers.base import LLMProvider
from llm_router.providers.schemas import DiscoveredModelInfo, ProviderHealthResult, ProviderResult


class FakeCloudAdapter(LLMProvider):
    def __init__(self, name: str, should_fail: bool = False):
        self.name = name
        self.should_fail = should_fail

    def generate(self, request, model: str) -> ProviderResult:
        if self.should_fail:
            raise ProviderUnavailableError(f"{self.name} down")
        return ProviderResult(
            content=f"Cloud reply from {model}",
            provider=self.name,
            model=model,
            input_tokens=4,
            output_tokens=6,
        )

    def test_connection(self) -> ProviderHealthResult:
        return ProviderHealthResult(status="connected", message="OK", http_status=200, latency_ms=5)

    def discover_models(self) -> list[DiscoveredModelInfo]:
        return [
            DiscoveredModelInfo(
                model_name="gpt-4o-mini",
                display_name="GPT-4o mini",
                context_window=128000,
                capabilities=["chat"],
            )
        ]


def test_cloud_provider_lifecycle_routing_fallback_and_secret_safety(client, monkeypatch):
    fernet_key = Fernet.generate_key().decode()
    test_settings = Settings(provider_encryption_key=fernet_key)
    app.dependency_overrides[get_settings] = lambda: test_settings

    fake_adapter = FakeCloudAdapter("openai")
    monkeypatch.setattr(routes, "instantiate_cloud_provider", lambda cfg, s: fake_adapter)
    monkeypatch.setattr(
        provider_registry, "instantiate_cloud_provider", lambda cfg, s: fake_adapter
    )

    try:
        # 1. Presets list
        presets = client.get("/providers/presets")
        assert presets.status_code == 200
        assert any(p["provider_type"] == "openai" for p in presets.json())

        # 2. Create provider config -> secret encrypted and masked
        secret = "sk-super-secret-9999"
        created = client.post(
            "/providers/configs",
            json={"provider_type": "openai", "api_key": secret},
        )
        assert created.status_code == 201
        body = created.json()
        assert body["provider_id"] == "openai"
        assert body["has_api_key"] is True
        assert secret not in str(body)
        assert body["api_key_hint"] == "••••9999"

        # 3. Empty api_key in PATCH must NOT overwrite existing key
        patched = client.patch("/providers/configs/openai", json={"api_key": ""})
        assert patched.status_code == 200
        assert patched.json()["has_api_key"] is True
        assert patched.json()["api_key_hint"] == "••••9999"

        # 4. Test connection & discover models
        test_res = client.post("/providers/configs/openai/test")
        assert test_res.status_code == 200
        assert test_res.json()["status"] == "connected"

        disc = client.get("/providers/configs/openai/models")
        assert disc.status_code == 200
        assert disc.json()["models"][0]["model_name"] == "gpt-4o-mini"
        assert disc.json()["models"][0]["pricing_known"] is False

        # 5. Register discovered model with known pricing and route to it
        reg = client.post(
            "/models",
            json={
                "model_identifier": "openai/gpt-4o-mini",
                "provider_name": "openai",
                "model_name": "gpt-4o-mini",
                "quality_tier": "high",
                "input_price_per_million": 0.15,
                "output_price_per_million": 0.60,
                "pricing_known": True,
                "pricing_source": "manual",
                "expected_latency_ms": 150,
                "max_context_tokens": 128000,
                "capabilities": ["chat"],
                "enabled": True,
            },
        )
        assert reg.status_code == 201

        chat_res = client.post(
            "/chat",
            json={"prompt": "Say hello", "model": "openai/gpt-4o-mini"},
        )
        assert chat_res.status_code == 200
        assert chat_res.json()["routing"]["provider"] == "openai"
        assert chat_res.json()["usage_source"] == "provider"
        assert secret not in chat_res.text

        # 6. Cross-provider fallback: openai fails -> falls back to mock-small
        fake_adapter.should_fail = True
        fb_res = client.post(
            "/chat",
            json={"prompt": "Fallback test", "policy": "cost_first"},
        )
        assert fb_res.status_code == 200
        assert fb_res.json()["routing"]["fallback_used"] is True
        assert fb_res.json()["routing"]["selected_model"] == "mock-small"

        # 7. Disable provider -> its models are excluded from routing
        disabled = client.patch("/providers/configs/openai", json={"enabled": False})
        assert disabled.status_code == 200
        blocked = client.post(
            "/chat",
            json={"prompt": "Should fail", "model": "openai/gpt-4o-mini"},
        )
        assert blocked.status_code == 503
        assert blocked.json()["error"]["code"] == "NO_ELIGIBLE_MODEL"

        # 8. Delete provider
        deleted = client.delete("/providers/configs/openai")
        assert deleted.status_code == 204
    finally:
        app.dependency_overrides.pop(get_settings, None)
