from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderResult:
    content: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    finish_reason: str = "stop"
    provider_request_id: str | None = None
