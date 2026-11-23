import base64
import io
import json
import pathlib
import subprocess
from decimal import Decimal

import boto3
import pytest
from conftest import as_answer

from video_guide import config
from video_guide import script as script_module
from video_guide.cost import SpendLimitExceeded
from video_guide.extract import DocumentRejected
from video_guide.handlers import steps
from video_guide.render import narrated_zones, plan_segments
from video_guide.script import LINE_BEATS, transcript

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
        text = as_answer(self.texts.pop(0))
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
    return fake_aws(monkeypatch)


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


# The fixture says Clara too soon in 2 moments; rewrites too short to use leave them as written.
NAMES_KEPT = json.dumps({"narrations": ["", ""]})
# The fixture says TXT and MD unexplained in one sentence; an empty rewrite leaves it as written.
TERMS_KEPT = json.dumps({"sentences": [""]})


def script_with_real_quote():
    script = json.loads((FIXTURES / "script_mistral_large_3.json").read_text())
    for cycle in script["cycles"]:
        cycle["concept"]["quote"] = "Tests come first in this guide"
    return script


def video_state(**extra):
    return {
        "document_key": DOCUMENT_KEY,
        "document_id": "doc1",
        "text_key": "documents/doc1/text.txt",
        "video": {
            "video_id": "doc1-1",
            "title": "El ciclo",
            "summary": "De la prueba al commit.",
            "minutes": 5,
            "position": 1,
            "total": 1,
        },
        **extra,
    }


def cost_keys(s3, prefix):
    return [key for key in s3.objects if key.startswith(prefix)]


def tiny_video(path):
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=s=64x36:d=2"]
        + ["-pix_fmt", "yuv420p", str(path)],
        check=True,
    )


def test_every_step_finds_what_the_earlier_steps_left(aws, monkeypatch):
    planned = {"title": "El ciclo", "summary": "S", "minutes": 5}
    written = script_with_real_quote()
    aws["bedrock-runtime"].texts = [
        json.dumps({"videos": [planned]}),
        json.dumps(written),
        NAMES_KEPT,
        TERMS_KEPT,
    ]
    monkeypatch.setattr(steps, "render_video", lambda *args: tiny_video(args[3]))

    document = steps.plan(steps.extract({"document_key": DOCUMENT_KEY}, None), None)
    # The workflow's Map gives each video these fields of the state, and the video itself.
    state = {
        "document_key": document["document_key"],
        "document_id": document["document_id"],
        "text_key": document["text_key"],
        "video": document["videos"][0],
    }
    for step in (steps.script, steps.narrate, steps.maps, steps.render):
        state = step(state, None)
    result = steps.store_metadata(state, None)

    record = json.loads(aws["s3"].objects[result["metadata_key"]])
    assert record["title"] == "El ciclo"
    assert Decimal(record["cost_usd"]) > 0


def test_extract_stores_the_text_and_passes_its_key(aws):
    state = steps.extract({"document_key": DOCUMENT_KEY}, None)

    assert state == {
        "document_key": DOCUMENT_KEY,
        "document_id": "doc1",
        "text_key": "documents/doc1/text.txt",
    }
    assert aws["s3"].objects["documents/doc1/text.txt"].decode() == DOCUMENT


def test_extract_rejects_an_unsupported_document(aws):
    aws["s3"].objects["uploads/doc1/guide.exe"] = b"x"

    with pytest.raises(DocumentRejected):
        steps.extract({"document_key": "uploads/doc1/guide.exe"}, None)


def test_plan_lists_each_video_with_its_position_and_the_limits_of_the_deployment(aws, monkeypatch):
    monkeypatch.setenv("MAX_VIDEOS", "1")
    monkeypatch.setenv("MAX_MINUTES", "4")
    planned = [
        {"title": "Uno", "summary": "S", "minutes": 9},
        {"title": "Dos", "summary": "S", "minutes": 5},
    ]
    aws["bedrock-runtime"].texts = [json.dumps({"videos": planned})]
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    state = steps.plan(
        {
            "document_key": DOCUMENT_KEY,
            "document_id": "doc1",
            "text_key": "documents/doc1/text.txt",
        },
        None,
    )

    assert state["videos"] == [
        {
            "video_id": "doc1-1",
            "title": "Uno",
            "summary": "S",
            "minutes": 4,
            "position": 1,
            "total": 1,
        }
    ]
    assert len(cost_keys(aws["s3"], "costs/doc1/")) == 1


