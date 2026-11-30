"""The stage contract: each stage writes its own metadata fragment and fails with a typed error."""

import json
from datetime import datetime

import pytest
from test_handlers import BUCKET, FakeS3

from video_guide import stage
from video_guide.stage import StageError, write_meta

OTHERS = {
    "videos/doc1-1/meta/script.json": b'{"stage": "script"}',
    "videos/doc1-2/meta/narrate.json": b'{"stage": "narrate"}',
    "videos/doc1-1/script.json": b"{}",
    "documents/doc1/meta/plan.json": b'{"stage": "plan"}',
    "costs/doc1-1/script/a/0.25": b"",
}


@pytest.fixture
def s3(monkeypatch):
    monkeypatch.setenv("BUCKET", BUCKET)
    fake = FakeS3()
    fake.objects.update(OTHERS)
    return fake


def test_a_video_stage_writes_its_fragment_and_changes_no_other_object(s3):
    key = write_meta(s3, "doc1-1", "narrate", {"zones": 12, "voice": "Lupe"})

    assert key == "videos/doc1-1/meta/narrate.json"
    fragment = json.loads(s3.objects[key])
    assert fragment["stage"] == "narrate"
    assert fragment["status"] == "done"
    assert fragment["data"] == {"zones": 12, "voice": "Lupe"}
    assert datetime.fromisoformat(fragment["written_at"]).tzinfo is not None
    assert {k: v for k, v in s3.objects.items() if k != key} == OTHERS


def test_a_document_stage_writes_under_the_document(s3):
    key = write_meta(s3, "doc1", "ingest", {"source_document": "uploads/doc1/guía.md"})

    assert key == "documents/doc1/meta/ingest.json"
    assert json.loads(s3.objects[key])["data"] == {"source_document": "uploads/doc1/guía.md"}
    assert {k: v for k, v in s3.objects.items() if k != key} == OTHERS


def test_writing_again_replaces_only_that_stages_fragment(s3):
    write_meta(s3, "doc1-1", "concat", {"duration_seconds": 1.0})
    write_meta(s3, "doc1-1", "concat", {"duration_seconds": 2.0})

    fragment = json.loads(s3.objects["videos/doc1-1/meta/concat.json"])
    assert fragment["data"] == {"duration_seconds": 2.0}
    assert {k: v for k, v in s3.objects.items() if "/meta/concat" not in k} == OTHERS


@pytest.mark.parametrize(
    "name", ["", "../plan", "plan/../../x", "plan.json", "Plan", "a b", "plan\n", "x" * 40]
)
def test_a_stage_name_that_could_change_the_key_is_refused(s3, name):
    with pytest.raises(ValueError, match="stage name"):
        write_meta(s3, "doc1-1", name, {})

    assert s3.objects == OTHERS


def test_a_replayed_video_writes_its_fragment_under_its_replay_id(s3):
    # replay.replay_step runs a video's step again as <video id>-replay-<replay id>.
    key = write_meta(s3, "doc1-1-replay-20261124t120000", "script", {})

    assert key == "videos/doc1-1-replay-20261124t120000/meta/script.json"


@pytest.mark.parametrize(
    "owner",
    ["", "../doc1", "doc1/x", "doc1-1/meta", "doc1-", "doc 1", "doc1-replay-r1", "doc1-1-replay-"],
)
def test_an_owner_id_that_could_change_the_key_is_refused(s3, owner):
    with pytest.raises(ValueError, match="owner id"):
        write_meta(s3, owner, "plan", {})

    assert s3.objects == OTHERS


def test_a_stage_error_names_its_stage_and_a_reason_safe_to_show():
    error = StageError("ingest", "The file has no text to read.")

    assert error.stage == "ingest"
    assert error.reason == "The file has no text to read."
    assert str(error) == "ingest: The file has no text to read."


def test_the_s3_helpers_round_trip_json_and_add_up_cost_records(s3):
    stage.write_json(s3, "videos/doc1-1/timing.json", {"opener": 2.5, "texto": "señal"})
    s3.objects["costs/doc1-1/narrate/b/0.5"] = b""

    assert stage.read_json(s3, "videos/doc1-1/timing.json") == {"opener": 2.5, "texto": "señal"}
    assert str(stage.recorded_usd(s3, "costs/doc1-1/")) == "0.75"
