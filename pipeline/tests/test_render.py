import json
import re
import subprocess
from itertools import pairwise
from pathlib import Path

import pytest

from video_guide.render import (
    AudioSlot,
    RenderError,
    Segment,
    Shot,
    Timeline,
    build_timeline,
    narrated_zones,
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
        "anecdote": {"moments": [moment("Una historia corta.", None, "A desk")]},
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
                    {"id": "a", "label": "A", "stage": 1, "anchor": "Primero leemos"},
                    {"id": "b", "label": "B", "stage": 2, "anchor": "Luego probamos"},
                    {"id": "c", "label": "C", "stage": 3, "anchor": "Al final medimos"},
                ],
                "edges": [],
                "columns": [],
                "rows": [],
            },
        },
        "connection": {
            "moments": [moment("Volvamos a la historia.", None, "Ana at her desk, smiling")],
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
                    {"id": "a", "label": "A", "stage": 1, "anchor": "Esto se extiende"},
                    {"id": "b", "label": "B", "stage": 2, "anchor": "Y se repite"},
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


def card(template, **fields):
    """A card with every field the schema requires, and only these filled."""
    empty = {"title": "", "subtitle": "", "text": "", "source": ""}
    lists = {"bullets": [], "anchors": [], "sections": [], "numbers": []}
    return {"template": template, **empty, **lists, **fields}


def moment(narration, shown_card, image_prompt="A scene"):
    """A moment as the script step stores it: a card moment, or a scene one with no card."""
    return {"narration": narration, "card": shown_card, "image_prompt": image_prompt}


def plan(script):
    return plan_segments(script)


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
    segments = plan(spoken_script())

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

    segments = plan(script)

    assert "tests come first" not in [segment.text for segment in segments]
    assert not [segment.key for segment in segments if "quote" in segment.key]
    assert "tests come first" in transcript(script).split("\n\n")


def test_sync_the_arguments_never_hold_model_text(monkeypatch, tmp_path):
    hostile = "HOSTILE'; rm -rf / #"
    script = spoken_script()
    script["opener"] = hostile
    script["cycles"][0]["anecdote"]["moments"][0]["narration"] = hostile
    script["cycles"][0]["concept"]["narration"] = hostile
    script["cycles"][0]["concept"]["quote"] = hostile
    script["cycles"][0]["concept"]["map"]["nodes"][0]["label"] = hostile
    script["cycles"][0]["connection"]["moments"][0]["narration"] = hostile
    script["cycles"][0]["expansion"]["narration"] = hostile
    script["cycles"][0]["expansion"]["next_link"] = hostile
    segments = plan(script)
    timeline = build_timeline(segments, timed(segments))
    shown = {shot.visual for shot in timeline.shots}
    visuals = {visual: tmp_path / f"v{i}.png" for i, visual in enumerate(shown)}
    audio = {slot.key: tmp_path / f"a{i}.mp3" for i, slot in enumerate(timeline.audio)}
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda args, **_: calls.append(args))

    render_video(timeline, visuals, audio, tmp_path / "video.mp4")

    assert calls
    assert not any("HOSTILE" in argument for call in calls for argument in call)


@pytest.mark.parametrize("seconds", [1.0, 30.0, 300.0])
def test_cards_every_cut_changes_the_picture_for_any_narration_length(seconds):
    segments = plan(spoken_script())

    shots = build_timeline(segments, timed(segments, seconds)).shots

    assert len(shots) > 1
    assert all(before.visual != after.visual for before, after in pairwise(shots))


def test_hold_a_short_image_ends_with_its_narration():
    segments = [Segment("c1-anecdote", "Corta.", "illustration-1", True)]

    timeline = build_timeline(segments, {"c1-anecdote": 12.0})

    assert timeline.shots == [Shot("illustration-1", 0, 12.0, "in")]
    assert timeline.audio == [AudioSlot("c1-anecdote", 12.0)]


def test_cards_the_opener_shows_on_its_own_card_before_the_first_scene():
    segments = plan(spoken_script())

    shots = build_timeline(segments, timed(segments, 20.0)).shots

    assert shots[0] == Shot("opener", 0, 20.0, None)
    assert shots[1] == Shot("illustration-1-anecdote-0", 20.0, 20.0, "in")


