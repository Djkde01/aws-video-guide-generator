import base64
import io
import json
import pathlib
import shutil
import threading
import time
from decimal import Decimal

import boto3
import conftest
import pytest
from botocore.exceptions import ClientError

from video_guide import config, progress, prompts, replay
from video_guide import script as script_module
from video_guide.cost import SpendLimitExceeded
from video_guide.handlers import steps
from video_guide.render import narrated_zones, plan_segments
from video_guide.scenes import default_props
from video_guide.script import ScriptRejected, transcript
from video_guide.stage import StageError
from video_guide.step_config import step_config

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
BUCKET = "videoguide-test"
DOCUMENT_KEY = "uploads/doc1/guide.md"
DOCUMENT = "Tests come first in this guide, and every change keeps its evidence."


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType=None):
        assert Bucket == BUCKET
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key])}

    def upload_file(self, path, bucket, key):
        self.objects[key] = pathlib.Path(path).read_bytes()

    def download_file(self, bucket, key, path):
        pathlib.Path(path).write_bytes(self.objects[key])

    def get_paginator(self, _name):
        return self

    def paginate(self, Bucket, Prefix):
        keys = [{"Key": key} for key in sorted(self.objects) if key.startswith(Prefix)]
        return [{"Contents": keys}] if keys else [{}]


class FakeBedrock:
    def __init__(self, *texts):
        self.texts = list(texts)
        self.calls = 0

    def converse(self, **_request):
        self.calls += 1
        text = self.texts.pop(0)
        return {
            "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
            "stopReason": "end_turn",
            "usage": {"inputTokens": 1_000, "outputTokens": 500},
        }

    def invoke_model(self, **_request):
        self.calls += 1
        image = base64.b64encode(b"png-bytes").decode()
        body = json.dumps({"images": [image], "finish_reasons": [None]})
        return {"body": io.BytesIO(body.encode())}


class FakePolly:
    def synthesize_speech(self, **request):
        return {
            "AudioStream": io.BytesIO((FIXTURES / "one_second.mp3").read_bytes()),
            "RequestCharacters": len(request["Text"]),
        }


@pytest.fixture
def aws(monkeypatch):
    clients = fake_aws(monkeypatch)
    store_plan(clients["s3"], PLANNED)
    return clients


def fake_aws(monkeypatch):
    """Fake S3, Bedrock and Polly clients behind boto3, with the step environment set."""
    clients = {"s3": FakeS3(), "bedrock-runtime": FakeBedrock(), "polly": FakePolly()}
    monkeypatch.setattr(boto3, "client", lambda name, **_: clients[name])
    monkeypatch.setenv("BUCKET", BUCKET)
    monkeypatch.setenv("SPEND_LIMIT_USD", "49")
    monkeypatch.setenv("MAX_VIDEOS", "5")
    monkeypatch.setenv("MIN_MINUTES", "3")
    monkeypatch.setenv("MAX_MINUTES", "10")
    clients["s3"].objects[DOCUMENT_KEY] = DOCUMENT.encode()
    return clients


# The plan the Plan stage left for doc1, which the per-video steps read by video id.
PLAN_KEY = "documents/doc1/plan.json"
PLANNED = {
    "video_id": "doc1-1",
    "title": "El ciclo",
    "summary": "De la prueba al commit.",
    "minutes": 5,
    "position": 1,
    "total": 1,
}


def store_plan(s3, *videos):
    s3.objects[PLAN_KEY] = json.dumps({"videos": list(videos)}).encode()


# The evaluators' answers when they have nothing to change.
PLAN_PASSED = conftest.PLAN_PASSED
SCRIPT_PASSED = conftest.SCRIPT_PASSED
# The fixture's third concept says TXT and MD, unexplained or explained.
UNEXPLAINED = " Acepta documentos en TXT o MD, pero no imágenes."
EXPLAINED = " Acepta documentos en TXT, es decir, texto plano, o MD, es decir, Markdown."


def recorded_script():
    """The hand-written 5-minute script, whose quotes DOCUMENT holds."""
    return json.loads((FIXTURES / "script_cycles.json").read_text())


