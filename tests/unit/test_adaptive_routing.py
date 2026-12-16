from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from llm_router.db.models import Base
from llm_router.db.repositories import (
    ModelRegistryRepository,
    PerformanceStatsRepository,
    RequestLogRepository,
)
from llm_router.db.seed import seed_mock_models
from llm_router.schemas.requests import ChatRequest
from llm_router.services.routing import AdaptiveConfig, CostEstimator, RoutingEngine


def test_adaptive_cold_start_and_hard_constraints(session):
    models = ModelRegistryRepository(session).list_all()
    engine = RoutingEngine(
        CostEstimator(32),
        cost_weight=0.65,
        latency_weight=0.35,
        adaptive_config=AdaptiveConfig(exploration_weight=0.35, min_samples=3),
    )

    # Explicit model override must remain authoritative
    explicit = engine.decide(
        ChatRequest(prompt="Write Python code", model="mock-small", policy="adaptive"),
        models,
        task_category="coding",
    )
    assert explicit.selected.model.model_identifier == "mock-small"

    # Hard latency constraint excludes mock-large (700ms > 300ms)
    constrained = engine.decide(
        ChatRequest(prompt="Write Python code", policy="adaptive", max_latency_ms=300),
        models,
        task_category="coding",
    )
    assert constrained.selected.model.model_identifier == "mock-small"
    assert "mock-large" in constrained.excluded


def test_adaptive_exploration_and_exploitation(session):
    models = ModelRegistryRepository(session).list_all()
    perf_repo = PerformanceStatsRepository(session)
    engine = RoutingEngine(
        CostEstimator(32),
        cost_weight=0.65,
        latency_weight=0.35,
        adaptive_config=AdaptiveConfig(exploration_weight=0.5, min_samples=2),
    )

    # Give mock-large 10 high-reward coding runs, and mock-small 0 runs -> UCB explores mock-small
    for _ in range(10):
        perf_repo.record_execution(
            model_identifier="mock-large",
            task_category="coding",
            success=True,
            latency_ms=400,
            recorded_cost=Decimal("0.01"),
            reward=0.85,
        )
    stats = perf_repo.get_for_task("coding")
    decision = engine.decide(
        ChatRequest(prompt="Write a Python function", policy="adaptive"),
        models,
        task_category="coding",
        performance_stats=stats,
    )
    assert decision.selected.model.model_identifier == "mock-small"
    assert decision.exploration_used is True

    # Now give mock-small poor observed coding rewards -> exploitation picks mock-large
    for _ in range(10):
        perf_repo.record_execution(
            model_identifier="mock-small",
            task_category="coding",
            success=True,
            latency_ms=200,
            recorded_cost=Decimal("0.002"),
            reward=0.25,
        )
    stats_after = perf_repo.get_for_task("coding")
    exploit_decision = engine.decide(
        ChatRequest(prompt="Write a Python function", policy="adaptive"),
        models,
        task_category="coding",
        performance_stats=stats_after,
    )
    assert exploit_decision.selected.model.model_identifier == "mock-large"
    assert exploit_decision.exploration_used is False


def test_adaptive_chat_flow_cache_isolation_fallback_and_feedback(client, session):
    # 1. Adaptive chat request -> records performance stat
    r1 = client.post(
        "/chat",
        json={"prompt": "Write a Python function to reverse a list", "policy": "adaptive"},
    )
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["routing"]["policy"] == "adaptive"
    assert b1["routing"]["task_classification"]["task"] == "coding"
    assert len(b1["routing"]["adaptive_scores"]) >= 1

    perf_before = client.get("/analytics/performance").json()
    assert len(perf_before) == 1
    assert perf_before[0]["total_requests"] == 1

    # 2. Exact cache hit -> must NOT increment model_performance_stats
    r2 = client.post(
        "/chat",
        json={"prompt": "Write a Python function to reverse a list", "policy": "adaptive"},
    )
    assert r2.status_code == 200
    assert r2.json()["cache_hit"] is True
    perf_after_cache = client.get("/analytics/performance").json()
    assert perf_after_cache[0]["total_requests"] == 1

    # 3. Fallback under adaptive policy
    r3 = client.post(
        "/chat",
        json={
            "prompt": "Solve 2x + 3 = 9",
            "policy": "adaptive",
            "simulate_failure": True,
            "simulate_failure_models": ["mock-small"],
        },
    )
    assert r3.status_code == 200
    assert r3.json()["routing"]["fallback_used"] is True

    # 4. Feedback submission + duplicate check + 404 check
    fb = client.post(
        "/feedback",
        json={"request_id": b1["request_id"], "rating": 5, "thumbs_up": True, "comment": "Great"},
    )
    assert fb.status_code == 201
    assert fb.json()["task_category"] == "coding"

    dup = client.post(
        "/feedback",
        json={"request_id": b1["request_id"], "rating": 4},
    )
    assert dup.status_code == 409

    missing = client.post(
        "/feedback",
        json={"request_id": "00000000-0000-0000-0000-000000000000", "rating": 3},
    )
    assert missing.status_code == 404

    log = RequestLogRepository(session).get_by_request_id(b1["request_id"])
    assert log is not None
    assert log.task_category == "coding"


def test_concurrent_performance_updates(tmp_path):
    db_file = tmp_path / "concurrent_perf.db"
    engine = create_engine(
        f"sqlite:///{db_file}", connect_args={"check_same_thread": False, "timeout": 30}
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        seed_mock_models(db)

    def worker() -> None:
        with factory() as db:
            PerformanceStatsRepository(db).record_execution(
                model_identifier="mock-small",
                task_category="general",
                success=True,
                latency_ms=100,
                recorded_cost=Decimal("0.001"),
                reward=0.8,
            )

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(worker) for _ in range(12)]
        for f in futures:
            f.result()

    with factory() as db:
        stats = PerformanceStatsRepository(db).get_for_task("general")
        assert stats["mock-small"].total_requests == 12
        assert stats["mock-small"].successful_requests == 12