def test_a_table_reveals_its_row_stages_as_the_narration_goes():
    script = spoken_script()
    script["cycles"][0]["concept"]["map"] = {
        "kind": "table",
        "nodes": [],
        "edges": [],
        "columns": ["Uno", "Dos"],
        "rows": [
            {"cells": ["a", "b"], "stage": 1, "anchor": "Primero leemos"},
            {"cells": ["c", "d"], "stage": 2, "anchor": "Luego probamos"},
        ],
    }

    assert beat_visuals(plan(script), "concept") == [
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
    segments = plan(spoken_script())

    shots = build_timeline(segments, timed(segments)).shots

    assert {shot.zoom for shot in shots if shot.visual.startswith("map")} == {None}
    assert {shot.zoom for shot in shots if shot.visual.startswith("illustration")} == {"in"}
    assert {shot.zoom for shot in shots if shot.visual.startswith(("card", "opener"))} == {None}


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
    segments = plan(spoken_script())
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
    visuals = beat_visuals(plan(spoken_script()), "concept")

    assert visuals == [
        "map-1-concept-1",
        "map-1-concept-2",
        "map-1-concept-3",
    ]


def test_reveal_more_stages_than_sentences_still_ends_on_the_full_map():
    script = spoken_script()
    script["cycles"][0]["concept"]["narration"] = "Una sola frase."

    visuals = beat_visuals(plan(script), "concept")

    assert visuals == ["map-1-concept-3"]


def test_reveal_short_sentences_share_a_zone_that_shows_the_full_map():
    script = spoken_script()
    script["cycles"][0]["concept"]["narration"] = "Uno. Dos. Tres. Cuatro. Cinco. Seis. Siete."

    zones = [s for s in plan(script) if "-concept-zone" in s.key]

    assert [zone.visual for zone in zones] == ["map-1-concept-3"]
    assert " ".join(zone.text for zone in zones) == "Uno. Dos. Tres. Cuatro. Cinco. Seis. Siete."


def test_reveal_uses_the_stage_numbers_the_map_declares():
    script = spoken_script()
    for node, stage in zip(script["cycles"][0]["concept"]["map"]["nodes"], [2, 5, 9], strict=True):
        node["stage"] = stage

    visuals = beat_visuals(plan(script), "concept")

    assert visuals[:3] == ["map-1-concept-2", "map-1-concept-5", "map-1-concept-9"]


def test_beats_show_the_visual_the_scope_names():
    segments = plan(spoken_script())

    assert set(beat_visuals(segments, "anecdote")) == {"illustration-1-anecdote-0"}
    assert set(beat_visuals(segments, "connection")) == {"illustration-1-connection-0"}
    assert all(visual.startswith("map-1-concept-") for visual in beat_visuals(segments, "concept"))
    assert all(
        visual.startswith("map-1-expansion-") for visual in beat_visuals(segments, "expansion")
    )


def test_beats_of_a_real_script_read_every_word_of_the_transcript_but_the_quotes(recorded):
    script = json.loads(recorded("script_mistral_large_3"))

    spoken = " ".join(segment.text for segment in plan(script))

    assert spoken.split() == " ".join(narrated_segments(script)).split()
    for cycle in script["cycles"]:
        assert cycle["concept"]["quote"] in transcript(script)


def test_beats_of_each_cycle_use_their_own_illustration(recorded):
    script = json.loads(recorded("script_mistral_large_3"))

    segments = plan(script)

    for beat in ("anecdote", "connection"):
        visuals = beat_visuals(segments, beat)
        scenes = {visual.rsplit("-", 1)[0] for visual in visuals if visual.startswith("illus")}
        assert scenes == {f"illustration-1-{beat}", f"illustration-2-{beat}"}


def test_beats_skip_an_empty_opener_and_an_empty_link():
    script = spoken_script()
    script["opener"] = ""
    script["cycles"][0]["expansion"]["next_link"] = ""

    texts = [segment.text for segment in plan(script)]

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

    closing = plan(script)[-1]

    assert (closing.key, closing.text, closing.visual) == ("closing", script["closing"], "closing")


def test_the_closing_card_holds_still_without_zoom():
    segments = plan(spoken_script())

    shots = build_timeline(segments, timed(segments)).shots

    assert shots[-1].visual == "closing"
    assert shots[-1].zoom is None


# The slowest rate demo-run-4 measured, over its 10 segments: 0.373 seconds per word.
SECONDS_PER_WORD = 0.375


def real_timing(script):
    return {key: len(text.split()) * SECONDS_PER_WORD for key, text in narrated_zones(script)}


def test_pacing_a_map_beat_highlights_its_parts_once_its_stages_run_out():
    script = spoken_script()
    starts = ["Primero leemos", "Luego probamos", "Al final medimos", "Y", "Y"]
    script["cycles"][0]["concept"]["narration"] = " ".join(
        f"{start} {'una frase de quince palabras ' * 2}." for start in starts
    )

    visuals = beat_visuals(plan(script), "concept")

    assert visuals == [
        "map-1-concept-1",
        "map-1-concept-2",
        "map-1-concept-3",
        "map-1-concept-h0",
        "map-1-concept-h1",
    ]


def test_pacing_the_link_is_read_in_the_zones_of_its_expansion():
    segments = plan(spoken_script())

    expansion = [s for s in segments if s.key.startswith("c1-expansion")]

    assert expansion[-1].text.endswith("Sigamos.")
    assert all(segment.key.startswith("c1-expansion-zone") for segment in expansion)


LONG_SENTENCE = "Una frase de unas quince palabras que no comparte zona con ninguna otra frase."


def line_beat(*moments):
    """A script whose anecdote holds these moments, each as its zone count and its card."""
    script = spoken_script()
    script["cycles"][0]["anecdote"]["moments"] = [
        moment(" ".join([LONG_SENTENCE] * zone_count), shown_card, f"Scene {index}")
        for index, (zone_count, shown_card) in enumerate(moments)
    ]
    return script


def frames(segments, durations, beat="anecdote"):
    """Each full frame of a beat, in order, as what it shows and how long it holds.

    A frame is one moment: its scene, or its card with the parts it reveals as it is read.
    """
    result: list[list] = []
    last = None
    for segment in segments:
        if not segment.key.startswith(f"c1-{beat}-"):
            continue
        if segment.zooms:
            kind, frame = "scene", segment.visual
        else:
            kind, frame = segment.card[0]["template"], segment.visual.rsplit("-", 1)[0]
        if frame != last:
            result.append([kind, 0.0])
            last = frame
        result[-1][1] += durations[segment.key]
    return [(kind, round(seconds, 3)) for kind, seconds in result]


def recorded_like(script, seconds, beat="anecdote"):
    """Recorded-like timing, with these seconds for the zones of one beat in order."""
    durations = real_timing(script)
    keys = [key for key, _ in narrated_zones(script) if key.startswith(f"c1-{beat}-")]
    assert len(keys) == len(seconds)
    durations.update(zip(keys, seconds, strict=True))
    return durations


SECTIONS = card(
    "sections",
    title="Tres partes",
    sections=[{"heading": f"Parte {index}", "text": "Una idea"} for index in range(3)],
)
VARIED = [
    card("statement", text="Ana abre el documento"),
    # Both bullets are named as the moment starts, so they add no zone.
    card("hierarchy", title="Tres dudas", bullets=["Una", "Dos"], anchors=["Una frase"] * 2),
    card("number", numbers=[{"value": "50", "label": "páginas"}]),
    card("quote", text="Tests come first", source="La guía"),
    card("comparison", numbers=[{"value": "1", "label": "a"}, {"value": "5", "label": "b"}]),
    SECTIONS,
]


def test_rhythm_each_moment_is_one_frame_held_for_its_recorded_audio():
    script = line_beat((1, None), (2, VARIED[0]), (1, VARIED[1]), (2, None), (1, VARIED[2]))
    seconds = [7.4, 4.1, 4.6, 8.2, 3.9, 4.4, 9.1]
    durations = recorded_like(script, seconds)

    shown = frames(plan_segments(script), durations)

    assert shown == [
        ("scene", 7.4),
        ("statement", 8.7),
        ("hierarchy", 8.2),
        ("scene", 8.3),
        ("number", 9.1),
    ]


def test_rhythm_a_scene_shows_on_the_first_moment_and_every_3rd_after():
    script = line_beat(*[(1, shown_card) for shown_card in VARIED], (1, VARIED[0]))
    durations = recorded_like(script, [8.0] * 7)

    shown = frames(plan_segments(script), durations)

    assert [kind for kind, _ in shown] == [
        "scene",
        "hierarchy",
        "number",
        "scene",
        "comparison",
        "sections",
        "scene",
    ]


def test_rhythm_a_moment_without_its_card_shows_its_own_scene():
    script = line_beat((1, None), (1, VARIED[0]), (1, None), (1, None), (1, VARIED[1]))
    durations = recorded_like(script, [8.0] * 5)

    beat = [s for s in plan_segments(script) if s.key.startswith("c1-anecdote-")]

    assert [s.visual for s in beat] == [
        "illustration-1-anecdote-0",
        "card-1-anecdote-1-0",
        "illustration-1-anecdote-2",
        "illustration-1-anecdote-3",
        "card-1-anecdote-4-2",
    ]
    assert len(build_timeline(beat, durations).shots) == 5


def test_rhythm_scenes_zoom_and_cards_hold_still():
    script = line_beat((2, None), (2, VARIED[0]))
    durations = recorded_like(script, [4.0] * 4)

    beat = [s for s in plan_segments(script) if s.key.startswith("c1-anecdote-")]
    shots = build_timeline(beat, durations).shots

    assert [(shot.visual, shot.seconds, shot.zoom) for shot in shots] == [
        ("illustration-1-anecdote-0", 8.0, "in"),
        ("card-1-anecdote-1-0", 8.0, None),
    ]


@pytest.mark.parametrize(
    "shown_card, steps",
    [
        # Bullets follow their anchors: one opens the moment, the other its second zone.
        (
            card(
                "hierarchy",
                title="Tres dudas",
                bullets=["Una", "Dos"],
                anchors=["Una frase", "una frase que no se lee"],
            ),
            [1, 2],
        ),
        (SECTIONS, [0, 2]),
        (VARIED[4], [0, 1]),
        (VARIED[0], [0, 0]),
    ],
    ids=["hierarchy", "sections", "comparison", "statement"],
)
def test_rhythm_parts_of_a_card_reveal_across_the_zones_of_its_moment(shown_card, steps):
    # A moment of over 20 words reads in two zones.
    script = line_beat((1, None), (2, shown_card))
    durations = recorded_like(script, [8.0, 4.0, 4.5])

    segments = plan_segments(script)

    revealed = [s.card[1] for s in segments if s.card and s.key.startswith("c1-anecdote-")]
    assert revealed == steps
    assert [kind for kind, _ in frames(segments, durations)] == ["scene", shown_card["template"]]


def test_rhythm_the_opener_and_the_closing_are_statement_cards():
    segments = plan(spoken_script())

    for segment, text in [(segments[0], "Este es el primer video."), (segments[-1], "¿Qué")]:
        shown, step = segment.card
        assert shown["template"] == "statement"
        assert shown["text"].startswith(text)
        assert step == 0
        assert not segment.zooms


def test_rhythm_a_real_script_changes_its_frame_with_each_moment(recorded):
    script = json.loads(recorded("script_paced"))
    durations = real_timing(script)

    segments = plan_segments(script)

    for beat in ("anecdote", "connection"):
        moments = script["cycles"][0][beat]["moments"]
        shown = frames(segments, durations, beat)
        assert len(shown) == len(moments)
        assert [kind == "scene" for kind, _ in shown][::3] == [True] * len(shown[::3])
        for (_, held), spoken in zip(shown, moments, strict=True):
            assert held == pytest.approx(len(spoken["narration"].split()) * SECONDS_PER_WORD)
    shots = build_timeline(segments, durations).shots
    assert all(before.visual != after.visual for before, after in pairwise(shots))


def test_follow_each_moment_shows_its_own_visual_while_its_narration_plays(recorded):
    script = json.loads(recorded("script_paced"))

    segments = plan_segments(script)

    for number, cycle in enumerate(script["cycles"], start=1):
        for beat in ("anecdote", "connection"):
            beat_segments = [s for s in segments if s.key.startswith(f"c{number}-{beat}-")]
            read = iter(beat_segments)
            for index, spoken in enumerate(cycle[beat]["moments"]):
                heard = []
                while " ".join(heard) != spoken["narration"]:
                    segment = next(read)
                    heard.append(segment.text)
                    if index % 3:
                        assert segment.visual.startswith(f"card-{number}-{beat}-{index}-")
                        assert segment.card[0] == spoken["card"]
                    else:
                        assert segment.visual == f"illustration-{number}-{beat}-{index}"
            assert next(read, None) is None


def test_follow_a_beat_reads_every_word_of_its_moments_in_order(recorded):
    script = json.loads(recorded("script_paced"))

    spoken = " ".join(s.text for s in plan_segments(script) if s.key.startswith("c1-anecdote-"))

    assert spoken == " ".join(m["narration"] for m in script["cycles"][0]["anecdote"]["moments"])


ANCHORED_CONCEPT = (
    "Todo empieza con una entrevista corta. Después escribimos una prueba que falla, "
    "y solo al final hacemos el commit."
)


def anchored_script(stages=(1, 2, 3)):
    """A concept map whose nodes are named mid-sentence, each by its anchor."""
    script = spoken_script()
    concept = script["cycles"][0]["concept"]
    concept["narration"] = ANCHORED_CONCEPT
    anchors = ["una entrevista", "una prueba que falla", "el commit"]
    for node, stage, anchor in zip(concept["map"]["nodes"], stages, anchors, strict=True):
        node.update(stage=stage, anchor=anchor)
    return script


def test_anchor_each_map_stage_starts_at_the_zone_its_anchor_opens():
    # AC-anchor-reveal: a node shows with the clause that names it, never in an earlier one.
    zones = [s for s in plan(anchored_script()) if s.key.startswith("c1-concept-")]

    assert [(s.text, s.map[2]) for s in zones] == [
        ("Todo empieza con una entrevista corta.", 1),
        ("Después escribimos una prueba que falla,", 2),
        ("y solo al final hacemos el commit.", 3),
    ]


def test_anchor_a_stage_shared_by_two_nodes_shows_once_both_are_named():
    zones = [s for s in plan(anchored_script((1, 2, 2))) if s.key.startswith("c1-concept-")]

    assert [s.map[2] for s in zones] == [1, 1, 2]


def test_anchor_each_card_bullet_shows_from_the_zone_its_anchor_opens():
    narration = (
        "Hoy revisamos el plan. Primero miramos los criterios con cuidado. "
        "Después escribimos las tareas."
    )
    bullets = card("hierarchy", title="Plan", bullets=["Criterios", "Tareas"])
    bullets["anchors"] = ["los criterios", "las tareas"]
    script = spoken_script()
    script["cycles"][0]["anecdote"]["moments"] = [
        moment(LONG_SENTENCE, None),
        moment(narration, bullets),
    ]

    zones = [s for s in plan(script) if s.key.startswith("c1-anecdote-") and s.card]

    assert [(s.text, s.card[1]) for s in zones] == [
        ("Hoy revisamos el plan.", 0),
        ("Primero miramos los criterios con cuidado.", 1),
        ("Después escribimos las tareas.", 2),
    ]


def test_zones_of_the_names_run_never_cut_a_clause(recorded):
    # The owner heard "Ella intenta correr [pause] pruebas manualmente" at 0:35 of the run of
    # 2026-11-19: a card anchor opened a zone mid-clause, and each zone is its own audio.
    script = json.loads(recorded("script_names_run"))

    mid_clause = [
        text for _, text in narrated_zones(script) if not re.search(r"[.!?…,;:][\"'»”)]*$", text)
    ]

    assert mid_clause == []
