"""add pgvector extension, semantic_cache_entries, and request_logs.cache_type

Revision ID: 0005_semantic_cache
Revises: 0004_budgets_and_accounting
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision = "0005_semantic_cache"
down_revision = "0004_budgets_and_accounting"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("request_logs", sa.Column("cache_type", sa.String(16), nullable=True))
    op.execute("UPDATE request_logs SET cache_type = 'exact' WHERE cache_hit = true")

    op.create_table(
        "semantic_cache_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("prompt_hash", sa.String(64), nullable=False),
        sa.Column("embedding_model", sa.String(128), nullable=False),
        sa.Column("embedding", Vector(768), nullable=False),
        sa.Column("model_identifier", sa.String(128), nullable=False),
        sa.Column("model_name", sa.String(128), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("quality_requirement", sa.String(16), nullable=False),
        sa.Column("required_capabilities", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("temperature", sa.Float(), nullable=True),
        sa.Column("max_tokens", sa.Integer(), nullable=True),
        sa.Column("response_payload", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hit_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_semantic_cache_entries_prompt_hash", "semantic_cache_entries", ["prompt_hash"]
    )
    op.create_index(
        "ix_semantic_cache_entries_embedding_model", "semantic_cache_entries", ["embedding_model"]
    )
    op.create_index(
        "ix_semantic_cache_entries_model_identifier",
        "semantic_cache_entries",
        ["model_identifier"],
    )
    op.create_index("ix_semantic_cache_entries_provider", "semantic_cache_entries", ["provider"])
    op.create_index(
        "ix_semantic_cache_entries_expires_at", "semantic_cache_entries", ["expires_at"]
    )
    op.execute(
        "CREATE INDEX ix_semantic_cache_entries_embedding_hnsw "
        "ON semantic_cache_entries USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.drop_table("semantic_cache_entries")
    op.drop_column("request_logs", "cache_type")