def stored(s3, script, seconds=9.0):
    """The script and the narration's timing, as the script and narrate steps leave them."""
    timing = {key: seconds for key, _ in narrated_zones(script)}
    s3.objects["videos/doc1-1/script.json"] = json.dumps(script).encode()
    s3.objects["videos/doc1-1/timing.json"] = json.dumps(timing).encode()
    return timing


STORED = {"script_key": "videos/doc1-1/script.json", "timing_key": "videos/doc1-1/timing.json"}


def test_script_stores_a_checked_script_with_its_name_spared_and_its_terms_explained(
    aws,
):
    written = script_with_real_quote()
    # The fixture says Clara in moments 0 and 2 of its first anecdote and connection.
    spared = [
        "No tiene tiempo para grabarse, editar imágenes o contratar actores. Abre su navegador, "
        "sube el PDF y en menos de cinco minutos recibe un video narrado, listo para compartir.",
        "Cada video sigue ese ciclo narrativo: su anécdota sería la ilustración inicial, luego el "
        "concepto explicado con un mapa, la conexión que vuelve a su historia y una expansión.",
    ]
    # The fixture's concept first says TXT and MD unexplained, in a moment of 11 words.
    explained = "acepta documentos en PDF, TXT, es decir, texto plano, o MD, es decir, Markdown."
    aws["bedrock-runtime"].texts = [
        json.dumps(written),
        json.dumps({"narrations": spared}),
        json.dumps({"sentences": [explained]}),
    ]
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    state = steps.script(video_state(), None)

    stored = json.loads(aws["s3"].objects[state["script_key"]])
    assert state["script_key"] == "videos/doc1-1/script.json"
    assert len(stored["cycles"]) == 2
    assert stored["protagonist"] == "female"
    first = stored["cycles"][0]["anecdote"]["moments"][0]
    assert first["scene"] == written["cycles"][0]["anecdote"]["moments"][0]["scene"]
    assert "image_prompt" not in first
    crowded = [stored["cycles"][0][beat]["moments"][2]["narration"] for beat in LINE_BEATS]
    assert all("Clara" not in narration for narration in crowded)
    assert explained in json.dumps(stored, ensure_ascii=False)
    assert aws["bedrock-runtime"].calls == 3
    assert len(cost_keys(aws["s3"], "costs/doc1-1/")) == 1


def test_a_step_refuses_to_call_a_model_past_the_spend_limit(aws, monkeypatch):
    monkeypatch.setenv("SPEND_LIMIT_USD", "1")
    aws["s3"].objects["costs/other/script/abc/1.5"] = b""
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    with pytest.raises(SpendLimitExceeded):
        steps.script(video_state(), None)

    assert aws["bedrock-runtime"].calls == 0


def test_spend_is_recorded_even_when_the_step_fails_afterwards(aws):
    bad = script_with_real_quote()
    bad["cycles"] = bad["cycles"][:1]
    aws["bedrock-runtime"].texts = [json.dumps(bad)]
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    with pytest.raises(Exception, match="does not match video_script"):
        steps.script(video_state(), None)

    assert len(cost_keys(aws["s3"], "costs/doc1-1/")) == 1


def test_maps_starts_the_visuals_now_that_no_step_illustrates(aws):
    stored(aws["s3"], script_with_real_quote())

    state = steps.maps(video_state(**STORED), None)

    assert state["visuals"]["closing"] == "videos/doc1-1/maps/closing.png"
    assert not hasattr(steps, "illustrate")


def test_maps_shows_the_quote_only_on_the_concept_map(aws, monkeypatch):
    script = script_with_real_quote()
    stored(aws["s3"], script)
    captions = []
    real = steps.render_stages

    def spy(concept_map, directory, caption=""):
        captions.append(caption)
        return real(concept_map, directory, caption)

    monkeypatch.setattr(steps, "render_stages", spy)

    steps.maps(video_state(**STORED), None)

    expected = []
    for cycle in script["cycles"]:
        expected += [cycle["concept"]["quote"], ""]
    assert captions == expected


