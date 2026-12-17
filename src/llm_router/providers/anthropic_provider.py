import time
from typing import Any

import httpx

from llm_router.errors import (
    InvalidProviderResponseError,
    ProviderAuthenticationError,
    ProviderError,
    ProviderQuotaError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from llm_router.schemas.requests import ChatRequest

from .base import LLMProvider
from .schemas import DiscoveredModelInfo, ProviderHealthResult, ProviderResult


class AnthropicProvider(LLMProvider):
    """Native Anthropic Messages API adapter."""

    def __init__(
        self,
        *,
        name: str = "anthropic",
        base_url: str = "https://api.anthropic.com/v1",
        api_key: str,
        timeout_ms: int = 30000,
        client: httpx.Client | None = None,
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.timeout_seconds = timeout_ms / 1000.0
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

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
        }

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        return self._get_client().request(
            method, f"{self.base_url}{path}", headers=self._headers(), **kwargs
        )

    def generate(self, request: ChatRequest, model: str) -> ProviderResult:
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": request.max_tokens or 1024,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature

        try:
            response = self._request("POST", "/messages", json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Anthropic request timed out.") from exc
        except (httpx.ConnectError, httpx.NetworkError, httpx.TransportError) as exc:
            raise ProviderUnavailableError("Anthropic API is unavailable.") from exc

        self._raise_for_status(response, model)

        try:
            data = response.json()
        except ValueError as exc:
            raise InvalidProviderResponseError("Anthropic returned invalid JSON.") from exc

        if not isinstance(data, dict):
            raise InvalidProviderResponseError("Anthropic returned a non-object JSON payload.")

        blocks = data.get("content")
        if not isinstance(blocks, list) or not blocks:
            raise InvalidProviderResponseError("Anthropic response is missing content blocks.")
        text_parts = [
            block["text"]
            for block in blocks
            if isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ]
        content = "".join(text_parts)
        if not content.strip():
            raise InvalidProviderResponseError("Anthropic returned empty text content.")

        usage = data.get("usage")
        input_tokens: int | None = None
        output_tokens: int | None = None
        if isinstance(usage, dict):
            if isinstance(usage.get("input_tokens"), int) and usage["input_tokens"] >= 0:
                input_tokens = usage["input_tokens"]
            if isinstance(usage.get("output_tokens"), int) and usage["output_tokens"] >= 0:
                output_tokens = usage["output_tokens"]

        return ProviderResult(
            content=content,
            provider=self.name,
            model=str(data.get("model") or model),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            finish_reason=str(data.get("stop_reason") or "stop"),
            provider_request_id=str(data["id"]) if data.get("id") else None,
        )

    def _raise_for_status(self, response: httpx.Response, model: str | None = None) -> None:
        code = response.status_code
        if code < 400:
            return
        if code in (401, 403):
            raise ProviderAuthenticationError("Anthropic authentication failed.")
        if code == 402:
            raise ProviderQuotaError("Anthropic account has insufficient credits.")
        if code == 429:
            raise ProviderRateLimitError("Anthropic rate limit reached.")
        if code >= 500:
            raise ProviderUnavailableError(f"Anthropic returned server error {code}.")
        if code == 404:
            raise ProviderError(
                "Anthropic model or endpoint not found" + (f" ({model})." if model else ".")
            )
        raise ProviderError(f"Anthropic rejected the request (status {code}).")

    def test_connection(self) -> ProviderHealthResult:
        started = time.perf_counter()
        try:
            response = self._request("GET", "/models")
        except httpx.TimeoutException:
            return ProviderHealthResult(status="timeout", message="Anthropic connection timed out.")
        except (httpx.ConnectError, httpx.NetworkError, httpx.TransportError):
            return ProviderHealthResult(
                status="unavailable", message="Could not reach Anthropic API."
            )
        latency_ms = round((time.perf_counter() - started) * 1000)

        code = response.status_code
        if code < 400:
            return ProviderHealthResult(
                status="connected",
                message="Anthropic API key verified.",
                http_status=code,
                latency_ms=latency_ms,
            )
        if code in (401, 403):
            return ProviderHealthResult(
                status="auth_failed",
                message="Invalid Anthropic API key.",
                http_status=code,
                latency_ms=latency_ms,
            )
        if code == 402:
            return ProviderHealthResult(
                status="insufficient_credits",
                message="Anthropic account has insufficient credits.",
                http_status=code,
                latency_ms=latency_ms,
            )
        if code == 429:
            return ProviderHealthResult(
                status="rate_limited",
                message="Anthropic rate limit reached.",
                http_status=code,
                latency_ms=latency_ms,
            )
        return ProviderHealthResult(
            status="unavailable",
            message=f"Anthropic returned HTTP {code}.",
            http_status=code,
            latency_ms=latency_ms,
        )

    def discover_models(self) -> list[DiscoveredModelInfo]:
        try:
            response = self._request("GET", "/models")
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Anthropic model discovery timed out.") from exc
        except (httpx.ConnectError, httpx.NetworkError, httpx.TransportError) as exc:
            raise ProviderUnavailableError("Anthropic API is unavailable.") from exc

        self._raise_for_status(response)
        try:
            data = response.json()
        except ValueError as exc:
            raise InvalidProviderResponseError(
                "Anthropic discovery returned invalid JSON."
            ) from exc

        raw_list = data.get("data") if isinstance(data, dict) else None
        if not isinstance(raw_list, list):
            raise InvalidProviderResponseError("Anthropic discovery response missing 'data' list.")

        discovered: list[DiscoveredModelInfo] = []
        for item in raw_list:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            model_id = item["id"].strip()
            if not model_id:
                continue
            discovered.append(
                DiscoveredModelInfo(
                    model_name=model_id,
                    display_name=str(item.get("display_name") or model_id),
                    capabilities=["chat"],
                )
            )
        return sorted(discovered, key=lambda m: m.model_name)
