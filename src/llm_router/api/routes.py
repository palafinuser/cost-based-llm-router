import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from llm_router.config import Settings, get_settings
from llm_router.db.repositories import ModelRegistryRepository
from llm_router.db.session import database_is_available, get_db
from llm_router.errors import ProviderError
from llm_router.providers.ollama import OllamaProvider
from llm_router.providers.registry import ProviderRegistry, build_provider_registry
from llm_router.schemas.requests import (
    BudgetUpsertRequest,
    ChatRequest,
    ModelRegisterRequest,
    ModelStatusUpdateRequest,
)
from llm_router.schemas.responses import (
    AnalyticsOverviewResponse,
    BudgetResponse,
    BudgetUsageResponse,
    CacheCleanupResponse,
    ChatResponse,
    DailyUsageItem,
    ErrorDetail,
    ErrorResponse,
    ModelAnalyticsItem,
    ModelResponse,
    OllamaDiscoveredModel,
    OllamaDiscoveryResponse,
    ProvidersResponse,
    ProviderStatusItem,
    RecentRequestsResponse,
)
from llm_router.services.analytics import AnalyticsService
from llm_router.services.budget import BudgetService
from llm_router.services.cache import CacheService
from llm_router.services.chat_service import ChatService
from llm_router.services.embeddings import EmbeddingProvider, OllamaEmbeddingProvider
from llm_router.services.routing import CostEstimator, RoutingEngine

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
    settings: Settings = Depends(get_settings),
) -> ProviderRegistry:
    return build_provider_registry(settings)


def get_embedding_provider(
    settings: Settings = Depends(get_settings),
) -> EmbeddingProvider | None:
    if not settings.semantic_cache_enabled:
        return None
    return OllamaEmbeddingProvider(
        base_url=settings.ollama_base_url,
        model_name=settings.ollama_embedding_model,
        timeout_ms=settings.ollama_embedding_timeout_ms,
        expected_dimensions=settings.semantic_cache_embedding_dimensions,
    )


@router.post("/chat", response_model=ChatResponse, responses={503: {"model": ErrorResponse}})
def chat(
    request: ChatRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    providers: ProviderRegistry = Depends(get_provider_registry),
    embedding_provider: EmbeddingProvider | None = Depends(get_embedding_provider),
) -> ChatResponse | JSONResponse:
    request_id = uuid4()
    routing_engine = RoutingEngine(
        CostEstimator(settings.default_output_tokens),
        settings.balanced_cost_weight,
        settings.balanced_latency_weight,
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
    try:
        response = ChatService(providers, db, routing_engine, cache=cache_service).chat(
            request, request_id
        )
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


@router.get("/models", response_model=list[ModelResponse])
def list_models(db: Session = Depends(get_db)) -> list[ModelResponse]:
    return [
        ModelResponse(
            model_identifier=model.model_identifier,
            provider=model.provider_name,
            model_name=model.model_name,
            quality_tier=model.quality_tier,
            input_price_per_million=model.input_price_per_million,
            output_price_per_million=model.output_price_per_million,
            expected_latency_ms=model.expected_latency_ms,
            max_context_tokens=model.max_context_tokens,
            capabilities=model.capabilities,
            enabled=model.enabled,
        )
        for model in ModelRegistryRepository(db).list_all()
    ]


@router.post("/models", response_model=ModelResponse, status_code=status.HTTP_201_CREATED)
def register_model(
    request: ModelRegisterRequest,
    db: Session = Depends(get_db),
) -> ModelResponse:
    saved = ModelRegistryRepository(db).upsert(request.model_dump())
    return ModelResponse(
        model_identifier=saved.model_identifier,
        provider=saved.provider_name,
        model_name=saved.model_name,
        quality_tier=saved.quality_tier,
        input_price_per_million=saved.input_price_per_million,
        output_price_per_million=saved.output_price_per_million,
        expected_latency_ms=saved.expected_latency_ms,
        max_context_tokens=saved.max_context_tokens,
        capabilities=saved.capabilities,
        enabled=saved.enabled,
    )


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
    saved = repo.upsert({"model_identifier": model_identifier, "enabled": request.enabled})
    return ModelResponse(
        model_identifier=saved.model_identifier,
        provider=saved.provider_name,
        model_name=saved.model_name,
        quality_tier=saved.quality_tier,
        input_price_per_million=saved.input_price_per_million,
        output_price_per_million=saved.output_price_per_million,
        expected_latency_ms=saved.expected_latency_ms,
        max_context_tokens=saved.max_context_tokens,
        capabilities=saved.capabilities,
        enabled=saved.enabled,
    )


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
