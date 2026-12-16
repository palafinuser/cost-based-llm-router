from decimal import Decimal


def test_analytics_empty_database(client):
    overview = client.get("/analytics/overview")
    assert overview.status_code == 200
    assert overview.json() == {
        "total_requests": 0,
        "successful_requests": 0,
        "failed_requests": 0,
        "rejected_requests": 0,
        "cache_hits": 0,
        "exact_cache_hits": 0,
        "semantic_cache_hits": 0,
        "cache_hit_rate": 0.0,
        "total_tokens_processed": 0,
        "total_recorded_cost": "0",
        "estimated_cache_savings": "0",
        "average_latency_ms": 0.0,
        "fallback_count": 0,
        "exploration_count": 0,
    }
    assert client.get("/analytics/models").json() == []
    assert client.get("/analytics/usage").json() == []
    recent = client.get("/analytics/recent-requests").json()
    assert recent["items"] == []
    assert recent["total"] == 0


def test_analytics_overview_models_usage_and_pagination(client):
    # 1. Success on mock-small
    r1 = client.post("/chat", json={"prompt": "alpha beta", "model": "mock-small"})
    assert r1.status_code == 200
    # 2. Cache hit on mock-small
    r2 = client.post("/chat", json={"prompt": "alpha beta", "model": "mock-small"})
    assert r2.status_code == 200
    assert r2.json()["cache_hit"] is True
    # 3. Fallback from mock-small to mock-large
    r3 = client.post(
        "/chat",
        json={
            "prompt": "gamma",
            "policy": "cost_first",
            "simulate_failure": True,
            "simulate_failure_models": ["mock-small"],
        },
    )
    assert r3.status_code == 200
    # 4. Single-model failure (no fallback eligible)
    r4 = client.post(
        "/chat", json={"prompt": "delta", "model": "mock-large", "simulate_failure": True}
    )
    assert r4.status_code == 503

    overview = client.get("/analytics/overview").json()
    assert overview["total_requests"] == 4
    assert overview["successful_requests"] == 3
    assert overview["failed_requests"] == 1
    assert overview["cache_hits"] == 1
    assert overview["cache_hit_rate"] == 25.0
    assert overview["fallback_count"] == 1
    assert overview["total_tokens_processed"] > 0
    assert Decimal(overview["total_recorded_cost"]) > 0
    assert Decimal(overview["estimated_cache_savings"]) > 0

    models = client.get("/analytics/models").json()
    by_name = {item["model_name"]: item for item in models}
    assert set(by_name.keys()) == {"mock-small", "mock-large"}
    assert by_name["mock-small"]["request_count"] == 2
    assert by_name["mock-large"]["request_count"] == 2
    assert by_name["mock-large"]["failure_count"] == 1

    daily = client.get("/analytics/usage").json()
    assert len(daily) == 1
    assert daily[0]["request_count"] == 4
    assert daily[0]["cache_hits"] == 1

    page1 = client.get("/analytics/recent-requests?limit=2&offset=0").json()
    page2 = client.get("/analytics/recent-requests?limit=2&offset=2").json()
    assert page1["total"] == 4
    assert len(page1["items"]) == 2
    assert len(page2["items"]) == 2
    ids_1 = {item["request_id"] for item in page1["items"]}
    ids_2 = {item["request_id"] for item in page2["items"]}
    assert ids_1.isdisjoint(ids_2)
    # Ensure prompt content is not exposed
    assert "prompt" not in page1["items"][0]
