import math
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .models.entities import (
    BudgetConfiguration,
    BudgetReservation,
    CacheEntry,
    ModelConfiguration,
    RequestAttempt,
    RequestLog,
    SemanticCacheEntry,
)


class ModelRegistryRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_enabled(self) -> list[ModelConfiguration]:
        return list(
            self.session.scalars(
                select(ModelConfiguration)
                .where(ModelConfiguration.enabled.is_(True))
                .order_by(ModelConfiguration.model_identifier)
            )
        )

    def list_all(self) -> list[ModelConfiguration]:
        return list(
            self.session.scalars(
                select(ModelConfiguration).order_by(ModelConfiguration.model_identifier)
            )
        )

    def get(self, model_identifier: str) -> ModelConfiguration | None:
        return self.session.scalar(
            select(ModelConfiguration).where(
                ModelConfiguration.model_identifier == model_identifier
            )
        )

    def upsert(self, values: dict[str, object]) -> ModelConfiguration:
        model_id = str(values["model_identifier"])
        record = self.get(model_id)
        if record is None:
            record = ModelConfiguration(**values)
            self.session.add(record)
        else:
            for key, value in values.items():
                setattr(record, key, value)
        self.session.commit()
        self.session.refresh(record)
        return record


class RequestLogRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, **values: object) -> RequestLog:
        record = RequestLog(**values)
        self.session.add(record)
        self.session.commit()
        self.session.refresh(record)
        return record

    def get_by_request_id(self, request_id: UUID | str) -> RequestLog | None:
        if isinstance(request_id, str):
            request_id = UUID(request_id)
        return self.session.scalar(select(RequestLog).where(RequestLog.request_id == request_id))

    def record_success(
        self,
        request_id: UUID,
        provider: str,
        model: str,
        input_tokens: int | None,
        output_tokens: int | None,
        estimated_cost: Decimal,
        latency_ms: int,
        expected_latency_ms: int | None = None,
        routing_policy: str | None = None,
        routing_reason: str | None = None,
        model_configuration_id: int | None = None,
        *,
        total_tokens: int | None = None,
        recorded_cost: Decimal | None = None,
        avoided_cost: Decimal | None = None,
        usage_source: str | None = "simulated",
        cache_hit: bool = False,
        cache_type: str | None = None,
        fallback_used: bool = False,
    ) -> RequestLog:
        computed_total = (
            total_tokens
            if total_tokens is not None
            else (
                input_tokens + output_tokens
                if input_tokens is not None and output_tokens is not None
                else None
            )
        )
        return self.create(
            request_id=request_id,
            provider=provider,
            model=model,
            status="completed",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=computed_total,
            estimated_cost=estimated_cost,
            recorded_cost=recorded_cost if recorded_cost is not None else estimated_cost,
            avoided_cost=avoided_cost,
            usage_source=usage_source,
            cache_hit=cache_hit,
            cache_type=cache_type,
            fallback_used=fallback_used,
            latency_ms=latency_ms,
            expected_latency_ms=expected_latency_ms,
            routing_policy=routing_policy,
            routing_reason=routing_reason,
            model_configuration_id=model_configuration_id,
            error_code=None,
        )

    def record_failure(
        self,
        request_id: UUID,
        provider: str,
        model: str,
        error_code: str,
        latency_ms: int,
        routing_policy: str | None = None,
        routing_reason: str | None = None,
        model_configuration_id: int | None = None,
        *,
        status: str = "failed",
        estimated_cost: Decimal | None = None,
        fallback_used: bool = False,
    ) -> RequestLog:
        return self.create(
            request_id=request_id,
            provider=provider,
            model=model,
            status=status,
            input_tokens=None,
            output_tokens=None,
            total_tokens=None,
            estimated_cost=estimated_cost,
            recorded_cost=Decimal("0"),
            avoided_cost=None,
            usage_source="none",
            cache_hit=False,
            fallback_used=fallback_used,
            latency_ms=latency_ms,
            expected_latency_ms=None,
            routing_policy=routing_policy,
            routing_reason=routing_reason,
            model_configuration_id=model_configuration_id,
            error_code=error_code,
        )


class RequestAttemptRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def record(
        self,
        request_id: UUID,
        model: str,
        provider: str,
        status: str,
        latency_ms: int,
        error_code: str | None = None,
    ) -> RequestAttempt:
        attempt = RequestAttempt(
            request_id=request_id,
            model=model,
            provider=provider,
            status=status,
            latency_ms=latency_ms,
            error_code=error_code,
        )
        self.session.add(attempt)
        self.session.commit()
        self.session.refresh(attempt)
        return attempt

    def list_for_request(self, request_id: UUID | str) -> list[RequestAttempt]:
        if isinstance(request_id, str):
            request_id = UUID(request_id)
        return list(
            self.session.scalars(
                select(RequestAttempt)
                .where(RequestAttempt.request_id == request_id)
                .order_by(RequestAttempt.id)
            )
        )


class CacheRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_key(self, cache_key: str) -> CacheEntry | None:
        return self.session.scalar(select(CacheEntry).where(CacheEntry.cache_key == cache_key))

    def upsert(
        self,
        cache_key: str,
        model_identifier: str,
        provider: str,
        response_payload: dict[str, object],
        expires_at: datetime,
    ) -> CacheEntry:
        entry = self.get_by_key(cache_key)
        if entry is None:
            entry = CacheEntry(
                cache_key=cache_key,
                model_identifier=model_identifier,
                provider=provider,
                response_payload=response_payload,
                expires_at=expires_at,
                hit_count=0,
                last_accessed_at=None,
            )
            self.session.add(entry)
        else:
            entry.model_identifier = model_identifier
            entry.provider = provider
            entry.response_payload = response_payload
            entry.expires_at = expires_at
            entry.hit_count = 0
            entry.last_accessed_at = None
        self.session.commit()
        self.session.refresh(entry)
        return entry

    def record_hit(self, entry: CacheEntry, accessed_at: datetime) -> CacheEntry:
        entry.hit_count += 1
        entry.last_accessed_at = accessed_at
        self.session.commit()
        self.session.refresh(entry)
        return entry

    def delete_expired(self, now: datetime | None = None) -> int:
        cutoff = now or datetime.now(UTC)
        result = self.session.execute(delete(CacheEntry).where(CacheEntry.expires_at <= cutoff))
        self.session.commit()
        return int(result.rowcount or 0)


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class SemanticCacheRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def _compatibility_filters(
        self,
        *,
        embedding_model: str,
        model_identifier: str,
        model_name: str,
        provider: str,
        quality_requirement: str,
        temperature: float | None,
        max_tokens: int | None,
    ) -> list[object]:
        filters: list[object] = [
            SemanticCacheEntry.embedding_model == embedding_model,
            SemanticCacheEntry.model_identifier == model_identifier,
            SemanticCacheEntry.model_name == model_name,
            SemanticCacheEntry.provider == provider,
            SemanticCacheEntry.quality_requirement == quality_requirement,
        ]
        if temperature is None:
            filters.append(SemanticCacheEntry.temperature.is_(None))
        else:
            filters.append(SemanticCacheEntry.temperature == temperature)
        if max_tokens is None:
            filters.append(SemanticCacheEntry.max_tokens.is_(None))
        else:
            filters.append(SemanticCacheEntry.max_tokens == max_tokens)
        return filters

    def find_best_match(
        self,
        *,
        query_embedding: list[float],
        embedding_model: str,
        model_identifier: str,
        model_name: str,
        provider: str,
        quality_requirement: str,
        required_capabilities: list[str],
        temperature: float | None,
        max_tokens: int | None,
        similarity_threshold: float,
        now: datetime,
    ) -> tuple[SemanticCacheEntry, float] | None:
        filters = self._compatibility_filters(
            embedding_model=embedding_model,
            model_identifier=model_identifier,
            model_name=model_name,
            provider=provider,
            quality_requirement=quality_requirement,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        filters.append(SemanticCacheEntry.expires_at > now)
        sorted_caps = sorted(required_capabilities)

        if self.session.bind is not None and self.session.bind.dialect.name == "postgresql":
            distance_expr = SemanticCacheEntry.embedding.cosine_distance(query_embedding)
            max_distance = 1.0 - similarity_threshold
            stmt = (
                select(SemanticCacheEntry, distance_expr.label("distance"))
                .where(*filters, distance_expr <= max_distance)
                .order_by(distance_expr.asc())
                .limit(10)
            )
            for entry, distance in self.session.execute(stmt):
                if sorted(entry.required_capabilities or []) != sorted_caps:
                    continue
                similarity = 1.0 - float(distance)
                if similarity >= similarity_threshold:
                    return entry, similarity
            return None

        candidates = list(self.session.scalars(select(SemanticCacheEntry).where(*filters)))
        best_entry: SemanticCacheEntry | None = None
        best_similarity = -1.0
        for entry in candidates:
            if sorted(entry.required_capabilities or []) != sorted_caps:
                continue
            sim = _cosine_similarity(query_embedding, list(entry.embedding))
            if sim >= similarity_threshold and sim > best_similarity:
                best_similarity = sim
                best_entry = entry
        if best_entry is not None:
            return best_entry, best_similarity
        return None

    def upsert(
        self,
        *,
        prompt_hash: str,
        embedding_model: str,
        embedding: list[float],
        model_identifier: str,
        model_name: str,
        provider: str,
        quality_requirement: str,
        required_capabilities: list[str],
        temperature: float | None,
        max_tokens: int | None,
        response_payload: dict[str, object],
        expires_at: datetime,
    ) -> SemanticCacheEntry:
        filters = self._compatibility_filters(
            embedding_model=embedding_model,
            model_identifier=model_identifier,
            model_name=model_name,
            provider=provider,
            quality_requirement=quality_requirement,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        filters.append(SemanticCacheEntry.prompt_hash == prompt_hash)
        sorted_caps = sorted(required_capabilities)

        existing: SemanticCacheEntry | None = None
        for candidate in self.session.scalars(select(SemanticCacheEntry).where(*filters)):
            if sorted(candidate.required_capabilities or []) == sorted_caps:
                existing = candidate
                break

        if existing is None:
            entry = SemanticCacheEntry(
                prompt_hash=prompt_hash,
                embedding_model=embedding_model,
                embedding=embedding,
                model_identifier=model_identifier,
                model_name=model_name,
                provider=provider,
                quality_requirement=quality_requirement,
                required_capabilities=sorted_caps,
                temperature=temperature,
                max_tokens=max_tokens,
                response_payload=response_payload,
                expires_at=expires_at,
                hit_count=0,
                last_accessed_at=None,
            )
            self.session.add(entry)
        else:
            existing.embedding = embedding
            existing.response_payload = response_payload
            existing.expires_at = expires_at
            existing.hit_count = 0
            existing.last_accessed_at = None
            entry = existing

        self.session.commit()
        self.session.refresh(entry)
        return entry

    def record_hit(self, entry: SemanticCacheEntry, accessed_at: datetime) -> SemanticCacheEntry:
        entry.hit_count += 1
        entry.last_accessed_at = accessed_at
        self.session.commit()
        self.session.refresh(entry)
        return entry

    def delete_expired(self, now: datetime | None = None) -> int:
        cutoff = now or datetime.now(UTC)
        result = self.session.execute(
            delete(SemanticCacheEntry).where(SemanticCacheEntry.expires_at <= cutoff)
        )
        self.session.commit()
        return int(result.rowcount or 0)


class BudgetRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_global(self, *, lock: bool = False) -> BudgetConfiguration | None:
        stmt = select(BudgetConfiguration).where(BudgetConfiguration.name == "global")
        if (
            lock
            and self.session.bind is not None
            and self.session.bind.dialect.name == "postgresql"
        ):
            stmt = stmt.with_for_update()
        return self.session.scalar(stmt)

    def upsert_global(
        self,
        limit_amount: Decimal,
        period: str,
        period_start: datetime,
        period_end: datetime,
        enabled: bool,
    ) -> BudgetConfiguration:
        record = self.get_global()
        if record is None:
            record = BudgetConfiguration(
                name="global",
                limit_amount=limit_amount,
                period=period,
                period_start=period_start,
                period_end=period_end,
                enabled=enabled,
            )
            self.session.add(record)
        else:
            record.limit_amount = limit_amount
            record.period = period
            record.period_start = period_start
            record.period_end = period_end
            record.enabled = enabled
        self.session.commit()
        self.session.refresh(record)
        return record

    def update_period(
        self, budget: BudgetConfiguration, period_start: datetime, period_end: datetime
    ) -> BudgetConfiguration:
        budget.period_start = period_start
        budget.period_end = period_end
        self.session.commit()
        self.session.refresh(budget)
        return budget

    def sum_spending(self, period_start: datetime, period_end: datetime) -> Decimal:
        total = self.session.scalar(
            select(func.coalesce(func.sum(RequestLog.recorded_cost), 0)).where(
                RequestLog.status == "completed",
                RequestLog.cache_hit.is_(False),
                RequestLog.created_at >= period_start,
                RequestLog.created_at < period_end,
            )
        )
        return Decimal(str(total or 0))

    def sum_active_reservations(self, period_start: datetime, period_end: datetime) -> Decimal:
        total = self.session.scalar(
            select(func.coalesce(func.sum(BudgetReservation.reserved_amount), 0)).where(
                BudgetReservation.status == "active",
                BudgetReservation.created_at >= period_start,
                BudgetReservation.created_at < period_end,
            )
        )
        return Decimal(str(total or 0))

    def count_requests(self, period_start: datetime, period_end: datetime) -> tuple[int, int]:
        processed = self.session.scalar(
            select(func.count(RequestLog.id)).where(
                RequestLog.status.in_(("completed", "failed")),
                RequestLog.created_at >= period_start,
                RequestLog.created_at < period_end,
            )
        )
        rejected = self.session.scalar(
            select(func.count(RequestLog.id)).where(
                RequestLog.status == "rejected",
                RequestLog.created_at >= period_start,
                RequestLog.created_at < period_end,
            )
        )
        return int(processed or 0), int(rejected or 0)

    def create_reservation(
        self, request_id: UUID, model_identifier: str, reserved_amount: Decimal
    ) -> BudgetReservation:
        reservation = BudgetReservation(
            request_id=request_id,
            model_identifier=model_identifier,
            reserved_amount=reserved_amount,
            status="active",
        )
        self.session.add(reservation)
        self.session.commit()
        self.session.refresh(reservation)
        return reservation

    def settle_reservation(
        self, reservation: BudgetReservation, final_amount: Decimal
    ) -> BudgetReservation:
        reservation.status = "settled"
        reservation.final_amount = final_amount
        self.session.commit()
        self.session.refresh(reservation)
        return reservation

    def release_reservation(self, reservation: BudgetReservation) -> BudgetReservation:
        reservation.status = "released"
        reservation.final_amount = Decimal("0")
        self.session.commit()
        self.session.refresh(reservation)
        return reservation
