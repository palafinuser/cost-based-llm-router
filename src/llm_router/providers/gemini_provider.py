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


class GeminiProvider(LLMProvider):
    """Native Google Gemini API adapter using x-goog-api-key header (never URL query params)."""

    def __init__(
        self,
        *,
        name: str = "gemini",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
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
            "x-goog-api-key": self._api_key,
        }

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        return self._get_client().request(
            method, f"{self.base_url}{path}", headers=self._headers(), **kwargs
        )

    def generate(self, request: ChatRequest, model: str) -> ProviderResult:
        clean_model = model.removeprefix("models/")
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": request.prompt}]}],
        }
        gen_config: dict[str, Any] = {}
        if request.temperature is not None:
            gen_config["temperature"] = request.temperature
        if request.max_tokens is not None:
            gen_config["maxOutputTokens"] = request.max_tokens
        if gen_config:
            payload["generationConfig"] = gen_config

        try:
            response = self._request("POST", f"/models/{clean_model}:generateContent", json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Gemini request timed out.") from exc
        except (httpx.ConnectError, httpx.NetworkError, httpx.TransportError) as exc:
            raise ProviderUnavailableError("Gemini API is unavailable.") from exc

        self._raise_for_status(response, clean_model)

        try:
            data = response.json()
        except ValueError as exc:
            raise InvalidProviderResponseError("Gemini returned invalid JSON.") from exc

        if not isinstance(data, dict):
            raise InvalidProviderResponseError("Gemini returned a non-object JSON payload.")

        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise InvalidProviderResponseError("Gemini response is missing candidates.")
        first = candidates[0]
        content_obj = first.get("content") if isinstance(first, dict) else None
        parts = content_obj.get("parts") if isinstance(content_obj, dict) else None
        if not isinstance(parts, list) or not parts:
            raise InvalidProviderResponseError("Gemini response is missing content parts.")
        text = "".join(
            p["text"] for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)
        )
        if not text.strip():
            raise InvalidProviderResponseError("Gemini returned empty text content.")

        usage = data.get("usageMetadata")
        input_tokens: int | None = None
        output_tokens: int | None = None
        if isinstance(usage, dict):
            if isinstance(usage.get("promptTokenCount"), int) and usage["promptTokenCount"] >= 0:
                input_tokens = usage["promptTokenCount"]
            if (
                isinstance(usage.get("candidatesTokenCount"), int)
                and usage["candidatesTokenCount"] >= 0
            ):
                output_tokens = usage["candidatesTokenCount"]

        return ProviderResult(
            content=text,
            provider=self.name,
            model=clean_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            finish_reason=str(first.get("finishReason") or "stop").lower(),
        )

    def _raise_for_status(self, response: httpx.Response, model: str | None = None) -> None:
        code = response.status_code
        if code < 400:
            return
        if code in (401, 403):
            raise ProviderAuthenticationError("Gemini authentication failed.")
        if code == 429:
            text_lower = response.text.lower()
            if "quota" in text_lower or "billing" in text_lower:
                raise ProviderQuotaError("Gemini quota or billing limit reached.")
            raise ProviderRateLimitError("Gemini rate limit reached.")
        if code >= 500:
            raise ProviderUnavailableError(f"Gemini returned server error {code}.")
        if code == 404:
            raise ProviderError(
                "Gemini model or endpoint not found" + (f" ({model})." if model else ".")
            )
        raise ProviderError(f"Gemini rejected the request (status {code}).")

    def test_connection(self) -> ProviderHealthResult:
        started = time.perf_counter()
        try:
            response = self._request("GET", "/models")
        except httpx.TimeoutException:
            return ProviderHealthResult(status="timeout", message="Gemini connection timed out.")
        except (httpx.ConnectError, httpx.NetworkError, httpx.TransportError):
            return ProviderHealthResult(status="unavailable", message="Could not reach Gemini API.")
        latency_ms = round((time.perf_counter() - started) * 1000)

        code = response.status_code
        if code < 400:
            return ProviderHealthResult(
                status="connected",
                message="Gemini API key verified.",
                http_status=code,
                latency_ms=latency_ms,
            )
        if code in (400, 401, 403):
            return ProviderHealthResult(
                status="auth_failed",
                message="Invalid Gemini API key.",
                http_status=code,
                latency_ms=latency_ms,
            )
        if code == 429:
            return ProviderHealthResult(
                status="rate_limited",
                message="Gemini rate limit or quota reached.",
                http_status=code,
                latency_ms=latency_ms,
            )
        return ProviderHealthResult(
            status="unavailable",
            message=f"Gemini returned HTTP {code}.",
            http_status=code,
            latency_ms=latency_ms,
        )

    def discover_models(self) -> list[DiscoveredModelInfo]:
        try:
            response = self._request("GET", "/models")
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Gemini model discovery timed out.") from exc
        except (httpx.ConnectError, httpx.NetworkError, httpx.TransportError) as exc:
            raise ProviderUnavailableError("Gemini API is unavailable.") from exc

        self._raise_for_status(response)
        try:
            data = response.json()
        except ValueError as exc:
            raise InvalidProviderResponseError("Gemini discovery returned invalid JSON.") from exc

        raw_list = data.get("models") if isinstance(data, dict) else None
        if not isinstance(raw_list, list):
            raise InvalidProviderResponseError("Gemini discovery response missing 'models' list.")

        discovered: list[DiscoveredModelInfo] = []
        for item in raw_list:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                continue
            methods = item.get("supportedGenerationMethods") or []
            if isinstance(methods, list) and methods and "generateContent" not in methods:
                continue
            model_name = item["name"].removeprefix("models/").strip()
            if not model_name:
                continue
            ctx = item.get("inputTokenLimit")
            context_window = int(ctx) if isinstance(ctx, int) and ctx > 0 else None
            discovered.append(
                DiscoveredModelInfo(
                    model_name=model_name,
                    display_name=str(item.get("displayName") or model_name),
                    context_window=context_window,
                    capabilities=["chat"],
                )
            )
        return sorted(discovered, key=lambda m: m.model_name)
