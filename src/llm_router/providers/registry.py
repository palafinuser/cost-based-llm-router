from llm_router.errors import ProviderUnavailableError

from .base import LLMProvider


class ProviderRegistry:
    def __init__(self, providers: list[LLMProvider]) -> None:
        self._providers = {provider.name: provider for provider in providers}

    def get(self, name: str) -> LLMProvider:
        try:
            return self._providers[name]
        except KeyError as error:
            raise ProviderUnavailableError(f"No provider is registered for {name}") from error
