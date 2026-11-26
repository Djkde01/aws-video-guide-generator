import copy
import json
from itertools import pairwise
from pathlib import Path

import pytest
from test_handlers import fake_aws, video_state

from video_guide import config
from video_guide import maps as maps_module
from video_guide.handlers import steps
from video_guide.maps import MIN_TEXT_PX, card_steps, map_layout, parts_of
from video_guide.render import (
    Segment,
    chain_map,
    lay_out,
    narrated_zones,
    plan_segments,
    statement,
)
from video_guide.render_props import FPS, SHOWN_BEFORE, chunk_ranges, render_props
from video_guide.scenes import default_props
from video_guide.script import WORD_TOLERANCE, shows_map
from video_guide.stage import StageError

FIXTURES = Path(__file__).parent / "fixtures"

SECONDS_PER_WORD = 0.35


def timing(script):
    return {key: len(text.split()) * SECONDS_PER_WORD for key, text in narrated_zones(script)}


# What a situation zone shows in tests that build their own segments.
SCENE = {"protagonist": "female", "companion": "", "mood": "neutral", "panel": {}}


@pytest.fixture
def paced(recorded):
    script = json.loads(recorded("script_cycles"))
    return plan_segments(script), timing(script), lay_out(script)


def test_props_frames_add_up_to_the_narration(paced):
    segments, durations, layouts = paced

    props = render_props(segments, durations, layouts, "videos/v/audio")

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
    segments, durations, layouts = paced

    props = render_props(segments, durations, layouts, "videos/v/audio")

    assert [slot["src"] for slot in props["audio"]] == [
        f"videos/v/audio/{segment.key}.mp3" for segment in segments
    ]


def test_props_rounds_frames_from_the_start_so_they_never_drift():
    closing = {"summary": "", "concepts": [], "cta": "Una frase para cerrar el video."}
    segments = plan_segments({"opener": "", "cycles": [], "closing": closing})
    durations = {"cta": 10 / 3}

    props = render_props(segments, durations, {}, "a")

    assert props["durationInFrames"] == 100


def test_props_holds_one_card_across_its_zones_and_reveals_each_part_inside_it(paced):
    segments, durations, layouts = paced

    props = render_props(segments, durations, layouts, "videos/v/audio")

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
    segments, durations, layouts = paced

    props = render_props(segments, durations, layouts, "videos/v/audio")

    kinds = {shot["kind"] for shot in props["shots"]}
    assert kinds == {"card", "scene", "map"}


def test_props_draw_each_recorded_map_as_one_shot_of_its_data_and_graph_layout(recorded):
    script = json.loads(recorded("script_cycles"))
    segments = plan_segments(script)

    props = render_props(segments, timing(script), lay_out(script), "a")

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


MAP = {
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


def map_segment(stage, highlight=None, number=1):
    shown = stage if highlight is None else f"h{highlight}"
    key = f"c1-concept-zone{number}"
    return Segment(key, "Texto.", f"map-1-concept-{shown}", map=(MAP, "Cita", stage, highlight))


def map_layouts():
    return {"c1-concept": map_layout(MAP, "Cita")}


def test_props_reveal_each_map_part_at_the_zone_of_its_stage_then_mark_parts_in_turn():
    segments = [map_segment(1, number=1), map_segment(2, number=2),
                map_segment(2, 0, number=3), map_segment(2, 2, number=4)]  # fmt: skip
    durations = {segment.key: 1.0 for segment in segments}

    props = render_props(segments, durations, map_layouts(), "a")

    [shot] = props["shots"]
    assert (shot["kind"], shot["from"], shot["frames"]) == ("map", 0, 120)
    assert shot["reveals"] == [0, 30, 30]
    assert shot["highlights"] == [{"at": 60, "part": 0}, {"at": 90, "part": 2}]


def test_props_show_every_part_a_skipped_stage_holds_from_the_zone_that_passes_it():
    segments = [map_segment(2, number=1)]

    props = render_props(segments, {"c1-concept-zone1": 2.0}, map_layouts(), "a")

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
        Segment("c1-situation-zone1", "Una escena.", "illustration-1", True, scene=SCENE),
        Segment("c1-concept-zone1", "Uno dos tres.", "card-1-concept-2", card=(card, 2)),
        Segment("cta", "Fin.", "cta", card=(statement("Fin."), 0)),
    ]
    durations = {segment.key: 2.0 for segment in segments}

    props = render_props(segments, durations, {}, "a")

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
        Segment("c1-situation-zone1", "Uno.", "illustration-1", True, scene=SCENE),
        Segment("c2-situation-zone1", "Dos.", "illustration-2", True, scene=SCENE),
        Segment("cta", "Fin.", "cta", card=(statement("Fin."), 0)),
    ]
    durations = {"c1-situation-zone1": 2.0, "c2-situation-zone1": 0.01, "cta": 2.0}

    props = render_props(segments, durations, {}, "a")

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

    planned = render_props(segments, timing(script), lay_out(script), "videos/v/audio")

    assert json.loads(fixture.read_text()) == planned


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

    props = render_props(segments, durations, {}, "a")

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