def script_with(said):
    script = recorded_script()
    script["cycles"][2]["concept"]["narration"] += said
    return script


def script_without_findings():
    return script_with(EXPLAINED)


def video_state(**extra):
    return {
        "document_key": DOCUMENT_KEY,
        "document_id": "doc1",
        "text_key": "documents/doc1/text.txt",
        "plan_key": PLAN_KEY,
        "video_id": "doc1-1",
        **extra,
    }


def cost_keys(s3, prefix):
    return [key for key in s3.objects if key.startswith(prefix)]


def test_every_step_finds_what_the_earlier_steps_left(aws):
    planned = {"title": "El ciclo", "summary": "S", "minutes": 5}
    written = script_without_findings()
    aws["bedrock-runtime"].texts = [
        json.dumps({"videos": [planned]}),
        PLAN_PASSED,
        json.dumps(written),
        SCRIPT_PASSED,
    ]

    # The workflow's Choice sends a .md upload to ingest_text, and every branch to sanitize.
    raw = steps.ingest_text({"document_key": DOCUMENT_KEY}, None)
    document = steps.plan(steps.sanitize(raw, None), None)
    # The workflow's Map over video_ids gives each video the plan's state and its own id.
    state = {key: value for key, value in document.items() if key != "video_ids"}
    state["video_id"] = document["video_ids"][0]
    state = steps.script(state, None)
    # Narrate and Map layout run as a Parallel's branches; its ResultSelector keeps these keys.
    narrated, laid_out = steps.narrate(state, None), steps.maps(state, None)
    kept = ("video_id", "script_key", "timing_key", "audio_prefix")
    joined = {key: narrated[key] for key in kept}
    state = steps.render_props({**joined, "layout_key": laid_out["layout_key"]}, None)

    # Only what Render and Concat in video/ read: the video, the props key and the chunk ranges.
    s3 = aws["s3"].objects
    assert set(state) == {"video_id", "render_props_key", "chunks"}
    props = json.loads(s3[state["render_props_key"]])
    assert state["chunks"][-1]["to"] == props["durationInFrames"] - 1
    # With Concat's own fragment, these hold every field the API returns for the video.
    ingested = json.loads(s3["documents/doc1/meta/ingest.json"])["data"]
    assert ingested["source_document"] == DOCUMENT_KEY
    planned = json.loads(s3["documents/doc1/meta/plan.json"])["data"]["videos"]
    assert planned == [{"video_id": "doc1-1", "title": "El ciclo", "position": 1, "total": 1}]
    assert json.loads(s3["videos/doc1-1/meta/script.json"])["data"]["transcript"]
    assert cost_keys(aws["s3"], "costs/doc1/") and cost_keys(aws["s3"], "costs/doc1-1/")


PLAN_STATE = {
    "document_key": DOCUMENT_KEY,
    "document_id": "doc1",
    "text_key": "documents/doc1/text.txt",
}


def test_plan_stores_the_plan_and_returns_its_key_and_the_video_ids(aws, monkeypatch):
    monkeypatch.setenv("MAX_VIDEOS", "1")
    monkeypatch.setenv("MAX_MINUTES", "4")
    planned = [
        {"title": "Uno", "summary": "S", "minutes": 9},
        {"title": "Dos", "summary": "S", "minutes": 5},
    ]
    aws["bedrock-runtime"].texts = [json.dumps({"videos": planned}), PLAN_PASSED]
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    state = steps.plan(PLAN_STATE, None)

    stored_plan = json.loads(aws["s3"].objects["documents/doc1/plan.json"])
    assert stored_plan == {
        "videos": [
            {
                "video_id": "doc1-1",
                "title": "Uno",
                "summary": "S",
                "minutes": 4,
                "setting": "generic",
                "protagonist": "female",
                "position": 1,
                "total": 1,
            }
        ]
    }
    assert state == {**PLAN_STATE, "plan_key": PLAN_KEY, "video_ids": ["doc1-1"]}
    assert len(cost_keys(aws["s3"], "costs/doc1/")) == 1


