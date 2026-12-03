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


class ChatResponse(BaseModel):
    request_id: UUID
    response: str
    routing: RoutingInfo
    usage: Usage
    estimated_cost: Decimal = Field(ge=0)
    actual_cost: Decimal | None = None
    latency_ms: int = Field(ge=0)
    cache_hit: bool = False
    finish_reason: str = "stop"
    status: Literal["completed"] = "completed"


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: UUID | None = None


class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    error: ErrorDetail
