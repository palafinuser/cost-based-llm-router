from decimal import Decimal

import httpx
import pytest
from cryptography.fernet import Fernet

from llm_router.errors import (
    InvalidProviderResponseError,
    ProviderAuthenticationError,
    ProviderError,
    ProviderQuotaError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from llm_router.providers.anthropic_provider import AnthropicProvider
from llm_router.providers.gemini_provider import GeminiProvider
from llm_router.providers.openai_compatible import OpenAICompatibleProvider
from llm_router.schemas.requests import ChatRequest
from llm_router.services.encryption import EncryptionConfigError, SecretEncryptor, mask_api_key


def test_secret_encryptor_and_masking():
    key = Fernet.generate_key().decode()
    enc = SecretEncryptor(key)
    secret = "sk-test-1234567890abcdef"
    cipher = enc.encrypt(secret)
    assert cipher != secret
    assert secret not in cipher
    assert enc.decrypt(cipher) == secret
    assert mask_api_key(secret) == "••••cdef"

    with pytest.raises(EncryptionConfigError):
        SecretEncryptor(None)

    other = SecretEncryptor(Fernet.generate_key().decode())
    with pytest.raises(EncryptionConfigError):
        other.decrypt(cipher)


def test_openai_compatible_adapter_success_errors_and_discovery():
    def ok_handler(req: httpx.Request) -> httpx.Response:
        assert req.headers.get("Authorization") == "Bearer sk-test"
        if req.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "gpt-4o-mini",
                            "context_length": 128000,
                            "pricing": {"prompt": "0.00000015", "completion": "0.0000006"},
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-1",
                "model": "gpt-4o-mini",
                "choices": [{"message": {"content": "Hello from OpenAI"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 7},
            },
        )

    adapter = OpenAICompatibleProvider(
        name="openai",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        client=httpx.Client(transport=httpx.MockTransport(ok_handler)),
    )
    res = adapter.generate(ChatRequest(prompt="hi"), "gpt-4o-mini")
    assert res.content == "Hello from OpenAI"
    assert res.input_tokens == 5
    assert res.output_tokens == 7
    assert adapter.test_connection().status == "connected"
    models = adapter.discover_models()
    assert len(models) == 1
    assert models[0].model_name == "gpt-4o-mini"
    assert models[0].input_price_per_million == Decimal("0.150000")

    for status_code, exc_cls in (
        (401, ProviderAuthenticationError),
        (402, ProviderQuotaError),
        (429, ProviderRateLimitError),
        (404, ProviderError),
        (503, ProviderUnavailableError),
    ):
        err_adapter = OpenAICompatibleProvider(
            name="openai",
            base_url="https://api.openai.com/v1",
            api_key="sk-bad",
            client=httpx.Client(
                transport=httpx.MockTransport(
                    lambda _r, sc=status_code: httpx.Response(sc, text="err")
                )
            ),
        )
        with pytest.raises(exc_cls):
            err_adapter.generate(ChatRequest(prompt="hi"), "gpt-4o-mini")

    timeout_adapter = OpenAICompatibleProvider(
        name="openai",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("timeout", request=r))
            )
        ),
    )
    with pytest.raises(ProviderTimeoutError):
        timeout_adapter.generate(ChatRequest(prompt="hi"), "gpt-4o-mini")

    malformed_adapter = OpenAICompatibleProvider(
        name="openai",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        client=httpx.Client(
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=b"bad"))
        ),
    )
    with pytest.raises(InvalidProviderResponseError):
        malformed_adapter.generate(ChatRequest(prompt="hi"), "gpt-4o-mini")


def test_anthropic_and_gemini_adapters():
    def anth_handler(req: httpx.Request) -> httpx.Response:
        assert req.headers.get("x-api-key") == "sk-ant"
        if req.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={"data": [{"id": "claude-3-5-sonnet", "display_name": "Claude 3.5 Sonnet"}]},
            )
        return httpx.Response(
            200,
            json={
                "id": "msg_1",
                "model": "claude-3-5-sonnet",
                "content": [{"type": "text", "text": "Hello from Claude"}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 10, "output_tokens": 12},
            },
        )

    anth = AnthropicProvider(
        api_key="sk-ant", client=httpx.Client(transport=httpx.MockTransport(anth_handler))
    )
    ares = anth.generate(ChatRequest(prompt="hi"), "claude-3-5-sonnet")
    assert ares.content == "Hello from Claude"
    assert ares.input_tokens == 10
    assert anth.discover_models()[0].model_name == "claude-3-5-sonnet"

    def gem_handler(req: httpx.Request) -> httpx.Response:
        assert req.headers.get("x-goog-api-key") == "gem-key"
        assert "gem-key" not in str(req.url)
        if req.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/gemini-2.0-flash",
                            "displayName": "Gemini 2.0 Flash",
                            "inputTokenLimit": 1048576,
                            "supportedGenerationMethods": ["generateContent"],
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": "Hello from Gemini"}]}, "finishReason": "STOP"}
                ],
                "usageMetadata": {"promptTokenCount": 6, "candidatesTokenCount": 8},
            },
        )

    gem = GeminiProvider(
        api_key="gem-key", client=httpx.Client(transport=httpx.MockTransport(gem_handler))
    )
    gres = gem.generate(ChatRequest(prompt="hi"), "gemini-2.0-flash")
    assert gres.content == "Hello from Gemini"
    assert gres.output_tokens == 8
    gmodels = gem.discover_models()
    assert gmodels[0].model_name == "gemini-2.0-flash"
    assert gmodels[0].context_window == 1048576
