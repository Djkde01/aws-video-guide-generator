import base64
import io
import json
from decimal import Decimal

import pytest

from video_guide import config
from video_guide.cost import CostLedger, SpendLimitExceeded
from video_guide.images import ImageFailed, ImageFiltered, illustrate_script

PNG = b"png bytes"


class FakeImageClient:
    """Answers invoke_model in order, shaped like Stable Image on Bedrock."""

    def __init__(self, *finish_reasons):
        self.finish_reasons = list(finish_reasons)
        self.bodies = []

    def invoke_model(self, modelId, body):
        self.bodies.append({"modelId": modelId, **json.loads(body)})
        payload = {
            "seeds": [1],
            "finish_reasons": [self.finish_reasons.pop(0)],
            "images": [base64.b64encode(PNG).decode()],
        }
        return {"body": io.BytesIO(json.dumps(payload).encode())}


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[Key] = Body


def script(cycles=2):
    return {
        "opener": "",
        "cycles": [
            {"anecdote": {"narration": "N", "image_prompt": f"Scene {n}"}} for n in range(cycles)
        ],
    }


def illustrate(client, s3=None, cycles=2, costs=None):
    return illustrate_script(
        client,
        s3 or FakeS3(),
        costs or CostLedger(limit_usd=Decimal("50")),
        "video",
        "bucket",
        script(cycles),
    )


FILTERED = "Filter reason: output image"


def test_each_cycle_stores_its_own_image_by_key():
    s3 = FakeS3()

    keys = illustrate(FakeImageClient(None, None), s3)

    assert keys == ["videos/video/images/cycle-1.png", "videos/video/images/cycle-2.png"]
    assert s3.objects[keys[0]] == PNG


def test_a_filtered_image_retries_once_with_a_reworded_prompt():
    client = FakeImageClient(None, FILTERED, None)
    s3 = FakeS3()

    keys = illustrate(client, s3)

    assert len(client.bodies) == 3
    assert client.bodies[2]["prompt"] != client.bodies[1]["prompt"]
    assert "Scene 1" in client.bodies[2]["prompt"]
    assert keys[1] == "videos/video/images/cycle-2.png"
    assert keys[1] in s3.objects


def test_a_filtered_retry_reuses_the_previous_image_with_no_more_calls():
    client = FakeImageClient(None, FILTERED, "Filter reason: prompt")
    s3 = FakeS3()

    keys = illustrate(client, s3)

    assert len(client.bodies) == 3
    assert keys == ["videos/video/images/cycle-1.png", "videos/video/images/cycle-1.png"]
    assert list(s3.objects) == ["videos/video/images/cycle-1.png"]


def test_a_filtered_first_image_has_nothing_to_reuse_and_fails_clearly():
    client = FakeImageClient(FILTERED, FILTERED)

    with pytest.raises(ImageFiltered, match="cycle 1"):
        illustrate(client)

    assert len(client.bodies) == 2


def test_an_inference_error_is_not_treated_as_filtered():
    client = FakeImageClient("Inference error")

    with pytest.raises(ImageFailed):
        illustrate(client)

    assert len(client.bodies) == 1


def test_every_call_is_charged_even_when_filtered():
    costs = CostLedger(limit_usd=Decimal("50"))

    illustrate(FakeImageClient(None, FILTERED, None), costs=costs)

    assert costs.video_total("video") == Decimal("0.12")


def test_a_call_over_the_spend_limit_never_reaches_the_model():
    client = FakeImageClient(None)

    with pytest.raises(SpendLimitExceeded):
        illustrate(client, costs=CostLedger(limit_usd=Decimal("0.01")))

    assert client.bodies == []


def test_every_request_uses_the_one_fixed_style():
    client = FakeImageClient(None, FILTERED, None)

    illustrate(client)

    for body in client.bodies:
        # Core ignored a style placed after a long subject, so the style leads.
        assert body["prompt"].startswith(config.IMAGE_STYLE)
        assert config.IMAGE_STYLE.startswith("Hand-drawn sketchnote illustration")
        assert body["negative_prompt"] == config.IMAGE_NEGATIVE_PROMPT
        assert body["aspect_ratio"] == "16:9"
        assert body["modelId"] == config.IMAGE_MODEL_ID


def test_style_every_prompt_asks_for_a_hand_drawn_scene_with_no_text():
    client = FakeImageClient(None, None)

    illustrate(client)

    for body in client.bodies:
        assert ", showing: " in body["prompt"]
        assert "Drawn by hand, not a photograph" in body["prompt"]
        assert "no words, letters or signs" in body["prompt"]
