"""add model intelligence profiles, benchmarks, performance stats, and feedback

Revision ID: 0006_intelligence_adaptive
Revises: 0005_semantic_cache
Create Date: 2026-12-16
"""

import sqlalchemy as sa

from alembic import op

revision = "0006_intelligence_adaptive"
down_revision = "0005_semantic_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "model_configurations",
        sa.Column("task_scores", sa.JSON(), server_default="{}", nullable=False),
    )
    op.add_column(
        "model_configurations",
        sa.Column("profile_source", sa.String(32), server_default="manual", nullable=False),
    )
    op.add_column(
        "model_configurations",
        sa.Column("last_evaluated_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.add_column("request_logs", sa.Column("task_category", sa.String(32), nullable=True))
    op.add_column("request_logs", sa.Column("task_complexity", sa.String(16), nullable=True))
    op.add_column(
        "request_logs",
        sa.Column(
            "exploration_used", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.create_index("ix_request_logs_task_category", "request_logs", ["task_category"])

    op.create_table(
        "benchmark_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "model_identifier",
            sa.String(128),
            sa.ForeignKey("model_configurations.model_identifier", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task_category", sa.String(32), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("avg_latency_ms", sa.Float(), nullable=False),
        sa.Column(
            "evaluated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_benchmark_results_model_identifier", "benchmark_results", ["model_identifier"]
    )
    op.create_index("ix_benchmark_results_task_category", "benchmark_results", ["task_category"])

    op.create_table(
        "model_performance_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "model_identifier",
            sa.String(128),
            sa.ForeignKey("model_configurations.model_identifier", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task_category", sa.String(32), nullable=False),
        sa.Column("total_requests", sa.Integer(), server_default="0", nullable=False),
        sa.Column("successful_requests", sa.Integer(), server_default="0", nullable=False),
        sa.Column("failed_requests", sa.Integer(), server_default="0", nullable=False),
        sa.Column("avg_latency_ms", sa.Float(), server_default="0", nullable=False),
        sa.Column("avg_cost", sa.Numeric(12, 6), server_default="0", nullable=False),
        sa.Column("avg_reward", sa.Float(), server_default="0", nullable=False),
        sa.Column("feedback_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("avg_feedback_score", sa.Float(), server_default="0", nullable=False),
        sa.Column(
            "last_updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("model_identifier", "task_category", name="uq_perf_model_task"),
    )
    op.create_index(
        "ix_model_performance_stats_model_identifier",
        "model_performance_stats",
        ["model_identifier"],
    )
    op.create_index(
        "ix_model_performance_stats_task_category", "model_performance_stats", ["task_category"]
    )

    op.create_table(
        "request_feedback",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("model_identifier", sa.String(128), nullable=False),
        sa.Column("task_category", sa.String(32), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("thumbs_up", sa.Boolean(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("rating >= 1 AND rating <= 5", name="ck_feedback_rating"),
    )
    op.create_index("ix_request_feedback_request_id", "request_feedback", ["request_id"])
    op.create_index(
        "ix_request_feedback_model_identifier", "request_feedback", ["model_identifier"]
    )
    op.create_index("ix_request_feedback_task_category", "request_feedback", ["task_category"])


def downgrade() -> None:
    op.drop_table("request_feedback")
    op.drop_table("model_performance_stats")
    op.drop_table("benchmark_results")
    op.drop_index("ix_request_logs_task_category", table_name="request_logs")
    for col in ("exploration_used", "task_complexity", "task_category"):
        op.drop_column("request_logs", col)
    for col in ("last_evaluated_at", "profile_source", "task_scores"):
        op.drop_column("model_configurations", col)
