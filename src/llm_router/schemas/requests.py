from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=10_000)
    model: str = "auto"
    policy: Literal["cost_first", "balanced", "quality_first", "adaptive"] = "balanced"
    quality_requirement: Literal["basic", "standard", "high"] = "standard"
    max_cost: Decimal | None = Field(default=None, ge=0)
    max_latency_ms: int | None = Field(default=None, gt=0)
    required_capabilities: set[str] = Field(default_factory=set)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, gt=0)
    simulate_failure: bool = Field(default=False, exclude=True)
    simulate_failure_models: set[str] = Field(default_factory=set, exclude=True)

    @field_validator("prompt")
    @classmethod
    def prompt_must_contain_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Prompt must not be blank")
        return value


class BudgetUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limit: Decimal = Field(ge=0)
    period: Literal["daily", "monthly"]
    enabled: bool = True


class ModelRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_identifier: str = Field(min_length=1, max_length=128)
    provider_name: str = Field(default="ollama", min_length=1, max_length=64)
    model_name: str = Field(min_length=1, max_length=128)
    display_name: str = Field(default="", max_length=128)
    quality_tier: Literal["low", "medium", "high"]
    input_price_per_million: Decimal = Field(default=Decimal("0"), ge=0)
    output_price_per_million: Decimal = Field(default=Decimal("0"), ge=0)
    pricing_known: bool = True
    pricing_source: Literal["seed", "manual", "provider", "unknown"] = "manual"
    expected_latency_ms: int = Field(default=1000, ge=0)
    max_context_tokens: int = Field(default=8192, gt=0)
    capabilities: list[str] = Field(default_factory=list)
    enabled: bool = True

    @field_validator("model_identifier", "model_name", "provider_name")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value must not be blank")
        return value


class ModelStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    display_name: str | None = Field(default=None, max_length=128)
    quality_tier: Literal["low", "medium", "high"] | None = None
    input_price_per_million: Decimal | None = Field(default=None, ge=0)
    output_price_per_million: Decimal | None = Field(default=None, ge=0)
    pricing_known: bool | None = None
    pricing_source: Literal["seed", "manual", "provider", "unknown"] | None = None
    expected_latency_ms: int | None = Field(default=None, ge=0)
    max_context_tokens: int | None = Field(default=None, gt=0)
    capabilities: list[str] | None = None


class FeedbackCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=1)
    rating: int = Field(ge=1, le=5)
    thumbs_up: bool | None = None
    comment: str | None = Field(default=None, max_length=1000)


class ModelBenchmarkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    update_quality_tier: bool = False
    max_tokens: int = Field(default=64, gt=0, le=512)
    task_categories: list[str] | None = None


class RuntimeSettingsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_routing_policy: (
        Literal["cost_first", "balanced", "quality_first", "adaptive"] | None
    ) = None
    default_model: str | None = Field(default=None, min_length=1, max_length=128)
    cache_enabled: bool | None = None
    semantic_cache_enabled: bool | None = None
    semantic_cache_similarity_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    task_classification_enabled: bool | None = None


class ProviderConfigCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_type: Literal[
        "openai", "anthropic", "gemini", "openrouter", "groq", "deepseek", "mistral", "custom"
    ]
    provider_id: str | None = Field(default=None, min_length=1, max_length=64)
    display_name: str | None = Field(default=None, max_length=128)
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    enabled: bool = True


class ProviderConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    enabled: bool | None = None