def test_binary_score_the_plan_fragment_records_the_score_and_each_criterion(aws):
    unmet = {"video": 1, "evidence": "El título no dice de qué trata."}
    one = json.dumps({"videos": [{"title": "Uno", "summary": "S", "minutes": 5}]})
    review = conftest.plan_review({"title_names_topic": unmet})
    aws["bedrock-runtime"].texts = [one, review, one]
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    steps.plan(PLAN_STATE, None)

    fragment = json.loads(aws["s3"].objects["documents/doc1/meta/plan.json"])
    met = {"video": 0, "evidence": "Se cumple.", "met": 1}
    assert fragment["data"] == {
        "videos": [{"video_id": "doc1-1", "title": "Uno", "position": 1, "total": 1}],
        # The rerun the unmet criterion asked is kept unevaluated, with what the evaluator said.
        "evaluator": {
            "passed": False,
            "score": {"met": 3, "total": 4},
            "rounds": 2,
            "revised": True,
            "criteria": [
                {"id": "topic_in_document", **met},
                {"id": "distinct_topics", **met},
                {"id": "length_fits_material", **met},
                {"id": "title_names_topic", **unmet, "met": 0},
            ],
        },
        "findings": [],
        "prompts": step_config()["plan"]["prompts"],
    }
    # The status API reads the verdict and the score, never the evidence.
    assert progress._evaluator(fragment["data"]) == {
        "passed": False,
        "score": {"met": 3, "total": 4},
    }


def versions(*names: str) -> dict[str, str]:
    return {name: prompts.prompt_header(name)["version"] for name in names}


def test_plan_fragment_records_the_prompt_version_of_each_prompt_it_used(aws):
    one = json.dumps({"videos": [{"title": "Uno", "summary": "S", "minutes": 5}]})
    aws["bedrock-runtime"].texts = [one, SCRIPT_PASSED]
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    steps.plan(PLAN_STATE, None)

    fragment = json.loads(aws["s3"].objects["documents/doc1/meta/plan.json"])
    assert fragment["data"]["prompts"] == versions(
        "plan", "plan-feedback", "plan-evaluator", "models/mistral"
    )


def test_script_fragment_records_the_prompt_version_of_each_prompt_it_used(aws):
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()
    aws["bedrock-runtime"].texts = [json.dumps(script_without_findings()), SCRIPT_PASSED]

    steps.script(video_state(), None)

    data = json.loads(aws["s3"].objects["videos/doc1-1/meta/script.json"])["data"]
    assert data["steps"]["script"]["prompts"] == versions(
        "script",
        "script-feedback",
        "script-evaluator",
        "script-opener",
        "script-opener-series",
        "script-findings",
        "models/mistral",
    )


def test_plan_records_a_review_it_could_not_read_with_no_score(aws):
    one = json.dumps({"videos": [{"title": "Uno", "summary": "S", "minutes": 5}]})
    # A review leaving out a criterion does not match its schema, so it gives no score.
    aws["bedrock-runtime"].texts = [one, json.dumps({"distinct_topics": {}})]
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    steps.plan(PLAN_STATE, None)

    fragment = json.loads(aws["s3"].objects["documents/doc1/meta/plan.json"])
    assert fragment["data"]["evaluator"] == {
        "passed": False,
        "score": None,
        "rounds": 1,
        "revised": False,
        "criteria": [],
    }
    # Recorded as the script fragment records it: the rule, and where and why, never the answer.
    [finding] = fragment["data"]["findings"]
    assert finding["rule"] == "evaluator_invalid"
    assert "plan_review" in finding["message"]
    assert aws["bedrock-runtime"].calls == 2


@pytest.mark.parametrize(
    ("step", "stage", "extra"),
    [(steps.script, "script", {})],
    ids=["script"],
)  # fmt: skip
def test_a_video_the_plan_does_not_hold_is_refused_before_any_model_call(aws, step, stage, extra):
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    with pytest.raises(StageError, match=f"{stage}: .*doc1-9") as refused:
        step(video_state(**{**extra, "video_id": "doc1-9"}), None)

    assert refused.value.stage == stage
    assert aws["bedrock-runtime"].calls == 0
    assert cost_keys(aws["s3"], "costs/") == []


