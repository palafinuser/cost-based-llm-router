"""Measure routing overhead before (balanced) vs after (classification + adaptive UCB)."""

import time

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from llm_router.db.models import Base
from llm_router.db.repositories import ModelRegistryRepository, PerformanceStatsRepository
from llm_router.db.seed import seed_mock_models
from llm_router.schemas.requests import ChatRequest
from llm_router.services.classifier import RuleBasedTaskClassifier
from llm_router.services.routing import CostEstimator, RoutingEngine


def main() -> None:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    with factory() as db:
        seed_mock_models(db)
        models = ModelRegistryRepository(db).list_all()
        stats = PerformanceStatsRepository(db).get_for_task("coding")

    router = RoutingEngine(CostEstimator(32), cost_weight=0.65, latency_weight=0.35)
    classifier = RuleBasedTaskClassifier()
    iterations = 500
    prompt = "Write a Python function to merge two sorted lists."

    t0 = time.perf_counter()
    req_balanced = ChatRequest(prompt=prompt, policy="balanced")
    for _ in range(iterations):
        router.decide(req_balanced, models)
    baseline_ms = (time.perf_counter() - t0) * 1000 / iterations

    t1 = time.perf_counter()
    req_adaptive = ChatRequest(prompt=prompt, policy="adaptive")
    for _ in range(iterations):
        cls = classifier.classify(prompt)
        router.decide(req_adaptive, models, task_category=cls.task, performance_stats=stats)
    adaptive_ms = (time.perf_counter() - t1) * 1000 / iterations

    print(f"Baseline routing avg: {baseline_ms:.4f} ms/req")
    print(f"Classification + Adaptive UCB avg: {adaptive_ms:.4f} ms/req")
    print(f"Added overhead: {adaptive_ms - baseline_ms:.4f} ms/req")


if __name__ == "__main__":
    main()
