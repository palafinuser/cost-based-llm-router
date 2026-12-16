from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from llm_router.db.models.entities import BudgetConfiguration, BudgetReservation
from llm_router.db.repositories import BudgetRepository
from llm_router.errors import BudgetExceededError
from llm_router.schemas.responses import BudgetResponse, BudgetUsageResponse


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def compute_period_bounds(period: str, now: datetime) -> tuple[datetime, datetime]:
    utc_now = _ensure_utc(now)
    if period == "daily":
        start = utc_now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        return start, end
    if period == "monthly":
        start = utc_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if start.month == 12:
            end = start.replace(year=start.year + 1, month=1)
        else:
            end = start.replace(month=start.month + 1)
        return start, end
    raise ValueError(f"Unsupported budget period: {period}")


class BudgetService:
    """Manages the global prototype budget and transaction-safe spend reservations."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.repository = BudgetRepository(session)

    def get_active_budget(
        self, now: datetime | None = None, *, lock: bool = False
    ) -> BudgetConfiguration | None:
        budget = self.repository.get_global(lock=lock)
        if budget is None:
            return None
        current_time = _ensure_utc(now or datetime.now(UTC))
        if current_time >= _ensure_utc(budget.period_end):
            start, end = compute_period_bounds(budget.period, current_time)
            budget = self.repository.update_period(budget, start, end)
        return budget

    def upsert_budget(
        self, limit: Decimal, period: str, enabled: bool, now: datetime | None = None
    ) -> BudgetResponse:
        current_time = _ensure_utc(now or datetime.now(UTC))
        start, end = compute_period_bounds(period, current_time)
        budget = self.repository.upsert_global(limit, period, start, end, enabled)
        return self._to_budget_response(budget)

    def get_budget_status(self, now: datetime | None = None) -> BudgetResponse | None:
        budget = self.get_active_budget(now)
        if budget is None:
            return None
        return self._to_budget_response(budget)

    def get_usage(self, now: datetime | None = None) -> BudgetUsageResponse | None:
        budget = self.get_active_budget(now)
        if budget is None:
            return None
        start = _ensure_utc(budget.period_start)
        end = _ensure_utc(budget.period_end)
        spending = self.repository.sum_spending(start, end)
        reserved = self.repository.sum_active_reservations(start, end)
        remaining = max(Decimal("0"), budget.limit_amount - spending - reserved)
        percentage = (
            float((spending + reserved) / budget.limit_amount * Decimal(100))
            if budget.limit_amount > 0
            else (100.0 if (spending + reserved) > 0 else 0.0)
        )
        processed, rejected = self.repository.count_requests(start, end)
        return BudgetUsageResponse(
            configured_budget=budget.limit_amount,
            current_spending=spending,
            reserved_amount=reserved,
            remaining_budget=remaining,
            percentage_consumed=round(percentage, 2),
            period=budget.period,  # type: ignore[arg-type]
            period_start=start,
            period_end=end,
            enabled=budget.enabled,
            requests_processed=processed,
            rejected_requests=rejected,
        )

    def reserve_for_request(
        self,
        request_id: UUID,
        model_identifier: str,
        estimated_cost: Decimal,
        now: datetime | None = None,
    ) -> BudgetReservation | None:
        budget = self.get_active_budget(now, lock=True)
        if budget is None or not budget.enabled:
            return None
        start = _ensure_utc(budget.period_start)
        end = _ensure_utc(budget.period_end)
        spending = self.repository.sum_spending(start, end)
        reserved = self.repository.sum_active_reservations(start, end)
        remaining = budget.limit_amount - spending - reserved
        if estimated_cost > remaining:
            raise BudgetExceededError(
                f"Estimated cost {estimated_cost} exceeds remaining budget {max(Decimal('0'), remaining)}"
            )
        return self.repository.create_reservation(request_id, model_identifier, estimated_cost)

    def settle_reservation(
        self, reservation: BudgetReservation | None, final_amount: Decimal, *, commit: bool = True
    ) -> None:
        if reservation is not None:
            self.repository.settle_reservation(reservation, final_amount, commit=commit)

    def release_reservation(self, reservation: BudgetReservation | None) -> None:
        if reservation is not None:
            self.repository.release_reservation(reservation)

    def _to_budget_response(self, budget: BudgetConfiguration) -> BudgetResponse:
        start = _ensure_utc(budget.period_start)
        end = _ensure_utc(budget.period_end)
        spending = self.repository.sum_spending(start, end)
        reserved = self.repository.sum_active_reservations(start, end)
        remaining = max(Decimal("0"), budget.limit_amount - spending - reserved)
        return BudgetResponse(
            id=budget.id,
            limit=budget.limit_amount,
            period=budget.period,  # type: ignore[arg-type]
            period_start=start,
            period_end=end,
            enabled=budget.enabled,
            current_spending=spending,
            reserved_amount=reserved,
            remaining_budget=remaining,
            created_at=_ensure_utc(budget.created_at),
            updated_at=_ensure_utc(budget.updated_at),
        )
