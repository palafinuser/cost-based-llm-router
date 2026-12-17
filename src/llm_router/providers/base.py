from abc import ABC, abstractmethod

from llm_router.schemas.requests import ChatRequest

from .schemas import DiscoveredModelInfo, ProviderHealthResult, ProviderResult


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def generate(self, request: ChatRequest, model: str) -> ProviderResult:
        """Generate a normalized result for a validated chat request."""

    def test_connection(self) -> ProviderHealthResult:
        """Verify provider connectivity and credentials."""
        return ProviderHealthResult(status="connected", message="Provider is available.")

    def discover_models(self) -> list[DiscoveredModelInfo]:
        """Discover models supported by this provider."""
        return []
