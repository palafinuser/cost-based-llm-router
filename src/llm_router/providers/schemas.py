from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class ProviderResult:
    content: str
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    finish_reason: str = "stop"
    provider_request_id: str | None = None
    total_duration_ms: float | None = None
    prompt_eval_duration_ms: float | None = None
    eval_duration_ms: float | None = None


@dataclass(frozen=True)
class ProviderHealthResult:
    status: str  # connected | auth_failed | insufficient_credits | rate_limited | unavailable | timeout | unsupported_endpoint
    message: str
    http_status: int | None = None
    latency_ms: int | None = None


@dataclass(frozen=True)
class DiscoveredModelInfo:
    model_name: str
    display_name: str
    context_window: int | None = None
    input_price_per_million: Decimal | None = None
    output_price_per_million: Decimal | None = None
    capabilities: list[str] = field(default_factory=lambda: ["chat"])
