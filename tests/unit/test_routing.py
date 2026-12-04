from decimal import Decimal

import pytest

from llm_router.db.models.entities import ModelConfiguration
from llm_router.errors import NoEligibleModelError
from llm_router.schemas.requests import ChatRequest
from llm_router.services.routing import CostEstimator, RoutingEngine


def model(identifier: str, quality: str, price: str, latency: int, enabled: bool = True):
    return ModelConfiguration(
        model_identifier=identifier,
        provider_name="mock",
        model_name=identifier,
        quality_tier=quality,
        input_price_per_million=Decimal(price),
        output_price_per_million=Decimal(price),
        expected_latency_ms=latency,
        max_context_tokens=10_000,
        capabilities=["chat"],
        enabled=enabled,
    )


@pytest.fixture()
def engine():
    return RoutingEngine(
        CostEstimator(default_output_tokens=10), cost_weight=0.65, latency_weight=0.35
    )


def test_cost_estimate_uses_input_and_output_prices():
    estimate = CostEstimator(10).estimate(model("cheap", "medium", "100", 100), "one two")
    assert estimate == Decimal("0.001200")


def test_cost_first_selects_cheapest_eligible(engine):
    decision = engine.decide(
        ChatRequest(prompt="hello", policy="cost_first"),
        [model("small", "medium", "100", 200), model("large", "high", "500", 700)],
    )
    assert decision.selected.model.model_identifier == "small"


def test_quality_first_selects_highest_quality(engine):
    decision = engine.decide(
        ChatRequest(prompt="hello", policy="quality_first"),
        [model("small", "medium", "100", 200), model("large", "high", "500", 700)],
    )
    assert decision.selected.model.model_identifier == "large"


def test_hard_constraints_and_capabilities_exclude_models(engine):
    decision = engine.decide(
        ChatRequest(prompt="hello", max_latency_ms=300, required_capabilities={"chat"}),
        [model("small", "medium", "100", 200), model("large", "high", "500", 700)],
    )
    assert decision.selected.model.model_identifier == "small"
    assert "latency" in decision.excluded["large"]


def test_no_eligible_model_is_explainable(engine):
    with pytest.raises(NoEligibleModelError):
        engine.decide(
            ChatRequest(prompt="hello", quality_requirement="high"),
            [model("disabled", "high", "100", 100, enabled=False)],
        )