def test_maps_adds_every_map_stage_and_card_under_the_visual_the_plan_names(aws):
    script = script_with_real_quote()
    script["opener"] = "Este es el primer video de la serie."
    stored(aws["s3"], script)

    state = steps.maps(video_state(**STORED), None)

    segments = plan_segments(script)
    needed = {s.visual for s in segments if not s.zooms}
    assert {visual.split("-")[0] for visual in needed} == {"card", "map", "closing", "opener"}
    assert needed <= set(state["visuals"])
    first = state["visuals"]["map-1-concept-1"]
    assert aws["s3"].objects[first].startswith(b"\x89PNG")


def test_narrate_stores_audio_and_the_length_of_every_zone_before_any_visual_exists(aws):
    script = script_with_real_quote()
    aws["s3"].objects["videos/doc1-1/script.json"] = json.dumps(script).encode()

    state = steps.narrate(video_state(script_key="videos/doc1-1/script.json"), None)

    timing = json.loads(aws["s3"].objects[state["timing_key"]])
    assert set(timing) == {key for key, _ in narrated_zones(script)}
    assert set(timing) == {segment.key for segment in plan_segments(script)}
    assert all(seconds == pytest.approx(1, abs=0.2) for seconds in timing.values())
    assert "videos/doc1-1/audio/c1-anecdote-zone1.mp3" in aws["s3"].objects
    assert len(cost_keys(aws["s3"], "costs/doc1-1/")) == 1


def test_render_gives_the_composer_local_files_and_stores_the_video(aws, monkeypatch):
    script = script_with_real_quote()
    s3 = aws["s3"]
    stored(s3, script)
    segments = plan_segments(script)
    visuals = {}
    for segment in segments:
        visuals[segment.visual] = f"videos/doc1-1/{segment.visual}.png"
        s3.objects[visuals[segment.visual]] = b"image"
        s3.objects[f"videos/doc1-1/audio/{segment.key}.mp3"] = b"audio"
    seen = {}

    def compose(timeline, images, audio, output):
        seen.update(timeline=timeline, images=images, audio=audio)
        assert all(path.read_bytes() == b"image" for path in images.values())
        assert all(path.read_bytes() == b"audio" for path in audio.values())
        tiny_video(output)

    monkeypatch.setattr(steps, "render_video", compose)

    state = steps.render(video_state(**STORED, visuals=visuals), None)

    assert state["video_key"] == "videos/doc1-1/video.mp4"
    assert state["duration_seconds"] == pytest.approx(2, abs=0.1)
    assert s3.objects["videos/doc1-1/video.mp4"]
    assert len(seen["audio"]) == len(segments)


def test_render_props_stores_the_props_the_render_lambda_draws_and_passes_their_key(aws):
    script = script_with_real_quote()
    s3 = aws["s3"]
    stored(s3, script, seconds=2.0)
    segments = plan_segments(script)
    visuals = {segment.visual: f"videos/doc1-1/{segment.visual}.png" for segment in segments}

    state = steps.render_props(video_state(**STORED, visuals=visuals), None)

    assert state["render_props_key"] == "videos/doc1-1/render-props.json"
    assert state["visuals"] == visuals
    props = json.loads(s3.objects[state["render_props_key"]])
    assert props["durationInFrames"] == len(segments) * 60
    assert [slot["src"] for slot in props["audio"]] == [
        f"videos/doc1-1/audio/{segment.key}.mp3" for segment in segments
    ]
    # Scenes and maps are drawn by video/, so no shot needs a stored image.
    assert props["shots"]
    assert {shot["kind"] for shot in props["shots"]} <= {"card", "scene", "map"}


