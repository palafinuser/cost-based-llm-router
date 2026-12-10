from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=10_000)
    model: str = "auto"
    policy: Literal["cost_first", "balanced", "quality_first"] = "balanced"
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
