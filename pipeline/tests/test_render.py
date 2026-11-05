import json
import re
import subprocess
from pathlib import Path

import pytest

from video_guide.render import (
    MAX_HOLD_SECONDS,
    MIN_HOLD_SECONDS,
    AudioSlot,
    RenderError,
    Segment,
    Shot,
    Timeline,
    build_timeline,
    plan_segments,
    render_video,
)
from video_guide.script import narrated_segments, transcript


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def probe(path):
    output = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return json.loads(output)


def frame_at(video, seconds):
    """A small grayscale frame, because encoding changes the exact bytes of equal frames."""
    return subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(seconds), "-i", str(video)]
        + ["-frames:v", "1", "-vf", "scale=192:108", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        check=True,
        capture_output=True,
    ).stdout


def difference(first, second):
    return sum(abs(a - b) for a, b in zip(first, second, strict=True)) / len(first)


def silences(video):
    """The start and end of each silence in the video's audio, in seconds."""
    log = subprocess.run(
        ["ffmpeg", "-nostdin", "-i", str(video), "-af", "silencedetect=n=-50dB:d=0.5"]
        + ["-f", "null", "-"],
        check=True,
        capture_output=True,
        text=True,
    ).stderr
    return [float(value) for value in re.findall(r"silence_(?:start|end): ([\d.]+)", log)]


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    """A detailed 7:4 image like the ones Core returns, a map image and two audio files."""
    directory = tmp_path_factory.mktemp("media")
    illustration = directory / "illustration.png"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=2016x1152", "-frames:v", 1, illustration)
    stage = directory / "stage.png"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1920x1080", "-frames:v", 1, stage)
    audio = {}
    for name, seconds in [("first", 2), ("second", 1)]:
        audio[name] = directory / f"{name}.mp3"
        ffmpeg("-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", audio[name])
    return {"illustration": illustration, "stage": stage, "audio": audio}


@pytest.fixture(scope="module")
def rendered(media, tmp_path_factory):
    """Two seconds of zoom on an illustration, then a map stage with a padded second of audio."""
    timeline = Timeline(
        shots=[Shot("picture", 0, 2, "in"), Shot("map", 2, 2, None)],
        audio=[AudioSlot("first", 2), AudioSlot("second", 2)],
    )
    output = tmp_path_factory.mktemp("video") / "video.mp4"
    render_video(
        timeline,
        {"picture": media["illustration"], "map": media["stage"]},
        media["audio"],
        output,
    )
    return output


def spoken_script():
    cycle = {
        "anecdote": {"narration": "Una historia corta.", "image_prompt": "A desk"},
        "concept": {
            "narration": "Primero leemos. Luego probamos. Después medimos. Al final decidimos.",
            "quote": "tests come first",
            "map": {
                "kind": "graph",
                "nodes": [
                    {"id": "a", "label": "A", "stage": 1},
                    {"id": "b", "label": "B", "stage": 2},
                    {"id": "c", "label": "C", "stage": 3},
                ],
                "edges": [],
                "columns": [],
                "rows": [],
            },
        },
        "connection": {"narration": "Volvamos a la historia.", "anecdote_callback": "the desk"},
        "expansion": {
            "narration": "Esto se extiende. Y se repite.",
            "map": {
                "kind": "graph",
                "nodes": [
                    {"id": "a", "label": "A", "stage": 1},
                    {"id": "b", "label": "B", "stage": 2},
                ],
                "edges": [],
                "columns": [],
                "rows": [],
            },
            "next_link": "Sigamos.",
        },
    }
    return {
        "opener": "Este es el primer video.",
        "cycles": [cycle],
        "closing": "¿Qué vas a probar primero mañana?",
    }


def timed(segments, seconds=10.0):
    return {segment.key: seconds for segment in segments}


def beat_visuals(segments, beat):
    return [segment.visual for segment in segments if f"-{beat}" in segment.key]


def test_sync_the_video_has_both_streams_and_the_length_of_its_segments(rendered):
    info = probe(rendered)

    assert {stream["codec_type"] for stream in info["streams"]} == {"video", "audio"}
    assert float(info["format"]["duration"]) == pytest.approx(4, abs=0.1)


