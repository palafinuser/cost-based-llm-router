from abc import ABC, abstractmethod

from llm_router.schemas.requests import ChatRequest

from .schemas import ProviderResult


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def generate(self, request: ChatRequest, model: str) -> ProviderResult:
        """Generate a normalized result for a validated chat request."""
