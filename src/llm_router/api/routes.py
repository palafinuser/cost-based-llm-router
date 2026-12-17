import logging
from datetime import UTC, datetime
from functools import lru_cache
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from llm_router.config import Settings, get_settings
from llm_router.db.repositories import (
    BenchmarkRepository,
    FeedbackRepository,
    ModelRegistryRepository,
    PerformanceStatsRepository,
    ProviderConfigRepository,
    RequestAttemptRepository,
    RequestLogRepository,
)
from llm_router.db.session import database_is_available, get_db
from llm_router.errors import ProviderError
from llm_router.providers.ollama import OllamaProvider
from llm_router.providers.presets import PROVIDER_PRESETS
from llm_router.providers.registry import (
    ProviderRegistry,
    build_provider_registry,
    instantiate_cloud_provider,
)
from llm_router.schemas.requests import (
    BudgetUpsertRequest,
    ChatRequest,
    FeedbackCreateRequest,
    ModelBenchmarkRequest,
    ModelRegisterRequest,
    ModelStatusUpdateRequest,
    ProviderConfigCreateRequest,
    ProviderConfigUpdateRequest,
    RuntimeSettingsUpdateRequest,
)
from llm_router.schemas.responses import (
    AnalyticsOverviewResponse,
    BenchmarkResultItem,
    BudgetResponse,
    BudgetUsageResponse,
    CacheCleanupResponse,
    ChatResponse,
    CloudModelDiscoveryResponse,
    DailyUsageItem,
    DiscoveredCloudModelItem,
    ErrorDetail,
    ErrorResponse,
    FeedbackResponse,
    ModelAnalyticsItem,
    ModelBenchmarkResponse,
    ModelResponse,
    OllamaDiscoveredModel,
    OllamaDiscoveryResponse,
    PerformanceStatItem,
    ProviderConfigResponse,
    ProviderConnectionTestResponse,
    ProviderPresetResponse,
    ProvidersResponse,
    ProviderStatusItem,
    RecentRequestItem,
    RecentRequestsResponse,
    RequestAttemptItem,
    RequestDetailResponse,
    RuntimeSettingsResponse,
)
from llm_router.services.analytics import AnalyticsService
from llm_router.services.benchmark import BenchmarkService
from llm_router.services.budget import BudgetService
from llm_router.services.cache import CacheService
from llm_router.services.chat_service import ChatService
from llm_router.services.classifier import RuleBasedTaskClassifier
from llm_router.services.embeddings import EmbeddingProvider, OllamaEmbeddingProvider
from llm_router.services.encryption import EncryptionConfigError, SecretEncryptor, mask_api_key
from llm_router.services.routing import AdaptiveConfig, CostEstimator, RoutingEngine

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", response_model=None, responses={503: {"model": ErrorResponse}})
def ready() -> dict[str, str] | JSONResponse:
    if not database_is_available():
        error = ErrorResponse(
            error=ErrorDetail(
                code="DATABASE_UNAVAILABLE",
                message="The database is unavailable.",
            )
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=error.model_dump(mode="json"),
        )
    return {"status": "ready"}


