import math
from dataclasses import dataclass, field
from decimal import Decimal

from llm_router.db.models.entities import ModelConfiguration, ModelPerformanceStat
from llm_router.errors import NoEligibleModelError
from llm_router.schemas.requests import ChatRequest

QUALITY_ORDER = {"low": 0, "medium": 1, "high": 2}
REQUESTED_QUALITY = {"basic": "low", "standard": "medium", "high": "high"}
TIER_BASELINE_QUALITY = {"low": 0.45, "medium": 0.70, "high": 0.90}


@dataclass(frozen=True)
class AdaptiveConfig:
    exploration_weight: float = 0.35
    quality_weight: float = 0.45
    cost_weight: float = 0.25
    latency_weight: float = 0.15
    reliability_weight: float = 0.15
    min_samples: int = 3
    feedback_weight: float = 0.20


def compute_execution_reward(
    *,
    model: ModelConfiguration,
    task_category: str,
    success: bool,
    latency_ms: int,
    recorded_cost: Decimal,
    max_ref_cost: Decimal,
    max_ref_latency_ms: int,
    config: AdaptiveConfig | None = None,
) -> float:
    """Compute normalized [0, 1] execution reward for adaptive performance tracking."""
    if not success:
        return 0.0
    cfg = config or AdaptiveConfig()
    task_scores = model.task_scores or {}
    quality = float(
        task_scores.get(task_category, TIER_BASELINE_QUALITY.get(model.quality_tier, 0.70))
    )
    cost_eff = 1.0 - min(1.0, float(recorded_cost / max_ref_cost)) if max_ref_cost > 0 else 1.0
    lat_eff = 1.0 - min(1.0, latency_ms / max(1, max_ref_latency_ms))
    reliability = 1.0
    total_w = cfg.quality_weight + cfg.cost_weight + cfg.latency_weight + cfg.reliability_weight
    if total_w <= 0:
        return round(quality, 4)
    raw = (
        cfg.quality_weight * quality
        + cfg.cost_weight * cost_eff
        + cfg.latency_weight * lat_eff
        + cfg.reliability_weight * reliability
    ) / total_w
    return round(max(0.0, min(1.0, raw)), 4)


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
class AdaptiveCandidateScore:
    model_identifier: str
    base_score: float
    exploration_bonus: float
    ucb_score: float
    task_quality: float
    sample_count: int


@dataclass(frozen=True)
class RoutingDecision:
    selected: Candidate
    policy: str
    candidates: list[str]
    excluded: dict[str, str]
    reason: str
    exploration_used: bool = False
    adaptive_scores: list[AdaptiveCandidateScore] = field(default_factory=list)


