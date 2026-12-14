import os
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from llm_router.api import routes
from llm_router.config import Settings, get_settings
from llm_router.db.models import Base
from llm_router.db.models.entities import SemanticCacheEntry
from llm_router.db.repositories import RequestAttemptRepository
from llm_router.db.seed import seed_mock_models
from llm_router.main import app
from llm_router.providers.mock import MockProvider
from llm_router.services.embeddings import EmbeddingError


def _vec(idx: int, mix: float = 0.0, dim: int = 768) -> list[float]:
    v = [0.0] * dim
    v[idx] = 1.0
    if mix:
        v[(idx + 1) % dim] = mix
    return v


class MockSemanticEmbedder:
    model_name = "nomic-embed-text"

    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self.vectors = vectors
        self.calls: list[str] = []

    def embed(self, text: str) -> list[float]:
        self.calls.append(text)
        key = text.strip()
        if key not in self.vectors:
            raise EmbeddingError("simulated embedding failure")
        return self.vectors[key]


def test_full_semantic_cache_chat_flow_and_analytics(client, session, monkeypatch):
    provider_calls = 0
    orig_generate = MockProvider.generate

    def counted_generate(self, request, model):
        nonlocal provider_calls
        provider_calls += 1
        return orig_generate(self, request, model)

    monkeypatch.setattr(MockProvider, "generate", counted_generate)

    embedder = MockSemanticEmbedder(
        {
            "Explain binary search": _vec(0),
            "How does binary search work?": _vec(0, mix=0.1),  # sim ~= 0.995
            "What is the capital of France?": _vec(5),  # orthogonal -> sim = 0.0
        }
    )

    test_settings = Settings(
        semantic_cache_enabled=True,
        semantic_cache_similarity_threshold=0.95,
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[routes.get_embedding_provider] = lambda: embedder

    try:
        # 1. First request -> provider called, cached in both exact and semantic
        r1 = client.post(
            "/chat",
            json={"prompt": "Explain binary search", "policy": "cost_first", "temperature": 0.2},
        )
        assert r1.status_code == 200
        assert r1.json()["cache_hit"] is False
        assert provider_calls == 1

        # 2. Identical request -> exact cache hit, no new embed call
        embed_count_before = len(embedder.calls)
        r2 = client.post(
            "/chat",
            json={"prompt": "Explain binary search", "policy": "cost_first", "temperature": 0.2},
        )
        assert r2.status_code == 200
        assert r2.json()["cache_hit"] is True
        assert r2.json()["cache_type"] == "exact"
        assert len(embedder.calls) == embed_count_before
        assert provider_calls == 1

        # 3. Paraphrased request -> semantic cache hit, no provider call, no fake attempt
        r3 = client.post(
            "/chat",
            json={
                "prompt": "How does binary search work?",
                "policy": "cost_first",
                "temperature": 0.2,
            },
        )
        assert r3.status_code == 200
        r3_body = r3.json()
        assert r3_body["cache_hit"] is True
        assert r3_body["cache_type"] == "semantic"
        assert r3_body["similarity_score"] >= 0.95
        assert Decimal(r3_body["recorded_cost"]) == Decimal("0")
        assert Decimal(r3_body["avoided_cost"]) > Decimal("0")
        assert r3_body["response"] == r1.json()["response"]
        assert provider_calls == 1
        assert RequestAttemptRepository(session).list_for_request(r3_body["request_id"]) == []

        # 4. Incompatible temperature -> cache miss, provider called
        r4 = client.post(
            "/chat",
            json={
                "prompt": "How does binary search work?",
                "policy": "cost_first",
                "temperature": 0.9,
            },
        )
        assert r4.status_code == 200
        assert r4.json()["cache_hit"] is False
        assert provider_calls == 2

        # 5. Unrelated prompt -> cache miss, provider called
        r5 = client.post(
            "/chat",
            json={
                "prompt": "What is the capital of France?",
                "policy": "cost_first",
                "temperature": 0.2,
            },
        )
        assert r5.status_code == 200
        assert r5.json()["cache_hit"] is False
        assert provider_calls == 3

        # 6. Embedding failure -> graceful fallback to provider
        r6 = client.post(
            "/chat",
            json={"prompt": "Prompt missing from mock embedder", "policy": "cost_first"},
        )
        assert r6.status_code == 200
        assert r6.json()["cache_hit"] is False
        assert provider_calls == 4

        # 7. Analytics distinguish exact vs semantic cache hits
        overview = client.get("/analytics/overview").json()
        assert overview["total_requests"] == 6
        assert overview["cache_hits"] == 2
        assert overview["exact_cache_hits"] == 1
        assert overview["semantic_cache_hits"] == 1
    finally:
        app.dependency_overrides.pop(get_settings, None)
        app.dependency_overrides.pop(routes.get_embedding_provider, None)


@pytest.mark.skipif(
    not os.getenv("TEST_POSTGRES_URL") and os.getenv("RUN_LIVE_POSTGRES") != "1",
    reason="Set RUN_LIVE_POSTGRES=1 (uses .env DATABASE_URL) or TEST_POSTGRES_URL to run.",
)
def test_postgres_pgvector_similarity_query():
    from datetime import UTC, datetime, timedelta

    from llm_router.db.repositories import SemanticCacheRepository

    db_url = os.getenv("TEST_POSTGRES_URL") or get_settings().database_url
    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)
    SessionFactory = sessionmaker(bind=engine, expire_on_commit=False)

    with SessionFactory() as db:
        seed_mock_models(db)
        repo = SemanticCacheRepository(db)
        now = datetime.now(UTC)
        repo.upsert(
            prompt_hash="pgvector-test-hash",
            embedding_model="nomic-embed-text",
            embedding=_vec(0),
            model_identifier="mock-small",
            model_name="mock-small",
            provider="mock",
            quality_requirement="standard",
            required_capabilities=[],
            temperature=0.2,
            max_tokens=100,
            response_payload={"content": "pgvector hit", "usage_source": "simulated"},
            expires_at=now + timedelta(hours=1),
        )
        match = repo.find_best_match(
            query_embedding=_vec(0, mix=0.1),
            embedding_model="nomic-embed-text",
            model_identifier="mock-small",
            model_name="mock-small",
            provider="mock",
            quality_requirement="standard",
            required_capabilities=[],
            temperature=0.2,
            max_tokens=100,
            similarity_threshold=0.95,
            now=now,
        )
        assert match is not None
        entry, sim = match
        assert entry.response_payload["content"] == "pgvector hit"
        assert sim >= 0.95
        db.query(SemanticCacheEntry).filter(
            SemanticCacheEntry.prompt_hash == "pgvector-test-hash"
        ).delete()
        db.commit()
