import logging
from functools import lru_cache

from sqlalchemy.orm import Session

from llm_router.config import Settings
from llm_router.db.models.entities import ProviderConfiguration
from llm_router.db.repositories import ProviderConfigRepository
from llm_router.errors import ProviderUnavailableError

from .anthropic_provider import AnthropicProvider
from .base import LLMProvider
from .gemini_provider import GeminiProvider
from .mock import MockProvider
from .ollama import OllamaProvider
from .openai_compatible import OpenAICompatibleProvider
from .presets import PROVIDER_PRESETS

logger = logging.getLogger(__name__)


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
def _cached_local_providers(
    mock_latency_ms: int,
    ollama_base_url: str,
    ollama_timeout_ms: int,
    ollama_keep_alive: str,
    ollama_max_concurrent_requests: int,
) -> tuple[MockProvider, OllamaProvider]:
    return (
        MockProvider(latency_ms=mock_latency_ms),
        OllamaProvider(
            base_url=ollama_base_url,
            timeout_ms=ollama_timeout_ms,
            keep_alive=ollama_keep_alive,
            max_concurrent_requests=ollama_max_concurrent_requests,
        ),
    )


def instantiate_cloud_provider(
    config: ProviderConfiguration,
    settings: Settings,
) -> LLMProvider | None:
    from llm_router.services.encryption import EncryptionConfigError, SecretEncryptor

    preset = PROVIDER_PRESETS.get(config.provider_type)
    if preset is None:
        logger.warning("unknown_provider_type provider_id=%s", config.provider_id)
        return None

    api_key: str | None = None
    if config.encrypted_api_key:
        try:
            encryptor = SecretEncryptor(settings.provider_encryption_key)
            api_key = encryptor.decrypt(config.encrypted_api_key)
        except EncryptionConfigError as exc:
            logger.warning(
                "provider_key_decryption_failed provider_id=%s reason=%s",
                config.provider_id,
                exc,
            )
            return None
    elif preset.requires_api_key:
        logger.warning("provider_missing_api_key provider_id=%s", config.provider_id)
        return None

    base_url = config.base_url or preset.default_base_url
    if preset.adapter_kind == "anthropic":
        assert api_key is not None
        return AnthropicProvider(
            name=config.provider_id,
            base_url=base_url or "https://api.anthropic.com/v1",
            api_key=api_key,
            timeout_ms=settings.cloud_provider_timeout_ms,
        )
    if preset.adapter_kind == "gemini":
        assert api_key is not None
        return GeminiProvider(
            name=config.provider_id,
            base_url=base_url or "https://generativelanguage.googleapis.com/v1beta",
            api_key=api_key,
            timeout_ms=settings.cloud_provider_timeout_ms,
        )
    if not base_url:
        logger.warning("provider_missing_base_url provider_id=%s", config.provider_id)
        return None
    return OpenAICompatibleProvider(
        name=config.provider_id,
        base_url=base_url,
        api_key=api_key,
        timeout_ms=settings.cloud_provider_timeout_ms,
    )


def build_provider_registry(settings: Settings, session: Session | None = None) -> ProviderRegistry:
    local_mock, local_ollama = _cached_local_providers(
        settings.mock_latency_ms,
        settings.ollama_base_url,
        settings.ollama_timeout_ms,
        settings.ollama_keep_alive,
        settings.ollama_max_concurrent_requests,
    )
    providers: list[LLMProvider] = [local_mock, local_ollama]
    if session is not None:
        for cfg in ProviderConfigRepository(session).list_enabled():
            instance = instantiate_cloud_provider(cfg, settings)
            if instance is not None:
                providers.append(instance)
    return ProviderRegistry(providers)
