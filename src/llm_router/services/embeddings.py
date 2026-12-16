import math
from typing import Any, Protocol

import httpx


class EmbeddingError(Exception):
    """Raised when local embedding generation fails or returns invalid data."""


class EmbeddingProvider(Protocol):
    model_name: str

    def embed(self, text: str) -> list[float]: ...


class OllamaEmbeddingProvider:
    """Generates prompt embeddings via Ollama's /api/embed endpoint."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model_name: str = "nomic-embed-text",
        timeout_ms: int = 10000,
        expected_dimensions: int | None = 768,
        keep_alive: str = "5m",
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.timeout_seconds = timeout_ms / 1000.0
        self.expected_dimensions = expected_dimensions
        self.keep_alive = keep_alive
        self._client = client
        self._pooled_client: httpx.Client | None = None

    def _post_embed(self, payload: dict[str, Any]) -> httpx.Response:
        if self._client is not None:
            return self._client.request("POST", f"{self.base_url}/api/embed", json=payload)
        if self._pooled_client is None:
            self._pooled_client = httpx.Client(
                timeout=self.timeout_seconds,
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._pooled_client.request("POST", f"{self.base_url}/api/embed", json=payload)

    def embed(self, text: str) -> list[float]:
        if not text or not text.strip():
            raise EmbeddingError("Cannot generate embedding for empty text.")

        payload = {"model": self.model_name, "input": text.strip(), "keep_alive": self.keep_alive}
        try:
            response = self._post_embed(payload)
        except httpx.TimeoutException as exc:
            raise EmbeddingError("Ollama embedding request timed out.") from exc
        except (httpx.ConnectError, httpx.NetworkError, httpx.TransportError) as exc:
            raise EmbeddingError("Ollama embedding server is unavailable.") from exc

        if response.status_code >= 400:
            raise EmbeddingError(
                f"Ollama embedding request failed with status {response.status_code}."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise EmbeddingError("Ollama embedding response is not valid JSON.") from exc

        if not isinstance(data, dict):
            raise EmbeddingError("Ollama embedding response must be a JSON object.")
        if "error" in data:
            raise EmbeddingError(f"Ollama embedding error: {data['error']}")

        embeddings = data.get("embeddings")
        if not isinstance(embeddings, list) or not embeddings:
            raise EmbeddingError("Ollama embedding response is missing embeddings.")

        vector = embeddings[0]
        if not isinstance(vector, list) or not vector:
            raise EmbeddingError("Ollama embedding vector is empty or malformed.")

        parsed: list[float] = []
        for value in vector:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise EmbeddingError("Ollama embedding vector contains non-numeric values.")
            fval = float(value)
            if not math.isfinite(fval):
                raise EmbeddingError("Ollama embedding vector contains non-finite values.")
            parsed.append(fval)

        if self.expected_dimensions is not None and len(parsed) != self.expected_dimensions:
            raise EmbeddingError(
                f"Expected {self.expected_dimensions} embedding dimensions, got {len(parsed)}."
            )

        return parsed
