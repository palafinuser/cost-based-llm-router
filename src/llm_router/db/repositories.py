from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models.entities import RequestLog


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
            error_code=None,
        )

    def record_failure(
        self, request_id: UUID, provider: str, model: str, error_code: str, latency_ms: int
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
            error_code=error_code,
        )
