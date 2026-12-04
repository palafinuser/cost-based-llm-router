"""extend registry and add routing persistence

Revision ID: 0002_registry
Revises: 0001_phase1
Create Date: 2026-12-03
"""

import sqlalchemy as sa

from alembic import op

revision = "0002_registry"
down_revision = "0001_phase1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "model_configurations",
        sa.Column("model_name", sa.String(128), server_default="", nullable=False),
    )
    op.add_column(
        "model_configurations",
        sa.Column("quality_tier", sa.String(16), server_default="medium", nullable=False),
    )
    op.add_column(
        "model_configurations",
        sa.Column("input_price_per_million", sa.Numeric(12, 6), server_default="0", nullable=False),
    )
    op.add_column(
        "model_configurations",
        sa.Column(
            "output_price_per_million", sa.Numeric(12, 6), server_default="0", nullable=False
        ),
    )
    op.add_column(
        "model_configurations",
        sa.Column("expected_latency_ms", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "model_configurations",
        sa.Column("max_context_tokens", sa.Integer(), server_default="10000", nullable=False),
    )
    op.add_column(
        "model_configurations",
        sa.Column("capabilities", sa.JSON(), server_default="[]", nullable=False),
    )
    op.add_column(
        "model_configurations",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.add_column("request_logs", sa.Column("expected_latency_ms", sa.Integer()))
    op.add_column("request_logs", sa.Column("routing_policy", sa.String(32)))
    op.add_column("request_logs", sa.Column("routing_reason", sa.Text()))
    op.create_table(
        "request_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("error_code", sa.String(64)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_request_attempts_request_id", "request_attempts", ["request_id"])
    op.execute(
        "INSERT INTO model_configurations "
        "(provider_name, model_identifier, model_name, quality_tier, input_price_per_million, "
        "output_price_per_million, expected_latency_ms, max_context_tokens, capabilities, enabled) "
        "VALUES ('mock', 'mock-small', 'mock-small', 'medium', 100, 200, 200, 10000, "
        "'[\"chat\"]', true), "
        "('mock', 'mock-large', 'mock-large', 'high', 400, 800, 700, 20000, "
        '\'["chat", "tools"]\', true) ON CONFLICT (model_identifier) DO NOTHING'
    )


def downgrade() -> None:
    op.drop_table("request_attempts")
    for column in ("routing_reason", "routing_policy", "expected_latency_ms"):
        op.drop_column("request_logs", column)
    for column in (
        "updated_at",
        "capabilities",
        "max_context_tokens",
        "expected_latency_ms",
        "output_price_per_million",
        "input_price_per_million",
        "quality_tier",
        "model_name",
    ):
        op.drop_column("model_configurations", column)
