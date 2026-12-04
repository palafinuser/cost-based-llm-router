import time
from uuid import UUID

from sqlalchemy.orm import Session

from llm_router.db.repositories import (
    ModelRegistryRepository,
    RequestAttemptRepository,
    RequestLogRepository,
)
from llm_router.errors import (
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from llm_router.providers.registry import ProviderRegistry
from llm_router.schemas.requests import ChatRequest
from llm_router.schemas.responses import ChatResponse, RoutingInfo, Usage

from .routing import RoutingEngine


class ChatService:
    def __init__(
        self, providers: ProviderRegistry, session: Session, router: RoutingEngine
    ) -> None:
        self.providers = providers
        self.models = ModelRegistryRepository(session)
        self.logs = RequestLogRepository(session)
        self.attempts = RequestAttemptRepository(session)
        self.router = router

    def chat(self, request: ChatRequest, request_id: UUID) -> ChatResponse:
        available_models = self.models.list_all()
        failed_models: set[str] = set()
        fallback_used = False
        while True:
            decision = self.router.decide(request, available_models, failed_models)
            candidate = decision.selected
            provider = self.providers.get(candidate.model.provider_name)
            started = time.perf_counter()
            try:
                result = provider.generate(request, candidate.model.model_name)
            except ProviderError as error:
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
                )
                raise
            latency_ms = round((time.perf_counter() - started) * 1000)
            self.attempts.record(
                request_id,
                candidate.model.model_identifier,
                provider.name,
                "completed",
                latency_ms,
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
                latency_ms=latency_ms,
                finish_reason=result.finish_reason,
            )

    @staticmethod
    def _is_retryable(error: ProviderError) -> bool:
        return isinstance(
            error, (ProviderUnavailableError, ProviderTimeoutError, ProviderRateLimitError)
        )