SCRIPT_KEY, TIMING_KEY = "videos/doc1-1/script.json", "videos/doc1-1/timing.json"
LAYOUT_KEY, PROPS_KEY = "videos/doc1-1/layout.json", "videos/doc1-1/render-props.json"


@pytest.fixture
def aws(monkeypatch):
    return fake_aws(monkeypatch)


def assemble_event():
    return video_state(
        script_key=SCRIPT_KEY,
        timing_key=TIMING_KEY,
        layout_key=LAYOUT_KEY,
        audio_prefix="videos/v/audio",
    )


def stored_for_assemble(s3, script, layouts=None):
    """What Narrate and Map layout leave for Assemble, at the fixture's timing."""
    s3.objects[SCRIPT_KEY] = json.dumps(script).encode()
    s3.objects[TIMING_KEY] = json.dumps(timing(script)).encode()
    layouts = lay_out(script) if layouts is None else layouts
    s3.objects[LAYOUT_KEY] = json.dumps(layouts).encode()


def no_graphviz(monkeypatch):
    def refused(*_args):
        raise AssertionError("Assemble ran Graphviz")

    monkeypatch.setattr(maps_module, "_dot", refused)


def test_assemble_reads_script_timing_and_layout_by_id_and_writes_the_recorded_props(
    aws, recorded, monkeypatch
):
    stored_for_assemble(aws["s3"], json.loads(recorded("script_cycles")))
    no_graphviz(monkeypatch)

    steps.render_props(assemble_event(), None)

    recorded_props = json.loads((FIXTURES / "script_cycles.props.json").read_text())
    assert json.loads(aws["s3"].objects[PROPS_KEY]) == recorded_props


def test_assemble_refuses_a_graph_whose_layout_was_not_stored_before_writing(
    aws, recorded, monkeypatch
):
    script = json.loads(recorded("script_cycles"))
    layouts = lay_out(script)
    del layouts["c1-concept"]
    stored_for_assemble(aws["s3"], script, layouts)
    no_graphviz(monkeypatch)

    with pytest.raises(StageError) as raised:
        steps.render_props(assemble_event(), None)

    assert raised.value.stage == "assemble"
    assert raised.value.reason == "The map of cycle 1 has no stored layout."
    assert PROPS_KEY not in aws["s3"].objects


def test_duration_gate_is_the_longest_video_the_product_plans_with_the_script_tolerance():
    # 10 minutes at most, and the script's word total may run 30% over its target.
    longest = config.DEFAULT_LIMITS.max_minutes * 60 * FPS * (1 + WORD_TOLERANCE)
    assert config.MAX_VIDEO_FRAMES == round(longest) == 23_400


def test_duration_gate_refuses_a_video_over_the_maximum_before_writing_anything_for_the_render(
    aws, recorded, monkeypatch
):
    script = json.loads(recorded("script_cycles"))
    stored_for_assemble(aws["s3"], script)
    monkeypatch.setattr(config, "MAX_VIDEO_FRAMES", 6940)

    with pytest.raises(StageError) as raised:
        steps.render_props(assemble_event(), None)

    assert raised.value.stage == "assemble"
    assert raised.value.reason == (
        "The video lasts 231.4 seconds, over the 231.3 seconds a video may last."
    )
    assert PROPS_KEY not in aws["s3"].objects
    assert "videos/doc1-1/meta/assemble.json" not in aws["s3"].objects


def test_duration_gate_lets_a_video_of_exactly_the_maximum_through(aws, recorded, monkeypatch):
    stored_for_assemble(aws["s3"], json.loads(recorded("script_cycles")))
    monkeypatch.setattr(config, "MAX_VIDEO_FRAMES", 6941)

    steps.render_props(assemble_event(), None)

    assert PROPS_KEY in aws["s3"].objects


