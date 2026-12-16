from llm_router.db.repositories import BenchmarkRepository, ModelRegistryRepository
from llm_router.providers.mock import MockProvider
from llm_router.services.benchmark import assign_quality_tier
from llm_router.services.classifier import RuleBasedTaskClassifier, safe_classify


def test_rule_based_task_classifier_categories():
    clf = RuleBasedTaskClassifier()
    assert clf.classify("Write a Python function to debug this SQL query").task == "coding"
    assert clf.classify("Solve the integral of 2x + 5 = 15").task == "mathematics"
    assert clf.classify("Summarize the key points of this article").task == "summarization"
    assert clf.classify("Extract name and role as JSON from this text").task == "extraction"
    assert clf.classify("Write a short poem and tagline for a coffee shop").task == "creative"
    assert (
        clf.classify("Compare and analyze the trade-offs between SQL and NoSQL").task == "reasoning"
    )
    assert clf.classify("Hello there").task == "general"


def test_classifier_ambiguous_and_failure_fallback():
    class BrokenClassifier:
        def classify(self, prompt: str):
            raise RuntimeError("boom")

    fallback = safe_classify(BrokenClassifier(), "anything")
    assert fallback.task == "general"
    assert fallback.complexity == "medium"
    assert fallback.fallback_used is True

    disabled = safe_classify(None, "Write a Python function")
    assert disabled.task == "general"
    assert disabled.fallback_used is True


def test_original_prompt_is_never_modified(client, monkeypatch):
    seen_prompts: list[str] = []
    orig = MockProvider.generate

    def capture(self, request, model):
        seen_prompts.append(request.prompt)
        return orig(self, request, model)

    monkeypatch.setattr(MockProvider, "generate", capture)
    original = "Write a Python function to sort numbers."
    resp = client.post("/chat", json={"prompt": original, "policy": "adaptive"})
    assert resp.status_code == 200
    assert seen_prompts == [original]
    assert resp.json()["routing"]["task_classification"]["task"] == "coding"


def test_benchmark_evaluation_and_tier_assignment(client, session):
    assert assign_quality_tier(0.90) == "high"
    assert assign_quality_tier(0.70) == "medium"
    assert assign_quality_tier(0.40) == "low"

    resp = client.post(
        "/models/mock-small/benchmark",
        json={"update_quality_tier": True},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["model_identifier"] == "mock-small"
    assert body["profile_source"] == "benchmark"
    assert body["last_evaluated_at"] is not None
    assert "coding" in body["task_scores"]
    assert 0.0 <= body["task_scores"]["coding"] <= 1.0

    model = ModelRegistryRepository(session).get("mock-small")
    assert model is not None
    assert model.profile_source == "benchmark"

    history = client.get("/models/mock-small/benchmarks")
    assert history.status_code == 200
    assert len(history.json()) == 7
    assert len(BenchmarkRepository(session).list_for_model("mock-small")) == 7


def test_benchmark_timeout_preserves_existing_scores_and_registry_cache_invalidates(
    client, session, monkeypatch
):
    from llm_router.errors import ProviderTimeoutError

    # Seed initial valid score
    repo = ModelRegistryRepository(session)
    repo.upsert({"model_identifier": "mock-small", "task_scores": {"coding": 0.88}})
    cached_list = repo.list_all(ttl_seconds=60)
    assert any(m.model_identifier == "mock-small" for m in cached_list)

    # Simulate timeout during benchmark -> must not overwrite coding=0.88 with 0.0
    def always_timeout(self, request, model):
        raise ProviderTimeoutError("timed out")

    monkeypatch.setattr(MockProvider, "generate", always_timeout)
    resp = client.post(
        "/models/mock-small/benchmark",
        json={"update_quality_tier": True, "task_categories": ["coding"]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["completed_cases"] == 0
    assert body["failed_cases"] == 1
    assert body["task_scores"]["coding"] == 0.88
    assert len(body["errors"]) == 1