def get_provider_registry(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderRegistry:
    return build_provider_registry(settings, db)


@lru_cache(maxsize=4)
def _cached_embedding_provider(
    base_url: str,
    model_name: str,
    timeout_ms: int,
    expected_dimensions: int,
    keep_alive: str,
) -> OllamaEmbeddingProvider:
    return OllamaEmbeddingProvider(
        base_url=base_url,
        model_name=model_name,
        timeout_ms=timeout_ms,
        expected_dimensions=expected_dimensions,
        keep_alive=keep_alive,
    )


def get_embedding_provider(
    settings: Settings = Depends(get_settings),
) -> EmbeddingProvider | None:
    if not settings.semantic_cache_enabled:
        return None
    return _cached_embedding_provider(
        settings.ollama_base_url,
        settings.ollama_embedding_model,
        settings.ollama_embedding_timeout_ms,
        settings.semantic_cache_embedding_dimensions,
        settings.ollama_keep_alive,
    )


@lru_cache
def _cached_routing_engine(
    default_output_tokens: int,
    balanced_cost_weight: float,
    balanced_latency_weight: float,
    exploration_weight: float,
    quality_weight: float,
    cost_weight: float,
    latency_weight: float,
    reliability_weight: float,
    min_samples: int,
    feedback_weight: float,
) -> RoutingEngine:
    return RoutingEngine(
        CostEstimator(default_output_tokens),
        balanced_cost_weight,
        balanced_latency_weight,
        adaptive_config=AdaptiveConfig(
            exploration_weight=exploration_weight,
            quality_weight=quality_weight,
            cost_weight=cost_weight,
            latency_weight=latency_weight,
            reliability_weight=reliability_weight,
            min_samples=min_samples,
            feedback_weight=feedback_weight,
        ),
    )


@lru_cache
def _cached_classifier() -> RuleBasedTaskClassifier:
    return RuleBasedTaskClassifier()


@router.post("/chat", response_model=ChatResponse, responses={503: {"model": ErrorResponse}})
def chat(
    request: ChatRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    providers: ProviderRegistry = Depends(get_provider_registry),
    embedding_provider: EmbeddingProvider | None = Depends(get_embedding_provider),
) -> ChatResponse | JSONResponse:
    request_id = uuid4()
    routing_engine = _cached_routing_engine(
        settings.default_output_tokens,
        settings.balanced_cost_weight,
        settings.balanced_latency_weight,
        settings.adaptive_ucb_exploration_weight,
        settings.adaptive_quality_weight,
        settings.adaptive_cost_weight,
        settings.adaptive_latency_weight,
        settings.adaptive_reliability_weight,
        settings.adaptive_min_samples,
        settings.adaptive_feedback_weight,
    )
    cache_service = CacheService(
        db,
        ttl_seconds=settings.cache_ttl_seconds,
        enabled=settings.cache_enabled,
        semantic_enabled=settings.semantic_cache_enabled,
        semantic_ttl_seconds=settings.semantic_cache_ttl_seconds,
        similarity_threshold=settings.semantic_cache_similarity_threshold,
        embedding_provider=embedding_provider,
    )
    classifier = _cached_classifier() if settings.task_classification_enabled else None
    try:
        response = ChatService(
            providers,
            db,
            routing_engine,
            cache=cache_service,
            classifier=classifier,
            ema_alpha=settings.adaptive_ema_alpha,
            model_cache_ttl_seconds=settings.model_cache_ttl_seconds,
        ).chat(request, request_id)
    except ProviderError as error:
        logger.warning("chat_failed request_id=%s error=%s", request_id, error.code)
        detail = ErrorResponse(
            error=ErrorDetail(code=error.code, message=error.public_message, request_id=request_id)
        )
        return JSONResponse(
            status_code=getattr(error, "http_status", status.HTTP_503_SERVICE_UNAVAILABLE),
            content=detail.model_dump(mode="json"),
        )
    logger.info(
        "chat_completed request_id=%s provider=%s model=%s latency_ms=%s",
        request_id,
        response.routing.provider,
        response.routing.selected_model,
        response.latency_ms,
    )
    return response


def _to_model_response(model) -> ModelResponse:
    return ModelResponse(
        model_identifier=model.model_identifier,
        provider=model.provider_name,
        model_name=model.model_name,
        display_name=getattr(model, "display_name", "") or model.model_identifier,
        quality_tier=model.quality_tier,
        input_price_per_million=model.input_price_per_million,
        output_price_per_million=model.output_price_per_million,
        pricing_known=getattr(model, "pricing_known", True),
        pricing_source=getattr(model, "pricing_source", "manual"),
        expected_latency_ms=model.expected_latency_ms,
        max_context_tokens=model.max_context_tokens,
        capabilities=model.capabilities,
        task_scores=model.task_scores or {},
        profile_source=model.profile_source,
        last_evaluated_at=model.last_evaluated_at,
        enabled=model.enabled,
    )


@router.get("/models", response_model=list[ModelResponse])
def list_models(db: Session = Depends(get_db)) -> list[ModelResponse]:
    return [_to_model_response(model) for model in ModelRegistryRepository(db).list_all()]


@router.post("/models", response_model=ModelResponse, status_code=status.HTTP_201_CREATED)
def register_model(
    request: ModelRegisterRequest,
    db: Session = Depends(get_db),
) -> ModelResponse:
    saved = ModelRegistryRepository(db).upsert(request.model_dump())
    return _to_model_response(saved)


@router.patch(
    "/models/{model_identifier}",
    response_model=ModelResponse,
    responses={404: {"model": ErrorResponse}},
)
def update_model_status(
    model_identifier: str,
    request: ModelStatusUpdateRequest,
    db: Session = Depends(get_db),
) -> ModelResponse | JSONResponse:
    repo = ModelRegistryRepository(db)
    existing = repo.get(model_identifier)
    if existing is None:
        error = ErrorResponse(
            error=ErrorDetail(
                code="MODEL_NOT_FOUND",
                message=f"Model '{model_identifier}' is not registered.",
            )
        )
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=error.model_dump(mode="json"),
        )
    updates = request.model_dump(exclude_none=True)
    updates["model_identifier"] = model_identifier
    saved = repo.upsert(updates)
    return _to_model_response(saved)


