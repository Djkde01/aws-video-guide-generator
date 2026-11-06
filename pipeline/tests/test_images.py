import base64
import io
import json
from decimal import Decimal

import pytest

from video_guide import config
from video_guide.cost import CostLedger, SpendLimitExceeded
from video_guide.images import ImageFailed, ImageFiltered, drawable_script, illustrate_script
from video_guide.model_call import ModelResponseInvalid
from video_guide.narration import zones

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


def script(connection="N", anecdote_prompts=("Scene 0",), connection_prompts=("Scene 1",)):
    """One cycle whose two illustrated beats need one scene each, unless told otherwise."""
    return {
        "opener": "",
        "cycles": [
            {
                "anecdote": {
                    "narration": "N",
                    "cards": [],
                    "image_prompts": list(anecdote_prompts),
                },
                "connection": {
                    "narration": connection,
                    "cards": [],
                    "image_prompts": list(connection_prompts),
                },
            }
        ],
    }


def timing(written, seconds=9.0):
    """Every zone of the illustrated beats read in this many seconds, a full change each."""
    return {
        f"c1-{beat}-zone{index}": seconds
        for beat in ("anecdote", "connection")
        for index in range(1, len(zones(written["cycles"][0][beat]["narration"])) + 1)
    }


def illustrate(client, s3=None, costs=None, written=None):
    written = written or script()
    return illustrate_script(
        client,
        s3 or FakeS3(),
        costs or CostLedger(limit_usd=Decimal("50")),
        "video",
        "bucket",
        written,
        timing(written),
    )


ANECDOTE = "videos/video/images/illustration-1-anecdote-0.png"
CONNECTION = "videos/video/images/illustration-1-connection-0.png"
# Each sentence fills its own zone, so these are 4 zones.
FOUR_ZONES = " ".join(
    "Esta es una oración larga que ocupa una zona entera de la narración, sin compartirla."
    for _ in range(4)
)


FILTERED = "Filter reason: output image"


def test_each_scene_stores_its_own_image_under_its_visual():
    s3 = FakeS3()

    keys = illustrate(FakeImageClient(None, None), s3)

    assert keys == {
        "illustration-1-anecdote-0": ANECDOTE,
        "illustration-1-connection-0": CONNECTION,
    }
    assert s3.objects[ANECDOTE] == PNG


def test_scenes_a_beat_without_cards_draws_a_new_scene_for_each_change_in_order():
    client = FakeImageClient(None, None, None)

    keys = illustrate(client, written=script(FOUR_ZONES, connection_prompts=("Scene 1", "Scene 2")))

    assert list(keys) == [
        "illustration-1-anecdote-0",
        "illustration-1-connection-0",
        "illustration-1-connection-1",
    ]
    assert [body["prompt"].split("showing: ")[1][:7] for body in client.bodies] == [
        "Scene 0",
        "Scene 1",
        "Scene 2",
    ]


def test_scenes_prompts_past_what_the_narration_needs_are_never_drawn():
    client = FakeImageClient(None, None)
    costs = CostLedger(limit_usd=Decimal("50"))

    keys = illustrate(client, costs=costs, written=script(anecdote_prompts=("Scene 0", "Extra")))

    assert len(keys) == 2
    assert not any("Extra" in body["prompt"] for body in client.bodies)
    assert costs.video_total("video") == Decimal("0.08")


def test_a_filtered_image_retries_once_with_a_reworded_prompt():
    client = FakeImageClient(None, FILTERED, None)
    s3 = FakeS3()

    keys = illustrate(client, s3)

    assert len(client.bodies) == 3
    assert client.bodies[2]["prompt"] != client.bodies[1]["prompt"]
    assert "Scene 1" in client.bodies[2]["prompt"]
    assert keys["illustration-1-connection-0"] == CONNECTION
    assert CONNECTION in s3.objects


def test_a_filtered_retry_reuses_the_previous_image_with_no_more_calls():
    client = FakeImageClient(None, FILTERED, "Filter reason: prompt")
    s3 = FakeS3()

    keys = illustrate(client, s3)

    assert len(client.bodies) == 3
    assert keys == {"illustration-1-anecdote-0": ANECDOTE, "illustration-1-connection-0": ANECDOTE}
    assert list(s3.objects) == [ANECDOTE]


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
        # "Sketchnote" and "notebook paper" filled scenes with made-up handwriting in demo-run-7.
        assert config.IMAGE_STYLE.startswith("Hand-drawn illustration, black ink line drawing")
        assert "sketchnote" not in config.IMAGE_STYLE
        assert "notebook" not in config.IMAGE_STYLE
        assert "handwriting" in body["negative_prompt"]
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
        # A screen in the scene drew made-up text, even when asked to be blank.
        assert "Any screen faces away from the viewer" in body["prompt"]
        assert "every page, board and sign is blank" in body["prompt"]


def rewrite(client, written=None, costs=None):
    return drawable_script(
        client, costs or CostLedger(limit_usd=Decimal("50")), "video", written or script()
    )


def scenes_sent(client):
    user = client.requests[0]["messages"][0]["content"][0]["text"]
    return json.loads(user.split("<scenes>")[1].split("</scenes>")[0])


def test_rewrite_replaces_each_scene_in_order(fake_bedrock):
    client = fake_bedrock(json.dumps({"scenes": ["Clara walks", "Clara smiles"]}))
    written = script()

    drawable = rewrite(client, written)

    assert drawable["cycles"][0]["anecdote"]["image_prompts"] == ["Clara walks"]
    assert drawable["cycles"][0]["connection"]["image_prompts"] == ["Clara smiles"]
    assert written["cycles"][0]["anecdote"]["image_prompts"] == ["Scene 0"]


def test_rewrite_sends_every_scene_in_one_call_because_the_timing_comes_later(fake_bedrock):
    client = fake_bedrock(json.dumps({"scenes": ["A", "B", "C"]}))

    drawable = rewrite(client, script(anecdote_prompts=("Scene 0", "Extra")))

    assert len(client.requests) == 1
    assert scenes_sent(client) == ["Scene 0", "Extra", "Scene 1"]
    assert drawable["cycles"][0]["anecdote"]["image_prompts"] == ["A", "B"]
    assert drawable["cycles"][0]["connection"]["image_prompts"] == ["C"]


def test_rewrite_asks_for_scenes_with_no_screen_page_or_board(fake_bedrock):
    client = fake_bedrock(json.dumps({"scenes": ["A", "B"]}))

    rewrite(client)

    request = client.requests[0]
    system = request["system"][0]["text"]
    # The script model built 9 of 9 scenes in demo-run-8 around what a screen shows.
    for banned in ("screen", "document", "whiteboard", "sticky note", "sign"):
        assert banned in system
    assert "same person" in system
    assert request["modelId"] == config.SCRIPT_MODEL_ID


def test_rewrite_is_charged_to_the_video(fake_bedrock):
    costs = CostLedger(limit_usd=Decimal("50"))
    client = fake_bedrock(
        json.dumps({"scenes": ["A", "B"]}), input_tokens=1_000_000, output_tokens=1_000_000
    )

    rewrite(client, costs=costs)

    assert costs.video_total("video") == Decimal("2.00")


def test_rewrite_with_the_wrong_scene_count_is_rejected(fake_bedrock):
    with pytest.raises(ModelResponseInvalid):
        rewrite(fake_bedrock(json.dumps({"scenes": ["Only one"]})))