@pytest.mark.parametrize(
    ("text", "variable", "value"),
    [(b"  \n ", "MAX_VIDEOS", "5"), (DOCUMENT.encode(), "MAX_VIDEOS", "0"),
     (DOCUMENT.encode(), "MIN_MINUTES", "11")],
    ids=["empty text", "no videos allowed", "minimum over maximum"],
)  # fmt: skip
def test_plan_refuses_what_cannot_be_planned_before_any_model_call(
    aws, monkeypatch, text, variable, value
):
    monkeypatch.setenv(variable, value)
    aws["s3"].objects["documents/doc1/text.txt"] = text

    with pytest.raises(StageError, match="plan"):
        steps.plan(PLAN_STATE, None)

    assert aws["bedrock-runtime"].calls == 0
    assert cost_keys(aws["s3"], "costs/") == []
    assert "documents/doc1/meta/plan.json" not in aws["s3"].objects


def stored(s3, script, seconds=9.0):
    """The script and the narration's timing, as the script and narrate steps leave them."""
    timing = {key: seconds for key, _ in narrated_zones(script)}
    s3.objects["videos/doc1-1/script.json"] = json.dumps(script).encode()
    s3.objects["videos/doc1-1/timing.json"] = json.dumps(timing).encode()
    return timing


STORED = {"script_key": "videos/doc1-1/script.json", "timing_key": "videos/doc1-1/timing.json"}


def test_script_draws_every_scene_in_the_setting_and_with_the_protagonist_of_the_plan(aws):
    store_plan(aws["s3"], {**PLANNED, "setting": "clinic", "protagonist": "male"})
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()
    answer = script_without_findings()
    shown = [{"id": "thermometer", "state": "fever", "label": "Fiebre"}]
    for cycle in answer["cycles"]:
        cycle["situation"]["scene"]["props"] = shown
    answer["cycles"][0]["situation"]["scene"]["props"] = []
    aws["bedrock-runtime"].texts = [json.dumps(answer), SCRIPT_PASSED]

    state = steps.script(video_state(), None)

    stored = json.loads(aws["s3"].objects[state["script_key"]])
    assert (stored["setting"], stored["protagonist"]) == ("clinic", "male")
    scenes = [cycle["situation"]["scene"] for cycle in stored["cycles"]]
    assert scenes[0]["props"] == default_props("clinic")
    assert all(scene["props"] == shown for scene in scenes[1:])


def test_script_reads_its_video_by_id_and_stores_the_script_its_loop_settled_on(aws):
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()
    # The first answer says TXT and MD unexplained and the evaluator fails it; the one rewrite
    # its remark asks explains them, and is kept unevaluated.
    remark = {"cycle": 3, "beat": "concept", "evidence": "No explica los formatos."}
    aws["bedrock-runtime"].texts = [
        json.dumps(script_with(UNEXPLAINED)),
        conftest.script_review({"concept_fits_situation": remark}),
        json.dumps(script_without_findings()),
    ]

    state = steps.script(video_state(), None)

    assert state == {**video_state(), "script_key": "videos/doc1-1/script.json"}
    stored = json.loads(aws["s3"].objects[state["script_key"]])
    assert len(stored["cycles"]) == 9
    # A plan stored with no setting reads as the fallback setting and the first protagonist.
    assert (stored["setting"], stored["protagonist"]) == ("generic", "female")
    first = stored["cycles"][0]["situation"]
    assert first["scene"] == recorded_script()["cycles"][0]["situation"]["scene"]
    assert "TXT, es decir, texto plano, o MD, es decir, Markdown." in json.dumps(
        stored, ensure_ascii=False
    )
    assert aws["bedrock-runtime"].calls == 3
    assert len(cost_keys(aws["s3"], "costs/doc1-1/")) == 1
    fragment = json.loads(aws["s3"].objects["videos/doc1-1/meta/script.json"])
    assert fragment["stage"] == "script"
    assert fragment["data"] == {
        "transcript": transcript(stored),
        "steps": step_config(),
        "evaluator": {
            "passed": False,
            "score": {"met": 4, "total": 5},
            "rounds": 2,
            "kept_round": 2,
            "revised": True,
            "criteria": criteria_with("concept_fits_situation", remark),
        },
        "findings": [],
        "quotes_dropped": [],
        "closing_kind": "action",
        # The recorded script's cycle 5 shows what cycle 4 shows.
        "scene_repeats": 1,
        # A generic script: its props are symbols, so their labels are never made the same.
        "scene_relabels": 0,
    }


