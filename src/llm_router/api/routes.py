import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from llm_router.config import Settings, get_settings
from llm_router.db.repositories import ModelRegistryRepository
from llm_router.db.session import database_is_available, get_db
from llm_router.errors import ProviderError
from llm_router.providers.mock import MockProvider
from llm_router.providers.registry import ProviderRegistry
from llm_router.schemas.requests import ChatRequest
from llm_router.schemas.responses import ChatResponse, ErrorDetail, ErrorResponse, ModelResponse
from llm_router.services.chat_service import ChatService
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


@router.post("/chat", response_model=ChatResponse, responses={503: {"model": ErrorResponse}})
def chat(
    request: ChatRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ChatResponse | JSONResponse:
    request_id = uuid4()
    providers = ProviderRegistry([MockProvider(latency_ms=settings.mock_latency_ms)])
    routing_engine = RoutingEngine(
        CostEstimator(settings.default_output_tokens),
        settings.balanced_cost_weight,
        settings.balanced_latency_weight,
    )
    try:
        response = ChatService(providers, db, routing_engine).chat(request, request_id)
    except ProviderError as error:
        logger.warning("chat_failed request_id=%s error=%s", request_id, error.code)
        detail = ErrorResponse(
            error=ErrorDetail(code=error.code, message=error.public_message, request_id=request_id)
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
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
