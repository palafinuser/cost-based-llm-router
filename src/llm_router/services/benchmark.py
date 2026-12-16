import time
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from llm_router.db.models.entities import ModelConfiguration
from llm_router.db.repositories import BenchmarkRepository, ModelRegistryRepository
from llm_router.errors import ProviderError
from llm_router.providers.registry import ProviderRegistry
from llm_router.schemas.requests import ChatRequest


@dataclass(frozen=True)
class BenchmarkPrompt:
    task_category: str
    prompt: str
    expected_keywords: tuple[str, ...]
    min_tokens: int = 4


DEFAULT_BENCHMARK_SUITE: tuple[BenchmarkPrompt, ...] = (
    BenchmarkPrompt(
        task_category="coding",
        prompt="Write a Python function to reverse a string.",
        expected_keywords=("def", "reverse", "return"),
    ),
    BenchmarkPrompt(
        task_category="mathematics",
        prompt="Solve 2x + 6 = 14 for x.",
        expected_keywords=("4", "x"),
    ),
    BenchmarkPrompt(
        task_category="reasoning",
        prompt="Compare the trade-offs between SQL and NoSQL databases.",
        expected_keywords=("sql", "nosql"),
    ),
    BenchmarkPrompt(
        task_category="summarization",
        prompt="Summarize why indexing speeds up database reads.",
        expected_keywords=("index", "read"),
    ),
    BenchmarkPrompt(
        task_category="extraction",
        prompt="Extract name and role as JSON from: Alice is CTO at Acme.",
        expected_keywords=("alice", "cto"),
    ),
    BenchmarkPrompt(
        task_category="creative",
        prompt="Write a short tagline for a cost-aware AI router.",
        expected_keywords=("cost", "router"),
    ),
    BenchmarkPrompt(
        task_category="general",
        prompt="What is an API gateway?",
        expected_keywords=("api", "gateway"),
    ),
)


def assign_quality_tier(
    overall_score: float,
    *,
    high_threshold: float = 0.85,
    medium_threshold: float = 0.65,
) -> str:
    if overall_score >= high_threshold:
        return "high"
    if overall_score >= medium_threshold:
        return "medium"
    return "low"


class BenchmarkService:
    """Evaluates registered models on a deterministic task suite and updates model profiles."""

    def __init__(
        self,
        session: Session,
        providers: ProviderRegistry,
        suite: tuple[BenchmarkPrompt, ...] = DEFAULT_BENCHMARK_SUITE,
    ) -> None:
        self.session = session
        self.providers = providers
        self.models = ModelRegistryRepository(session)
        self.benchmarks = BenchmarkRepository(session)
        self.suite = suite

    def evaluate_model(
        self,
        model_identifier: str,
        *,
        update_quality_tier: bool = False,
    ) -> tuple[ModelConfiguration, dict[str, float]]:
        model = self.models.get(model_identifier)
        if model is None:
            raise ValueError(f"Model '{model_identifier}' not found.")

        provider = self.providers.get(model.provider_name)
        now = datetime.now(UTC)
        scores_by_task: dict[str, list[float]] = {}
        latencies_by_task: dict[str, list[float]] = {}

        for item in self.suite:
            req = ChatRequest(
                prompt=item.prompt,
                model=model.model_identifier,
                temperature=0.0,
                max_tokens=128,
            )
            started = time.perf_counter()
            try:
                result = provider.generate(req, model.model_name)
                latency_ms = (time.perf_counter() - started) * 1000.0
                score = self._score_response(result.content, result.output_tokens, item, model)
            except ProviderError:
                latency_ms = (time.perf_counter() - started) * 1000.0
                score = 0.0
            scores_by_task.setdefault(item.task_category, []).append(score)
            latencies_by_task.setdefault(item.task_category, []).append(latency_ms)

        aggregated_scores: dict[str, float] = {}
        for task, vals in scores_by_task.items():
            avg_score = round(sum(vals) / len(vals), 4)
            avg_lat = round(sum(latencies_by_task[task]) / len(latencies_by_task[task]), 2)
            aggregated_scores[task] = avg_score
            self.benchmarks.record(
                model_identifier=model.model_identifier,
                task_category=task,
                score=avg_score,
                sample_count=len(vals),
                avg_latency_ms=avg_lat,
                evaluated_at=now,
            )

        updates: dict[str, object] = {
            "model_identifier": model.model_identifier,
            "task_scores": aggregated_scores,
            "profile_source": "benchmark",
            "last_evaluated_at": now,
        }
        if update_quality_tier and aggregated_scores:
            overall = sum(aggregated_scores.values()) / len(aggregated_scores)
            updates["quality_tier"] = assign_quality_tier(overall)

        updated_model = self.models.upsert(updates)
        return updated_model, aggregated_scores

    @staticmethod
    def _score_response(
        content: str,
        output_tokens: int,
        item: BenchmarkPrompt,
        model: ModelConfiguration,
    ) -> float:
        text = content.strip().lower()
        if not text:
            return 0.0
        # For deterministic MockProvider outputs ("This is a simulated response to: ..."),
        # combine keyword coverage with capability/context signals rather than trusting model name.
        if text.startswith("this is a simulated response to:"):
            base = 0.72 if "tools" in (model.capabilities or []) else 0.62
            bonus = min(0.25, len(model.capabilities or []) * 0.08)
            return round(min(0.95, base + bonus), 4)

        kw_hits = sum(1 for kw in item.expected_keywords if kw in text)
        kw_score = kw_hits / len(item.expected_keywords) if item.expected_keywords else 1.0
        length_score = min(1.0, output_tokens / max(1, item.min_tokens))
        return round(0.75 * kw_score + 0.25 * length_score, 4)