@pytest.mark.parametrize("frames", [1, 1799, 1800, 1801, 6941, 7200, 18_000, 23_400])
def test_chunk_ranges_cover_every_frame_once_in_order_and_only_the_last_is_shorter(frames):
    length = config.CHUNK_FRAMES

    chunks = chunk_ranges(frames)

    assert [chunk["index"] for chunk in chunks] == list(range(len(chunks)))
    # to is inclusive, as Remotion's frameRange and the render handler take it.
    covered = [frame for chunk in chunks for frame in range(chunk["from"], chunk["to"] + 1)]
    assert covered == list(range(frames))
    assert all(chunk["to"] - chunk["from"] + 1 == length for chunk in chunks[:-1])
    assert 1 <= chunks[-1]["to"] - chunks[-1]["from"] + 1 <= length


def test_chunk_length_is_a_minute_of_video_so_4_minutes_take_4_chunks_and_10_take_10():
    assert config.CHUNK_FRAMES == 60 * FPS
    assert len(chunk_ranges(4 * 60 * FPS)) == 4
    assert len(chunk_ranges(10 * 60 * FPS)) == 10
    assert len(chunk_ranges(config.MAX_VIDEO_FRAMES)) == 13


def test_assemble_returns_only_keys_ids_and_the_chunks_and_writes_its_fragment(aws, recorded):
    stored_for_assemble(aws["s3"], json.loads(recorded("script_cycles")))

    result = steps.render_props({**assemble_event(), "title": "El ciclo"}, None)

    frames = json.loads(aws["s3"].objects[PROPS_KEY])["durationInFrames"]
    # The script stays out: Render and Concat read only the props and the chunk ranges.
    assert result == video_state(render_props_key=PROPS_KEY, chunks=chunk_ranges(frames))
    fragment = json.loads(aws["s3"].objects["videos/doc1-1/meta/assemble.json"])
    assert fragment["stage"] == "assemble"
    assert fragment["data"] == {"frames": 6941, "chunks": 4, "seconds": 231.367}


def chained_props(script):
    layouts = lay_out(script)
    segments = plan_segments(script, chained=layouts["chain"] is not None)
    return layouts, render_props(segments, timing(script), layouts, "a")


def smallest_text(layout):
    return min(line["size"] for node in layout["nodes"] for line in node["lines"])


def concept_cards(props):
    """The cards naming one concept: a hierarchy without bullets, which only the summary has."""
    return [
        shot
        for shot in props["shots"]
        if shot["kind"] == "card"
        and shot["card"]["template"] == "hierarchy"
        and not shot["card"]["bullets"]
    ]


def with_a_tenth_cycle(script):
    script["cycles"].append(copy.deepcopy(script["cycles"][0]))
    script["cycles"][-1]["concept"]["map"]["nodes"] = []
    return script


def test_chain_map_chains_every_concept_name_in_cycle_order(recorded):
    script = json.loads(recorded("script_cycles"))

    chain = chain_map(script)

    names = [cycle["concept"]["name"] for cycle in script["cycles"]]
    assert [node["label"] for node in chain["nodes"]] == names
    assert [node["stage"] for node in chain["nodes"]] == list(range(1, len(names) + 1))
    ids = [node["id"] for node in chain["nodes"]]
    assert chain["edges"] == [{"source": a, "target": b} for a, b in pairwise(ids)]
    assert (chain["kind"], chain["columns"], chain["rows"]) == ("graph", [], [])


def test_chain_map_grows_cycle_by_cycle_over_the_concepts_that_had_a_plain_card(recorded):
    script = json.loads(recorded("script_cycles"))

    layouts, props = chained_props(script)

    assert layouts["chain"] is not None
    chained = [
        shot
        for shot in props["shots"]
        if shot["kind"] == "map" and shot["map"] == chain_map(script)
    ]
    plain = [n for n, cycle in enumerate(script["cycles"], 1) if not shows_map(cycle["concept"])]
    assert len(chained) == len(plain) == 6
    for shot, number in zip(chained, plain, strict=True):
        assert (shot["layout"], shot["caption"], shot["highlights"]) == (layouts["chain"], "", [])
        before, now, after = (
            shot["reveals"][: number - 1],
            shot["reveals"][number - 1],
            shot["reveals"][number:],
        )
        # Earlier concepts are fully drawn when the shot starts; later ones never show in it.
        assert all(at == SHOWN_BEFORE < 0 for at in before)
        assert now == 0
        assert all(at == shot["frames"] for at in after)
    # No concept card is left; concepts with their own map, steps or table keep them.
    assert concept_cards(props) == []
    own = [
        shot["map"]["kind"]
        for shot in props["shots"]
        if shot["kind"] == "map" and shot not in chained
    ]
    assert own == ["graph", "table", "steps"]
    # The quote of a concept that had a plain card still shows on its last zone.
    quotes = [
        shot
        for shot in props["shots"]
        if shot["kind"] == "card" and shot["card"]["template"] == "quote"
    ]
    assert [shot["card"]["text"] for shot in quotes] == [script["cycles"][3]["concept"]["quote"]]


