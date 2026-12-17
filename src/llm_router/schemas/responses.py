from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Usage(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class TaskIntelligenceInfo(BaseModel):
    task: str
    complexity: str
    reasoning_required: bool
    capabilities_required: list[str] = Field(default_factory=list)
    minimum_quality: str
    confidence: float = 0.0
    fallback_used: bool = False


class AdaptiveScoreInfo(BaseModel):
    model_identifier: str
    base_score: float
    exploration_bonus: float
    ucb_score: float
    task_quality: float
    sample_count: int


class RoutingInfo(BaseModel):
    policy: Literal["cost_first", "balanced", "quality_first", "adaptive"]
    requested_model: str
    selected_model: str
    provider: str
    reason: str
    fallback_used: bool = False
    expected_latency_ms: int | None = Field(default=None, ge=0)
    candidates: list[str] = Field(default_factory=list)
    excluded: dict[str, str] = Field(default_factory=dict)
    task_classification: TaskIntelligenceInfo | None = None
    exploration_used: bool = False
    adaptive_scores: list[AdaptiveScoreInfo] = Field(default_factory=list)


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
    exploration_count: int = 0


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
    task_category: str | None = None
    task_complexity: str | None = None
    exploration_used: bool = False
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
    display_name: str = ""
    quality_tier: str
    input_price_per_million: Decimal
    output_price_per_million: Decimal
    pricing_known: bool = True
    pricing_source: str = "manual"
    expected_latency_ms: int
    max_context_tokens: int
    capabilities: list[str]
    task_scores: dict[str, float] = Field(default_factory=dict)
    profile_source: str = "manual"
    last_evaluated_at: datetime | None = None
    enabled: bool


class BenchmarkResultItem(BaseModel):
    task_category: str
    score: float
    sample_count: int
    avg_latency_ms: float
    evaluated_at: datetime


class ModelBenchmarkResponse(BaseModel):
    model_identifier: str
    quality_tier: str
    profile_source: str
    task_scores: dict[str, float]
    last_evaluated_at: datetime | None = None
    completed_cases: int = 0
    failed_cases: int = 0
    errors: list[str] = Field(default_factory=list)


class PerformanceStatItem(BaseModel):
    model_identifier: str
    task_category: str
    total_requests: int
    successful_requests: int
    failed_requests: int
    success_rate: float
    avg_latency_ms: float
    avg_cost: Decimal
    avg_reward: float
    feedback_count: int
    avg_feedback_score: float
    last_updated_at: datetime


class FeedbackResponse(BaseModel):
    request_id: UUID
    model_identifier: str
    task_category: str
    rating: int
    thumbs_up: bool | None = None
    comment: str | None = None
    created_at: datetime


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


class RequestAttemptItem(BaseModel):
    id: int
    model: str
    provider: str
    status: str
    latency_ms: int | None
    error_code: str | None
    created_at: datetime


class RequestDetailResponse(BaseModel):
    request: RecentRequestItem
    attempts: list[RequestAttemptItem] = Field(default_factory=list)


class RuntimeSettingsResponse(BaseModel):
    default_routing_policy: str
    default_model: str
    cache_enabled: bool
    cache_ttl_seconds: int
    semantic_cache_enabled: bool
    semantic_cache_similarity_threshold: float
    semantic_cache_ttl_seconds: int
    ollama_embedding_model: str
    task_classification_enabled: bool
    model_cache_ttl_seconds: int


class ProviderPresetResponse(BaseModel):
    provider_type: str
    display_name: str
    default_base_url: str | None
    requires_api_key: bool
    supports_discovery: bool
    description: str


class ProviderConfigResponse(BaseModel):
    provider_id: str
    provider_type: str
    display_name: str
    base_url: str | None
    has_api_key: bool
    api_key_hint: str | None
    enabled: bool
    connection_status: str
    last_error: str | None
    last_connected_at: datetime | None
    registered_model_count: int
    created_at: datetime
    updated_at: datetime


class ProviderConnectionTestResponse(BaseModel):
    provider_id: str
    status: str
    message: str
    http_status: int | None = None
    latency_ms: int | None = None


class DiscoveredCloudModelItem(BaseModel):
    model_name: str
    display_name: str
    context_window: int | None = None
    input_price_per_million: Decimal | None = None
    output_price_per_million: Decimal | None = None
    pricing_known: bool = False
    capabilities: list[str] = Field(default_factory=list)
    registered: bool = False
    enabled: bool = False
    model_identifiers: list[str] = Field(default_factory=list)


class CloudModelDiscoveryResponse(BaseModel):
    provider_id: str
    models: list[DiscoveredCloudModelItem] = Field(default_factory=list)