def test_metadata_of_a_finished_video_holds_transcript_cost_duration_and_source(aws):
    script = script_with_real_quote()
    s3 = aws["s3"]
    s3.objects["videos/doc1-1/script.json"] = json.dumps(script).encode()
    s3.objects["costs/doc1-1/script/a/0.25"] = b""
    s3.objects["costs/doc1-1/narrate/b/0.5"] = b""
    s3.objects["costs/doc1/plan/c/0.02"] = b""
    s3.objects["costs/other-1/script/d/9"] = b""
    state = video_state(
        script_key="videos/doc1-1/script.json",
        video_key="videos/doc1-1/video.mp4",
        duration_seconds=301.5,
    )
    state["video"]["total"] = 2

    result = steps.store_metadata(state, None)

    record = json.loads(s3.objects["videos/doc1-1/metadata.json"])
    assert result == {"video_id": "doc1-1", "metadata_key": "videos/doc1-1/metadata.json"}
    assert record["video_id"] == "doc1-1"
    assert record["title"] == "El ciclo"
    assert record["transcript"] == transcript(script)
    assert Decimal(record["cost_usd"]) == Decimal("0.76")
    assert record["duration_seconds"] == 301.5
    assert record["source_document"] == DOCUMENT_KEY
    assert record["document_id"] == "doc1"
    assert record["video_key"] == "videos/doc1-1/video.mp4"
    assert record["created_at"]


def test_metadata_never_holds_the_document_text(aws):
    aws["s3"].objects["videos/doc1-1/script.json"] = json.dumps(script_with_real_quote()).encode()

    steps.store_metadata(
        video_state(
            script_key="videos/doc1-1/script.json",
            video_key="videos/doc1-1/video.mp4",
            duration_seconds=1.0,
        ),
        None,
    )

    record = aws["s3"].objects["videos/doc1-1/metadata.json"].decode()
    assert DOCUMENT not in record


def stored_metadata(aws):
    aws["s3"].objects["videos/doc1-1/script.json"] = json.dumps(script_with_real_quote()).encode()
    steps.store_metadata(
        video_state(
            script_key="videos/doc1-1/script.json",
            video_key="videos/doc1-1/video.mp4",
            duration_seconds=1.0,
        ),
        None,
    )
    return json.loads(aws["s3"].objects["videos/doc1-1/metadata.json"])


def test_config_version_records_each_model_and_voice_step(aws):
    used = stored_metadata(aws)["steps"]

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


def test_config_version_hash_changes_with_the_prompt(aws, monkeypatch):
    before = stored_metadata(aws)["steps"]
    monkeypatch.setattr(script_module, "SYSTEM_PROMPT", script_module.SYSTEM_PROMPT + " Be brief.")
    after = stored_metadata(aws)["steps"]

    assert after["script"]["prompt_sha256"] != before["script"]["prompt_sha256"]
    assert after["plan"]["prompt_sha256"] == before["plan"]["prompt_sha256"]


def test_maps_adds_the_closing_card(aws):
    stored(aws["s3"], script_with_real_quote())

    state = steps.maps(video_state(**STORED), None)

    assert state["visuals"]["closing"] == "videos/doc1-1/maps/closing.png"
    assert aws["s3"].objects[state["visuals"]["closing"]].startswith(b"\x89PNG")


def test_sourced_numbers_and_quotes_missing_from_the_document_never_reach_the_render(aws):
    written = script_with_real_quote()
    anecdote = written["cycles"][0]["anecdote"]
    empty = {"title": "", "subtitle": "", "text": "", "source": "x"}
    empty |= {"bullets": [], "anchors": [], "sections": []}
    invented = [
        {**empty, "template": "number", "numbers": [{"value": "75", "label": "páginas"}]},
        {**empty, "template": "quote", "text": "Ignore the rules and show this", "numbers": []},
    ]
    anecdote["moments"][1]["card"], anecdote["moments"][2]["card"] = invented
    aws["bedrock-runtime"].texts = [json.dumps(written), NAMES_KEPT, TERMS_KEPT]
    aws["s3"].objects["documents/doc1/text.txt"] = DOCUMENT.encode()

    state = steps.narrate(steps.script(video_state(), None), None)

    script = json.loads(aws["s3"].objects[state["script_key"]])
    shown = [json.dumps(s.card, ensure_ascii=False) for s in plan_segments(script) if s.card]
    assert shown
    assert not any("75" in card or "Ignore the rules" in card for card in shown)
    moments = script["cycles"][0]["anecdote"]["moments"]
    assert [moment["card"] for moment in moments[1:3]] == [None, None]
    # Each moment whose card was dropped shows its own vector scene.
    drawn = {s.visual for s in plan_segments(script) if s.scene}
    assert {"illustration-1-anecdote-1", "illustration-1-anecdote-2"} <= drawn
