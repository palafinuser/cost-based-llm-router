from decimal import Decimal

from llm_router.db.repositories import RequestAttemptRepository, RequestLogRepository
from llm_router.db.seed import seed_mock_models
from llm_router.services.accounting import calculate_recorded_cost


def test_successful_request_accounting_distinguishes_estimated_and_recorded_cost(client, session):
    resp = client.post("/chat", json={"prompt": "one two three", "model": "mock-small"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["usage_source"] == "simulated"
    assert body["cache_hit"] is False
    assert Decimal(body["estimated_cost"]) != Decimal(body["recorded_cost"])

    log = RequestLogRepository(session).get_by_request_id(body["request_id"])
    assert log is not None
    assert log.status == "completed"
    assert log.input_tokens == 3
    assert log.output_tokens == 11
    assert log.total_tokens == 14
    assert log.usage_source == "simulated"
    assert log.cache_hit is False
    assert log.fallback_used is False
    assert log.recorded_cost == Decimal(body["recorded_cost"])


def test_failed_and_fallback_requests_are_recorded_properly(client, session):
    resp = client.post(
        "/chat",
        json={
            "prompt": "fallback accounting",
            "policy": "cost_first",
            "simulate_failure": True,
            "simulate_failure_models": ["mock-small"],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    log = RequestLogRepository(session).get_by_request_id(body["request_id"])
    assert log is not None
    assert log.fallback_used is True
    assert log.model == "mock-large"
    attempts = RequestAttemptRepository(session).list_for_request(body["request_id"])
    assert len(attempts) == 2
    assert [a.status for a in attempts] == ["failed", "completed"]


def test_cache_hit_tracks_avoided_cost_separately_without_fake_attempts(client, session):
    first = client.post("/chat", json={"prompt": "cache savings test", "model": "mock-small"})
    assert first.status_code == 200
    second = client.post("/chat", json={"prompt": "cache savings test", "model": "mock-small"})
    assert second.status_code == 200
    body = second.json()
    assert body["cache_hit"] is True
    assert Decimal(body["recorded_cost"]) == Decimal("0")
    assert Decimal(body["avoided_cost"]) > Decimal("0")
    assert body["usage_source"] == "cache"

    log = RequestLogRepository(session).get_by_request_id(body["request_id"])
    assert log is not None
    assert log.cache_hit is True
    assert log.recorded_cost == Decimal("0")
    assert log.avoided_cost > Decimal("0")
    assert log.input_tokens is None
    assert log.output_tokens is None
    assert log.total_tokens is None
    assert RequestAttemptRepository(session).list_for_request(body["request_id"]) == []


def test_missing_provider_usage_falls_back_to_estimate(session):
    seed_mock_models(session)
    from llm_router.db.repositories import ModelRegistryRepository

    model = ModelRegistryRepository(session).get("mock-small")
    assert model is not None
    cost, source = calculate_recorded_cost(model, None, None, Decimal("0.0123"))
    assert cost == Decimal("0.0123")
    assert source == "estimated"
