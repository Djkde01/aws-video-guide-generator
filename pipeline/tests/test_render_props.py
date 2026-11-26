import json
from itertools import pairwise
from pathlib import Path

import pytest

from video_guide.maps import card_steps, map_layout, parts_of
from video_guide.render import Segment, narrated_zones, plan_segments, statement
from video_guide.render_props import FPS, render_props
from video_guide.script import shows_map

SECONDS_PER_WORD = 0.35


def timing(script):
    return {key: len(text.split()) * SECONDS_PER_WORD for key, text in narrated_zones(script)}


def visuals_of(segments):
    return {segment.visual: f"videos/v/visuals/{segment.visual}.png" for segment in segments}


@pytest.fixture
def paced(recorded):
    script = json.loads(recorded("script_cycles"))
    segments = plan_segments(script)
    return segments, timing(script), visuals_of(segments)


def test_props_frames_add_up_to_the_narration(paced):
    segments, durations, visuals = paced

    props = render_props(segments, durations, visuals, "videos/v/audio")

    # Added up zone by zone, as frames are counted from the start: sum() compensates its float
    # error, and this fixture's 231.35 seconds round to a frame either side of 6940.5.
    seconds = 0.0
    for segment in segments:
        seconds += durations[segment.key]
    total = round(seconds * FPS)
    assert props["fps"] == FPS == 30
    assert (props["width"], props["height"]) == (1920, 1080)
    assert props["durationInFrames"] == total
    assert sum(shot["frames"] for shot in props["shots"]) == total
    assert sum(slot["frames"] for slot in props["audio"]) == total
    for before, after in pairwise(props["shots"]):
        assert after["from"] == before["from"] + before["frames"]
    for before, after in pairwise(props["audio"]):
        assert after["from"] == before["from"] + before["frames"]


def test_props_audio_plays_every_zone_in_narrated_order(paced):
    segments, durations, visuals = paced

    props = render_props(segments, durations, visuals, "videos/v/audio")

    assert [slot["src"] for slot in props["audio"]] == [
        f"videos/v/audio/{segment.key}.mp3" for segment in segments
    ]


def test_props_rounds_frames_from_the_start_so_they_never_drift():
    closing = {"summary": "", "concepts": [], "cta": "Una frase para cerrar el video."}
    segments = plan_segments({"opener": "", "cycles": [], "closing": closing})
    durations = {"cta": 10 / 3}

    props = render_props(segments, durations, visuals_of(segments), "a")

    assert props["durationInFrames"] == 100


def test_props_holds_one_card_across_its_zones_and_reveals_each_part_inside_it(paced):
    segments, durations, visuals = paced

    props = render_props(segments, durations, visuals, "videos/v/audio")

    cards = [shot for shot in props["shots"] if shot["kind"] == "card"]
    assert cards
    for shot in cards:
        reveals = shot["reveals"]
        assert len(reveals) == card_steps(shot["card"])
        assert reveals[0] == 0
        assert reveals == sorted(reveals)
        assert all(0 <= at < shot["frames"] for at in reveals)
    for before, after in pairwise(props["shots"]):
        if before["kind"] == after["kind"] == "card":
            assert before["card"] != after["card"]


def test_props_draw_scenes_and_maps_in_video_with_no_stored_image(paced):
    segments, durations, visuals = paced

    props = render_props(segments, durations, visuals, "videos/v/audio")

    kinds = {shot["kind"] for shot in props["shots"]}
    assert kinds == {"card", "scene", "map"}


def test_props_draw_each_recorded_map_as_one_shot_of_its_data_and_graph_layout(recorded):
    script = json.loads(recorded("script_cycles"))
    segments = plan_segments(script)

    props = render_props(segments, timing(script), visuals_of(segments), "a")

    maps = [shot for shot in props["shots"] if shot["kind"] == "map"]
    concepts = [cycle["concept"] for cycle in script["cycles"] if shows_map(cycle["concept"])]
    assert len(maps) == len(concepts) == 3
    for shot, concept in zip(maps, concepts, strict=True):
        visual, caption = concept["map"], concept["quote"]
        assert (shot["map"], shot["caption"]) == (visual, caption)
        if visual["kind"] == "graph":
            assert shot["layout"] == map_layout(visual, caption)
        else:
            assert shot["layout"] is None
        assert len(shot["reveals"]) == len(parts_of(visual))
        assert all(0 <= at < shot["frames"] for at in shot["reveals"])
        marks = [mark["at"] for mark in shot["highlights"]]
        assert all(max(shot["reveals"]) < at < shot["frames"] for at in marks)


