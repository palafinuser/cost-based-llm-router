import threading
from typing import Any

import httpx

from llm_router.errors import (
    InvalidProviderResponseError,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from llm_router.schemas.requests import ChatRequest

from .base import LLMProvider
from .schemas import ProviderResult


def _ns_to_ms(value: Any) -> float | None:
    if isinstance(value, (int, float)) and value >= 0:
        return round(float(value) / 1_000_000.0, 3)
    return None


class OllamaProvider(LLMProvider):
    """Synchronous provider adapter for local Ollama inference via HTTP."""

    name = "ollama"

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        timeout_ms: int = 30000,
        keep_alive: str = "5m",
        max_concurrent_requests: int = 2,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_ms / 1000.0
        self.keep_alive = keep_alive
        self._semaphore = threading.BoundedSemaphore(max(1, max_concurrent_requests))
        self._client = client
        self._pooled_client: httpx.Client | None = None

    def _get_client(self) -> httpx.Client:
        if self._client is not None:
            return self._client
        if self._pooled_client is None:
            self._pooled_client = httpx.Client(
                timeout=self.timeout_seconds,
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._pooled_client

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        return self._get_client().request(method, f"{self.base_url}{path}", **kwargs)

    def generate(self, request: ChatRequest, model: str) -> ProviderResult:
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": request.prompt}],
            "stream": False,
            "keep_alive": self.keep_alive,
        }
        options: dict[str, Any] = {}
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if request.max_tokens is not None:
            options["num_predict"] = request.max_tokens
        if options:
            payload["options"] = options

        try:
            with self._semaphore:
                response = self._request("POST", "/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Ollama request timed out.") from exc
        except (httpx.ConnectError, httpx.NetworkError, httpx.TransportError) as exc:
            raise ProviderUnavailableError("Ollama server is unavailable.") from exc

        if response.status_code == 429:
            raise ProviderRateLimitError("Ollama rate limit reached.")
        if response.status_code == 404:
            raise ProviderError(
                f"Ollama model '{model}' is not loaded or not found. Run 'ollama pull {model}'."
            )
        if response.status_code >= 500:
            raise ProviderUnavailableError("Ollama server returned a server error.")
        if response.status_code in (400, 422):
            raise ProviderError(f"Ollama rejected the request (status {response.status_code}).")
        if response.status_code >= 400:
            raise ProviderError(
                f"Ollama returned an unexpected error (status {response.status_code})."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise InvalidProviderResponseError("Ollama returned invalid JSON.") from exc

        if not isinstance(data, dict):
            raise InvalidProviderResponseError("Ollama returned a non-object JSON payload.")
        if "error" in data:
            raise ProviderError("Ollama failed to generate a response.")

        message = data.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise InvalidProviderResponseError("Ollama response is missing message content.")

        content = message["content"]
        if not content.strip():
            raise InvalidProviderResponseError("Ollama returned an empty response.")

        prompt_eval_count = data.get("prompt_eval_count", 0)
        eval_count = data.get("eval_count", 0)
        if not isinstance(prompt_eval_count, int) or prompt_eval_count < 0:
            raise InvalidProviderResponseError("Ollama returned an invalid prompt_eval_count.")
        if not isinstance(eval_count, int) or eval_count < 0:
            raise InvalidProviderResponseError("Ollama returned an invalid eval_count.")

        finish_reason = str(data.get("done_reason") or "stop")
        return ProviderResult(
            content=content,
            provider=self.name,
            model=str(data.get("model") or model),
            input_tokens=prompt_eval_count,
            output_tokens=eval_count,
            finish_reason=finish_reason,
            total_duration_ms=_ns_to_ms(data.get("total_duration")),
            prompt_eval_duration_ms=_ns_to_ms(data.get("prompt_eval_duration")),
            eval_duration_ms=_ns_to_ms(data.get("eval_duration")),
        )

    def list_local_models(self) -> list[str]:
        """Fetch installed model names from Ollama's GET /api/tags endpoint."""
        try:
            response = self._request("GET", "/api/tags")
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Ollama discovery request timed out.") from exc
        except (httpx.ConnectError, httpx.NetworkError, httpx.TransportError) as exc:
            raise ProviderUnavailableError("Ollama server is unavailable.") from exc

        if response.status_code >= 500:
            raise ProviderUnavailableError("Ollama server returned a server error.")
        if response.status_code >= 400:
            raise ProviderError(f"Ollama discovery failed (status {response.status_code}).")

        try:
            data = response.json()
        except ValueError as exc:
            raise InvalidProviderResponseError("Ollama tags response is not valid JSON.") from exc

        models = data.get("models") if isinstance(data, dict) else None
        if not isinstance(models, list):
            raise InvalidProviderResponseError("Ollama tags response is missing models list.")

        names: list[str] = []
        for item in models:
            if (
                isinstance(item, dict)
                and isinstance(item.get("name"), str)
                and item["name"].strip()
            ):
                names.append(item["name"].strip())
        return sorted(set(names))

    def is_available(self) -> tuple[bool, int | None]:
        """Return (available, models_available) without raising when Ollama is down."""
        try:
            models = self.list_local_models()
            return True, len(models)
        except ProviderError:
            return False, None