@router.post(
    "/models/{model_identifier}/benchmark",
    response_model=ModelBenchmarkResponse,
    responses={404: {"model": ErrorResponse}},
)
def benchmark_model(
    model_identifier: str,
    request: ModelBenchmarkRequest | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    providers: ProviderRegistry = Depends(get_provider_registry),
) -> ModelBenchmarkResponse | JSONResponse:
    try:
        summary = BenchmarkService(db, providers).evaluate_model(
            model_identifier,
            update_quality_tier=bool(request.update_quality_tier) if request else False,
            max_tokens=request.max_tokens if request else settings.benchmark_max_tokens,
            task_categories=request.task_categories if request else None,
        )
    except ValueError:
        error = ErrorResponse(
            error=ErrorDetail(
                code="MODEL_NOT_FOUND",
                message=f"Model '{model_identifier}' is not registered.",
            )
        )
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=error.model_dump(mode="json"),
        )
    return ModelBenchmarkResponse(
        model_identifier=summary.model.model_identifier,
        quality_tier=summary.model.quality_tier,
        profile_source=summary.model.profile_source,
        task_scores=summary.task_scores,
        last_evaluated_at=summary.model.last_evaluated_at,
        completed_cases=summary.completed_cases,
        failed_cases=summary.failed_cases,
        errors=summary.errors,
    )


@router.get(
    "/models/{model_identifier}/benchmarks",
    response_model=list[BenchmarkResultItem],
)
def list_model_benchmarks(
    model_identifier: str,
    db: Session = Depends(get_db),
) -> list[BenchmarkResultItem]:
    rows = BenchmarkRepository(db).list_for_model(model_identifier)
    return [
        BenchmarkResultItem(
            task_category=row.task_category,
            score=row.score,
            sample_count=row.sample_count,
            avg_latency_ms=row.avg_latency_ms,
            evaluated_at=row.evaluated_at,
        )
        for row in rows
    ]


@router.get("/providers", response_model=ProvidersResponse)
def list_providers(
    providers: ProviderRegistry = Depends(get_provider_registry),
) -> ProvidersResponse:
    items: list[ProviderStatusItem] = []
    for provider in providers.list_providers():
        if isinstance(provider, OllamaProvider):
            available, count = provider.is_available()
            items.append(
                ProviderStatusItem(name=provider.name, available=available, models_available=count)
            )
        else:
            items.append(ProviderStatusItem(name=provider.name, available=True))
    return ProvidersResponse(providers=items)


@router.get("/providers/ollama/models", response_model=OllamaDiscoveryResponse)
def discover_ollama_models(
    db: Session = Depends(get_db),
    providers: ProviderRegistry = Depends(get_provider_registry),
) -> OllamaDiscoveryResponse:
    try:
        provider = providers.get("ollama")
        if not isinstance(provider, OllamaProvider):
            return OllamaDiscoveryResponse(available=False, models=[])
        installed = provider.list_local_models()
    except ProviderError:
        return OllamaDiscoveryResponse(available=False, models=[])

    registered_ollama = [
        m for m in ModelRegistryRepository(db).list_all() if m.provider_name == "ollama"
    ]
    by_model_name: dict[str, list] = {}
    for model in registered_ollama:
        by_model_name.setdefault(model.model_name, []).append(model)

    discovered = []
    for name in installed:
        matches = by_model_name.get(name, [])
        discovered.append(
            OllamaDiscoveredModel(
                model_name=name,
                registered=bool(matches),
                enabled=any(m.enabled for m in matches),
                model_identifiers=[m.model_identifier for m in matches],
            )
        )
    return OllamaDiscoveryResponse(available=True, models=discovered)