def test_chain_map_keeps_concept_cards_once_its_text_would_shrink_under_28_px(recorded):
    script = json.loads(recorded("script_cycles"))
    assert smallest_text(map_layout(chain_map(script))) >= MIN_TEXT_PX == 28
    longer = with_a_tenth_cycle(script)
    assert smallest_text(map_layout(chain_map(longer))) < MIN_TEXT_PX

    layouts, props = chained_props(longer)

    assert layouts["chain"] is None
    assert [shot for shot in props["shots"] if shot["kind"] == "map"] == [
        shot
        for shot in render_props(plan_segments(longer), timing(longer), layouts, "a")["shots"]
        if shot["kind"] == "map"
    ]
    assert len(concept_cards(props)) == 7


def test_chain_map_is_not_built_for_one_cycle_or_when_every_concept_shows_its_own_map(recorded):
    script = json.loads(recorded("script_cycles"))
    one = {**script, "cycles": script["cycles"][:1]}
    own = {**script, "cycles": [script["cycles"][0], script["cycles"][1], script["cycles"][5]]}

    assert chain_map(one) is chain_map(own) is None
    assert lay_out(one)["chain"] is lay_out(own)["chain"] is None


def test_chain_map_layout_comes_from_the_layout_stage_and_assemble_requires_its_entry(
    aws, recorded, monkeypatch
):
    script = json.loads(recorded("script_cycles"))
    layouts = lay_out(script)
    del layouts["chain"]
    stored_for_assemble(aws["s3"], script, layouts)
    no_graphviz(monkeypatch)

    with pytest.raises(StageError) as raised:
        steps.render_props(assemble_event(), None)

    assert raised.value.stage == "assemble"
    assert raised.value.reason == "The layout holds no entry for the map of the video's concepts."
    assert PROPS_KEY not in aws["s3"].objects


def test_chain_map_video_fixture_is_what_the_pipeline_plans_for_the_third_cycle(recorded):
    """video/ draws its chain stills from this fixture: cycle 3 of script_cycles, chained."""
    fixture = Path(__file__).parents[2] / "video" / "fixtures" / "chain.props.json"
    script = json.loads(recorded("script_cycles"))
    segments = [s for s in plan_segments(script, chained=True) if s.chain and s.key[:3] == "c3-"]

    planned = render_props(segments, timing(script), lay_out(script), "videos/v/audio")

    assert json.loads(fixture.read_text()) == planned


def scene_shots(s3):
    return [shot["scene"] for shot in json.loads(s3.objects[PROPS_KEY])["shots"]
            if shot["kind"] == "scene"]  # fmt: skip


def test_setting_assemble_draws_every_scene_shot_in_the_setting_the_script_stage_stored(
    aws, recorded
):
    script = json.loads(recorded("script_cycles"))
    stored_for_assemble(aws["s3"], {**script, "setting": "generic", "protagonist": "male"})

    steps.render_props(assemble_event(), None)

    scenes = scene_shots(aws["s3"])
    asked = [cycle["situation"]["scene"] for cycle in script["cycles"]]
    assert len(scenes) == len(asked)
    for drawn, wanted in zip(scenes, asked, strict=True):
        # Written explicitly on every shot: video/ reads a scene with no setting as the office.
        assert (drawn["setting"], drawn["protagonist"]) == ("generic", "male")
        assert drawn["props"] == wanted["props"]
        assert drawn.get("pose") == wanted.get("pose")
        assert "panel" not in drawn


def test_setting_assemble_plans_a_script_stored_before_settings_without_error(aws, recorded):
    script = json.loads(recorded("script_cycles"))
    panel = {"kind": "tasks", "title": "", "items": [{"text": "Probar", "state": "pending"}],
             "lines": [], "outcome": "success", "text": ""}  # fmt: skip
    for cycle in script["cycles"]:
        cycle["situation"]["scene"] = {"mood": "neutral", "companion": "none", "panel": panel}
    stored_for_assemble(aws["s3"], script)

    steps.render_props(assemble_event(), None)

    for drawn in scene_shots(aws["s3"]):
        assert (drawn["setting"], drawn["protagonist"]) == ("generic", "female")
        assert drawn["props"] == default_props("generic")
        assert "panel" not in drawn
