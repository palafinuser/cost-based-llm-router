from decimal import Decimal

from llm_router.db.models.entities import ModelConfiguration
from llm_router.schemas.requests import ChatRequest
from llm_router.services.routing import CostEstimator, RoutingEngine


def _ollama_models() -> list[ModelConfiguration]:
    return [
        ModelConfiguration(
            provider_name="ollama",
            model_identifier="ollama-fast",
            model_name="llama3.2:1b",
            quality_tier="low",
            input_price_per_million=Decimal("0"),
            output_price_per_million=Decimal("0"),
            expected_latency_ms=400,
            max_context_tokens=8192,
            capabilities=["chat"],
            enabled=True,
        ),
        ModelConfiguration(
            provider_name="ollama",
            model_identifier="ollama-strong",
            model_name="llama3.1:8b",
            quality_tier="high",
            input_price_per_million=Decimal("0"),
            output_price_per_million=Decimal("0"),
            expected_latency_ms=1500,
            max_context_tokens=8192,
            capabilities=["chat", "code"],
            enabled=True,
        ),
        ModelConfiguration(
            provider_name="ollama",
            model_identifier="ollama-disabled",
            model_name="mistral:7b",
            quality_tier="medium",
            input_price_per_million=Decimal("0"),
            output_price_per_million=Decimal("0"),
            expected_latency_ms=800,
            max_context_tokens=8192,
            capabilities=["chat"],
            enabled=False,
        ),
    ]


def test_ollama_routing_policies_and_constraints():
    engine = RoutingEngine(
        CostEstimator(default_output_tokens=32), cost_weight=0.65, latency_weight=0.35
    )
    models = _ollama_models()

    # cost_first (both $0 -> tie-breaks deterministically by model_identifier)
    d_cost = engine.decide(
        ChatRequest(prompt="hello", policy="cost_first", quality_requirement="basic"), models
    )
    assert d_cost.selected.model.model_identifier == "ollama-fast"
    assert d_cost.excluded["ollama-disabled"] == "model is disabled"

    # balanced (lower latency wins when both are $0)
    d_bal = engine.decide(
        ChatRequest(prompt="hello", policy="balanced", quality_requirement="basic"), models
    )
    assert d_bal.selected.model.model_identifier == "ollama-fast"

    # quality_first
    d_qual = engine.decide(
        ChatRequest(prompt="hello", policy="quality_first", quality_requirement="basic"), models
    )
    assert d_qual.selected.model.model_identifier == "ollama-strong"

    # quality requirement filters out low-tier ollama-fast
    d_req_q = engine.decide(
        ChatRequest(prompt="hello", policy="cost_first", quality_requirement="high"), models
    )
    assert d_req_q.selected.model.model_identifier == "ollama-strong"
    assert d_req_q.excluded["ollama-fast"] == "quality tier is below requirement"

    # latency requirement filters out slow ollama-strong
    d_req_l = engine.decide(
        ChatRequest(
            prompt="hello", policy="quality_first", quality_requirement="basic", max_latency_ms=600
        ),
        models,
    )
    assert d_req_l.selected.model.model_identifier == "ollama-fast"
    assert d_req_l.excluded["ollama-strong"] == "expected latency exceeds max_latency_ms"

    # explicit model selection
    d_explicit = engine.decide(ChatRequest(prompt="hello", model="ollama-strong"), models)
    assert d_explicit.selected.model.model_identifier == "ollama-strong"
