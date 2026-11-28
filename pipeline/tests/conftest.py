import json
import pathlib

import pytest

from video_guide.schemas import PLAN_CRITERIA, SCRIPT_CRITERIA

FIXTURES = pathlib.Path(__file__).parent / "fixtures"

# Where a met criterion's evidence points: the series, or the opener.
PLAN_WHERE = {"video": 0}
SCRIPT_WHERE = {"cycle": 0, "beat": "opener"}


def review_of(criteria, where, unmet=None, skip=()):
    """An evaluator's answer: every criterion met, except each id unmet maps to its location and
    evidence, and those in skip, left out."""
    unmet = unmet or {}
    return json.dumps(
        {
            "criteria": [
                {"id": c, **unmet[c], "met": 0}
                if c in unmet
                else {"id": c, **where, "evidence": "Se cumple.", "met": 1}
                for c in criteria
                if c not in skip
            ]
        }
    )


def plan_review(unmet=None, skip=()):
    return review_of(PLAN_CRITERIA, PLAN_WHERE, unmet, skip)


def script_review(unmet=None, skip=()):
    return review_of(SCRIPT_CRITERIA, SCRIPT_WHERE, unmet, skip)


# The evaluators' answers when they have nothing to change.
PLAN_PASSED = plan_review()
SCRIPT_PASSED = script_review()


def schema_name(request: dict) -> str:
    return request["outputConfig"]["textFormat"]["structure"]["jsonSchema"]["name"]


class FakeBedrockClient:
    """Answers converse calls in order, shaped like the Bedrock Converse response.

    The script evaluator's calls are answered apart, from reviews, and pass once reviews run out,
    so a test of the script's own rules gives only the scripts. requests holds every other call.
    """

    def __init__(
        self, *texts, reviews=(), input_tokens=1_000, output_tokens=500, stop_reason="end_turn"
    ):
        self.texts = list(texts)
        self.reviews = list(reviews)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.stop_reason = stop_reason
        self.requests = []
        self.review_requests = []

    def converse(self, **request):
        if schema_name(request) == "script_review":
            self.review_requests.append(request)
            text = self.reviews.pop(0) if self.reviews else SCRIPT_PASSED
        else:
            self.requests.append(request)
            text = self.texts.pop(0)
        return {
            "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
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
