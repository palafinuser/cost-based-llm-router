import time
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from llm_router.db.repositories import (
    ModelRegistryRepository,
    PerformanceStatsRepository,
    ProviderConfigRepository,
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
from llm_router.schemas.responses import (
    AdaptiveScoreInfo,
    ChatResponse,
    RoutingInfo,
    TaskIntelligenceInfo,
    Usage,
)

from .accounting import calculate_recorded_cost
from .budget import BudgetService
from .cache import CacheService
from .classifier import RuleBasedTaskClassifier, TaskClassifier, safe_classify
from .routing import RoutingEngine, compute_execution_reward


class ChatService:
    def __init__(
        self,
        providers: ProviderRegistry,
        session: Session,
        router: RoutingEngine,
        cache: CacheService | None = None,
        budget: BudgetService | None = None,
        classifier: TaskClassifier | None = None,
        ema_alpha: float = 0.25,
        model_cache_ttl_seconds: int = 0,
    ) -> None:
        self.providers = providers
        self.models = ModelRegistryRepository(session)
        self.logs = RequestLogRepository(session)
        self.attempts = RequestAttemptRepository(session)
        self.perf_stats = PerformanceStatsRepository(session)
        self.provider_configs = ProviderConfigRepository(session)
        self.router = router
        self.cache = cache or CacheService(session)
        self.budget = budget or BudgetService(session)
        self.classifier = classifier if classifier is not None else RuleBasedTaskClassifier()
        self.ema_alpha = ema_alpha
        self.model_cache_ttl_seconds = model_cache_ttl_seconds

    def chat(self, request: ChatRequest, request_id: UUID) -> ChatResponse:
        classification = safe_classify(self.classifier, request.prompt)
        task_info = TaskIntelligenceInfo(
            task=classification.task,
            complexity=classification.complexity,
            reasoning_required=classification.reasoning_required,
            capabilities_required=classification.capabilities_required,
            minimum_quality=classification.minimum_quality,
            confidence=classification.confidence,
            fallback_used=classification.fallback_used,
        )
        available_models = self.models.list_all(ttl_seconds=self.model_cache_ttl_seconds)
        disabled_providers = {
            cfg.provider_id for cfg in self.provider_configs.list_all() if not cfg.enabled
        }
        perf_stats = (
            self.perf_stats.get_for_task(classification.task)
            if request.policy == "adaptive"
            else {}
        )
        failed_models: set[str] = set()
        fallback_used = False
        while True:
            decision = self.router.decide(
                request,
                available_models,
                failed_models,
                task_category=classification.task,
                performance_stats=perf_stats,
                disabled_providers=disabled_providers,
            )
            candidate = decision.selected
            adaptive_scores_info = [
                AdaptiveScoreInfo(
                    model_identifier=s.model_identifier,
                    base_score=s.base_score,
                    exploration_bonus=s.exploration_bonus,
                    ucb_score=s.ucb_score,
                    task_quality=s.task_quality,
                    sample_count=s.sample_count,
                )
                for s in decision.adaptive_scores
            ]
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
                        task_category=classification.task,
                        task_complexity=classification.complexity,
                        exploration_used=decision.exploration_used,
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
                            task_classification=task_info,
                            exploration_used=decision.exploration_used,
                            adaptive_scores=adaptive_scores_info,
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
                    task_category=classification.task,
                    task_complexity=classification.complexity,
                    exploration_used=decision.exploration_used,
                )
                raise
            provider = self.providers.get(candidate.model.provider_name)
            started = time.perf_counter()
            try:
                result = provider.generate(request, candidate.model.model_name)
            except ProviderError as error:
                self.budget.release_reservation(reservation)
                latency_ms = round((time.perf_counter() - started) * 1000)
                self.perf_stats.record_execution(
                    model_identifier=candidate.model.model_identifier,
                    task_category=classification.task,
                    success=False,
                    latency_ms=latency_ms,
                    recorded_cost=Decimal("0"),
                    reward=0.0,
                    ema_alpha=self.ema_alpha,
                )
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
                        self.router.decide(
                            request,
                            available_models,
                            failed_models,
                            task_category=classification.task,
                            performance_stats=perf_stats,
                            disabled_providers=disabled_providers,
                        )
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
                            task_category=classification.task,
                            task_complexity=classification.complexity,
                            exploration_used=decision.exploration_used,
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
                    task_category=classification.task,
                    task_complexity=classification.complexity,
                    exploration_used=decision.exploration_used,
                )
                raise
            latency_ms = round((time.perf_counter() - started) * 1000)
            recorded_cost, usage_source = calculate_recorded_cost(
                candidate.model,
                result.input_tokens,
                result.output_tokens,
                candidate.estimated_cost,
            )
            self.budget.settle_reservation(reservation, recorded_cost, commit=False)
            max_ref_cost = max(
                (self.router.estimator.estimate(m, request.prompt) for m in available_models),
                default=Decimal("1"),
            )
            max_ref_latency = max((m.expected_latency_ms for m in available_models), default=1000)
            reward = compute_execution_reward(
                model=candidate.model,
                task_category=classification.task,
                success=True,
                latency_ms=latency_ms,
                recorded_cost=recorded_cost,
                max_ref_cost=max_ref_cost,
                max_ref_latency_ms=max_ref_latency,
                config=self.router.adaptive_config,
            )
            self.perf_stats.record_execution(
                model_identifier=candidate.model.model_identifier,
                task_category=classification.task,
                success=True,
                latency_ms=latency_ms,
                recorded_cost=recorded_cost,
                reward=reward,
                ema_alpha=self.ema_alpha,
                commit=False,
            )
            self.attempts.record(
                request_id,
                candidate.model.model_identifier,
                provider.name,
                "completed",
                latency_ms,
                commit=False,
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
                task_category=classification.task,
                task_complexity=classification.complexity,
                exploration_used=decision.exploration_used,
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
                    task_classification=task_info,
                    exploration_used=decision.exploration_used,
                    adaptive_scores=adaptive_scores_info,
                ),
                usage=Usage(
                    input_tokens=result.input_tokens or 0,
                    output_tokens=result.output_tokens or 0,
                    total_tokens=(result.input_tokens or 0) + (result.output_tokens or 0),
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