@router.post("/cache/cleanup", response_model=CacheCleanupResponse)
def cleanup_cache(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CacheCleanupResponse:
    deleted = CacheService(
        db, ttl_seconds=settings.cache_ttl_seconds, enabled=settings.cache_enabled
    ).cleanup_expired()
    return CacheCleanupResponse(deleted_entries=deleted)


def _budget_not_found_response() -> JSONResponse:
    error = ErrorResponse(
        error=ErrorDetail(
            code="BUDGET_NOT_CONFIGURED",
            message="No global budget has been configured.",
        )
    )
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content=error.model_dump(mode="json"),
    )


@router.get("/budgets", response_model=BudgetResponse, responses={404: {"model": ErrorResponse}})
def get_budget(db: Session = Depends(get_db)) -> BudgetResponse | JSONResponse:
    budget = BudgetService(db).get_budget_status()
    if budget is None:
        return _budget_not_found_response()
    return budget


@router.put("/budgets", response_model=BudgetResponse)
def upsert_budget(
    request: BudgetUpsertRequest,
    db: Session = Depends(get_db),
) -> BudgetResponse:
    return BudgetService(db).upsert_budget(
        limit=request.limit,
        period=request.period,
        enabled=request.enabled,
    )


@router.get(
    "/budgets/usage", response_model=BudgetUsageResponse, responses={404: {"model": ErrorResponse}}
)
def get_budget_usage(db: Session = Depends(get_db)) -> BudgetUsageResponse | JSONResponse:
    usage = BudgetService(db).get_usage()
    if usage is None:
        return _budget_not_found_response()
    return usage


@router.get("/analytics/overview", response_model=AnalyticsOverviewResponse)
def analytics_overview(db: Session = Depends(get_db)) -> AnalyticsOverviewResponse:
    return AnalyticsService(db).get_overview()


@router.get("/analytics/models", response_model=list[ModelAnalyticsItem])
def analytics_models(db: Session = Depends(get_db)) -> list[ModelAnalyticsItem]:
    return AnalyticsService(db).get_models()


@router.get("/analytics/usage", response_model=list[DailyUsageItem])
def analytics_usage(db: Session = Depends(get_db)) -> list[DailyUsageItem]:
    return AnalyticsService(db).get_daily_usage()


@router.get("/analytics/recent-requests", response_model=RecentRequestsResponse)
def analytics_recent_requests(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RecentRequestsResponse:
    return AnalyticsService(db).get_recent_requests(limit=limit, offset=offset)


@router.get("/analytics/performance", response_model=list[PerformanceStatItem])
def analytics_performance(db: Session = Depends(get_db)) -> list[PerformanceStatItem]:
    return AnalyticsService(db).get_performance_stats()


@router.post(
    "/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def submit_feedback(
    request: FeedbackCreateRequest,
    db: Session = Depends(get_db),
) -> FeedbackResponse | JSONResponse:
    try:
        req_uuid = UUID(request.request_id)
    except ValueError:
        error = ErrorResponse(
            error=ErrorDetail(code="INVALID_REQUEST_ID", message="Invalid request_id UUID.")
        )
        return JSONResponse(status_code=422, content=error.model_dump(mode="json"))

    log = RequestLogRepository(db).get_by_request_id(req_uuid)
    if log is None:
        error = ErrorResponse(
            error=ErrorDetail(
                code="REQUEST_NOT_FOUND",
                message=f"Request '{request.request_id}' not found.",
            )
        )
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND, content=error.model_dump(mode="json")
        )

    fb_repo = FeedbackRepository(db)
    if fb_repo.get_by_request_id(req_uuid) is not None:
        error = ErrorResponse(
            error=ErrorDetail(
                code="FEEDBACK_ALREADY_EXISTS",
                message="Feedback has already been submitted for this request.",
            )
        )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT, content=error.model_dump(mode="json")
        )

    task_cat = log.task_category or "general"
    saved = fb_repo.create(
        request_id=req_uuid,
        model_identifier=log.model,
        task_category=task_cat,
        rating=request.rating,
        thumbs_up=request.thumbs_up,
        comment=request.comment,
    )
    normalized = (request.rating - 1) / 4.0
    PerformanceStatsRepository(db).record_feedback_aggregate(
        model_identifier=log.model,
        task_category=task_cat,
        normalized_score=normalized,
    )
    return FeedbackResponse(
        request_id=saved.request_id,
        model_identifier=saved.model_identifier,
        task_category=saved.task_category,
        rating=saved.rating,
        thumbs_up=saved.thumbs_up,
        comment=saved.comment,
        created_at=saved.created_at,
    )