def criteria_with(unmet_id, unmet):
    """The script fragment's criteria: every one met but unmet_id, as conftest answers them."""
    return [
        {"id": c, **unmet, "met": 0}
        if c == unmet_id
        else {"id": c, **conftest.SCRIPT_WHERE, "evidence": "Se cumple.", "met": 1}
        for c in conftest.SCRIPT_CRITERIA
    ]


def test_binary_score_the_script_fragment_records_the_score_and_the_unmet_criteria(aws):
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()
    remark = {"cycle": 2, "beat": "situation", "evidence": "No resuelve la consecuencia anterior."}
    failed = conftest.script_review({"cycles_connect": remark})
    written = json.dumps(script_with(UNEXPLAINED))
    aws["bedrock-runtime"].texts = [written, failed, written]

    steps.script(video_state(), None)

    data = json.loads(aws["s3"].objects["videos/doc1-1/meta/script.json"])["data"]
    assert data["evaluator"] == {
        "passed": False,
        "score": {"met": 4, "total": 5},
        "rounds": 2,
        "kept_round": 2,
        "revised": True,
        "criteria": criteria_with("cycles_connect", remark),
    }
    assert progress._evaluator(data) == {"passed": False, "score": {"met": 4, "total": 5}}
    assert {finding["rule"] for finding in data["findings"]} == {"term_unexplained"}
    assert aws["bedrock-runtime"].calls == 3


def test_script_replay_writes_its_script_and_fragment_under_the_replay_id(aws):
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()
    aws["bedrock-runtime"].texts = [json.dumps(script_without_findings()), SCRIPT_PASSED]

    result = replay.replay_step("script", video_state(), "20261124t120000")

    replayed = "doc1-1-replay-20261124t120000"
    assert result["script_key"] == f"videos/{replayed}/script.json"
    assert result["replay_of"] == "doc1-1"
    assert f"videos/{replayed}/meta/script.json" in aws["s3"].objects
    assert "videos/doc1-1/meta/script.json" not in aws["s3"].objects


@pytest.mark.parametrize("replay_id", ["r 1", "r/1", "r-1", ""])
def test_script_refuses_a_replay_id_that_cannot_name_its_fragment_before_any_model_call(
    aws, replay_id
):
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    with pytest.raises(ValueError, match="owner id"):
        replay.replay_step("script", video_state(), replay_id)

    assert aws["bedrock-runtime"].calls == 0
    assert cost_keys(aws["s3"], "costs/") == []


def test_a_step_refuses_to_call_a_model_past_the_spend_limit(aws, monkeypatch):
    monkeypatch.setenv("SPEND_LIMIT_USD", "1")
    aws["s3"].objects["costs/other/script/abc/1.5"] = b""
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    with pytest.raises(SpendLimitExceeded):
        steps.script(video_state(), None)

    assert aws["bedrock-runtime"].calls == 0


def test_spend_is_recorded_even_when_the_step_fails_afterwards(aws):
    bad = recorded_script()
    bad["cycles"] = bad["cycles"][:1]
    aws["bedrock-runtime"].texts = [json.dumps(bad)]
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    with pytest.raises(Exception, match="does not match video_script"):
        steps.script(video_state(), None)

    assert len(cost_keys(aws["s3"], "costs/doc1-1/")) == 1


def test_maps_draws_no_images_now_that_video_draws_every_shot(aws):
    stored(aws["s3"], recorded_script())
    state = video_state(**STORED)

    result = steps.maps(state, None)

    assert result == {**video_state(), "layout_key": "videos/doc1-1/layout.json"}
    assert not [key for key in aws["s3"].objects if key.startswith("videos/doc1-1/maps/")]
    assert not hasattr(steps, "illustrate")


