import pathlib

import pytest

FIXTURES = pathlib.Path(__file__).parent / "fixtures"


class FakeBedrockClient:
    """Answers converse calls in order, shaped like the Bedrock Converse response."""

    def __init__(self, *texts, input_tokens=1_000, output_tokens=500, stop_reason="end_turn"):
        self.texts = list(texts)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.stop_reason = stop_reason
        self.requests = []

    def converse(self, **request):
        self.requests.append(request)
        return {
            "output": {"message": {"role": "assistant", "content": [{"text": self.texts.pop(0)}]}},
            "stopReason": self.stop_reason,
            "usage": {"inputTokens": self.input_tokens, "outputTokens": self.output_tokens},
        }


@pytest.fixture
def fake_bedrock():
    return FakeBedrockClient


@pytest.fixture
def recorded():
    """Fixture responses. Hand-written until the script spike records real ones."""

    def load(name: str) -> str:
        return (FIXTURES / f"{name}.json").read_text()

    return load
