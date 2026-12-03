import time
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from llm_router.db.repositories import RequestLogRepository
from llm_router.errors import ProviderError
from llm_router.providers.base import LLMProvider
from llm_router.schemas.requests import ChatRequest
from llm_router.schemas.responses import ChatResponse, RoutingInfo, Usage


class ChatService:
    def __init__(self, provider: LLMProvider, session: Session, default_model: str) -> None:
        self.provider = provider
        self.logs = RequestLogRepository(session)
        self.default_model = default_model

    def chat(self, request: ChatRequest, request_id: UUID) -> ChatResponse:
        model = self.default_model if request.model == "auto" else request.model
        started = time.perf_counter()
        try:
            result = self.provider.generate(request, model)
        except ProviderError as error:
            latency_ms = round((time.perf_counter() - started) * 1000)
            self.logs.record_failure(request_id, self.provider.name, model, error.code, latency_ms)
            raise
        latency_ms = round((time.perf_counter() - started) * 1000)
        estimated_cost = Decimal("0")
        self.logs.record_success(
            request_id,
            result.provider,
            result.model,
            result.input_tokens,
            result.output_tokens,
            estimated_cost,
            latency_ms,
        )
        return ChatResponse(
            request_id=request_id,
            response=result.content,
            routing=RoutingInfo(
                policy=request.policy,
                requested_model=request.model,
                selected_model=result.model,
                provider=result.provider,
                reason="Phase 1 uses the configured mock model; routing is not implemented.",
            ),
            usage=Usage(
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                total_tokens=result.input_tokens + result.output_tokens,
            ),
            estimated_cost=estimated_cost,
            latency_ms=latency_ms,
            finish_reason=result.finish_reason,
        )