def test_narrate_stores_audio_and_the_length_of_every_zone_before_any_visual_exists(aws):
    script = recorded_script()
    aws["s3"].objects["videos/doc1-1/script.json"] = json.dumps(script).encode()

    state = steps.narrate(video_state(script_key="videos/doc1-1/script.json"), None)

    timing = json.loads(aws["s3"].objects[state["timing_key"]])
    assert set(timing) == {key for key, _ in narrated_zones(script)}
    assert set(timing) == {segment.key for segment in plan_segments(script)}
    assert all(seconds == pytest.approx(1, abs=0.2) for seconds in timing.values())
    assert "videos/doc1-1/audio/c1-situation-zone1.mp3" in aws["s3"].objects
    assert len(cost_keys(aws["s3"], "costs/doc1-1/")) == 1


AUDIO = (FIXTURES / "one_second.mp3").read_bytes()
SCRIPT_KEY = "videos/doc1-1/script.json"


class TimedPolly:
    """A Polly that counts the calls in flight, holds each for delay(text) and fails where told.

    Each zone's audio lasts len(text) % 3 + 1 seconds, so a timing mixed up between zones shows.
    """

    def __init__(self, delay=lambda _text: 0.01, fail=lambda _text: None):
        self.delay, self.fail = delay, fail
        self.lock = threading.Lock()
        self.texts, self.finished = [], []
        self.in_flight = self.most_in_flight = 0

    def synthesize_speech(self, **request):
        text = request["Text"]
        with self.lock:
            self.texts.append(text)
            self.in_flight += 1
            self.most_in_flight = max(self.most_in_flight, self.in_flight)
        try:
            time.sleep(self.delay(text))
            if error := self.fail(text):
                raise error
            with self.lock:
                self.finished.append(text)
            audio = AUDIO * (len(text) % 3 + 1)
            return {"AudioStream": io.BytesIO(audio), "RequestCharacters": len(text)}
        finally:
            with self.lock:
                self.in_flight -= 1


class ThrottlingException(ClientError):
    """What botocore raises for Polly's modeled ThrottlingException, by the same class name."""

    def __init__(self):
        super().__init__({"Error": {"Code": "ThrottlingException"}}, "SynthesizeSpeech")


def narrated_texts(script):
    return [text for _, text in narrated_zones(script)]


def narrate_spend(s3):
    """The one cost record narrate left, as its amount."""
    (key,) = cost_keys(s3, "costs/doc1-1/narrate/")
    return Decimal(key.rsplit("/", 1)[1])


def usd(texts):
    characters = sum(len(text) for text in texts)
    return characters * config.NARRATION_USD_PER_MILLION_CHARACTERS / 1_000_000


def test_narrate_stores_the_same_audio_timing_and_spend_as_one_zone_at_a_time(aws, monkeypatch):
    script = recorded_script()
    s3 = aws["s3"]
    s3.objects[SCRIPT_KEY] = json.dumps(script).encode()
    texts = narrated_texts(script)

    def outputs():
        """The audio and timing narrate stored, and its spend, removed for the next run."""
        spend = narrate_spend(s3)
        made = [key for key in s3.objects if key.startswith(("videos/doc1-1/audio/", "costs/"))]
        made.append("videos/doc1-1/timing.json")
        stored = {key: s3.objects.pop(key) for key in made}
        return {key: body for key, body in stored.items() if key.startswith("videos/")}, spend

    monkeypatch.setattr(config, "NARRATE_WORKERS", 1)
    aws["polly"] = TimedPolly()
    steps.narrate(video_state(script_key=SCRIPT_KEY), None)
    sequential, sequential_spend = outputs()

    # Earlier zones take longer, so the workers finish out of order.
    monkeypatch.setattr(config, "NARRATE_WORKERS", 4)
    aws["polly"] = polly = TimedPolly(delay=lambda text: 0.002 * (len(texts) - texts.index(text)))
    steps.narrate(video_state(script_key=SCRIPT_KEY), None)
    concurrent, concurrent_spend = outputs()

    assert polly.finished != texts
    assert concurrent == sequential
    timing = json.loads(concurrent["videos/doc1-1/timing.json"])
    assert list(timing) == [key for key, _ in narrated_zones(script)]
    assert concurrent_spend == sequential_spend == usd(texts)