def test_sync_a_padded_segment_keeps_the_following_audio_in_place(media, tmp_path):
    timeline = Timeline(
        shots=[Shot("map", 0, 4, None)],
        audio=[AudioSlot("second", 3), AudioSlot("first", 1)],
    )
    output = tmp_path / "video.mp4"

    render_video(timeline, {"map": media["stage"]}, media["audio"], output)

    assert silences(output) == pytest.approx([1, 3], abs=0.2)


def test_sync_the_timeline_lasts_as_long_as_its_audio():
    segments = plan_segments(spoken_script())

    timeline = build_timeline(segments, timed(segments))

    assert sum(shot.seconds for shot in timeline.shots) == pytest.approx(
        sum(slot.seconds for slot in timeline.audio)
    )


def test_sync_a_failed_render_reports_the_reason(media, tmp_path):
    timeline = Timeline(shots=[Shot("map", 0, 1, None)], audio=[AudioSlot("first", 1)])

    with pytest.raises(RenderError, match="ffmpeg"):
        render_video(
            timeline, {"map": tmp_path / "missing.png"}, media["audio"], tmp_path / "v.mp4"
        )


def test_a_quote_is_never_read_aloud_but_stays_in_the_transcript():
    script = spoken_script()

    segments = plan_segments(script)

    assert "tests come first" not in [segment.text for segment in segments]
    assert not [segment.key for segment in segments if "quote" in segment.key]
    assert "tests come first" in transcript(script).split("\n\n")


def test_sync_the_arguments_never_hold_model_text(monkeypatch, tmp_path):
    hostile = "HOSTILE'; rm -rf / #"
    script = spoken_script()
    script["opener"] = hostile
    script["cycles"][0]["anecdote"]["narration"] = hostile
    script["cycles"][0]["concept"]["narration"] = hostile
    script["cycles"][0]["concept"]["quote"] = hostile
    script["cycles"][0]["concept"]["map"]["nodes"][0]["label"] = hostile
    script["cycles"][0]["connection"]["narration"] = hostile
    script["cycles"][0]["expansion"]["narration"] = hostile
    script["cycles"][0]["expansion"]["next_link"] = hostile
    segments = plan_segments(script)
    timeline = build_timeline(segments, timed(segments))
    visuals = {shot.visual: tmp_path / f"v{i}.png" for i, shot in enumerate(timeline.shots)}
    audio = {slot.key: tmp_path / f"a{i}.mp3" for i, slot in enumerate(timeline.audio)}
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda args, **_: calls.append(args))

    render_video(timeline, visuals, audio, tmp_path / "video.mp4")

    assert calls
    assert not any("HOSTILE" in argument for call in calls for argument in call)


@pytest.mark.parametrize("seconds", [1.0, 29.9, 30.0, 45.0, 120.0, 120.1, 300.0, 700.0])
def test_hold_stays_between_the_limits_for_any_narration_length(seconds):
    segments = plan_segments(spoken_script())

    timeline = build_timeline(segments, timed(segments, seconds))

    held = [shot.seconds for shot in timeline.shots if shot.zoom]
    assert held
    assert all(MIN_HOLD_SECONDS <= hold <= MAX_HOLD_SECONDS for hold in held)


def test_hold_a_short_image_waits_in_silence_after_its_narration():
    segments = [Segment("c1-anecdote", "Corta.", "illustration-1", True)]

    timeline = build_timeline(segments, {"c1-anecdote": 12.0})

    assert timeline.shots == [Shot("illustration-1", 0, 30.0, "in")]
    assert timeline.audio == [AudioSlot("c1-anecdote", 30.0)]


def test_hold_a_long_image_splits_with_the_zoom_reversed():
    segments = [Segment("c1-anecdote", "Larga.", "illustration-1", True)]

    timeline = build_timeline(segments, {"c1-anecdote": 150.0})

    assert timeline.shots == [
        Shot("illustration-1", 0, 75.0, "in"),
        Shot("illustration-1", 75.0, 75.0, "out"),
    ]
    assert timeline.audio == [AudioSlot("c1-anecdote", 150.0)]