@router.get(
    "/requests/{request_id}",
    response_model=RequestDetailResponse,
    responses={404: {"model": ErrorResponse}},
)
def get_request_detail(
    request_id: UUID,
    db: Session = Depends(get_db),
) -> RequestDetailResponse | JSONResponse:
    record = RequestLogRepository(db).get_by_request_id(request_id)
    if record is None:
        error = ErrorResponse(
            error=ErrorDetail(
                code="REQUEST_NOT_FOUND",
                message=f"Request '{request_id}' not found.",
            )
        )
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND, content=error.model_dump(mode="json")
        )
    attempts = RequestAttemptRepository(db).list_for_request(request_id)
    return RequestDetailResponse(
        request=RecentRequestItem(
            request_id=record.request_id,
            model=record.model,
            provider=record.provider,
            routing_policy=record.routing_policy,
            routing_reason=record.routing_reason,
            status=record.status,
            estimated_cost=record.estimated_cost,
            recorded_cost=record.recorded_cost,
            avoided_cost=record.avoided_cost,
            usage_source=record.usage_source,
            input_tokens=record.input_tokens,
            output_tokens=record.output_tokens,
            total_tokens=record.total_tokens,
            latency_ms=record.latency_ms,
            cache_hit=record.cache_hit,
            cache_type=record.cache_type,
            fallback_used=record.fallback_used,
            task_category=record.task_category,
            task_complexity=record.task_complexity,
            exploration_used=record.exploration_used,
            error_code=record.error_code,
            created_at=record.created_at,
        ),
        attempts=[
            RequestAttemptItem(
                id=a.id,
                model=a.model,
                provider=a.provider,
                status=a.status,
                latency_ms=a.latency_ms,
                error_code=a.error_code,
                created_at=a.created_at,
            )
            for a in attempts
        ],
    )


def _to_settings_response(settings: Settings) -> RuntimeSettingsResponse:
    return RuntimeSettingsResponse(
        default_routing_policy=settings.default_routing_policy,
        default_model=settings.default_model,
        cache_enabled=settings.cache_enabled,
        cache_ttl_seconds=settings.cache_ttl_seconds,
        semantic_cache_enabled=settings.semantic_cache_enabled,
        semantic_cache_similarity_threshold=settings.semantic_cache_similarity_threshold,
        semantic_cache_ttl_seconds=settings.semantic_cache_ttl_seconds,
        ollama_embedding_model=settings.ollama_embedding_model,
        task_classification_enabled=settings.task_classification_enabled,
        model_cache_ttl_seconds=settings.model_cache_ttl_seconds,
    )


@router.get("/settings", response_model=RuntimeSettingsResponse)
def get_runtime_settings(
    settings: Settings = Depends(get_settings),
) -> RuntimeSettingsResponse:
    return _to_settings_response(settings)


@router.patch("/settings", response_model=RuntimeSettingsResponse)
def update_runtime_settings(
    request: RuntimeSettingsUpdateRequest,
    settings: Settings = Depends(get_settings),
) -> RuntimeSettingsResponse:
    for field, value in request.model_dump(exclude_none=True).items():
        setattr(settings, field, value)
    return _to_settings_response(settings)


def _to_provider_config_response(cfg, model_count: int) -> ProviderConfigResponse:
    return ProviderConfigResponse(
        provider_id=cfg.provider_id,
        provider_type=cfg.provider_type,
        display_name=cfg.display_name,
        base_url=cfg.base_url,
        has_api_key=bool(cfg.encrypted_api_key),
        api_key_hint=cfg.api_key_hint,
        enabled=cfg.enabled,
        connection_status=cfg.connection_status,
        last_error=cfg.last_error,
        last_connected_at=cfg.last_connected_at,
        registered_model_count=model_count,
        created_at=cfg.created_at,
        updated_at=cfg.updated_at,
    )


