import json

import pytest
from test_handlers import (
    DOCUMENT_KEY,
    NAMES_KEPT,
    TERMS_KEPT,
    fake_aws,
    script_with_real_quote,
    tiny_video,
)

from video_guide import replay
from video_guide.handlers import steps


@pytest.fixture
def aws(monkeypatch):
    return fake_aws(monkeypatch)


def history_event(name, state):
    return {
        "type": "TaskStateEntered",
        "stateEnteredEventDetails": {"name": name, "input": json.dumps(state)},
    }


@pytest.fixture
def stored_run(aws, monkeypatch):
    """A whole run on the fakes, and the input state each step received."""
    written = script_with_real_quote()
    aws["bedrock-runtime"].texts = [
        json.dumps({"videos": [{"title": "El ciclo", "summary": "S", "minutes": 5}]}),
        json.dumps(written),
        NAMES_KEPT,
        TERMS_KEPT,
    ]
    monkeypatch.setattr(steps, "render_video", lambda *args: tiny_video(args[3]))
    document = steps.plan(steps.extract({"document_key": DOCUMENT_KEY}, None), None)
    state = {
        "document_key": document["document_key"],
        "document_id": document["document_id"],
        "text_key": document["text_key"],
        "video": document["videos"][0],
    }
    inputs = {}
    for name in ("Script", "Narrate", "Maps", "Render"):
        inputs[name] = state
        state = getattr(steps, name.lower())(state, None)
    return inputs


def test_step_input_takes_the_named_step_of_the_named_video():
    events = [
        history_event("Render", {"video": {"video_id": "doc1-1"}, "n": 1}),
        history_event("Render", {"video": {"video_id": "doc1-2"}, "n": 2}),
        history_event("Narrate", {"video": {"video_id": "doc1-2"}, "n": 3}),
        {"type": "TaskStateExited", "stateExitedEventDetails": {"name": "Render"}},
    ]

    assert replay.step_input(events, "render", "doc1-2")["n"] == 2


def test_step_input_refuses_a_step_the_run_never_reached():
    events = [history_event("Script", {"video": {"video_id": "doc1-1"}})]

    with pytest.raises(replay.ReplayRefused, match="never reached Render for doc1-1"):
        replay.step_input(events, "render", "doc1-1")


def test_replay_refuses_an_unknown_step(aws):
    with pytest.raises(replay.ReplayRefused, match="plan cannot be replayed"):
        replay.replay_step("plan", {"video": {"video_id": "doc1-1"}}, "r1")


def test_replaying_render_writes_under_the_replay_prefix_and_keeps_the_run(aws, stored_run):
    before = dict(aws["s3"].objects)

    result = replay.replay_step("render", stored_run["Render"], "r1")

    assert result["video_key"] == "videos/doc1-1-replay-r1/video.mp4"
    assert result["video_key"] in aws["s3"].objects
    assert {key: aws["s3"].objects[key] for key in before} == before
    new = set(aws["s3"].objects) - set(before)
    assert new and all(key.startswith("videos/doc1-1-replay-r1/") for key in new)


def test_replayed_narration_feeds_a_replayed_render(aws, stored_run):
    before = dict(aws["s3"].objects)

    narrated = replay.replay_step("narrate", stored_run["Narrate"], "r1")
    narrated["visuals"] = stored_run["Render"]["visuals"]
    rendered = replay.replay_step("render", narrated, "r2")

    assert narrated["audio_prefix"] == "videos/doc1-1-replay-r1/audio"
    assert rendered["video_key"].endswith("/video.mp4")
    assert {key: aws["s3"].objects[key] for key in before} == before
    new = set(aws["s3"].objects) - set(before)
    assert all(
        key.startswith(("videos/doc1-1-replay-r1", "costs/doc1-1-replay-r1/")) for key in new
    )


def test_a_replayed_model_step_records_its_spend_apart_from_the_run(aws, stored_run):
    written = script_with_real_quote()
    aws["bedrock-runtime"].texts = [json.dumps(written), NAMES_KEPT, TERMS_KEPT]

    before = set(aws["s3"].objects)

    replay.replay_step("script", stored_run["Script"], "r1")

    new_costs = [key for key in set(aws["s3"].objects) - before if key.startswith("costs/")]
    assert new_costs
    assert all(key.startswith("costs/doc1-1-replay-r1/script/") for key in new_costs)