def map_segment(stage, highlight=None, number=1):
    visual = {
        "kind": "graph",
        "nodes": [
            {"id": "a", "label": "Uno", "stage": 1, "anchor": "Uno"},
            {"id": "b", "label": "Dos", "stage": 2, "anchor": "Dos"},
            {"id": "c", "label": "Tres", "stage": 2, "anchor": "Tres"},
        ],
        "edges": [{"source": "a", "target": "b"}],
        "columns": [],
        "rows": [],
    }
    shown = stage if highlight is None else f"h{highlight}"
    key = f"c1-concept-zone{number}"
    return Segment(key, "Texto.", f"map-1-concept-{shown}", map=(visual, "Cita", stage, highlight))


def test_props_reveal_each_map_part_at_the_zone_of_its_stage_then_mark_parts_in_turn():
    segments = [map_segment(1, number=1), map_segment(2, number=2),
                map_segment(2, 0, number=3), map_segment(2, 2, number=4)]  # fmt: skip
    durations = {segment.key: 1.0 for segment in segments}

    props = render_props(segments, durations, {}, "a")

    [shot] = props["shots"]
    assert (shot["kind"], shot["from"], shot["frames"]) == ("map", 0, 120)
    assert shot["reveals"] == [0, 30, 30]
    assert shot["highlights"] == [{"at": 60, "part": 0}, {"at": 90, "part": 2}]


def test_props_show_every_part_a_skipped_stage_holds_from_the_zone_that_passes_it():
    segments = [map_segment(2, number=1)]

    props = render_props(segments, {"c1-concept-zone1": 2.0}, {}, "a")

    assert (props["shots"][0]["reveals"], props["shots"][0]["highlights"]) == ([0, 0, 0], [])


def test_props_reveals_parts_that_share_a_zone_one_after_another():
    card = {
        "template": "hierarchy",
        "title": "Plan",
        "subtitle": "",
        "text": "Antes de escribir código.",
        "bullets": ["Criterios", "Tareas"],
        "sections": [],
        "numbers": [],
        "source": "",
    }
    segments = [
        Segment("c1-situation-zone1", "Una escena.", "illustration-1", True),
        Segment("c1-concept-zone1", "Uno dos tres.", "card-1-concept-2", card=(card, 2)),
        Segment("cta", "Fin.", "cta", card=(statement("Fin."), 0)),
    ]
    durations = {segment.key: 2.0 for segment in segments}

    props = render_props(segments, durations, visuals_of(segments), "a")

    shot = props["shots"][1]
    # One zone shows the whole card, so its three parts follow each other from its start.
    assert (shot["kind"], shot["card"], shot["reveals"]) == ("card", card, [0, 9, 18])


def test_props_reveals_each_part_at_the_zone_that_first_shows_it():
    card = {
        "template": "sections",
        "title": "Plan",
        "subtitle": "",
        "text": "",
        "bullets": [],
        "sections": [{"heading": "Uno", "text": "a"}, {"heading": "Dos", "text": "b"}],
        "numbers": [],
        "source": "",
    }
    segments = [
        Segment("c1-concept-zone1", "Uno.", "card-1-concept-0", card=(card, 0)),
        Segment("c1-concept-zone2", "Dos.", "card-1-concept-1", card=(card, 1)),
    ]

    props = render_props(segments, {"c1-concept-zone1": 3.0, "c1-concept-zone2": 2.0}, {}, "a")

    assert [shot["reveals"] for shot in props["shots"]] == [[0, 90]]


def test_props_give_every_zone_at_least_one_frame():
    segments = [
        Segment("c1-situation-zone1", "Uno.", "illustration-1", True),
        Segment("c2-situation-zone1", "Dos.", "illustration-2", True),
        Segment("cta", "Fin.", "cta", card=(statement("Fin."), 0)),
    ]
    durations = {"c1-situation-zone1": 2.0, "c2-situation-zone1": 0.01, "cta": 2.0}

    props = render_props(segments, durations, visuals_of(segments), "a")

    assert all(slot["frames"] >= 1 for slot in props["audio"])
    assert all(shot["frames"] >= 1 for shot in props["shots"])
    assert all(at >= 0 for shot in props["shots"] for at in shot.get("reveals", []))