def _provider_not_found(provider_id: str) -> JSONResponse:
    error = ErrorResponse(
        error=ErrorDetail(
            code="PROVIDER_NOT_FOUND",
            message=f"Provider '{provider_id}' is not configured.",
        )
    )
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND, content=error.model_dump(mode="json")
    )


@router.get("/providers/presets", response_model=list[ProviderPresetResponse])
def list_provider_presets() -> list[ProviderPresetResponse]:
    return [
        ProviderPresetResponse(
            provider_type=p.provider_type,
            display_name=p.display_name,
            default_base_url=p.default_base_url,
            requires_api_key=p.requires_api_key,
            supports_discovery=p.supports_discovery,
            description=p.description,
        )
        for p in PROVIDER_PRESETS.values()
    ]


@router.get("/providers/configs", response_model=list[ProviderConfigResponse])
def list_provider_configs(db: Session = Depends(get_db)) -> list[ProviderConfigResponse]:
    configs = ProviderConfigRepository(db).list_all()
    models = ModelRegistryRepository(db).list_all()
    counts: dict[str, int] = {}
    for m in models:
        counts[m.provider_name] = counts.get(m.provider_name, 0) + 1
    return [_to_provider_config_response(c, counts.get(c.provider_id, 0)) for c in configs]


@router.post(
    "/providers/configs",
    response_model=ProviderConfigResponse,
    status_code=status.HTTP_201_CREATED,
    responses={400: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def create_provider_config(
    request: ProviderConfigCreateRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderConfigResponse | JSONResponse:
    preset = PROVIDER_PRESETS[request.provider_type]
    provider_id = (request.provider_id or request.provider_type).strip().lower()
    if provider_id in ("mock", "ollama"):
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=ErrorResponse(
                error=ErrorDetail(
                    code="INVALID_PROVIDER_ID",
                    message=f"'{provider_id}' is reserved for local providers.",
                )
            ).model_dump(mode="json"),
        )

    repo = ProviderConfigRepository(db)
    if repo.get(provider_id) is not None:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=ErrorResponse(
                error=ErrorDetail(
                    code="PROVIDER_ALREADY_EXISTS",
                    message=f"Provider '{provider_id}' is already configured.",
                )
            ).model_dump(mode="json"),
        )

    base_url = (request.base_url or preset.default_base_url or "").strip() or None
    if not base_url:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=ErrorResponse(
                error=ErrorDetail(
                    code="MISSING_BASE_URL",
                    message="Base URL is required for custom providers.",
                )
            ).model_dump(mode="json"),
        )

    clean_key = request.api_key.strip() if request.api_key else None
    if preset.requires_api_key and not clean_key:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=ErrorResponse(
                error=ErrorDetail(
                    code="MISSING_API_KEY",
                    message=f"An API key is required for {preset.display_name}.",
                )
            ).model_dump(mode="json"),
        )

    encrypted_key: str | None = None
    hint: str | None = None
    if clean_key:
        try:
            encrypted_key = SecretEncryptor(settings.provider_encryption_key).encrypt(clean_key)
        except EncryptionConfigError as exc:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=ErrorResponse(
                    error=ErrorDetail(code="ENCRYPTION_NOT_CONFIGURED", message=str(exc))
                ).model_dump(mode="json"),
            )
        hint = mask_api_key(clean_key)

    created = repo.create(
        provider_id=provider_id,
        provider_type=request.provider_type,
        display_name=(request.display_name or preset.display_name).strip(),
        base_url=base_url,
        encrypted_api_key=encrypted_key,
        api_key_hint=hint,
        enabled=request.enabled,
        connection_status="untested",
    )
    return _to_provider_config_response(created, 0)