class RoutingEngine:
    def __init__(
        self,
        estimator: CostEstimator,
        cost_weight: float,
        latency_weight: float,
        adaptive_config: AdaptiveConfig | None = None,
    ) -> None:
        self.estimator = estimator
        self.cost_weight = cost_weight
        self.latency_weight = latency_weight
        self.adaptive_config = adaptive_config or AdaptiveConfig()

    def decide(
        self,
        request: ChatRequest,
        models: list[ModelConfiguration],
        excluded_models: set[str] | None = None,
        *,
        task_category: str = "general",
        performance_stats: dict[str, ModelPerformanceStat] | None = None,
        disabled_providers: set[str] | None = None,
    ) -> RoutingDecision:
        excluded: dict[str, str] = {}
        candidates: list[Candidate] = []
        minimum_quality = QUALITY_ORDER[REQUESTED_QUALITY[request.quality_requirement]]
        excluded_models = excluded_models or set()
        disabled_providers = disabled_providers or set()
        for model in models:
            reason = self._ineligible_reason(
                request, model, minimum_quality, excluded_models, disabled_providers
            )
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

        if request.policy == "adaptive":
            selected, exploration_used, adaptive_scores, reason = self._select_adaptive(
                request=request,
                candidates=candidates,
                task_category=task_category,
                performance_stats=performance_stats or {},
            )
            return RoutingDecision(
                selected=selected,
                policy=request.policy,
                candidates=[candidate.model.model_identifier for candidate in candidates],
                excluded=excluded,
                reason=reason,
                exploration_used=exploration_used,
                adaptive_scores=adaptive_scores,
            )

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
        disabled_providers: set[str],
    ) -> str | None:
        if model.model_identifier in excluded:
            return "excluded after provider failure"
        if model.provider_name in disabled_providers:
            return "provider is disabled"
        if request.model != "auto" and model.model_identifier != request.model:
            return "not the explicitly requested model"
        if not model.enabled:
            return "model is disabled"
        if (
            model.pricing_known is False
            and request.model == "auto"
            and (request.policy == "cost_first" or request.max_cost is not None)
        ):
            return "pricing is unknown"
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

    def _select_adaptive(
        self,
        *,
        request: ChatRequest,
        candidates: list[Candidate],
        task_category: str,
        performance_stats: dict[str, ModelPerformanceStat],
    ) -> tuple[Candidate, bool, list[AdaptiveCandidateScore], str]:
        cfg = self.adaptive_config
        max_cost = max(item.estimated_cost for item in candidates) or Decimal(1)
        max_latency = max(item.model.expected_latency_ms for item in candidates) or 1
        total_w = cfg.quality_weight + cfg.cost_weight + cfg.latency_weight + cfg.reliability_weight
        total_trials = sum(stat.total_requests for stat in performance_stats.values())

        # Reduce exploration when user imposes strict cost or latency constraints.
        effective_c = cfg.exploration_weight
        if request.max_cost is not None or request.max_latency_ms is not None:
            effective_c *= 0.5

        scored: list[tuple[Candidate, AdaptiveCandidateScore]] = []
        for candidate in candidates:
            model = candidate.model
            task_scores = model.task_scores or {}
            profile_quality = float(
                task_scores.get(task_category, TIER_BASELINE_QUALITY.get(model.quality_tier, 0.70))
            )
            norm_cost = float(candidate.estimated_cost / max_cost) if max_cost > 0 else 0.0
            norm_lat = model.expected_latency_ms / max_latency if max_latency > 0 else 0.0
            prior_score = (
                cfg.quality_weight * profile_quality
                + cfg.cost_weight * (1.0 - norm_cost)
                + cfg.latency_weight * (1.0 - norm_lat)
                + cfg.reliability_weight * 0.85
            ) / (total_w or 1.0)

            stat = performance_stats.get(model.model_identifier)
            sample_count = stat.total_requests if stat is not None else 0

            if stat is None or sample_count == 0:
                base_score = prior_score
            elif sample_count < cfg.min_samples:
                blend = sample_count / cfg.min_samples
                base_score = (1.0 - blend) * prior_score + blend * stat.avg_reward
            else:
                success_rate = stat.successful_requests / max(1, sample_count)
                base_score = 0.7 * stat.avg_reward + 0.3 * profile_quality
                if stat.feedback_count > 0:
                    fb_weight = min(cfg.feedback_weight, 0.05 * stat.feedback_count)
                    base_score = (
                        1.0 - fb_weight
                    ) * base_score + fb_weight * stat.avg_feedback_score
                if success_rate < 0.5:
                    base_score *= 0.6

            bonus = effective_c * math.sqrt(math.log(total_trials + 2) / (sample_count + 1))
            ucb_score = base_score + bonus
            scored.append(
                (
                    candidate,
                    AdaptiveCandidateScore(
                        model_identifier=model.model_identifier,
                        base_score=round(base_score, 4),
                        exploration_bonus=round(bonus, 4),
                        ucb_score=round(ucb_score, 4),
                        task_quality=round(profile_quality, 4),
                        sample_count=sample_count,
                    ),
                )
            )

        ucb_best, ucb_meta = max(
            scored, key=lambda pair: (pair[1].ucb_score, -pair[0].estimated_cost)
        )
        exploit_best, _ = max(
            scored, key=lambda pair: (pair[1].base_score, -pair[0].estimated_cost)
        )
        exploration_used = (
            ucb_best.model.model_identifier != exploit_best.model.model_identifier
            and len(candidates) > 1
        )
        if exploration_used:
            reason = (
                f"UCB exploration selected '{ucb_best.model.model_identifier}' for '{task_category}' "
                f"(ucb={ucb_meta.ucb_score:.3f}, samples={ucb_meta.sample_count})."
            )
        elif ucb_meta.sample_count < cfg.min_samples:
            reason = (
                f"Cold-start adaptive selection chose '{ucb_best.model.model_identifier}' for "
                f"'{task_category}' (task_quality={ucb_meta.task_quality:.2f})."
            )
        else:
            reason = (
                f"Best observed '{task_category}' performance within constraints "
                f"(score={ucb_meta.base_score:.3f}, samples={ucb_meta.sample_count})."
            )
        return ucb_best, exploration_used, [pair[1] for pair in scored], reason

    @staticmethod
    def _reason(policy: str) -> str:
        return {
            "cost_first": "Selected the lowest estimated-cost eligible model.",
            "balanced": "Selected the lowest normalized cost/latency score among eligible models.",
            "quality_first": "Selected the highest configured-quality eligible model.",
        }[policy]
