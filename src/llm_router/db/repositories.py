from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models.entities import ModelConfiguration, RequestAttempt, RequestLog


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
        input_tokens: int,
        output_tokens: int,
        estimated_cost: Decimal,
        latency_ms: int,
        expected_latency_ms: int | None = None,
        routing_policy: str | None = None,
        routing_reason: str | None = None,
        model_configuration_id: int | None = None,
    ) -> RequestLog:
        return self.create(
            request_id=request_id,
            provider=provider,
            model=model,
            status="completed",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost=estimated_cost,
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
    ) -> RequestLog:
        return self.create(
            request_id=request_id,
            provider=provider,
            model=model,
            status="failed",
            input_tokens=None,
            output_tokens=None,
            estimated_cost=None,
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
