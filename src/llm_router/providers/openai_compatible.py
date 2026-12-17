import time
from decimal import Decimal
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


def _parse_per_token_price_to_million(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        dec = Decimal(str(value))
        if dec < 0:
            return None
        return (dec * Decimal(1_000_000)).quantize(Decimal("0.000001"))
    except Exception:
        return None


class OpenAICompatibleProvider(LLMProvider):
    """Shared adapter for OpenAI, OpenRouter, Groq, DeepSeek, Mistral, and custom endpoints."""

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str | None = None,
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
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        return self._get_client().request(
            method, f"{self.base_url}{path}", headers=self._headers(), **kwargs
        )

    def generate(self, request: ChatRequest, model: str) -> ProviderResult:
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens

        try:
            response = self._request("POST", "/chat/completions", json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f"{self.name} request timed out.") from exc
        except (httpx.ConnectError, httpx.NetworkError, httpx.TransportError) as exc:
            raise ProviderUnavailableError(f"{self.name} is unavailable.") from exc

        self._raise_for_status(response, model)

        try:
            data = response.json()
        except ValueError as exc:
            raise InvalidProviderResponseError(f"{self.name} returned invalid JSON.") from exc

        if not isinstance(data, dict):
            raise InvalidProviderResponseError(f"{self.name} returned a non-object JSON payload.")

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise InvalidProviderResponseError(f"{self.name} response is missing choices.")
        first = choices[0]
        message = first.get("message") if isinstance(first, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise InvalidProviderResponseError(f"{self.name} returned empty message content.")

        usage = data.get("usage")
        input_tokens: int | None = None
        output_tokens: int | None = None
        if isinstance(usage, dict):
            raw_in = usage.get("prompt_tokens")
            raw_out = usage.get("completion_tokens")
            if isinstance(raw_in, int) and raw_in >= 0:
                input_tokens = raw_in
            if isinstance(raw_out, int) and raw_out >= 0:
                output_tokens = raw_out

        return ProviderResult(
            content=content,
            provider=self.name,
            model=str(data.get("model") or model),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            finish_reason=str(first.get("finish_reason") or "stop"),
            provider_request_id=str(data["id"]) if data.get("id") else None,
        )

    def _raise_for_status(self, response: httpx.Response, model: str | None = None) -> None:
        code = response.status_code
        if code < 400:
            return
        if code in (401, 403):
            raise ProviderAuthenticationError(f"{self.name} authentication failed.")
        if code == 402:
            raise ProviderQuotaError(f"{self.name} account has insufficient credits or quota.")
        if code == 429:
            text_lower = response.text.lower()
            if "insufficient_quota" in text_lower or "quota" in text_lower:
                raise ProviderQuotaError(f"{self.name} quota exceeded.")
            raise ProviderRateLimitError(f"{self.name} rate limit reached.")
        if code >= 500:
            raise ProviderUnavailableError(f"{self.name} returned server error {code}.")
        if code == 404:
            raise ProviderError(
                f"{self.name} model or endpoint not found" + (f" ({model})." if model else ".")
            )
        raise ProviderError(f"{self.name} rejected the request (status {code}).")

    def test_connection(self) -> ProviderHealthResult:
        started = time.perf_counter()
        try:
            response = self._request("GET", "/models")
        except httpx.TimeoutException:
            return ProviderHealthResult(status="timeout", message="Connection test timed out.")
        except (httpx.ConnectError, httpx.NetworkError, httpx.TransportError):
            return ProviderHealthResult(
                status="unavailable", message=f"Could not reach {self.base_url}."
            )
        latency_ms = round((time.perf_counter() - started) * 1000)

        code = response.status_code
        if code < 400:
            return ProviderHealthResult(
                status="connected",
                message="Authentication and connectivity verified.",
                http_status=code,
                latency_ms=latency_ms,
            )
        if code in (401, 403):
            return ProviderHealthResult(
                status="auth_failed",
                message="Invalid API key or insufficient permissions.",
                http_status=code,
                latency_ms=latency_ms,
            )
        if code == 402:
            return ProviderHealthResult(
                status="insufficient_credits",
                message="Account has insufficient credits or quota.",
                http_status=code,
                latency_ms=latency_ms,
            )
        if code == 429:
            return ProviderHealthResult(
                status="rate_limited",
                message="Provider rate limit or quota reached.",
                http_status=code,
                latency_ms=latency_ms,
            )
        if code == 404:
            return ProviderHealthResult(
                status="unsupported_endpoint",
                message="Provider endpoint returned 404 Not Found.",
                http_status=code,
                latency_ms=latency_ms,
            )
        return ProviderHealthResult(
            status="unavailable",
            message=f"Provider returned HTTP {code}.",
            http_status=code,
            latency_ms=latency_ms,
        )

    def discover_models(self) -> list[DiscoveredModelInfo]:
        try:
            response = self._request("GET", "/models")
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f"{self.name} model discovery timed out.") from exc
        except (httpx.ConnectError, httpx.NetworkError, httpx.TransportError) as exc:
            raise ProviderUnavailableError(f"{self.name} is unavailable.") from exc

        self._raise_for_status(response)
        try:
            data = response.json()
        except ValueError as exc:
            raise InvalidProviderResponseError(
                f"{self.name} model discovery returned invalid JSON."
            ) from exc

        raw_list = data.get("data") if isinstance(data, dict) else None
        if not isinstance(raw_list, list):
            raise InvalidProviderResponseError(
                f"{self.name} discovery response missing 'data' list."
            )

        discovered: list[DiscoveredModelInfo] = []
        seen: set[str] = set()
        for item in raw_list:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            model_id = item["id"].strip()
            if not model_id or model_id in seen:
                continue
            seen.add(model_id)
            ctx = (
                item.get("context_length") or item.get("context_window") or item.get("max_context")
            )
            context_window = int(ctx) if isinstance(ctx, int) and ctx > 0 else None

            pricing = item.get("pricing") if isinstance(item.get("pricing"), dict) else {}
            in_price = _parse_per_token_price_to_million(pricing.get("prompt"))
            out_price = _parse_per_token_price_to_million(pricing.get("completion"))

            discovered.append(
                DiscoveredModelInfo(
                    model_name=model_id,
                    display_name=str(item.get("name") or model_id),
                    context_window=context_window,
                    input_price_per_million=in_price,
                    output_price_per_million=out_price,
                    capabilities=["chat"],
                )
            )
        return sorted(discovered, key=lambda m: m.model_name)
