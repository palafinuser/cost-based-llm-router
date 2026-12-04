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
        "enabled": True,
    },
)


def seed_mock_models(session: Session) -> None:
    registry = ModelRegistryRepository(session)
    for model in MOCK_MODELS:
        registry.upsert(model)
