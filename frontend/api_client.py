import os
from typing import Any

import httpx


class RouterAPIError(Exception):
    """Raised when the FastAPI router returns an HTTP error or is unreachable."""

    def __init__(
        self, message: str, status_code: int | None = None, code: str | None = None
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class RouterAPIClient:
    def __init__(
        self,
        base_url: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        resolved = base_url or os.getenv("ROUTER_API_URL", "http://localhost:8000")
        self.base_url = resolved.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.request(method, url, **kwargs)
        except httpx.TimeoutException as exc:
            raise RouterAPIError(f"Request timed out calling {path}") from exc
        except httpx.RequestError as exc:
            raise RouterAPIError(f"Could not connect to backend at {self.base_url}") from exc

        try:
            payload = response.json()
        except ValueError:
            payload = None

        if response.status_code >= 400:
            detail = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(detail, dict):
                raise RouterAPIError(
                    str(detail.get("message") or f"HTTP {response.status_code}"),
                    status_code=response.status_code,
                    code=detail.get("code"),
                )
            raise RouterAPIError(
                f"Backend returned HTTP {response.status_code}",
                status_code=response.status_code,
            )
        return payload

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self._request("GET", path, params=params)

    def post(self, path: str, json_body: dict[str, Any] | None = None) -> Any:
        return self._request("POST", path, json=json_body)

    def put(self, path: str, json_body: dict[str, Any] | None = None) -> Any:
        return self._request("PUT", path, json=json_body)

    def patch(self, path: str, json_body: dict[str, Any] | None = None) -> Any:
        return self._request("PATCH", path, json=json_body)

    def health(self) -> dict[str, Any]:
        return self.get("/health")

    def providers(self) -> dict[str, Any]:
        return self.get("/providers")

    def list_models(self) -> list[dict[str, Any]]:
        return self.get("/models")

    def discover_ollama_models(self) -> dict[str, Any]:
        return self.get("/providers/ollama/models")

    def register_model(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.post("/models", json_body=payload)

    def set_model_enabled(self, model_identifier: str, enabled: bool) -> dict[str, Any]:
        return self.patch(f"/models/{model_identifier}", json_body={"enabled": enabled})

    def chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.post("/chat", json_body=payload)

    def analytics_overview(self) -> dict[str, Any]:
        return self.get("/analytics/overview")

    def analytics_models(self) -> list[dict[str, Any]]:
        return self.get("/analytics/models")

    def analytics_usage(self) -> list[dict[str, Any]]:
        return self.get("/analytics/usage")

    def analytics_recent_requests(self, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        return self.get("/analytics/recent-requests", params={"limit": limit, "offset": offset})

    def get_budget(self) -> dict[str, Any]:
        return self.get("/budgets")

    def get_budget_usage(self) -> dict[str, Any]:
        return self.get("/budgets/usage")

    def upsert_budget(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.put("/budgets", json_body=payload)

    def cleanup_cache(self) -> dict[str, Any]:
        return self.post("/cache/cleanup")

    def analytics_performance(self) -> list[dict[str, Any]]:
        return self.get("/analytics/performance")

    def benchmark_model(
        self, model_identifier: str, update_quality_tier: bool = False
    ) -> dict[str, Any]:
        return self.post(
            f"/models/{model_identifier}/benchmark",
            json_body={"update_quality_tier": update_quality_tier},
        )

    def submit_feedback(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.post("/feedback", json_body=payload)
