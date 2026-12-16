from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from llm_router.db.models.entities import ModelPerformanceStat, RequestLog
from llm_router.schemas.responses import (
    AnalyticsOverviewResponse,
    DailyUsageItem,
    ModelAnalyticsItem,
    PerformanceStatItem,
    RecentRequestItem,
    RecentRequestsResponse,
)


class AnalyticsService:
    """Computes usage, cost, cache, and model analytics from persisted request logs."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_overview(self) -> AnalyticsOverviewResponse:
        row = self.session.execute(
            select(
                func.count(RequestLog.id),
                func.coalesce(func.sum(case((RequestLog.status == "completed", 1), else_=0)), 0),
                func.coalesce(func.sum(case((RequestLog.status == "failed", 1), else_=0)), 0),
                func.coalesce(func.sum(case((RequestLog.status == "rejected", 1), else_=0)), 0),
                func.coalesce(func.sum(case((RequestLog.cache_hit.is_(True), 1), else_=0)), 0),
                func.coalesce(func.sum(RequestLog.total_tokens), 0),
                func.coalesce(func.sum(RequestLog.recorded_cost), 0),
                func.coalesce(func.sum(RequestLog.avoided_cost), 0),
                func.coalesce(func.avg(RequestLog.latency_ms), 0.0),
                func.coalesce(func.sum(case((RequestLog.fallback_used.is_(True), 1), else_=0)), 0),
                func.coalesce(func.sum(case((RequestLog.cache_type == "exact", 1), else_=0)), 0),
                func.coalesce(func.sum(case((RequestLog.cache_type == "semantic", 1), else_=0)), 0),
                func.coalesce(
                    func.sum(case((RequestLog.exploration_used.is_(True), 1), else_=0)), 0
                ),
            )
        ).one()

        total = int(row[0] or 0)
        cache_hits = int(row[4] or 0)
        hit_rate = round((cache_hits / total) * 100, 2) if total > 0 else 0.0

        return AnalyticsOverviewResponse(
            total_requests=total,
            successful_requests=int(row[1] or 0),
            failed_requests=int(row[2] or 0),
            rejected_requests=int(row[3] or 0),
            cache_hits=cache_hits,
            exact_cache_hits=int(row[10] or 0),
            semantic_cache_hits=int(row[11] or 0),
            cache_hit_rate=hit_rate,
            total_tokens_processed=int(row[5] or 0),
            total_recorded_cost=Decimal(str(row[6] or 0)),
            estimated_cache_savings=Decimal(str(row[7] or 0)),
            average_latency_ms=round(float(row[8] or 0.0), 2),
            fallback_count=int(row[9] or 0),
            exploration_count=int(row[12] or 0),
        )

    def get_models(self) -> list[ModelAnalyticsItem]:
        rows = self.session.execute(
            select(
                RequestLog.model,
                func.count(RequestLog.id),
                func.coalesce(func.sum(RequestLog.total_tokens), 0),
                func.coalesce(func.sum(RequestLog.recorded_cost), 0),
                func.coalesce(func.avg(RequestLog.latency_ms), 0.0),
                func.coalesce(func.sum(case((RequestLog.status == "failed", 1), else_=0)), 0),
            )
            .group_by(RequestLog.model)
            .order_by(RequestLog.model)
        ).all()

        return [
            ModelAnalyticsItem(
                model_name=str(row[0]),
                request_count=int(row[1] or 0),
                token_usage=int(row[2] or 0),
                total_recorded_cost=Decimal(str(row[3] or 0)),
                average_latency_ms=round(float(row[4] or 0.0), 2),
                failure_count=int(row[5] or 0),
            )
            for row in rows
        ]

    def get_daily_usage(self) -> list[DailyUsageItem]:
        day_expr = func.date(RequestLog.created_at)
        rows = self.session.execute(
            select(
                day_expr,
                func.count(RequestLog.id),
                func.coalesce(func.sum(RequestLog.total_tokens), 0),
                func.coalesce(func.sum(RequestLog.recorded_cost), 0),
                func.coalesce(func.sum(case((RequestLog.cache_hit.is_(True), 1), else_=0)), 0),
            )
            .group_by(day_expr)
            .order_by(day_expr)
        ).all()

        return [
            DailyUsageItem(
                date=str(row[0]),
                request_count=int(row[1] or 0),
                token_usage=int(row[2] or 0),
                recorded_cost=Decimal(str(row[3] or 0)),
                cache_hits=int(row[4] or 0),
            )
            for row in rows
        ]

    def get_recent_requests(self, limit: int = 20, offset: int = 0) -> RecentRequestsResponse:
        total = int(self.session.scalar(select(func.count(RequestLog.id))) or 0)
        records = list(
            self.session.scalars(
                select(RequestLog)
                .order_by(RequestLog.created_at.desc(), RequestLog.id.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        items = [
            RecentRequestItem(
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
            )
            for record in records
        ]
        return RecentRequestsResponse(items=items, total=total, limit=limit, offset=offset)

    def get_performance_stats(self) -> list[PerformanceStatItem]:
        rows = list(
            self.session.scalars(
                select(ModelPerformanceStat).order_by(
                    ModelPerformanceStat.model_identifier, ModelPerformanceStat.task_category
                )
            )
        )
        return [
            PerformanceStatItem(
                model_identifier=row.model_identifier,
                task_category=row.task_category,
                total_requests=row.total_requests,
                successful_requests=row.successful_requests,
                failed_requests=row.failed_requests,
                success_rate=round(row.successful_requests / max(1, row.total_requests), 4),
                avg_latency_ms=round(row.avg_latency_ms, 2),
                avg_cost=row.avg_cost,
                avg_reward=round(row.avg_reward, 4),
                feedback_count=row.feedback_count,
                avg_feedback_score=round(row.avg_feedback_score, 4),
                last_updated_at=row.last_updated_at,
            )
            for row in rows
        ]
