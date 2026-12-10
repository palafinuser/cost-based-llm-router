from decimal import Decimal

from llm_router.db.models.entities import ModelConfiguration


def calculate_recorded_cost(
    model: ModelConfiguration,
    input_tokens: int | None,
    output_tokens: int | None,
    estimated_cost: Decimal,
) -> tuple[Decimal, str]:
    """Calculate recorded cost from reported token usage or fall back to pre-call estimate."""
    if input_tokens is not None and output_tokens is not None:
        input_cost = Decimal(input_tokens) * model.input_price_per_million / Decimal(1_000_000)
        output_cost = Decimal(output_tokens) * model.output_price_per_million / Decimal(1_000_000)
        usage_source = "simulated" if model.provider_name == "mock" else "provider"
        return input_cost + output_cost, usage_source
    return estimated_cost, "estimated"