@router.patch(
    "/providers/configs/{provider_id}",
    response_model=ProviderConfigResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def update_provider_config(
    provider_id: str,
    request: ProviderConfigUpdateRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderConfigResponse | JSONResponse:
    repo = ProviderConfigRepository(db)
    cfg = repo.get(provider_id)
    if cfg is None:
        return _provider_not_found(provider_id)

    updates: dict[str, object] = {}
    if request.display_name is not None:
        updates["display_name"] = request.display_name.strip()
    if request.base_url is not None:
        updates["base_url"] = request.base_url.strip() or cfg.base_url
    if request.enabled is not None:
        updates["enabled"] = request.enabled
    # Only replace API key when a non-empty key is explicitly provided.
    if request.api_key is not None and request.api_key.strip():
        clean_key = request.api_key.strip()
        try:
            updates["encrypted_api_key"] = SecretEncryptor(
                settings.provider_encryption_key
            ).encrypt(clean_key)
        except EncryptionConfigError as exc:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=ErrorResponse(
                    error=ErrorDetail(code="ENCRYPTION_NOT_CONFIGURED", message=str(exc))
                ).model_dump(mode="json"),
            )
        updates["api_key_hint"] = mask_api_key(clean_key)
        updates["connection_status"] = "untested"
        updates["last_error"] = None

    updated = repo.update(cfg, **updates) if updates else cfg
    model_count = sum(
        1 for m in ModelRegistryRepository(db).list_all() if m.provider_name == provider_id
    )
    return _to_provider_config_response(updated, model_count)


@router.delete(
    "/providers/configs/{provider_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": ErrorResponse}},
)
def delete_provider_config(provider_id: str, db: Session = Depends(get_db)):
    repo = ProviderConfigRepository(db)
    cfg = repo.get(provider_id)
    if cfg is None:
        return _provider_not_found(provider_id)
    repo.delete(cfg)
    return None


@router.post(
    "/providers/configs/{provider_id}/test",
    response_model=ProviderConnectionTestResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def test_provider_connection(
    provider_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderConnectionTestResponse | JSONResponse:
    repo = ProviderConfigRepository(db)
    cfg = repo.get(provider_id)
    if cfg is None:
        return _provider_not_found(provider_id)

    instance = instantiate_cloud_provider(cfg, settings)
    if instance is None:
        repo.update(
            cfg,
            connection_status="failed",
            last_error="Missing or invalid encryption key / credentials.",
        )
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=ErrorResponse(
                error=ErrorDetail(
                    code="PROVIDER_CONFIGURATION_INVALID",
                    message="Could not initialize provider with current credentials or encryption key.",
                )
            ).model_dump(mode="json"),
        )

    health_res = instance.test_connection()
    if health_res.status == "connected":
        repo.update(
            cfg,
            connection_status="connected",
            last_error=None,
            last_connected_at=datetime.now(UTC),
        )
    else:
        repo.update(cfg, connection_status="failed", last_error=health_res.message)

    return ProviderConnectionTestResponse(
        provider_id=provider_id,
        status=health_res.status,
        message=health_res.message,
        http_status=health_res.http_status,
        latency_ms=health_res.latency_ms,
    )


@router.get(
    "/providers/configs/{provider_id}/models",
    response_model=CloudModelDiscoveryResponse,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
    },
)
def discover_cloud_provider_models(
    provider_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CloudModelDiscoveryResponse | JSONResponse:
    repo = ProviderConfigRepository(db)
    cfg = repo.get(provider_id)
    if cfg is None:
        return _provider_not_found(provider_id)

    instance = instantiate_cloud_provider(cfg, settings)
    if instance is None:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=ErrorResponse(
                error=ErrorDetail(
                    code="PROVIDER_CONFIGURATION_INVALID",
                    message="Could not initialize provider with current credentials.",
                )
            ).model_dump(mode="json"),
        )

    try:
        discovered = instance.discover_models()
    except ProviderError as exc:
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content=ErrorResponse(
                error=ErrorDetail(code=exc.code, message=exc.public_message)
            ).model_dump(mode="json"),
        )

    registered = [
        m for m in ModelRegistryRepository(db).list_all() if m.provider_name == provider_id
    ]
    by_name: dict[str, list] = {}
    for m in registered:
        by_name.setdefault(m.model_name, []).append(m)

    items = []
    for d in discovered:
        matches = by_name.get(d.model_name, [])
        pricing_known = (
            d.input_price_per_million is not None and d.output_price_per_million is not None
        )
        items.append(
            DiscoveredCloudModelItem(
                model_name=d.model_name,
                display_name=d.display_name,
                context_window=d.context_window,
                input_price_per_million=d.input_price_per_million,
                output_price_per_million=d.output_price_per_million,
                pricing_known=pricing_known,
                capabilities=d.capabilities,
                registered=bool(matches),
                enabled=any(m.enabled for m in matches),
                model_identifiers=[m.model_identifier for m in matches],
            )
        )
    return CloudModelDiscoveryResponse(provider_id=provider_id, models=items)
