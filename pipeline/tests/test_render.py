import json
import re
import subprocess
from itertools import groupby, pairwise
from pathlib import Path

import pytest

from video_guide.render import (
    AudioSlot,
    RenderError,
    Segment,
    Shot,
    Timeline,
    build_timeline,
    line_panels,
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
        "anecdote": {
            "narration": "Una historia corta.",
            "lines": ["Ana y su escritorio"],
            "image_prompts": ["A desk"],
        },
        "concept": {
            # Sentences too long to share a zone, so each one reveals a stage.
            "narration": (
                "Primero leemos el documento completo con calma para entender bien qué pide "
                "el cliente. Luego probamos cada idea con un ejemplo pequeño antes de escribir "
                "una sola línea. Al final medimos el resultado y decidimos juntos si el cambio "
                "vale la pena."
            ),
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
        "connection": {
            "narration": "Volvamos a la historia.",
            "lines": ["De vuelta con Ana"],
            "image_prompts": ["Ana at her desk, smiling"],
            "anecdote_callback": "the desk",
        },
        "expansion": {
            "narration": (
                "Esto se extiende a todo el equipo cuando cada persona repite el mismo ciclo. "
                "Y se repite en cada entrega, hasta que el hábito queda firme en el grupo."
            ),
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
    shown = {shot.visual for shot in timeline.shots} | {shot.overlay for shot in timeline.shots}
    visuals = {visual: tmp_path / f"v{i}.png" for i, visual in enumerate(shown)}
    audio = {slot.key: tmp_path / f"a{i}.mp3" for i, slot in enumerate(timeline.audio)}
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda args, **_: calls.append(args))

    render_video(timeline, visuals, audio, tmp_path / "video.mp4")

    assert calls
    assert not any("HOSTILE" in argument for call in calls for argument in call)


def changes_picture(before, after):
    return (before.visual, before.framing) != (after.visual, after.framing)


@pytest.mark.parametrize("seconds", [1.0, 30.0, 300.0])
def test_framing_every_cut_changes_the_picture_for_any_narration_length(seconds):
    segments = plan_segments(spoken_script())

    shots = build_timeline(segments, timed(segments, seconds)).shots

    assert len(shots) > 1
    assert all(changes_picture(before, after) for before, after in pairwise(shots))


def test_hold_a_short_image_ends_with_its_narration():
    segments = [Segment("c1-anecdote", "Corta.", "illustration-1", True)]

    timeline = build_timeline(segments, {"c1-anecdote": 12.0})

    assert timeline.shots == [Shot("illustration-1", 0, 12.0, "in")]
    assert timeline.audio == [AudioSlot("c1-anecdote", 12.0)]


def test_framing_the_opener_and_the_first_line_frame_the_first_scene_apart():
    segments = plan_segments(spoken_script())

    shots = build_timeline(segments, timed(segments, 20.0)).shots

    assert shots[0] == Shot("illustration-1-anecdote-0", 0, 20.0, "in")
    assert shots[1] == Shot("illustration-1-anecdote-0", 20.0, 20.0, "out", "lines-1-anecdote-0", 1)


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
        "map-1-concept-h0",
    ]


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
    # Each cut on an illustration reverses the zoom of the one before.
    assert {shot.zoom for shot in shots if shot.visual.startswith("illustration")} == {"in", "out"}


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


def test_reveal_short_sentences_share_a_zone_that_shows_the_full_map():
    script = spoken_script()
    script["cycles"][0]["concept"]["narration"] = "Uno. Dos. Tres. Cuatro. Cinco. Seis. Siete."

    zones = [s for s in plan_segments(script) if "-concept-zone" in s.key]

    assert [zone.visual for zone in zones] == ["map-1-concept-3"]
    assert " ".join(zone.text for zone in zones) == "Uno. Dos. Tres. Cuatro. Cinco. Seis. Siete."


def test_reveal_uses_the_stage_numbers_the_map_declares():
    script = spoken_script()
    for node, stage in zip(script["cycles"][0]["concept"]["map"]["nodes"], [2, 5, 9], strict=True):
        node["stage"] = stage

    visuals = beat_visuals(plan_segments(script), "concept")

    assert visuals[:3] == ["map-1-concept-2", "map-1-concept-5", "map-1-concept-9"]


def test_beats_show_the_visual_the_scope_names():
    segments = plan_segments(spoken_script())

    assert set(beat_visuals(segments, "anecdote")) == {"illustration-1-anecdote-0"}
    assert set(beat_visuals(segments, "connection")) == {"illustration-1-connection-0"}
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

    for beat in ("anecdote", "connection"):
        scenes = {visual.rsplit("-", 1)[0] for visual in beat_visuals(segments, beat)}
        assert scenes == {f"illustration-1-{beat}", f"illustration-2-{beat}"}


def test_scenes_a_beat_shows_a_new_illustration_every_3_zones():
    script = spoken_script()
    script["cycles"][0]["connection"]["narration"] = " ".join(
        "Esta es una oración larga que ocupa una zona entera de la narración, sin compartirla."
        for _ in range(7)
    )

    visuals = beat_visuals(plan_segments(script), "connection")

    assert visuals == [f"illustration-1-connection-{index // 3}" for index in range(7)]


def test_beats_skip_an_empty_opener_and_an_empty_link():
    script = spoken_script()
    script["opener"] = ""
    script["cycles"][0]["expansion"]["next_link"] = ""

    texts = [segment.text for segment in plan_segments(script)]

    assert all(text.strip() for text in texts)
    assert not any("Sigamos." in text for text in texts)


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


# The slowest rate demo-run-4 measured, over its 10 segments: 0.373 seconds per word.
SECONDS_PER_WORD = 0.375


def real_timing(segments):
    return {segment.key: len(segment.text.split()) * SECONDS_PER_WORD for segment in segments}


def test_pacing_no_visual_holds_longer_than_10_seconds_in_a_real_script(recorded):
    script = json.loads(recorded("script_paced"))
    segments = plan_segments(script)

    shots = build_timeline(segments, real_timing(segments)).shots

    assert max(shot.seconds for shot in shots) <= 10
    assert sum(shot.seconds for shot in shots) > 200
    assert all(changes_picture(before, after) for before, after in pairwise(shots))
    scenes = [shot for shot in shots if shot.visual.startswith("illustration-")]
    longest = max(
        sum(shot.seconds for shot in group)
        for _, group in groupby(scenes, key=lambda shot: shot.visual)
    )
    assert longest <= 30


def test_pacing_a_long_beat_reads_in_zones_of_one_reveal_each():
    script = spoken_script()
    script["cycles"][0]["anecdote"]["narration"] = " ".join(["Una frase de cinco palabras."] * 12)
    script["cycles"][0]["anecdote"]["lines"] = [f"Línea {index}" for index in range(1, 4)]

    zones = [s for s in plan_segments(script) if s.key.startswith("c1-anecdote-")]

    assert [zone.overlay for zone in zones] == [f"lines-1-anecdote-{index}" for index in range(3)]
    assert all(len(zone.text.split()) <= 24 for zone in zones)


def test_lines_appear_in_order_and_end_on_the_last_line():
    script = spoken_script()
    script["cycles"][0]["connection"]["narration"] = "Uno. Dos. " + "Tres cuatro. " * 20
    script["cycles"][0]["connection"]["lines"] = ["a", "b", "c", "d", "e", "f"]

    overlays = [s.overlay for s in plan_segments(script) if s.key.startswith("c1-connection")]

    assert overlays == ["lines-1-connection-g0", "lines-1-connection-g1"]


def test_pacing_a_map_beat_highlights_its_parts_once_its_stages_run_out():
    script = spoken_script()
    script["cycles"][0]["concept"]["narration"] = " ".join(
        ["Una frase de veinte palabras " * 4 + "."] * 5
    )

    visuals = beat_visuals(plan_segments(script), "concept")

    assert visuals == [
        "map-1-concept-1",
        "map-1-concept-2",
        "map-1-concept-3",
        "map-1-concept-h0",
        "map-1-concept-h1",
    ]


def test_pacing_the_link_is_read_in_the_zones_of_its_expansion():
    segments = plan_segments(spoken_script())

    expansion = [s for s in segments if s.key.startswith("c1-expansion")]

    assert expansion[-1].text.endswith("Sigamos.")
    assert all(segment.key.startswith("c1-expansion-zone") for segment in expansion)


def test_framing_each_line_change_on_one_illustration_cuts_to_a_new_framing():
    segments = [
        Segment("a1", "Uno.", "illustration-1", True, "lines-1-anecdote-0"),
        Segment("a2", "Dos.", "illustration-1", True, "lines-1-anecdote-1"),
        Segment("a3", "Tres.", "illustration-1", True, "lines-1-anecdote-1"),
        Segment("a4", "Cuatro.", "illustration-1", True, "lines-1-anecdote-2"),
        Segment("a5", "Cinco.", "illustration-1", True, "lines-1-anecdote-3"),
    ]

    shots = build_timeline(segments, {"a1": 4.0, "a2": 3.0, "a3": 3.0, "a4": 2.0, "a5": 1.0}).shots

    assert shots == [
        Shot("illustration-1", 0, 4.0, "in", "lines-1-anecdote-0", 0),
        Shot("illustration-1", 4.0, 6.0, "out", "lines-1-anecdote-1", 1),
        Shot("illustration-1", 10.0, 2.0, "in", "lines-1-anecdote-2", 2),
        Shot("illustration-1", 12.0, 1.0, "out", "lines-1-anecdote-3", 0),
    ]


def test_lines_panel_is_drawn_over_the_zooming_illustration(media, tmp_path):
    panel = tmp_path / "panel.png"
    ffmpeg("-f", "lavfi", "-i", "color=c=black@1.0:s=400x200,format=rgba", "-frames:v", 1, panel)
    plain, covered = tmp_path / "plain.mp4", tmp_path / "covered.mp4"
    audio = {"first": media["audio"]["first"]}
    visuals = {"picture": media["illustration"], "panel": panel}

    render_video(
        Timeline([Shot("picture", 0, 2, "in")], [AudioSlot("first", 2)]), visuals, audio, plain
    )
    render_video(
        Timeline([Shot("picture", 0, 2, "in", "panel")], [AudioSlot("first", 2)]),
        visuals,
        audio,
        covered,
    )

    assert difference(frame_at(plain, 1), frame_at(covered, 1)) > 1
    assert probe(covered)["format"]["duration"] == probe(plain)["format"]["duration"]


@pytest.mark.parametrize("framing", [1, 2])
def test_framing_a_new_framing_shows_a_visibly_different_picture(media, tmp_path, framing):
    wide, close = tmp_path / "wide.mp4", tmp_path / "close.mp4"
    audio = {"first": media["audio"]["first"]}
    visuals = {"picture": media["illustration"]}

    for output, chosen in ((wide, 0), (close, framing)):
        render_video(
            Timeline([Shot("picture", 0, 2, "in", None, chosen)], [AudioSlot("first", 2)]),
            visuals,
            audio,
            output,
        )

    assert difference(frame_at(wide, 0), frame_at(close, 0)) > 5


def test_lines_are_marked_in_turn_once_a_long_beat_runs_out_of_them():
    script = spoken_script()
    script["cycles"][0]["anecdote"]["narration"] = " ".join(
        ["Una frase de unas quince palabras que no comparte zona con ninguna otra frase."] * 5
    )
    script["cycles"][0]["anecdote"]["lines"] = ["Uno", "Dos"]

    overlays = [s.overlay for s in plan_segments(script) if s.key.startswith("c1-anecdote")]

    assert overlays == [
        "lines-1-anecdote-0",
        "lines-1-anecdote-1",
        "lines-1-anecdote-r0",
        "lines-1-anecdote-r1",
        "lines-1-anecdote-r0",
    ]


LONG_SENTENCE = "Una frase de unas quince palabras que no comparte zona con ninguna otra frase."


@pytest.mark.parametrize("zone_count", range(1, 9))
@pytest.mark.parametrize("line_count", range(1, 15))
def test_lines_every_line_appears_in_order_for_any_count(zone_count, line_count):
    lines = [f"Línea {index}" for index in range(line_count)]
    text = " ".join([LONG_SENTENCE] * zone_count)

    panels = line_panels(1, "anecdote", text, lines)

    assert len(panels) == zone_count
    shown = [list(range(spec["first"], spec["shown"] + 1)) for _, spec in panels]
    assert set().union(*shown) == set(range(line_count))
    newest = [max(visible) for visible in shown[: min(zone_count, line_count)]]
    assert newest == sorted(newest)
    assert len({key for key, _ in panels[:line_count]}) == min(zone_count, line_count)


def test_lines_a_beat_with_more_lines_than_zones_shows_them_in_groups():
    text = " ".join([LONG_SENTENCE] * 2)

    panels = line_panels(1, "anecdote", text, ["a", "b", "c", "d", "e"])

    assert [spec for _, spec in panels] == [
        {"first": 0, "last": 2, "shown": 1},
        {"first": 2, "last": 5, "shown": 4},
    ]
