"""add provider_configurations and model pricing metadata columns

Revision ID: 0007_cloud_providers
Revises: 0006_intelligence_adaptive
Create Date: 2026-12-18
"""

import sqlalchemy as sa

from alembic import op

revision = "0007_cloud_providers"
down_revision = "0006_intelligence_adaptive"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "model_configurations",
        sa.Column("display_name", sa.String(128), server_default="", nullable=False),
    )
    op.add_column(
        "model_configurations",
        sa.Column("pricing_known", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.add_column(
        "model_configurations",
        sa.Column("pricing_source", sa.String(32), server_default="manual", nullable=False),
    )

    op.create_table(
        "provider_configurations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider_id", sa.String(64), nullable=False, unique=True),
        sa.Column("provider_type", sa.String(32), nullable=False),
        sa.Column("display_name", sa.String(128), nullable=False),
        sa.Column("base_url", sa.String(512), nullable=True),
        sa.Column("encrypted_api_key", sa.Text(), nullable=True),
        sa.Column("api_key_hint", sa.String(32), nullable=True),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("connection_status", sa.String(32), server_default="untested", nullable=False),
        sa.Column("last_error", sa.String(256), nullable=True),
        sa.Column("last_connected_at", sa.DateTime(timezone=True), nullable=True),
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
    )
    op.create_index(
        "ix_provider_configurations_provider_id", "provider_configurations", ["provider_id"]
    )
    op.create_index(
        "ix_provider_configurations_provider_type", "provider_configurations", ["provider_type"]
    )


def downgrade() -> None:
    op.drop_table("provider_configurations")
    for col in ("pricing_source", "pricing_known", "display_name"):
        op.drop_column("model_configurations", col)
