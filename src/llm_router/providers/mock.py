import time

from llm_router.errors import ProviderUnavailableError
from llm_router.schemas.requests import ChatRequest

from .base import LLMProvider
from .schemas import ProviderResult


class MockProvider(LLMProvider):
    name = "mock"
    supported_models = {"mock-small", "mock-large"}

    def __init__(self, latency_ms: int = 0) -> None:
        self.latency_ms = latency_ms

    def generate(self, request: ChatRequest, model: str) -> ProviderResult:
        if request.simulate_failure and (
            not request.simulate_failure_models or model in request.simulate_failure_models
        ):
            raise ProviderUnavailableError("Mock failure requested")
        if model not in self.supported_models:
            raise ProviderUnavailableError(f"Unsupported mock model: {model}")
        if self.latency_ms:
            time.sleep(self.latency_ms / 1000)
        input_tokens = len(request.prompt.split())
        return ProviderResult(
            content=f"This is a simulated response to: {request.prompt}",
            provider=self.name,
            model=model,
            input_tokens=input_tokens,
            output_tokens=8 + input_tokens,
        )
