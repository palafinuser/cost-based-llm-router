from llm_router.api import routes
from llm_router.db.repositories import RequestLogRepository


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
