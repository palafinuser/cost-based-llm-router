from dataclasses import dataclass
from decimal import Decimal

from llm_router.db.models.entities import ModelConfiguration
from llm_router.errors import NoEligibleModelError
from llm_router.schemas.requests import ChatRequest

QUALITY_ORDER = {"low": 0, "medium": 1, "high": 2}
REQUESTED_QUALITY = {"basic": "low", "standard": "medium", "high": "high"}


class CostEstimator:
    """Uses whitespace token approximation and a configured output allowance for routing only."""

    def __init__(self, default_output_tokens: int) -> None:
        self.default_output_tokens = default_output_tokens

    def input_tokens(self, prompt: str) -> int:
        return len(prompt.split())

    def estimate(self, model: ModelConfiguration, prompt: str) -> Decimal:
        input_cost = (
            Decimal(self.input_tokens(prompt)) * model.input_price_per_million / Decimal(1_000_000)
        )
        output_cost = (
            Decimal(self.default_output_tokens)
            * model.output_price_per_million
            / Decimal(1_000_000)
        )
        return input_cost + output_cost


@dataclass(frozen=True)
class Candidate:
    model: ModelConfiguration
    estimated_cost: Decimal


@dataclass(frozen=True)
class RoutingDecision:
    selected: Candidate
    policy: str
    candidates: list[str]
    excluded: dict[str, str]
    reason: str


class RoutingEngine:
    def __init__(self, estimator: CostEstimator, cost_weight: float, latency_weight: float) -> None:
        self.estimator = estimator
        self.cost_weight = cost_weight
        self.latency_weight = latency_weight

    def decide(
        self,
        request: ChatRequest,
        models: list[ModelConfiguration],
        excluded_models: set[str] | None = None,
    ) -> RoutingDecision:
        excluded: dict[str, str] = {}
        candidates: list[Candidate] = []
        minimum_quality = QUALITY_ORDER[REQUESTED_QUALITY[request.quality_requirement]]
        excluded_models = excluded_models or set()
        for model in models:
            reason = self._ineligible_reason(request, model, minimum_quality, excluded_models)
            if reason:
                excluded[model.model_identifier] = reason
                continue
            estimate = self.estimator.estimate(model, request.prompt)
            if request.max_cost is not None and estimate > request.max_cost:
                excluded[model.model_identifier] = "estimated cost exceeds max_cost"
                continue
            candidates.append(Candidate(model=model, estimated_cost=estimate))
        if not candidates:
            raise NoEligibleModelError("No configured model is eligible")
        selected = self._select(request.policy, candidates)
        return RoutingDecision(
            selected=selected,
            policy=request.policy,
            candidates=[candidate.model.model_identifier for candidate in candidates],
            excluded=excluded,
            reason=self._reason(request.policy),
        )

    def _ineligible_reason(
        self,
        request: ChatRequest,
        model: ModelConfiguration,
        minimum_quality: int,
        excluded: set[str],
    ) -> str | None:
        if model.model_identifier in excluded:
            return "excluded after provider failure"
        if request.model != "auto" and model.model_identifier != request.model:
            return "not the explicitly requested model"
        if not model.enabled:
            return "model is disabled"
        if model.quality_tier not in QUALITY_ORDER:
            return "invalid configured quality tier"
        if QUALITY_ORDER[model.quality_tier] < minimum_quality:
            return "quality tier is below requirement"
        if request.max_latency_ms and model.expected_latency_ms > request.max_latency_ms:
            return "expected latency exceeds max_latency_ms"
        if not request.required_capabilities.issubset(set(model.capabilities or [])):
            return "required capabilities are unavailable"
        if self.estimator.input_tokens(request.prompt) > model.max_context_tokens:
            return "prompt exceeds maximum context"
        return None

    def _select(self, policy: str, candidates: list[Candidate]) -> Candidate:
        if policy == "cost_first":
            return min(
                candidates, key=lambda item: (item.estimated_cost, item.model.model_identifier)
            )
        if policy == "quality_first":
            return min(
                candidates,
                key=lambda item: (
                    -QUALITY_ORDER[item.model.quality_tier],
                    item.estimated_cost,
                    item.model.model_identifier,
                ),
            )
        max_cost = max(item.estimated_cost for item in candidates) or Decimal(1)
        max_latency = max(item.model.expected_latency_ms for item in candidates) or 1
        return min(
            candidates,
            key=lambda item: (
                self.cost_weight * float(item.estimated_cost / max_cost)
                + self.latency_weight * (item.model.expected_latency_ms / max_latency),
                item.model.model_identifier,
            ),
        )

    @staticmethod
    def _reason(policy: str) -> str:
        return {
            "cost_first": "Selected the lowest estimated-cost eligible model.",
            "balanced": "Selected the lowest normalized cost/latency score among eligible models.",
            "quality_first": "Selected the highest configured-quality eligible model.",
        }[policy]
