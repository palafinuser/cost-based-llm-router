from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Usage(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class RoutingInfo(BaseModel):
    policy: Literal["cost_first", "balanced", "quality_first"]
    requested_model: str
    selected_model: str
    provider: str
    reason: str
    fallback_used: bool = False
    expected_latency_ms: int | None = Field(default=None, ge=0)
    candidates: list[str] = Field(default_factory=list)
    excluded: dict[str, str] = Field(default_factory=dict)


class ChatResponse(BaseModel):
    request_id: UUID
    response: str
    routing: RoutingInfo
    usage: Usage
    estimated_cost: Decimal = Field(ge=0)
    actual_cost: Decimal | None = None
    recorded_cost: Decimal | None = None
    avoided_cost: Decimal | None = None
    usage_source: str = "simulated"
    latency_ms: int = Field(ge=0)
    cache_hit: bool = False
    cache_type: Literal["exact", "semantic"] | None = None
    similarity_score: float | None = None
    finish_reason: str = "stop"
    status: Literal["completed"] = "completed"


class CacheCleanupResponse(BaseModel):
    deleted_entries: int = Field(ge=0)


class BudgetResponse(BaseModel):
    id: int
    limit: Decimal
    period: Literal["daily", "monthly"]
    period_start: datetime
    period_end: datetime
    enabled: bool
    current_spending: Decimal
    reserved_amount: Decimal
    remaining_budget: Decimal
    created_at: datetime
    updated_at: datetime


class BudgetUsageResponse(BaseModel):
    configured_budget: Decimal
    current_spending: Decimal
    reserved_amount: Decimal
    remaining_budget: Decimal
    percentage_consumed: float
    period: Literal["daily", "monthly"]
    period_start: datetime
    period_end: datetime
    enabled: bool
    requests_processed: int
    rejected_requests: int


class AnalyticsOverviewResponse(BaseModel):
    total_requests: int
    successful_requests: int
    failed_requests: int
    rejected_requests: int
    cache_hits: int
    exact_cache_hits: int = 0
    semantic_cache_hits: int = 0
    cache_hit_rate: float
    total_tokens_processed: int
    total_recorded_cost: Decimal
    estimated_cache_savings: Decimal
    average_latency_ms: float
    fallback_count: int


class ModelAnalyticsItem(BaseModel):
    model_name: str
    request_count: int
    token_usage: int
    total_recorded_cost: Decimal
    average_latency_ms: float
    failure_count: int


class DailyUsageItem(BaseModel):
    date: str
    request_count: int
    token_usage: int
    recorded_cost: Decimal
    cache_hits: int


class RecentRequestItem(BaseModel):
    request_id: UUID
    model: str
    provider: str
    routing_policy: str | None
    routing_reason: str | None
    status: str
    estimated_cost: Decimal | None
    recorded_cost: Decimal | None
    avoided_cost: Decimal | None
    usage_source: str | None
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    latency_ms: int | None
    cache_hit: bool
    cache_type: str | None = None
    fallback_used: bool
    error_code: str | None
    created_at: datetime


class RecentRequestsResponse(BaseModel):
    items: list[RecentRequestItem]
    total: int
    limit: int
    offset: int


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: UUID | None = None


class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    error: ErrorDetail


class ModelResponse(BaseModel):
    model_identifier: str
    provider: str
    model_name: str
    quality_tier: str
    input_price_per_million: Decimal
    output_price_per_million: Decimal
    expected_latency_ms: int
    max_context_tokens: int
    capabilities: list[str]
    enabled: bool


class ProviderStatusItem(BaseModel):
    name: str
    available: bool
    models_available: int | None = None


class ProvidersResponse(BaseModel):
    providers: list[ProviderStatusItem]


class OllamaDiscoveredModel(BaseModel):
    model_name: str
    registered: bool
    enabled: bool
    model_identifiers: list[str] = Field(default_factory=list)


class OllamaDiscoveryResponse(BaseModel):
    available: bool
    models: list[OllamaDiscoveredModel]
