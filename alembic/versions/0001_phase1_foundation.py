"""create Phase 1 request logging tables

Revision ID: 0001_phase1
Revises:
Create Date: 2026-11-27
"""

import sqlalchemy as sa

from alembic import op

revision = "0001_phase1"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_configurations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider_name", sa.String(64), nullable=False),
        sa.Column("model_identifier", sa.String(128), nullable=False, unique=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_model_configurations_provider_name", "model_configurations", ["provider_name"]
    )
    op.create_table(
        "request_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("estimated_cost", sa.Numeric(12, 6)),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("error_code", sa.String(64)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("model_configuration_id", sa.Integer(), sa.ForeignKey("model_configurations.id")),
    )
    for column in ("request_id", "provider", "model", "status"):
        op.create_index(f"ix_request_logs_{column}", "request_logs", [column])


def downgrade() -> None:
    op.drop_table("request_logs")
    op.drop_table("model_configurations")
