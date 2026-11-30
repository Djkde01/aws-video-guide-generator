import json

import pytest
from test_handlers import (
    DOCUMENT_KEY,
    PLAN_PASSED,
    SCRIPT_PASSED,
    fake_aws,
    script_without_findings,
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
def stored_run(aws):
    """A whole run on the fakes, and the input state each step received."""
    written = script_without_findings()
    aws["bedrock-runtime"].texts = [
        json.dumps({"videos": [{"title": "El ciclo", "summary": "S", "minutes": 5}]}),
        PLAN_PASSED,
        json.dumps(written),
        SCRIPT_PASSED,
    ]
    raw = steps.ingest_text({"document_key": DOCUMENT_KEY}, None)
    document = steps.plan(steps.sanitize(raw, None), None)
    state = {key: value for key, value in document.items() if key != "video_ids"}
    state["video_id"] = document["video_ids"][0]
    inputs = {"Script": state}
    state = steps.script(state, None)
    # Narrate and Map layout are a Parallel's branches, and the workflow joins their keys.
    inputs["Narrate"] = inputs["Maps"] = state
    inputs["RenderProps"] = steps.narrate(state, None) | steps.maps(state, None)
    return inputs


def test_step_input_takes_the_named_step_of_the_named_video():
    events = [
        history_event("Render", {"video_id": "doc1-1", "n": 1}),
        history_event("Render", {"video_id": "doc1-2", "n": 2}),
        history_event("Narrate", {"video_id": "doc1-2", "n": 3}),
        {"type": "TaskStateExited", "stateExitedEventDetails": {"name": "Render"}},
    ]

    assert replay.step_input(events, "render", "doc1-2")["n"] == 2


def test_step_input_refuses_a_step_the_run_never_reached():
    events = [history_event("Script", {"video_id": "doc1-1"})]

    with pytest.raises(replay.ReplayRefused, match="never reached Render for doc1-1"):
        replay.step_input(events, "render", "doc1-1")


def test_replay_refuses_an_unknown_step(aws):
    with pytest.raises(replay.ReplayRefused, match="plan cannot be replayed"):
        replay.replay_step("plan", {"video_id": "doc1-1"}, "r1")


def test_replay_refuses_a_run_recorded_before_the_plan_was_stored_by_id(aws):
    # Runs before plan.json carried the planned video in the state, which no step reads now.
    old = {"document_id": "doc1", "video": {"video_id": "doc1-1", "title": "El ciclo"}}
    events = [history_event("Script", old)]

    with pytest.raises(replay.ReplayRefused, match="recorded before .*plan.json"):
        replay.replay_step("script", replay.step_input(events, "script", "doc1-1"), "r1")

    assert aws["bedrock-runtime"].calls == 0


def test_replaying_narrate_writes_under_the_replay_prefix_and_keeps_the_run(aws, stored_run):
    before = dict(aws["s3"].objects)

    result = replay.replay_step("narrate", stored_run["Narrate"], "r1")

    assert result["timing_key"] == "videos/doc1-1-replay-r1/timing.json"
    assert result["audio_prefix"] == "videos/doc1-1-replay-r1/audio"
    assert result["timing_key"] in aws["s3"].objects
    assert "videos/doc1-1-replay-r1/meta/narrate.json" in aws["s3"].objects
    assert {key: aws["s3"].objects[key] for key in before} == before
    new = set(aws["s3"].objects) - set(before)
    assert new and all(
        key.startswith(("videos/doc1-1-replay-r1/", "costs/doc1-1-replay-r1/")) for key in new
    )


def test_a_replayed_model_step_records_its_spend_apart_from_the_run(aws, stored_run):
    written = script_without_findings()
    aws["bedrock-runtime"].texts = [json.dumps(written), SCRIPT_PASSED]

    before = set(aws["s3"].objects)

    result = replay.replay_step("script", stored_run["Script"], "r1")

    # The replay reads the run's planned video, and writes under its own id.
    assert result["script_key"] == "videos/doc1-1-replay-r1/script.json"
    assert stored_run["Script"]["video_id"] == "doc1-1"

    new_costs = [key for key in set(aws["s3"].objects) - before if key.startswith("costs/")]
    assert new_costs
    assert all(key.startswith("costs/doc1-1-replay-r1/script/") for key in new_costs)


def test_replaying_the_layout_stage_writes_its_layout_and_fragment_under_the_replay_id(
    aws, stored_run
):
    before = dict(aws["s3"].objects)

    result = replay.replay_step("maps", stored_run["Maps"], "r1")

    assert result["layout_key"] == "videos/doc1-1-replay-r1/layout.json"
    assert "videos/doc1-1-replay-r1/meta/layout.json" in aws["s3"].objects
    assert aws["s3"].objects[result["layout_key"]] == before["videos/doc1-1/layout.json"]
    assert {key: aws["s3"].objects[key] for key in before} == before


def test_step_input_finds_a_step_whose_state_name_joins_its_words():
    events = [history_event("RenderProps", {"video_id": "doc1-1", "n": 1})]

    assert replay.step_input(events, "render_props", "doc1-1")["n"] == 1


def test_replaying_assemble_writes_its_props_and_fragment_under_the_replay_id(aws, stored_run):
    before = dict(aws["s3"].objects)

    result = replay.replay_step("render_props", stored_run["RenderProps"], "r1")

    assert result["render_props_key"] == "videos/doc1-1-replay-r1/render-props.json"
    assert result["chunks"]
    assert "videos/doc1-1-replay-r1/meta/assemble.json" in aws["s3"].objects
    # The replay draws the run's narration, which it does not record again.
    props = json.loads(aws["s3"].objects[result["render_props_key"]])
    assert props["audio"][0]["src"].startswith("videos/doc1-1/audio/")
    assert {key: aws["s3"].objects[key] for key in before} == before
