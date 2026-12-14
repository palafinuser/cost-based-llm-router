import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from llm_router.db.models.entities import CacheEntry, ModelConfiguration, SemanticCacheEntry
from llm_router.db.repositories import CacheRepository, SemanticCacheRepository
from llm_router.providers.schemas import ProviderResult
from llm_router.schemas.requests import ChatRequest

from .embeddings import EmbeddingError, EmbeddingProvider

logger = logging.getLogger(__name__)


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@dataclass(frozen=True)
class CachedResponse:
    content: str
    input_tokens: int | None
    output_tokens: int | None
    finish_reason: str
    usage_source: str
    estimated_cost: Decimal | None


@dataclass(frozen=True)
class CacheLookupResult:
    cache_type: str  # "exact" | "semantic"
    response: CachedResponse
    similarity: float | None = None


class CacheService:
    """Exact-match and optional semantic response cache backed by PostgreSQL/SQLAlchemy."""

    def __init__(
        self,
        session: Session,
        ttl_seconds: int = 3600,
        enabled: bool = True,
        *,
        semantic_enabled: bool = False,
        semantic_ttl_seconds: int = 3600,
        similarity_threshold: float = 0.95,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self.session = session
        self.repository = CacheRepository(session)
        self.semantic_repository = SemanticCacheRepository(session)
        self.ttl_seconds = ttl_seconds
        self.enabled = enabled
        self.semantic_enabled = semantic_enabled
        self.semantic_ttl_seconds = semantic_ttl_seconds
        self.similarity_threshold = similarity_threshold
        self.embedding_provider = embedding_provider

    def build_key(self, request: ChatRequest, model: ModelConfiguration) -> str:
        payload = {
            "prompt": request.prompt.strip(),
            "model_identifier": model.model_identifier,
            "model_name": model.model_name,
            "provider": model.provider_name,
            "quality_requirement": request.quality_requirement,
            "required_capabilities": sorted(request.required_capabilities),
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _prompt_hash(prompt: str) -> str:
        return hashlib.sha256(prompt.strip().encode("utf-8")).hexdigest()

    def lookup(
        self, request: ChatRequest, model: ModelConfiguration, now: datetime | None = None
    ) -> tuple[str, CachedResponse] | None:
        key = self.build_key(request, model)
        if not self.enabled:
            return None
        entry = self.repository.get_by_key(key)
        if entry is None:
            return None
        current_time = _ensure_utc(now or datetime.now(UTC))
        if _ensure_utc(entry.expires_at) <= current_time:
            return None
        if (
            entry.model_identifier != model.model_identifier
            or entry.provider != model.provider_name
        ):
            return None
        self.repository.record_hit(entry, current_time)
        return key, self._deserialize(entry)

    def lookup_with_semantic(
        self, request: ChatRequest, model: ModelConfiguration, now: datetime | None = None
    ) -> tuple[CacheLookupResult | None, list[float] | None]:
        """Try exact cache first, then semantic cache if enabled.

        Returns (hit_or_none, computed_embedding_or_none) so a semantic miss can reuse the
        embedding when storing the provider response without re-calling the embedding service.
        """
        exact = self.lookup(request, model, now=now)
        if exact is not None:
            return CacheLookupResult(cache_type="exact", response=exact[1]), None

        if not self.semantic_enabled or self.embedding_provider is None:
            return None, None

        try:
            query_embedding = self.embedding_provider.embed(request.prompt)
        except EmbeddingError as exc:
            logger.warning("semantic_cache_embedding_failed reason=%s", exc)
            return None, None

        current_time = _ensure_utc(now or datetime.now(UTC))
        try:
            match = self.semantic_repository.find_best_match(
                query_embedding=query_embedding,
                embedding_model=self.embedding_provider.model_name,
                model_identifier=model.model_identifier,
                model_name=model.model_name,
                provider=model.provider_name,
                quality_requirement=request.quality_requirement,
                required_capabilities=sorted(request.required_capabilities),
                temperature=request.temperature,
                max_tokens=request.max_tokens,
                similarity_threshold=self.similarity_threshold,
                now=current_time,
            )
            if match is None:
                return None, query_embedding
            entry, similarity = match
            if _ensure_utc(entry.expires_at) <= current_time:
                return None, query_embedding
            self.semantic_repository.record_hit(entry, current_time)
            return (
                CacheLookupResult(
                    cache_type="semantic",
                    response=self._deserialize_payload(entry.response_payload),
                    similarity=round(similarity, 6),
                ),
                query_embedding,
            )
        except SQLAlchemyError as exc:
            logger.warning("semantic_cache_lookup_failed reason=%s", exc)
            self.session.rollback()
            return None, query_embedding

    def store(
        self,
        request: ChatRequest,
        model: ModelConfiguration,
        result: ProviderResult,
        recorded_cost: Decimal | None = None,
        usage_source: str = "simulated",
        now: datetime | None = None,
        *,
        precomputed_embedding: list[float] | None = None,
    ) -> CacheEntry | None:
        if not result.content or not result.content.strip():
            return None
        current_time = _ensure_utc(now or datetime.now(UTC))
        payload: dict[str, object] = {
            "content": result.content,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "finish_reason": result.finish_reason,
            "usage_source": usage_source,
            "recorded_cost": str(recorded_cost) if recorded_cost is not None else None,
        }

        exact_entry: CacheEntry | None = None
        if self.enabled:
            expires_at = current_time + timedelta(seconds=self.ttl_seconds)
            key = self.build_key(request, model)
            exact_entry = self.repository.upsert(
                cache_key=key,
                model_identifier=model.model_identifier,
                provider=model.provider_name,
                response_payload=payload,
                expires_at=expires_at,
            )

        if self.semantic_enabled and self.embedding_provider is not None:
            self._store_semantic(
                request=request,
                model=model,
                payload=payload,
                now=current_time,
                precomputed_embedding=precomputed_embedding,
            )

        return exact_entry

    def _store_semantic(
        self,
        *,
        request: ChatRequest,
        model: ModelConfiguration,
        payload: dict[str, object],
        now: datetime,
        precomputed_embedding: list[float] | None,
    ) -> SemanticCacheEntry | None:
        assert self.embedding_provider is not None
        embedding = precomputed_embedding
        if embedding is None:
            try:
                embedding = self.embedding_provider.embed(request.prompt)
            except EmbeddingError as exc:
                logger.warning("semantic_cache_store_embedding_failed reason=%s", exc)
                return None

        expires_at = now + timedelta(seconds=self.semantic_ttl_seconds)
        try:
            return self.semantic_repository.upsert(
                prompt_hash=self._prompt_hash(request.prompt),
                embedding_model=self.embedding_provider.model_name,
                embedding=embedding,
                model_identifier=model.model_identifier,
                model_name=model.model_name,
                provider=model.provider_name,
                quality_requirement=request.quality_requirement,
                required_capabilities=sorted(request.required_capabilities),
                temperature=request.temperature,
                max_tokens=request.max_tokens,
                response_payload=payload,
                expires_at=expires_at,
            )
        except SQLAlchemyError as exc:
            logger.warning("semantic_cache_store_failed reason=%s", exc)
            self.session.rollback()
            return None

    def cleanup_expired(self, now: datetime | None = None) -> int:
        deleted = self.repository.delete_expired(now)
        try:
            deleted += self.semantic_repository.delete_expired(now)
        except SQLAlchemyError as exc:
            logger.warning("semantic_cache_cleanup_failed reason=%s", exc)
            self.session.rollback()
        return deleted

    @classmethod
    def _deserialize(cls, entry: CacheEntry) -> CachedResponse:
        return cls._deserialize_payload(entry.response_payload)

    @staticmethod
    def _deserialize_payload(payload: dict[str, object]) -> CachedResponse:
        raw_cost = payload.get("recorded_cost")
        return CachedResponse(
            content=str(payload["content"]),
            input_tokens=(
                int(payload["input_tokens"]) if payload.get("input_tokens") is not None else None
            ),
            output_tokens=(
                int(payload["output_tokens"]) if payload.get("output_tokens") is not None else None
            ),
            finish_reason=str(payload.get("finish_reason", "stop")),
            usage_source=str(payload.get("usage_source", "simulated")),
            estimated_cost=Decimal(str(raw_cost)) if raw_cost is not None else None,
        )
