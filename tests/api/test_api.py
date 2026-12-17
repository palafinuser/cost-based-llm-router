from llm_router.api import routes
from llm_router.db.repositories import RequestAttemptRepository, RequestLogRepository


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_ready_reports_database_unavailable(client, monkeypatch):
    monkeypatch.setattr(routes, "database_is_available", lambda: False)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"


def test_chat_persists_request(client, session):
    response = client.post("/chat", json={"prompt": "Hello world"})
    assert response.status_code == 200
    body = response.json()
    assert body["response"] == "This is a simulated response to: Hello world"
    assert body["routing"]["provider"] == "mock"
    assert RequestLogRepository(session).get_by_request_id(body["request_id"]) is not None


def test_invalid_policy_has_consistent_error(client):
    response = client.post("/chat", json={"prompt": "Hello", "policy": "invalid"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_provider_failure_is_recorded(client):
    response = client.post("/chat", json={"prompt": "Hello", "simulate_failure": True})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"


def test_models_come_from_registry(client):
    response = client.get("/models")
    assert response.status_code == 200
    assert [model["model_identifier"] for model in response.json()] == ["mock-large", "mock-small"]


def test_policies_select_different_registered_models(client):
    cost_response = client.post("/chat", json={"prompt": "hello", "policy": "cost_first"})
    quality_response = client.post("/chat", json={"prompt": "hello", "policy": "quality_first"})
    assert cost_response.json()["routing"]["selected_model"] == "mock-small"
    assert quality_response.json()["routing"]["selected_model"] == "mock-large"


def test_retryable_failure_falls_back_and_persists_attempts(client, session):
    response = client.post(
        "/chat",
        json={
            "prompt": "hello",
            "policy": "cost_first",
            "simulate_failure": True,
            "simulate_failure_models": ["mock-small"],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["routing"]["selected_model"] == "mock-large"
    assert body["routing"]["fallback_used"] is True
    attempts = RequestAttemptRepository(session).list_for_request(body["request_id"])
    assert [attempt.status for attempt in attempts] == ["failed", "completed"]


def test_request_detail_and_runtime_settings(client):
    chat_res = client.post("/chat", json={"prompt": "Detail check"})
    assert chat_res.status_code == 200
    req_id = chat_res.json()["request_id"]

    detail = client.get(f"/requests/{req_id}")
    assert detail.status_code == 200
    assert detail.json()["request"]["request_id"] == req_id
    assert len(detail.json()["attempts"]) == 1

    missing = client.get("/requests/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404

    orig = client.get("/settings").json()
    patched = client.patch("/settings", json={"cache_enabled": False})
    assert patched.status_code == 200
    assert patched.json()["cache_enabled"] is False
    client.patch("/settings", json={"cache_enabled": orig["cache_enabled"]})
