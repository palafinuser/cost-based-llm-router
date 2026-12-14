import time
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from llm_router.db.repositories import (
    ModelRegistryRepository,
    RequestAttemptRepository,
    RequestLogRepository,
)
from llm_router.errors import (
    BudgetExceededError,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from llm_router.providers.registry import ProviderRegistry
from llm_router.schemas.requests import ChatRequest
from llm_router.schemas.responses import ChatResponse, RoutingInfo, Usage

from .accounting import calculate_recorded_cost
from .budget import BudgetService
from .cache import CacheService
from .routing import RoutingEngine


class ChatService:
    def __init__(
        self,
        providers: ProviderRegistry,
        session: Session,
        router: RoutingEngine,
        cache: CacheService | None = None,
        budget: BudgetService | None = None,
    ) -> None:
        self.providers = providers
        self.models = ModelRegistryRepository(session)
        self.logs = RequestLogRepository(session)
        self.attempts = RequestAttemptRepository(session)
        self.router = router
        self.cache = cache or CacheService(session)
        self.budget = budget or BudgetService(session)

    def chat(self, request: ChatRequest, request_id: UUID) -> ChatResponse:
        available_models = self.models.list_all()
        failed_models: set[str] = set()
        fallback_used = False
        while True:
            decision = self.router.decide(request, available_models, failed_models)
            candidate = decision.selected
            computed_embedding: list[float] | None = None
            if not fallback_used:
                started = time.perf_counter()
                cached, computed_embedding = self.cache.lookup_with_semantic(
                    request, candidate.model
                )
                if cached is not None:
                    cached_response = cached.response
                    latency_ms = round((time.perf_counter() - started) * 1000)
                    avoided_cost = (
                        cached_response.estimated_cost
                        if cached_response.estimated_cost is not None
                        else candidate.estimated_cost
                    )
                    self.logs.record_success(
                        request_id,
                        candidate.model.provider_name,
                        candidate.model.model_identifier,
                        None,
                        None,
                        candidate.estimated_cost,
                        latency_ms,
                        candidate.model.expected_latency_ms,
                        request.policy,
                        decision.reason,
                        candidate.model.id,
                        total_tokens=None,
                        recorded_cost=Decimal("0"),
                        avoided_cost=avoided_cost,
                        usage_source="cache",
                        cache_hit=True,
                        cache_type=cached.cache_type,
                        fallback_used=False,
                    )
                    return ChatResponse(
                        request_id=request_id,
                        response=cached_response.content,
                        routing=RoutingInfo(
                            policy=request.policy,
                            requested_model=request.model,
                            selected_model=candidate.model.model_identifier,
                            provider=candidate.model.provider_name,
                            reason=decision.reason,
                            fallback_used=False,
                            expected_latency_ms=candidate.model.expected_latency_ms,
                            candidates=decision.candidates,
                            excluded=decision.excluded,
                        ),
                        usage=Usage(input_tokens=0, output_tokens=0, total_tokens=0),
                        estimated_cost=candidate.estimated_cost,
                        actual_cost=Decimal("0"),
                        recorded_cost=Decimal("0"),
                        avoided_cost=avoided_cost,
                        usage_source="cache",
                        latency_ms=latency_ms,
                        cache_hit=True,
                        cache_type=cached.cache_type,  # type: ignore[arg-type]
                        similarity_score=cached.similarity,
                        finish_reason=cached_response.finish_reason,
                    )
            try:
                reservation = self.budget.reserve_for_request(
                    request_id,
                    candidate.model.model_identifier,
                    candidate.estimated_cost,
                )
            except BudgetExceededError as error:
                self.logs.record_failure(
                    request_id,
                    candidate.model.provider_name,
                    candidate.model.model_identifier,
                    error.code,
                    0,
                    request.policy,
                    decision.reason,
                    candidate.model.id,
                    status="rejected",
                    estimated_cost=candidate.estimated_cost,
                    fallback_used=fallback_used,
                )
                raise
            provider = self.providers.get(candidate.model.provider_name)
            started = time.perf_counter()
            try:
                result = provider.generate(request, candidate.model.model_name)
            except ProviderError as error:
                self.budget.release_reservation(reservation)
                latency_ms = round((time.perf_counter() - started) * 1000)
                self.attempts.record(
                    request_id,
                    candidate.model.model_identifier,
                    provider.name,
                    "failed",
                    latency_ms,
                    error.code,
                )
                if self._is_retryable(error):
                    failed_models.add(candidate.model.model_identifier)
                    try:
                        self.router.decide(request, available_models, failed_models)
                    except ProviderError:
                        self.logs.record_failure(
                            request_id,
                            provider.name,
                            candidate.model.model_identifier,
                            error.code,
                            latency_ms,
                            request.policy,
                            decision.reason,
                            candidate.model.id,
                            estimated_cost=candidate.estimated_cost,
                            fallback_used=fallback_used,
                        )
                        raise error from None
                    fallback_used = True
                    continue
                self.logs.record_failure(
                    request_id,
                    provider.name,
                    candidate.model.model_identifier,
                    error.code,
                    latency_ms,
                    request.policy,
                    decision.reason,
                    candidate.model.id,
                    estimated_cost=candidate.estimated_cost,
                    fallback_used=fallback_used,
                )
                raise
            latency_ms = round((time.perf_counter() - started) * 1000)
            recorded_cost, usage_source = calculate_recorded_cost(
                candidate.model,
                result.input_tokens,
                result.output_tokens,
                candidate.estimated_cost,
            )
            self.budget.settle_reservation(reservation, recorded_cost)
            self.attempts.record(
                request_id,
                candidate.model.model_identifier,
                provider.name,
                "completed",
                latency_ms,
            )
            self.cache.store(
                request,
                candidate.model,
                result,
                recorded_cost=recorded_cost,
                usage_source=usage_source,
                precomputed_embedding=computed_embedding,
            )
            self.logs.record_success(
                request_id,
                provider.name,
                candidate.model.model_identifier,
                result.input_tokens,
                result.output_tokens,
                candidate.estimated_cost,
                latency_ms,
                candidate.model.expected_latency_ms,
                request.policy,
                decision.reason,
                candidate.model.id,
                recorded_cost=recorded_cost,
                usage_source=usage_source,
                cache_hit=False,
                fallback_used=fallback_used,
            )
            return ChatResponse(
                request_id=request_id,
                response=result.content,
                routing=RoutingInfo(
                    policy=request.policy,
                    requested_model=request.model,
                    selected_model=candidate.model.model_identifier,
                    provider=provider.name,
                    reason=decision.reason,
                    fallback_used=fallback_used,
                    expected_latency_ms=candidate.model.expected_latency_ms,
                    candidates=decision.candidates,
                    excluded=decision.excluded,
                ),
                usage=Usage(
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                    total_tokens=result.input_tokens + result.output_tokens,
                ),
                estimated_cost=candidate.estimated_cost,
                actual_cost=recorded_cost,
                recorded_cost=recorded_cost,
                usage_source=usage_source,
                latency_ms=latency_ms,
                finish_reason=result.finish_reason,
            )

    @staticmethod
    def _is_retryable(error: ProviderError) -> bool:
        return isinstance(
            error, (ProviderUnavailableError, ProviderTimeoutError, ProviderRateLimitError)
        )
