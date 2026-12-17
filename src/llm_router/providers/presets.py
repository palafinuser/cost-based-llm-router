from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderPreset:
    provider_type: str
    display_name: str
    default_base_url: str | None
    adapter_kind: str  # openai_compatible | anthropic | gemini
    requires_api_key: bool = True
    supports_discovery: bool = True
    description: str = ""


PROVIDER_PRESETS: dict[str, ProviderPreset] = {
    "openai": ProviderPreset(
        provider_type="openai",
        display_name="OpenAI",
        default_base_url="https://api.openai.com/v1",
        adapter_kind="openai_compatible",
        requires_api_key=True,
        description="Official OpenAI API (GPT-4o, o1, o3-mini, etc.).",
    ),
    "anthropic": ProviderPreset(
        provider_type="anthropic",
        display_name="Anthropic",
        default_base_url="https://api.anthropic.com/v1",
        adapter_kind="anthropic",
        requires_api_key=True,
        description="Native Anthropic Messages API (Claude models).",
    ),
    "gemini": ProviderPreset(
        provider_type="gemini",
        display_name="Google Gemini",
        default_base_url="https://generativelanguage.googleapis.com/v1beta",
        adapter_kind="gemini",
        requires_api_key=True,
        description="Native Google Gemini API.",
    ),
    "openrouter": ProviderPreset(
        provider_type="openrouter",
        display_name="OpenRouter",
        default_base_url="https://openrouter.ai/api/v1",
        adapter_kind="openai_compatible",
        requires_api_key=True,
        description="Unified gateway across multiple cloud models.",
    ),
    "groq": ProviderPreset(
        provider_type="groq",
        display_name="Groq",
        default_base_url="https://api.groq.com/openai/v1",
        adapter_kind="openai_compatible",
        requires_api_key=True,
        description="High-speed LPU inference (OpenAI-compatible).",
    ),
    "deepseek": ProviderPreset(
        provider_type="deepseek",
        display_name="DeepSeek",
        default_base_url="https://api.deepseek.com/v1",
        adapter_kind="openai_compatible",
        requires_api_key=True,
        description="DeepSeek chat and reasoning models.",
    ),
    "mistral": ProviderPreset(
        provider_type="mistral",
        display_name="Mistral",
        default_base_url="https://api.mistral.ai/v1",
        adapter_kind="openai_compatible",
        requires_api_key=True,
        description="Mistral AI models (OpenAI-compatible).",
    ),
    "custom": ProviderPreset(
        provider_type="custom",
        display_name="Custom OpenAI-Compatible",
        default_base_url=None,
        adapter_kind="openai_compatible",
        requires_api_key=False,
        description="Any OpenAI-compatible endpoint (vLLM, LM Studio, LiteLLM, etc.).",
    ),
}