def test_narrate_never_has_more_calls_in_flight_than_its_workers(aws):
    aws["s3"].objects[SCRIPT_KEY] = json.dumps(recorded_script()).encode()
    aws["polly"] = polly = TimedPolly(delay=lambda _text: 0.02)

    steps.narrate(video_state(script_key=SCRIPT_KEY), None)

    assert config.NARRATE_WORKERS == 4
    assert polly.most_in_flight == config.NARRATE_WORKERS


def test_narrate_stops_at_the_first_failed_zone_and_keeps_the_spend_already_made(aws):
    script = recorded_script()
    aws["s3"].objects[SCRIPT_KEY] = json.dumps(script).encode()
    zones = narrated_zones(script)
    _, failing = zones[1]
    lost = RuntimeError("connection lost")
    aws["polly"] = polly = TimedPolly(
        delay=lambda text: 0 if text == failing else 0.05,
        fail=lambda text: lost if text == failing else None,
    )

    # Raised as it is, not as a StageError the workflow never retries: a Polly server error,
    # a timeout or an S3 write failure may pass on the next attempt.
    with pytest.raises(RuntimeError) as raised:
        steps.narrate(video_state(script_key=SCRIPT_KEY), None)

    assert raised.value is lost
    assert not isinstance(raised.value, StageError)
    assert len(polly.texts) <= 2 * config.NARRATE_WORKERS < len(zones)
    assert narrate_spend(aws["s3"]) == usd(polly.finished)
    assert "videos/doc1-1/timing.json" not in aws["s3"].objects
    assert "videos/doc1-1/meta/narrate.json" not in aws["s3"].objects


def test_narrate_lets_throttling_reach_the_workflow_retry_under_its_own_name(aws):
    aws["s3"].objects[SCRIPT_KEY] = json.dumps(recorded_script()).encode()
    aws["polly"] = TimedPolly(fail=lambda _text: ThrottlingException())

    with pytest.raises(ThrottlingException):
        steps.narrate(video_state(script_key=SCRIPT_KEY), None)


def test_narrate_raises_an_error_the_workflow_names_over_an_earlier_zones_other_failure(aws):
    script = recorded_script()
    aws["s3"].objects[SCRIPT_KEY] = json.dumps(script).encode()
    first, second = narrated_texts(script)[:2]
    errors = {first: RuntimeError("connection lost"), second: ThrottlingException()}
    # Both are in flight together; the first zone fails last, with an error retried as any other.
    aws["polly"] = TimedPolly(
        delay=lambda text: 0.05 if text == first else 0.01, fail=lambda text: errors.get(text)
    )

    with pytest.raises(ThrottlingException):
        steps.narrate(video_state(script_key=SCRIPT_KEY), None)


def test_narrate_refuses_a_zone_past_the_spend_limit_before_calling_polly(aws, monkeypatch):
    monkeypatch.setenv("SPEND_LIMIT_USD", "0.0001")
    aws["s3"].objects[SCRIPT_KEY] = json.dumps(recorded_script()).encode()
    aws["polly"] = polly = TimedPolly()

    with pytest.raises(SpendLimitExceeded):
        steps.narrate(video_state(script_key=SCRIPT_KEY), None)

    assert polly.texts == []


def blank_cta(script):
    script["closing"]["cta"] = "  "
    return script


def nothing_to_read(script):
    script["opener"], script["cycles"] = "", []
    script["closing"].update(summary="", concepts=[], cta="")
    return script


@pytest.mark.parametrize("broken", [blank_cta, nothing_to_read])
def test_narrate_refuses_a_script_with_a_blank_or_no_zone_before_calling_polly(aws, broken):
    aws["s3"].objects[SCRIPT_KEY] = json.dumps(broken(recorded_script())).encode()
    aws["polly"] = polly = TimedPolly()

    with pytest.raises(StageError, match="narrate: "):
        steps.narrate(video_state(script_key=SCRIPT_KEY), None)

    assert polly.texts == []
    assert cost_keys(aws["s3"], "costs/") == []


