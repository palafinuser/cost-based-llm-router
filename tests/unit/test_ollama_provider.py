import httpx
import pytest

from llm_router.errors import (
    InvalidProviderResponseError,
    ProviderError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from llm_router.providers.ollama import OllamaProvider
from llm_router.providers.registry import ProviderRegistry
from llm_router.schemas.requests import ChatRequest


def _make_provider(handler) -> OllamaProvider:
    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport)
    return OllamaProvider(base_url="http://localhost:11434", timeout_ms=5000, client=client)


def test_ollama_provider_success_normalizes_content_tokens_and_durations():
    captured_payload = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        captured_payload.update(json.loads(request.content.decode("utf-8")))
        assert request.url.path == "/api/chat"
        return httpx.Response(
            200,
            json={
                "model": "llama3.2:1b",
                "message": {"role": "assistant", "content": "Binary search splits sorted input."},
                "done": True,
                "done_reason": "stop",
                "total_duration": 150_000_000,
                "prompt_eval_duration": 25_000_000,
                "eval_duration": 100_000_000,
                "prompt_eval_count": 12,
                "eval_count": 18,
            },
        )

    provider = _make_provider(handler)
    req = ChatRequest(prompt="Explain binary search", temperature=0.3, max_tokens=128)
    result = provider.generate(req, "llama3.2:1b")

    assert captured_payload["model"] == "llama3.2:1b"
    assert captured_payload["stream"] is False
    assert captured_payload["messages"] == [{"role": "user", "content": "Explain binary search"}]
    assert captured_payload["options"] == {"temperature": 0.3, "num_predict": 128}

    assert result.content == "Binary search splits sorted input."
    assert result.provider == "ollama"
    assert result.model == "llama3.2:1b"
    assert result.input_tokens == 12
    assert result.output_tokens == 18
    assert result.input_tokens + result.output_tokens == 30
    assert result.finish_reason == "stop"
    assert result.total_duration_ms == 150.0
    assert result.prompt_eval_duration_ms == 25.0
    assert result.eval_duration_ms == 100.0


def test_ollama_provider_timeout_raises_provider_timeout_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    provider = _make_provider(handler)
    with pytest.raises(ProviderTimeoutError):
        provider.generate(ChatRequest(prompt="hello"), "llama3.2:1b")


def test_ollama_provider_connection_error_raises_provider_unavailable_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    provider = _make_provider(handler)
    with pytest.raises(ProviderUnavailableError):
        provider.generate(ChatRequest(prompt="hello"), "llama3.2:1b")


def test_ollama_provider_missing_model_raises_non_retryable_provider_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model 'unknown' not found"})

    provider = _make_provider(handler)
    with pytest.raises(ProviderError) as exc_info:
        provider.generate(ChatRequest(prompt="hello"), "unknown")
    assert not isinstance(exc_info.value, ProviderUnavailableError)
    assert not isinstance(exc_info.value, ProviderTimeoutError)


def test_ollama_provider_invalid_response_raises_invalid_provider_response_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json")

    provider = _make_provider(handler)
    with pytest.raises(InvalidProviderResponseError):
        provider.generate(ChatRequest(prompt="hello"), "llama3.2:1b")


def test_ollama_provider_empty_content_raises_invalid_provider_response_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "   "}})

    provider = _make_provider(handler)
    with pytest.raises(InvalidProviderResponseError):
        provider.generate(ChatRequest(prompt="hello"), "llama3.2:1b")


def test_provider_registry_resolves_ollama():
    provider = OllamaProvider()
    registry = ProviderRegistry([provider])
    assert registry.get("ollama") is provider
