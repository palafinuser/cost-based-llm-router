import pytest
from pydantic import ValidationError

from llm_router.errors import ProviderUnavailableError
from llm_router.providers.mock import MockProvider
from llm_router.schemas.requests import ChatRequest


def test_blank_prompt_is_rejected():
    with pytest.raises(ValidationError):
        ChatRequest(prompt="   ")


def test_negative_cost_is_rejected():
    with pytest.raises(ValidationError):
        ChatRequest(prompt="Hello", max_cost="-1")


def test_mock_provider_is_deterministic():
    result = MockProvider().generate(ChatRequest(prompt="Explain binary search."), "mock-small")
    assert result.content == "This is a simulated response to: Explain binary search."
    assert result.input_tokens == 3


def test_mock_failure_is_provider_error():
    with pytest.raises(ProviderUnavailableError):
        MockProvider().generate(ChatRequest(prompt="x", simulate_failure=True), "mock-small")
