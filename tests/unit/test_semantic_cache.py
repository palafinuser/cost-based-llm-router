from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy.exc import SQLAlchemyError

from llm_router.db.models.entities import SemanticCacheEntry
from llm_router.db.repositories import ModelRegistryRepository
from llm_router.providers.schemas import ProviderResult
from llm_router.schemas.requests import ChatRequest
from llm_router.services.cache import CacheService
from llm_router.services.embeddings import EmbeddingError, OllamaEmbeddingProvider


class FakeEmbeddingProvider:
    def __init__(self, mapping: dict[str, list[float]], model_name: str = "nomic-embed-text"):
        self.mapping = mapping
        self.model_name = model_name
        self.calls: list[str] = []

    def embed(self, text: str) -> list[float]:
        self.calls.append(text)
        key = text.strip()
        if key not in self.mapping:
            raise EmbeddingError(f"No fake embedding for {key!r}")
        return self.mapping[key]


def _unit_vec(index: int, dim: int = 768, mix: float = 0.0) -> list[float]:
    vec = [0.0] * dim
    vec[index] = 1.0
    if mix:
        vec[(index + 1) % dim] = mix
    return vec


def test_ollama_embedding_provider_success():
    expected = [0.1, 0.2, 0.3, 0.4]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/embed"
        return httpx.Response(200, json={"embeddings": [expected]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OllamaEmbeddingProvider(
        model_name="nomic-embed-text", expected_dimensions=4, client=client
    )
    assert provider.embed("hello world") == expected


@pytest.mark.parametrize(
    "response_factory",
    [
        lambda req: httpx.Response(500, json={"error": "boom"}),
        lambda req: httpx.Response(404, json={"error": "model not found"}),
        lambda req: httpx.Response(200, content=b"not-json"),
        lambda req: httpx.Response(200, json={"embeddings": []}),
        lambda req: httpx.Response(200, json={"embeddings": [["bad", "type"]]}),
        lambda req: httpx.Response(200, json={"embeddings": [[0.1, 0.2]]}),  # wrong dim
    ],
)
def test_ollama_embedding_provider_invalid_responses(response_factory):
    client = httpx.Client(transport=httpx.MockTransport(response_factory))
    provider = OllamaEmbeddingProvider(expected_dimensions=4, client=client)
    with pytest.raises(EmbeddingError):
        provider.embed("hello")


def test_ollama_embedding_provider_connection_and_timeout_errors():
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    for handler in (timeout_handler, connect_handler):
        client = httpx.Client(transport=httpx.MockTransport(handler))
        provider = OllamaEmbeddingProvider(expected_dimensions=4, client=client)
        with pytest.raises(EmbeddingError):
            provider.embed("hello")


def test_exact_cache_has_priority_over_semantic_embedding(session):
    model = ModelRegistryRepository(session).get("mock-small")
    assert model is not None
    embedder = FakeEmbeddingProvider({"Explain binary search": _unit_vec(0)})
    cache = CacheService(
        session,
        semantic_enabled=True,
        similarity_threshold=0.95,
        embedding_provider=embedder,
    )
    req = ChatRequest(prompt="Explain binary search", model="mock-small")
    cache.store(
        req,
        model,
        ProviderResult(
            content="Binary search halves a sorted array.",
            provider="mock",
            model="mock-small",
            input_tokens=3,
            output_tokens=10,
        ),
        recorded_cost=Decimal("0.0023"),
    )
    assert len(embedder.calls) == 1

    hit, _ = cache.lookup_with_semantic(req, model)
    assert hit is not None
    assert hit.cache_type == "exact"
    assert len(embedder.calls) == 1  # No extra embedding call on exact hit!


def test_semantic_similarity_threshold_and_compatibility_filters(session):
    model_small = ModelRegistryRepository(session).get("mock-small")
    model_large = ModelRegistryRepository(session).get("mock-large")
    assert model_small is not None and model_large is not None

    # cos_sim([1,0,...], [1,0.1,0,...]) = 1 / sqrt(1.01) ~= 0.995 >= 0.95
    # cos_sim([1,0,...], [1,1.0,0,...]) = 1 / sqrt(2) ~= 0.707 < 0.95
    embedder = FakeEmbeddingProvider(
        {
            "What is binary search?": _unit_vec(0),
            "Explain how binary search works": _unit_vec(0, mix=0.1),
            "What is a linked list?": _unit_vec(0, mix=1.0),
        }
    )
    cache = CacheService(
        session,
        semantic_enabled=True,
        similarity_threshold=0.95,
        embedding_provider=embedder,
    )

    base_req = ChatRequest(
        prompt="What is binary search?",
        model="mock-small",
        temperature=0.2,
        max_tokens=100,
        quality_requirement="standard",
    )
    cache.store(
        base_req,
        model_small,
        ProviderResult(
            content="Binary search answer.",
            provider="mock",
            model="mock-small",
            input_tokens=4,
            output_tokens=12,
        ),
        recorded_cost=Decimal("0.001"),
    )

    # Semantically similar + compatible -> HIT
    paraphrase_req = ChatRequest(
        prompt="Explain how binary search works",
        model="mock-small",
        temperature=0.2,
        max_tokens=100,
        quality_requirement="standard",
    )
    hit, _ = cache.lookup_with_semantic(paraphrase_req, model_small)
    assert hit is not None
    assert hit.cache_type == "semantic"
    assert hit.similarity is not None and hit.similarity >= 0.95

    # Verify hit_count incremented
    entry = session.query(SemanticCacheEntry).one()
    assert entry.hit_count == 1
    assert entry.last_accessed_at is not None

    # Below threshold -> MISS
    unrelated_req = ChatRequest(
        prompt="What is a linked list?",
        model="mock-small",
        temperature=0.2,
        max_tokens=100,
        quality_requirement="standard",
    )
    miss_low_sim, _ = cache.lookup_with_semantic(unrelated_req, model_small)
    assert miss_low_sim is None

    # Incompatible temperature -> MISS
    diff_temp_req = ChatRequest(
        prompt="Explain how binary search works",
        model="mock-small",
        temperature=0.9,
        max_tokens=100,
        quality_requirement="standard",
    )
    assert cache.lookup_with_semantic(diff_temp_req, model_small)[0] is None

    # Incompatible max_tokens -> MISS
    diff_tokens_req = ChatRequest(
        prompt="Explain how binary search works",
        model="mock-small",
        temperature=0.2,
        max_tokens=500,
        quality_requirement="standard",
    )
    assert cache.lookup_with_semantic(diff_tokens_req, model_small)[0] is None

    # Incompatible quality_requirement -> MISS
    diff_quality_req = ChatRequest(
        prompt="Explain how binary search works",
        model="mock-small",
        temperature=0.2,
        max_tokens=100,
        quality_requirement="high",
    )
    assert cache.lookup_with_semantic(diff_quality_req, model_small)[0] is None

    # Incompatible model -> MISS
    assert cache.lookup_with_semantic(paraphrase_req, model_large)[0] is None


def test_semantic_cache_expiration_disabled_and_failure_fallbacks(session, monkeypatch):
    model = ModelRegistryRepository(session).get("mock-small")
    assert model is not None
    embedder = FakeEmbeddingProvider({"p1": _unit_vec(0), "p2": _unit_vec(0, mix=0.05)})
    cache = CacheService(
        session,
        semantic_enabled=True,
        similarity_threshold=0.95,
        embedding_provider=embedder,
    )
    req1 = ChatRequest(prompt="p1", model="mock-small")
    cache.store(
        req1,
        model,
        ProviderResult("ans", "mock", "mock-small", 1, 2),
        recorded_cost=Decimal("0.001"),
    )

    # Expire entry -> ignored and cleaned up
    entry = session.query(SemanticCacheEntry).one()
    entry.expires_at = datetime.now(UTC) - timedelta(seconds=5)
    session.commit()
    assert (
        cache.lookup_with_semantic(ChatRequest(prompt="p2", model="mock-small"), model)[0] is None
    )
    assert cache.cleanup_expired() >= 1

    # Disabled semantic cache -> never calls embedder
    disabled_embedder = FakeEmbeddingProvider({"p3": _unit_vec(0)})
    disabled_cache = CacheService(
        session, semantic_enabled=False, embedding_provider=disabled_embedder
    )
    assert (
        disabled_cache.lookup_with_semantic(ChatRequest(prompt="p3", model="mock-small"), model)[0]
        is None
    )
    assert disabled_embedder.calls == []

    # EmbeddingError -> graceful cache miss
    miss_res, _ = cache.lookup_with_semantic(
        ChatRequest(prompt="unknown", model="mock-small"), model
    )
    assert miss_res is None

    # SQLAlchemyError during vector search -> graceful cache miss
    def broken_search(**kwargs):
        raise SQLAlchemyError("pgvector missing")

    monkeypatch.setattr(cache.semantic_repository, "find_best_match", broken_search)
    db_err_res, _ = cache.lookup_with_semantic(ChatRequest(prompt="p2", model="mock-small"), model)
    assert db_err_res is None