def test_the_video_fixture_matches_the_pipeline_card_steps():
    """video/ tests run against this fixture, so it must keep the pipeline's contract."""
    fixture = Path(__file__).parents[2] / "video" / "fixtures" / "anecdote.props.json"
    props = json.loads(fixture.read_text())

    for shot in props["shots"]:
        if shot["kind"] == "card":
            assert len(shot["reveals"]) == card_steps(shot["card"])
    assert sum(shot["frames"] for shot in props["shots"]) == props["durationInFrames"]


def test_the_video_maps_fixture_is_what_the_pipeline_plans_for_a_recorded_cycle(recorded):
    """video/ draws its map stills from this fixture: cycles 1 and 2 of script_cycles."""
    fixture = Path(__file__).parents[2] / "video" / "fixtures" / "maps.props.json"
    script = json.loads(recorded("script_cycles"))
    segments = [s for s in plan_segments(script) if s.map and s.key[:3] in ("c1-", "c2-")]

    planned = render_props(segments, timing(script), {}, "videos/v/audio")

    def without_layout(props):
        return [{**shot, "layout": shot["layout"] is not None} for shot in props["shots"]]

    stored = json.loads(fixture.read_text())
    assert without_layout(stored) == without_layout(planned)
    assert stored["audio"] == planned["audio"]


def anchored_script():
    """One cycle whose concept steps and summary concepts are named mid-sentence by anchors."""
    nodes = [
        {"id": "a", "label": "Entrevista", "stage": 1, "anchor": "una entrevista"},
        {"id": "b", "label": "Prueba", "stage": 2, "anchor": "una prueba que falla"},
        {"id": "c", "label": "Commit", "stage": 3, "anchor": "el commit"},
    ]
    visual = {"kind": "steps", "nodes": nodes, "edges": [], "columns": [], "rows": []}
    concept = (
        "Todo empieza con una entrevista corta. Después escribimos una prueba que falla, "
        "y solo al final hacemos el commit."
    )
    situation = {"narration": "Abres el documento del cliente.", "scene": None}
    cycle = {
        "situation": situation,
        "concept": {"name": "Ciclo", "narration": concept, "point": "", "map": visual, "quote": ""},
        "consequence": {"narration": "Pero tarda.", "statement": "Tarda"},
    }
    summary = "Hoy revisamos el plan. Primero miramos el ciclo con cuidado. Después la prueba."
    closing = {"summary": summary, "concepts": ["el ciclo", "la prueba"], "cta": "Fin."}
    return {"opener": "", "terms": [], "cycles": [cycle], "closing": closing}


def anchor_frames(segments, durations, beat):
    """The frame each zone of a beat starts at, keyed by its text."""
    frames, seconds = {}, 0.0
    for segment in segments:
        if segment.key.startswith((f"c1-{beat}-", f"{beat}-")):
            frames[segment.text] = round(seconds * FPS)
        seconds += durations[segment.key]
    return frames


def test_props_reveal_each_part_on_the_frame_its_anchor_zone_starts():
    # AC-anchor-reveal: a row, node or bullet appears with the clause that names it, never in an
    # earlier one.
    script = anchored_script()
    segments = plan_segments(script)
    durations = timing(script)

    props = render_props(segments, durations, visuals_of(segments), "a")

    concept = anchor_frames(segments, durations, "concept")
    steps = next(shot for shot in props["shots"] if shot["kind"] == "map")
    named = [
        "Todo empieza con una entrevista corta.",
        "Después escribimos una prueba que falla,",
        "y solo al final hacemos el commit.",
    ]
    assert [steps["from"] + at for at in steps["reveals"]] == [concept[text] for text in named]
    summary = anchor_frames(segments, durations, "summary")
    [bullets] = [
        shot for shot in props["shots"] if shot["kind"] == "card" and shot["card"]["bullets"]
    ]
    first, then = "Primero miramos el ciclo con cuidado.", "Después la prueba."
    assert [bullets["from"] + at for at in bullets["reveals"][1:]] == [
        summary[first],
        summary[then],
    ]
    assert bullets["reveals"][0] == 0
