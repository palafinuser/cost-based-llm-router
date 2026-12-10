import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from llm_router.db.models.entities import CacheEntry, ModelConfiguration
from llm_router.db.repositories import CacheRepository
from llm_router.providers.schemas import ProviderResult
from llm_router.schemas.requests import ChatRequest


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


class CacheService:
    """Exact-match persistent response cache backed by PostgreSQL/SQLAlchemy."""

    def __init__(self, session: Session, ttl_seconds: int = 3600, enabled: bool = True) -> None:
        self.repository = CacheRepository(session)
        self.ttl_seconds = ttl_seconds
        self.enabled = enabled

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

    def store(
        self,
        request: ChatRequest,
        model: ModelConfiguration,
        result: ProviderResult,
        recorded_cost: Decimal | None = None,
        usage_source: str = "simulated",
        now: datetime | None = None,
    ) -> CacheEntry | None:
        if not self.enabled:
            return None
        if not result.content or not result.content.strip():
            return None
        current_time = _ensure_utc(now or datetime.now(UTC))
        expires_at = current_time + timedelta(seconds=self.ttl_seconds)
        key = self.build_key(request, model)
        payload: dict[str, object] = {
            "content": result.content,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "finish_reason": result.finish_reason,
            "usage_source": usage_source,
            "recorded_cost": str(recorded_cost) if recorded_cost is not None else None,
        }
        return self.repository.upsert(
            cache_key=key,
            model_identifier=model.model_identifier,
            provider=model.provider_name,
            response_payload=payload,
            expires_at=expires_at,
        )

    def cleanup_expired(self, now: datetime | None = None) -> int:
        return self.repository.delete_expired(now)

    @staticmethod
    def _deserialize(entry: CacheEntry) -> CachedResponse:
        payload = entry.response_payload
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