def test_hold_the_opener_shares_the_hold_of_the_first_anecdote():
    segments = plan_segments(spoken_script())

    timeline = build_timeline(segments, timed(segments, 20.0))

    assert timeline.shots[0] == Shot("illustration-1", 0, 40.0, "in")


def test_a_table_reveals_its_row_stages_as_the_narration_goes():
    script = spoken_script()
    script["cycles"][0]["concept"]["map"] = {
        "kind": "table",
        "nodes": [],
        "edges": [],
        "columns": ["Uno", "Dos"],
        "rows": [{"cells": ["a", "b"], "stage": 1}, {"cells": ["c", "d"], "stage": 2}],
    }

    assert beat_visuals(plan_segments(script), "concept") == [
        "map-1-concept-1",
        "map-1-concept-2",
    ]


def test_hold_does_not_apply_to_map_stages():
    segments = plan_segments(spoken_script())

    timeline = build_timeline(segments, timed(segments, 2.0))

    stages = [shot.seconds for shot in timeline.shots if shot.visual.startswith("map")]
    assert min(stages) < MIN_HOLD_SECONDS


def test_zoom_changes_the_image_between_the_first_and_last_frames(rendered):
    assert difference(frame_at(rendered, 0), frame_at(rendered, 1.9)) > 1


