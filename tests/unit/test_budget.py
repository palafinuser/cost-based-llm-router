from decimal import Decimal

from llm_router.db.repositories import RequestLogRepository
from llm_router.providers.mock import MockProvider


def test_budget_create_and_update(client):
    assert client.get("/budgets").status_code == 404

    created = client.put("/budgets", json={"limit": 10.0, "period": "monthly", "enabled": True})
    assert created.status_code == 200
    body = created.json()
    assert Decimal(body["limit"]) == Decimal("10.0")
    assert body["period"] == "monthly"
    assert body["enabled"] is True

    fetched = client.get("/budgets")
    assert fetched.status_code == 200
    assert fetched.json()["period"] == "monthly"

    updated = client.put("/budgets", json={"limit": 2.5, "period": "daily", "enabled": True})
    assert updated.status_code == 200
    assert Decimal(updated.json()["limit"]) == Decimal("2.5")
    assert updated.json()["period"] == "daily"


def test_request_within_budget_succeeds_and_updates_usage(client):
    client.put("/budgets", json={"limit": 1.0, "period": "daily", "enabled": True})
    resp = client.post("/chat", json={"prompt": "Hello budget", "model": "mock-small"})
    assert resp.status_code == 200
    recorded = Decimal(resp.json()["recorded_cost"])
    assert recorded > 0

    usage = client.get("/budgets/usage")
    assert usage.status_code == 200
    usage_body = usage.json()
    assert Decimal(usage_body["current_spending"]) == recorded
    assert Decimal(usage_body["remaining_budget"]) == Decimal("1.0") - recorded
    assert usage_body["requests_processed"] == 1
    assert usage_body["rejected_requests"] == 0


def test_request_exceeding_budget_is_rejected_without_invoking_provider(
    client, session, monkeypatch
):
    calls = 0
    original_generate = MockProvider.generate

    def counted_generate(self, request, model):
        nonlocal calls
        calls += 1
        return original_generate(self, request, model)

    monkeypatch.setattr(MockProvider, "generate", counted_generate)

    client.put("/budgets", json={"limit": 0.0001, "period": "daily", "enabled": True})
    resp = client.post("/chat", json={"prompt": "Too expensive", "model": "mock-large"})
    assert resp.status_code == 429
    body = resp.json()
    assert body["error"]["code"] == "BUDGET_EXCEEDED"
    assert calls == 0

    usage = client.get("/budgets/usage").json()
    assert usage["rejected_requests"] == 1
    assert usage["requests_processed"] == 0
    log = RequestLogRepository(session).get_by_request_id(body["error"]["request_id"])
    assert log is not None
    assert log.status == "rejected"


def test_disabled_budget_does_not_block_requests(client):
    client.put("/budgets", json={"limit": 0.0, "period": "daily", "enabled": False})
    resp = client.post("/chat", json={"prompt": "Should succeed", "model": "mock-small"})
    assert resp.status_code == 200


def test_fallback_respects_budget_constraints(client):
    # mock-small estimated cost for 1 word + 32 output tokens = (1*100 + 32*200)/1e6 = 0.0065
    # mock-large estimated cost for 1 word + 32 output tokens = (1*400 + 32*800)/1e6 = 0.0260
    # Budget of 0.01 allows mock-small, but rejects fallback to mock-large!
    client.put("/budgets", json={"limit": 0.01, "period": "daily", "enabled": True})
    resp = client.post(
        "/chat",
        json={
            "prompt": "hello",
            "policy": "cost_first",
            "simulate_failure": True,
            "simulate_failure_models": ["mock-small"],
        },
    )
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "BUDGET_EXCEEDED"
