"""add budget tables and request accounting columns

Revision ID: 0004_budgets_and_accounting
Revises: 0003_response_cache
Create Date: 2026-12-10
"""

import sqlalchemy as sa

from alembic import op

revision = "0004_budgets_and_accounting"
down_revision = "0003_response_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("request_logs", sa.Column("total_tokens", sa.Integer()))
    op.add_column("request_logs", sa.Column("recorded_cost", sa.Numeric(12, 6)))
    op.add_column("request_logs", sa.Column("avoided_cost", sa.Numeric(12, 6)))
    op.add_column("request_logs", sa.Column("usage_source", sa.String(32)))
    op.add_column(
        "request_logs",
        sa.Column("cache_hit", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "request_logs",
        sa.Column("fallback_used", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_index("ix_request_logs_created_at", "request_logs", ["created_at"])

    op.create_table(
        "budget_configurations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(64), nullable=False, unique=True),
        sa.Column("limit_amount", sa.Numeric(12, 6), nullable=False),
        sa.Column("period", sa.String(16), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("limit_amount >= 0", name="ck_budget_limit_non_negative"),
        sa.CheckConstraint("period IN ('daily', 'monthly')", name="ck_budget_period_valid"),
    )

    op.create_table(
        "budget_reservations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("model_identifier", sa.String(128), nullable=False),
        sa.Column("reserved_amount", sa.Numeric(12, 6), nullable=False),
        sa.Column("final_amount", sa.Numeric(12, 6), nullable=True),
        sa.Column("status", sa.String(32), server_default="active", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("reserved_amount >= 0", name="ck_reservation_amount_non_negative"),
    )
    op.create_index("ix_budget_reservations_request_id", "budget_reservations", ["request_id"])
    op.create_index("ix_budget_reservations_status", "budget_reservations", ["status"])


def downgrade() -> None:
    op.drop_table("budget_reservations")
    op.drop_table("budget_configurations")
    op.drop_index("ix_request_logs_created_at", table_name="request_logs")
    for column in (
        "fallback_used",
        "cache_hit",
        "usage_source",
        "avoided_cost",
        "recorded_cost",
        "total_tokens",
    ):
        op.drop_column("request_logs", column)