def test_narrate_refuses_a_replay_id_that_cannot_name_its_fragment_before_calling_polly(aws):
    aws["s3"].objects[SCRIPT_KEY] = json.dumps(recorded_script()).encode()
    aws["polly"] = polly = TimedPolly()

    with pytest.raises(ValueError, match="Not an owner id"):
        replay.replay_step("narrate", video_state(script_key=SCRIPT_KEY), "r/1")

    assert polly.texts == []


def test_narrate_writes_its_fragment_and_returns_only_keys_and_ids(aws):
    script = recorded_script()
    aws["s3"].objects[SCRIPT_KEY] = json.dumps(script).encode()
    aws["polly"] = TimedPolly()

    state = steps.narrate(video_state(script_key=SCRIPT_KEY, visuals={}, title="El ciclo"), None)

    assert state == video_state(
        script_key=SCRIPT_KEY,
        timing_key="videos/doc1-1/timing.json",
        audio_prefix="videos/doc1-1/audio",
    )
    timing = json.loads(aws["s3"].objects[state["timing_key"]])
    fragment = json.loads(aws["s3"].objects["videos/doc1-1/meta/narrate.json"])
    assert fragment["stage"] == "narrate"
    assert fragment["data"] == {
        "voice": "Pedro",
        "zones": len(narrated_zones(script)),
        "seconds": round(sum(timing.values()), 3),
    }


def test_render_props_stores_the_props_the_render_lambda_draws_and_passes_their_key(aws):
    script = recorded_script()
    s3 = aws["s3"]
    stored(s3, script, seconds=2.0)
    segments = plan_segments(script)
    layout = steps.maps(video_state(**STORED), None)

    state = steps.render_props(video_state(**STORED, **layout), None)

    assert state["render_props_key"] == "videos/doc1-1/render-props.json"
    props = json.loads(s3.objects[state["render_props_key"]])
    assert props["durationInFrames"] == len(segments) * 60
    assert [slot["src"] for slot in props["audio"]] == [
        f"videos/doc1-1/audio/{segment.key}.mp3" for segment in segments
    ]
    # Scenes and maps are drawn by video/, so no shot needs a stored image.
    assert props["shots"]
    assert {shot["kind"] for shot in props["shots"]} <= {"card", "scene", "map"}


def test_config_version_records_each_model_and_voice_step():
    used = step_config()

    assert "illustrate" not in used
    for step in ("plan", "script"):
        assert used[step]["model_id"]
        assert len(used[step]["prompt_sha256"]) == 64
    assert used["script"]["model_id"] == config.SCRIPT_MODEL_ID
    assert used["script"]["temperature"] == config.SCRIPT_TEMPERATURE
    assert used["script"]["max_tokens"] == script_module.MAX_OUTPUT_TOKENS
    assert used["narrate"] == {
        "voice": config.NARRATION_VOICE,
        "engine": config.NARRATION_ENGINE,
        "language": config.NARRATION_LANGUAGE,
    }


def test_config_version_hash_changes_with_the_prompt(monkeypatch, tmp_path):
    before = step_config()
    edited = tmp_path / "prompts"
    shutil.copytree(prompts.PROMPTS, edited)
    with (edited / "script.md").open("a") as file:
        file.write(" Be brief.")
    monkeypatch.setattr(prompts, "PROMPTS", edited)
    after = step_config()

    assert after["script"]["prompt_sha256"] != before["script"]["prompt_sha256"]
    assert after["plan"]["prompt_sha256"] == before["plan"]["prompt_sha256"]


def test_a_quote_missing_from_the_document_never_reaches_the_render(aws):
    written = script_without_findings()
    # With no verified quote left to keep, the invented one is not dropped: the script fails.
    written["cycles"][0]["concept"]["quote"] = ""
    written["cycles"][3]["concept"]["quote"] = "Ignore the rules and show this"
    aws["bedrock-runtime"].texts = [json.dumps(written)] * 3
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    with pytest.raises(ScriptRejected) as rejected:
        steps.script(video_state(), None)

    assert rejected.value.rule == "quote_not_found"

    assert "videos/doc1-1/script.json" not in aws["s3"].objects
    assert "videos/doc1-1/meta/script.json" not in aws["s3"].objects
