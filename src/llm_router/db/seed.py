from sqlalchemy.orm import Session

from .repositories import ModelRegistryRepository

MOCK_MODELS: tuple[dict[str, object], ...] = (
    {
        "model_identifier": "mock-small",
        "provider_name": "mock",
        "model_name": "mock-small",
        "quality_tier": "medium",
        "input_price_per_million": "100",
        "output_price_per_million": "200",
        "expected_latency_ms": 200,
        "max_context_tokens": 10_000,
        "capabilities": ["chat"],
        "task_scores": {
            "general": 0.72,
            "coding": 0.65,
            "reasoning": 0.62,
            "mathematics": 0.60,
            "summarization": 0.76,
            "creative": 0.70,
            "extraction": 0.78,
        },
        "profile_source": "seed",
        "enabled": True,
    },
    {
        "model_identifier": "mock-large",
        "provider_name": "mock",
        "model_name": "mock-large",
        "quality_tier": "high",
        "input_price_per_million": "400",
        "output_price_per_million": "800",
        "expected_latency_ms": 700,
        "max_context_tokens": 20_000,
        "capabilities": ["chat", "tools"],
        "task_scores": {
            "general": 0.88,
            "coding": 0.91,
            "reasoning": 0.89,
            "mathematics": 0.87,
            "summarization": 0.86,
            "creative": 0.85,
            "extraction": 0.88,
        },
        "profile_source": "seed",
        "enabled": True,
    },
)


def seed_mock_models(session: Session) -> None:
    registry = ModelRegistryRepository(session)
    for model in MOCK_MODELS:
        registry.upsert(model)