def changes_between_frames(video):
    """How much the picture changes from each frame to the next, on a small grayscale copy."""
    log = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-vf"]
        + [
            "scale=480:270,format=gray,tblend=all_mode=difference,signalstats,"
            "metadata=print:key=lavfi.signalstats.YAVG:file=-"
        ]
        + ["-f", "null", "-"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [float(line.split("=")[1]) for line in log.splitlines() if "YAVG" in line]


@pytest.mark.parametrize("direction", ["in", "out"])
def test_zoom_moves_on_every_frame_instead_of_in_steps(tmp_path, direction):
    picture = tmp_path / "picture.png"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=2016x1152", "-frames:v", "1", picture)
    audio = tmp_path / "audio.mp3"
    ffmpeg("-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "12", audio)
    output = tmp_path / "video.mp4"

    render_video(
        Timeline([Shot("picture", 0, 12, direction)], [AudioSlot("sound", 12)]),
        {"picture": picture},
        {"sound": audio},
        output,
    )

    changes = changes_between_frames(output)[1:]
    assert min(changes) > 0.02


def test_zoom_never_runs_on_a_map_stage():
    segments = plan_segments(spoken_script())

    shots = build_timeline(segments, timed(segments)).shots

    assert {shot.zoom for shot in shots if shot.visual.startswith("map")} == {None}
    assert {shot.zoom for shot in shots if shot.visual.startswith("illustration")} == {"in"}


def test_zoom_leaves_a_map_stage_frame_still(rendered):
    assert difference(frame_at(rendered, 2.1), frame_at(rendered, 3.9)) < 1


def test_zoom_output_is_full_hd(rendered):
    video = next(s for s in probe(rendered)["streams"] if s["codec_type"] == "video")

    assert (video["width"], video["height"]) == (1920, 1080)


def audio_starts(timeline):
    starts, elapsed = {}, 0.0
    for slot in timeline.audio:
        starts[slot.key] = elapsed
        elapsed += slot.seconds
    return starts


def test_reveal_each_stage_starts_when_the_audio_of_its_zone_starts():
    segments = plan_segments(spoken_script())
    durations = {segment.key: 3.0 + index for index, segment in enumerate(segments)}

    timeline = build_timeline(segments, durations)

    starts = audio_starts(timeline)
    shot_starts = {shot.visual: shot.start for shot in timeline.shots}
    first_zone = {}
    for segment in segments:
        first_zone.setdefault(segment.visual, segment.key)
    map_visuals = [visual for visual in first_zone if visual.startswith("map")]
    assert len(map_visuals) == 5
    for visual in map_visuals:
        assert shot_starts[visual] == pytest.approx(starts[first_zone[visual]])


def test_reveal_stages_appear_in_order_and_end_on_the_full_map():
    visuals = beat_visuals(plan_segments(spoken_script()), "concept")

    assert visuals == [
        "map-1-concept-1",
        "map-1-concept-2",
        "map-1-concept-3",
    ]


def test_reveal_more_stages_than_sentences_still_ends_on_the_full_map():
    script = spoken_script()
    script["cycles"][0]["concept"]["narration"] = "Una sola frase."

    visuals = beat_visuals(plan_segments(script), "concept")

    assert visuals == ["map-1-concept-3"]


def test_reveal_more_sentences_than_stages_keeps_every_sentence():
    script = spoken_script()
    script["cycles"][0]["concept"]["narration"] = "Uno. Dos. Tres. Cuatro. Cinco. Seis. Siete."

    zones = [s for s in plan_segments(script) if "-concept-zone" in s.key]

    assert [zone.visual for zone in zones] == [
        "map-1-concept-1",
        "map-1-concept-2",
        "map-1-concept-3",
    ]
    assert " ".join(zone.text for zone in zones) == "Uno. Dos. Tres. Cuatro. Cinco. Seis. Siete."


def test_reveal_uses_the_stage_numbers_the_map_declares():
    script = spoken_script()
    for node, stage in zip(script["cycles"][0]["concept"]["map"]["nodes"], [2, 5, 9], strict=True):
        node["stage"] = stage

    visuals = beat_visuals(plan_segments(script), "concept")

    assert visuals[:3] == ["map-1-concept-2", "map-1-concept-5", "map-1-concept-9"]


def test_beats_show_the_visual_the_scope_names():
    segments = plan_segments(spoken_script())

    assert set(beat_visuals(segments, "anecdote")) == {"illustration-1"}
    assert set(beat_visuals(segments, "connection")) == {"illustration-1"}
    assert all(visual.startswith("map-1-concept-") for visual in beat_visuals(segments, "concept"))
    assert all(
        visual.startswith("map-1-expansion-") for visual in beat_visuals(segments, "expansion")
    )


def test_beats_of_a_real_script_read_every_word_of_the_transcript_but_the_quotes(recorded):
    script = json.loads(recorded("script_mistral_large_3"))

    spoken = " ".join(segment.text for segment in plan_segments(script))

    assert spoken.split() == " ".join(narrated_segments(script)).split()
    for cycle in script["cycles"]:
        assert cycle["concept"]["quote"] in transcript(script)


def test_beats_of_each_cycle_use_their_own_illustration(recorded):
    script = json.loads(recorded("script_mistral_large_3"))

    segments = plan_segments(script)

    assert set(beat_visuals(segments, "anecdote")) == {"illustration-1", "illustration-2"}
    assert set(beat_visuals(segments, "connection")) == {"illustration-1", "illustration-2"}


def test_beats_skip_an_empty_opener_and_an_empty_link():
    script = spoken_script()
    script["opener"] = ""
    script["cycles"][0]["expansion"]["next_link"] = ""

    texts = [segment.text for segment in plan_segments(script)]

    assert all(text.strip() for text in texts)
    assert "Sigamos." not in texts


def test_sync_paths_are_only_used_as_given(media, tmp_path):
    directory: Path = tmp_path / "with space"
    directory.mkdir()
    output = directory / "video.mp4"
    timeline = Timeline(shots=[Shot("map", 0, 1, None)], audio=[AudioSlot("second", 1)])

    render_video(timeline, {"map": media["stage"]}, media["audio"], output)

    assert output.exists()


def test_the_closing_is_the_last_segment_and_shows_its_card():
    script = spoken_script()

    assert plan_segments(script)[-1] == Segment("closing", script["closing"], "closing")


def test_the_closing_card_holds_still_without_zoom():
    segments = plan_segments(spoken_script())

    shots = build_timeline(segments, timed(segments)).shots

    assert shots[-1].visual == "closing"
    assert shots[-1].zoom is None
