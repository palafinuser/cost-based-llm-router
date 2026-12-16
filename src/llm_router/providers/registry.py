from functools import lru_cache

from llm_router.config import Settings
from llm_router.errors import ProviderUnavailableError

from .base import LLMProvider
from .mock import MockProvider
from .ollama import OllamaProvider


class ProviderRegistry:
    def __init__(self, providers: list[LLMProvider]) -> None:
        self._providers = {provider.name: provider for provider in providers}

    def get(self, name: str) -> LLMProvider:
        try:
            return self._providers[name]
        except KeyError as error:
            raise ProviderUnavailableError(f"No provider is registered for {name}") from error

    def list_providers(self) -> list[LLMProvider]:
        return list(self._providers.values())


@lru_cache(maxsize=4)
def _cached_registry(
    mock_latency_ms: int,
    ollama_base_url: str,
    ollama_timeout_ms: int,
    ollama_keep_alive: str,
    ollama_max_concurrent_requests: int,
) -> ProviderRegistry:
    return ProviderRegistry(
        [
            MockProvider(latency_ms=mock_latency_ms),
            OllamaProvider(
                base_url=ollama_base_url,
                timeout_ms=ollama_timeout_ms,
                keep_alive=ollama_keep_alive,
                max_concurrent_requests=ollama_max_concurrent_requests,
            ),
        ]
    )


def build_provider_registry(settings: Settings) -> ProviderRegistry:
    return _cached_registry(
        settings.mock_latency_ms,
        settings.ollama_base_url,
        settings.ollama_timeout_ms,
        settings.ollama_keep_alive,
        settings.ollama_max_concurrent_requests,
    )
