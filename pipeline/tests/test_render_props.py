import json
from itertools import pairwise
from pathlib import Path

import pytest

from video_guide.maps import card_steps
from video_guide.render import Segment, narrated_zones, plan_segments
from video_guide.render_props import FPS, render_props
from video_guide.script import statement

SECONDS_PER_WORD = 0.35


def timing(script):
    return {key: len(text.split()) * SECONDS_PER_WORD for key, text in narrated_zones(script)}


def visuals_of(segments):
    return {segment.visual: f"videos/v/visuals/{segment.visual}.png" for segment in segments}


@pytest.fixture
def paced(recorded):
    script = json.loads(recorded("script_paced"))
    segments = plan_segments(script)
    return segments, timing(script), visuals_of(segments)


def test_props_frames_add_up_to_the_narration(paced):
    segments, durations, visuals = paced

    props = render_props(segments, durations, visuals, "videos/v/audio")

    total = round(sum(durations.values()) * FPS)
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
    segments = plan_segments(
        {"opener": "", "cycles": [], "closing": "Una frase para cerrar el video."}
    )
    durations = {"closing": 10 / 3}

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


def test_props_draw_scenes_as_vectors_and_show_maps_still_from_their_stored_images(paced):
    segments, durations, visuals = paced

    props = render_props(segments, durations, visuals, "videos/v/audio")

    images = [shot for shot in props["shots"] if shot["kind"] == "image"]
    assert images
    for shot in images:
        assert shot["image"] in visuals.values()
        assert "/map-" in shot["image"]
        assert shot["zoom"] is False
    assert [shot for shot in props["shots"] if shot["kind"] == "scene"]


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
        Segment("c1-anecdote-zone1", "Una escena.", "illustration-1-anecdote-0", True),
        Segment("c1-anecdote-zone2", "Uno dos tres.", "card-1-anecdote-1-2", card=(card, 2)),
        Segment("closing", "Fin.", "closing", card=(statement("Fin."), 0)),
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
        Segment("c1-anecdote-zone1", "Uno.", "card-1-anecdote-0-0", card=(card, 0)),
        Segment("c1-anecdote-zone2", "Dos.", "card-1-anecdote-0-1", card=(card, 1)),
    ]

    props = render_props(segments, {"c1-anecdote-zone1": 3.0, "c1-anecdote-zone2": 2.0}, {}, "a")

    assert [shot["reveals"] for shot in props["shots"]] == [[0, 90]]


def test_props_give_every_zone_at_least_one_frame():
    segments = [
        Segment("c1-anecdote-zone1", "Uno.", "illustration-1-anecdote-0", True),
        Segment("c1-anecdote-zone2", "Dos.", "illustration-1-anecdote-1", True),
        Segment("closing", "Fin.", "closing", card=(statement("Fin."), 0)),
    ]
    durations = {"c1-anecdote-zone1": 2.0, "c1-anecdote-zone2": 0.01, "closing": 2.0}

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
