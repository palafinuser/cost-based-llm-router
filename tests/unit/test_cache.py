from datetime import UTC, datetime, timedelta

from llm_router.db.repositories import CacheRepository, RequestAttemptRepository
from llm_router.providers.mock import MockProvider
from llm_router.schemas.requests import ChatRequest
from llm_router.services.cache import CacheService


def test_cache_hit_skips_provider_and_increments_hit_count(client, session, monkeypatch):
    calls = 0
    original_generate = MockProvider.generate

    def counted_generate(self, request, model):
        nonlocal calls
        calls += 1
        return original_generate(self, request, model)

    monkeypatch.setattr(MockProvider, "generate", counted_generate)

    first = client.post("/chat", json={"prompt": "Explain binary search", "policy": "cost_first"})
    assert first.status_code == 200
    assert first.json()["cache_hit"] is False
    assert calls == 1

    second = client.post("/chat", json={"prompt": "Explain binary search", "policy": "cost_first"})
    assert second.status_code == 200
    second_body = second.json()
    assert second_body["cache_hit"] is True
    assert second_body["response"] == first.json()["response"]
    assert calls == 1

    # Cache hit must not create fake provider attempts
    attempts = RequestAttemptRepository(session).list_for_request(second_body["request_id"])
    assert attempts == []

    # Hit count incremented
    entries = session.query(CacheRepository(session).get_by_key.__globals__["CacheEntry"]).all()
    assert len(entries) == 1
    assert entries[0].hit_count == 1
    assert entries[0].last_accessed_at is not None


def test_different_models_do_not_share_cache_entries(client):
    first = client.post("/chat", json={"prompt": "Compare models", "model": "mock-small"})
    second = client.post("/chat", json={"prompt": "Compare models", "model": "mock-large"})
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["cache_hit"] is False
    assert second.json()["cache_hit"] is False
    assert first.json()["routing"]["selected_model"] == "mock-small"
    assert second.json()["routing"]["selected_model"] == "mock-large"


def test_different_generation_parameters_do_not_share_cache_entries(client):
    first = client.post(
        "/chat",
        json={"prompt": "Parameter test", "model": "mock-small", "temperature": 0.2},
    )
    second = client.post(
        "/chat",
        json={"prompt": "Parameter test", "model": "mock-small", "temperature": 0.8},
    )
    third = client.post(
        "/chat",
        json={
            "prompt": "Parameter test",
            "model": "mock-small",
            "temperature": 0.2,
            "max_tokens": 64,
        },
    )
    assert first.json()["cache_hit"] is False
    assert second.json()["cache_hit"] is False
    assert third.json()["cache_hit"] is False


def test_expired_cache_entries_are_ignored_and_cleaned_up(client, session):
    first = client.post("/chat", json={"prompt": "Expiring prompt", "model": "mock-small"})
    assert first.status_code == 200
    assert first.json()["cache_hit"] is False

    repo = CacheRepository(session)
    entries = session.query(repo.get_by_key.__globals__["CacheEntry"]).all()
    assert len(entries) == 1
    entries[0].expires_at = datetime.now(UTC) - timedelta(seconds=10)
    session.commit()

    second = client.post("/chat", json={"prompt": "Expiring prompt", "model": "mock-small"})
    assert second.status_code == 200
    assert second.json()["cache_hit"] is False

    # Mark expired again and test cleanup endpoint
    entries[0].expires_at = datetime.now(UTC) - timedelta(seconds=10)
    session.commit()
    cleanup = client.post("/cache/cleanup")
    assert cleanup.status_code == 200
    assert cleanup.json()["deleted_entries"] == 1


def test_failed_responses_are_not_cached(client):
    failed = client.post(
        "/chat",
        json={"prompt": "Fail once", "model": "mock-small", "simulate_failure": True},
    )
    assert failed.status_code == 503

    succeeded = client.post(
        "/chat",
        json={"prompt": "Fail once", "model": "mock-small", "simulate_failure": False},
    )
    assert succeeded.status_code == 200
    assert succeeded.json()["cache_hit"] is False


def test_cache_key_is_deterministic_sha256(session):
    from llm_router.db.repositories import ModelRegistryRepository

    model = ModelRegistryRepository(session).get("mock-small")
    assert model is not None
    service = CacheService(session)
    req = ChatRequest(prompt="  deterministic prompt  ", model="mock-small")
    key1 = service.build_key(req, model)
    key2 = service.build_key(ChatRequest(prompt="deterministic prompt", model="mock-small"), model)
    assert key1 == key2
    assert len(key1) == 64
    assert "deterministic prompt" not in key1
