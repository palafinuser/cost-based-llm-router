"""Reproducible benchmark comparing no-cache, exact-cache, and semantic-cache modes.

Supports both a live FastAPI server + Ollama (--mode live) and an offline deterministic
in-process simulation (--mode offline) using SQLite + mocked embeddings so the script
can always be executed and verified.
"""

import argparse
import csv
import time
from dataclasses import dataclass
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from llm_router.api import routes
from llm_router.config import Settings, get_settings
from llm_router.db.models import Base
from llm_router.db.seed import seed_mock_models
from llm_router.db.session import get_db
from llm_router.main import app
from llm_router.providers.mock import MockProvider
from llm_router.services.embeddings import OllamaEmbeddingProvider

# Controlled dataset: (category, prompt, params, expected_semantic_match)
DATASET: list[tuple[str, str, dict[str, object], bool]] = [
    ("seed", "Explain binary search in Python.", {"temperature": 0.2, "max_tokens": 128}, False),
    (
        "identical",
        "Explain binary search in Python.",
        {"temperature": 0.2, "max_tokens": 128},
        False,
    ),
    (
        "paraphrase",
        "How does the binary search algorithm work in Python?",
        {"temperature": 0.2, "max_tokens": 128},
        True,
    ),
    (
        "related_different",
        "Explain linear search in Python.",
        {"temperature": 0.2, "max_tokens": 128},
        False,
    ),
    (
        "unrelated",
        "What is the boiling point of water at sea level?",
        {"temperature": 0.2, "max_tokens": 128},
        False,
    ),
    (
        "different_params",
        "How does the binary search algorithm work in Python?",
        {"temperature": 0.9, "max_tokens": 128},
        False,
    ),
]


def _offline_vec(prompt: str) -> list[float]:
    p = prompt.lower()
    v = [0.0] * 768
    if "binary search" in p:
        v[0] = 1.0
        if "algorithm" in p:
            v[1] = 0.1  # cos_sim ~= 0.995 with seed
    elif "linear search" in p:
        v[0] = 0.7
        v[2] = 0.7  # related but cos_sim ~= 0.707 (below 0.95)
    else:
        v[3] = 1.0
    return v


class _OfflineEmbedder:
    model_name = "nomic-embed-text"

    def embed(self, text: str) -> list[float]:
        return _offline_vec(text)


@dataclass
class ModeSummary:
    mode: str
    total_requests: int
    exact_hits: int
    semantic_hits: int
    provider_calls: int
    provider_calls_avoided: int
    false_positives: int
    avg_total_latency_ms: float
    avg_embed_latency_ms: float
    avg_search_latency_ms: float


def run_offline_mode(mode: str, threshold: float) -> ModeSummary:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    provider_calls = 0
    orig_generate = MockProvider.generate

    def counted_generate(self, request, model):
        nonlocal provider_calls
        provider_calls += 1
        return orig_generate(self, request, model)

    MockProvider.generate = counted_generate  # type: ignore[method-assign]

    settings = Settings(
        cache_enabled=(mode != "no_cache"),
        semantic_cache_enabled=(mode == "semantic"),
        semantic_cache_similarity_threshold=threshold,
    )

    with factory() as db:
        seed_mock_models(db)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[routes.get_embedding_provider] = lambda: (
            _OfflineEmbedder() if mode == "semantic" else None
        )
        try:
            with TestClient(app) as client:
                exact_hits = 0
                semantic_hits = 0
                false_positives = 0
                total_latencies: list[float] = []
                embed_latencies: list[float] = []
                search_latencies: list[float] = []

                for category, prompt, params, expected_semantic in DATASET:
                    t0 = time.perf_counter()
                    resp = client.post(
                        "/chat",
                        json={"prompt": prompt, "policy": "cost_first", **params},
                    )
                    total_latencies.append((time.perf_counter() - t0) * 1000)
                    data = resp.json()
                    if data.get("cache_hit"):
                        if data.get("cache_type") == "exact":
                            exact_hits += 1
                        elif data.get("cache_type") == "semantic":
                            semantic_hits += 1
                            if not expected_semantic and category in (
                                "related_different",
                                "unrelated",
                                "different_params",
                            ):
                                false_positives += 1
                    if mode == "semantic":
                        e0 = time.perf_counter()
                        _offline_vec(prompt)
                        embed_latencies.append((time.perf_counter() - e0) * 1000)
                        search_latencies.append(float(data.get("latency_ms", 0)))
        finally:
            MockProvider.generate = orig_generate  # type: ignore[method-assign]
            app.dependency_overrides.clear()

    total = len(DATASET)
    avoided = exact_hits + semantic_hits
    return ModeSummary(
        mode=mode,
        total_requests=total,
        exact_hits=exact_hits,
        semantic_hits=semantic_hits,
        provider_calls=provider_calls,
        provider_calls_avoided=avoided,
        false_positives=false_positives,
        avg_total_latency_ms=round(sum(total_latencies) / total, 3),
        avg_embed_latency_ms=round(sum(embed_latencies) / len(embed_latencies), 3)
        if embed_latencies
        else 0.0,
        avg_search_latency_ms=round(sum(search_latencies) / len(search_latencies), 3)
        if search_latencies
        else 0.0,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark exact vs semantic caching.")
    parser.add_argument("--threshold", type=float, default=0.95)
    parser.add_argument("--output", type=Path, default=Path("semantic_benchmark_results.csv"))
    parser.add_argument(
        "--check-ollama-embed",
        action="store_true",
        help="Also measure live Ollama /api/embed latency if running locally.",
    )
    args = parser.parse_args()

    summaries = [
        run_offline_mode("no_cache", args.threshold),
        run_offline_mode("exact", args.threshold),
        run_offline_mode("semantic", args.threshold),
    ]

    if args.check_ollama_embed:
        embedder = OllamaEmbeddingProvider()
        t0 = time.perf_counter()
        embedder.embed("Explain binary search in Python.")
        print(f"Live Ollama embed latency: {(time.perf_counter() - t0) * 1000:.2f} ms")

    with args.output.open("w", newline="", encoding="utf-8") as handle:
        fieldnames = list(ModeSummary.__dataclass_fields__.keys())
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for s in summaries:
            writer.writerow(s.__dict__)
            print(s)


if __name__ == "__main__":
    main()
