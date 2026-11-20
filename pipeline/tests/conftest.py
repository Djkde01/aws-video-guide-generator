import json
import pathlib
from itertools import accumulate

import pytest

from video_guide.maps import MAP_BEATS, parts_of
from video_guide.narration import anchor_at, sentences

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
# The words of a map beat's moment, as the model is asked.
MAP_MOMENT_WORDS = 21
# The fewest and most moments the schema takes for a map beat of a 5-minute video, the one most
# tests write.
MAP_MOMENTS_FLOOR, MAP_MOMENTS_CAP = 5, 7


def part_label(part: dict) -> str:
    return part["cells"][0] if "cells" in part else part["label"]


def as_moments(beat: dict) -> None:
    """A map beat written as one narration whose anchors name its parts, as the model answers it.

    Tests write a map beat this way because it reads easier. The model writes moments, each naming
    the part it introduces: a moment starts where a part's anchor is read, and no moment names a
    part whose anchor is blank, never read, or read where another part's is.
    """
    words = beat.pop("narration").split()
    text = " ".join(words)
    starts: dict[int, str] = {}
    for part in parts_of(beat["map"]):
        anchor = part.get("anchor", "")
        at = anchor_at(text, anchor) if anchor.strip() else None
        if at is not None and at not in starts:
            starts[at] = part_label(part)
    for part in [*beat["map"].get("nodes", []), *beat["map"].get("rows", [])]:
        part.pop("anchor", None)
    # Cut between sentences, nearest each share of the words, as the model writes moments.
    read = list(accumulate(len(sentence.split()) for sentence in sentences(text)))
    count = max(round(len(words) / MAP_MOMENT_WORDS), MAP_MOMENTS_FLOOR)
    shares = (n * len(words) // count for n in range(1, count))
    cuts = sorted({0, *starts, *(min(read, key=lambda end: abs(end - share)) for share in shares)})
    cuts = [cut for cut in cuts if cut < len(words)] or [0]
    # Past the cap, the cuts between sentences go first: the ones at anchors time the parts.
    while len(cuts) > MAP_MOMENTS_CAP and (extra := [c for c in cuts if c and c not in starts]):
        cuts.remove(extra[len(extra) // 2])
    moments = [
        {"part": starts.get(start, ""), "narration": " ".join(words[start:end])}
        for start, end in zip(cuts, [*cuts[1:], len(words)], strict=True)
    ]
    # A beat of fewer words than the floor still holds the moments the schema takes.
    moments += [{"part": "", "narration": ""}] * (MAP_MOMENTS_FLOOR - len(moments))
    beat["moments"] = moments


def as_answer(text: str) -> str:
    """The text with every map beat written as one narration rewritten as moments."""
    try:
        answer = json.loads(text)
    except ValueError:
        return text
    if isinstance(answer, dict):
        for cycle in answer.get("cycles", []):
            for beat in MAP_BEATS:
                if "narration" in cycle.get(beat, {}) and "map" in cycle[beat]:
                    as_moments(cycle[beat])
    return json.dumps(answer)


class FakeBedrockClient:
    """Answers converse calls in order, shaped like the Bedrock Converse response."""

    def __init__(self, *texts, input_tokens=1_000, output_tokens=500, stop_reason="end_turn"):
        self.texts = [as_answer(text) for text in texts]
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
