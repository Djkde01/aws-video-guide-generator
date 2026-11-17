"""Vector scenes: the script asks each moment for one, code checks it, and render props draw it."""

import copy
import json
from decimal import Decimal

import pytest

from video_guide.cost import CostLedger
from video_guide.render import RenderError, build_timeline, plan_segments, render_video
from video_guide.render_props import render_props
from video_guide.scenes import (
    MAX_CODE_CHARS,
    MAX_CODE_LINES,
    MAX_PANEL_TEXT_WORDS,
    MAX_PANEL_WORDS,
    MAX_REVIEW_LINES,
    MAX_TASKS,
    drawn_scene,
)
from video_guide.schemas import SCRIPT_SCHEMA
from video_guide.script import LINE_BEATS, shows_scene, write_script
from video_guide.series import PlannedVideo

DOCUMENT = "Document text. Tests come first in this guide, and every change keeps its evidence."


def panel(kind, **fields):
    """A panel with every field the schema requires, and only these filled."""
    empty = {"title": "", "items": [], "lines": [], "outcome": "success", "text": ""}
    return {"kind": kind, **empty, **fields}


PANELS = {
    "tasks": panel(
        "tasks",
        title="Plan del filtro",
        items=[
            {"text": "Escribir la prueba", "state": "done"},
            {"text": "Normalizar acentos", "state": "failed"},
        ],
    ),
    "code": panel("code", title="busqueda.py", lines=["def buscar(q):", "    return []"]),
    "result": panel("result", title="Una prueba falla", outcome="failure", text="Falta el filtro."),
    "message": panel("message", title="Andrés", text="¿Revisaste los criterios?"),
    "review": panel("review", title="No maneja acentos", lines=["+ q = normalizar(texto)"]),
}


def scene(of="tasks", mood="focused", companion="none", **fields):
    return {"mood": mood, "companion": companion, "panel": {**PANELS[of], **fields}}


def moment(narration="Clara abre su portátil. Lee la tarea con calma.", card=None, shown=None):
    return {"narration": narration, "card": card, "scene": shown or scene()}


def headline_card(title):
    empty = {"subtitle": "", "text": "", "source": "", "bullets": [], "sections": [], "numbers": []}
    return {"template": "hierarchy", "title": title, **empty}


@pytest.fixture
def recorded_script(recorded):
    return json.loads(recorded("script_paced"))


def scene_moments(script):
    return [
        moment
        for cycle in script["cycles"]
        for beat in LINE_BEATS
        for index, moment in enumerate(cycle[beat]["moments"])
        if shows_scene(index, moment)
    ]


# The schema


def test_schema_asks_each_moment_for_a_scene_instead_of_an_image_prompt():
    beats = SCRIPT_SCHEMA["properties"]["cycles"]["items"]["properties"]
    for beat in LINE_BEATS:
        item = beats[beat]["properties"]["moments"]["items"]
        assert item["required"] == ["narration", "card", "scene"]
        shown = item["properties"]["scene"]
        assert shown["required"] == ["mood", "companion", "panel"]
        assert shown["properties"]["mood"]["enum"] == ["neutral", "puzzled", "focused", "happy"]
        assert shown["properties"]["companion"]["enum"] == ["none", "robot", "teammate"]
        kinds = shown["properties"]["panel"]["properties"]["kind"]["enum"]
        assert kinds == ["tasks", "code", "result", "message", "review"]
    assert "image_prompt" not in json.dumps(SCRIPT_SCHEMA)


def test_schema_names_the_human_protagonist_once_per_video():
    protagonist = SCRIPT_SCHEMA["properties"]["protagonist"]

    assert protagonist == {"type": "string", "enum": ["female", "male"]}
    assert "protagonist" in SCRIPT_SCHEMA["required"]


def test_schema_adds_no_array_bound_bedrock_does_not_document():
    beats = SCRIPT_SCHEMA["properties"]["cycles"]["items"]["properties"]
    shown = beats["anecdote"]["properties"]["moments"]["items"]["properties"]["scene"]

    assert "minItems" not in json.dumps(shown)
    assert "maxItems" not in json.dumps(shown)


def test_prompt_asks_for_scenes_within_their_word_limits(fake_bedrock, recorded_script):
    client = fake_bedrock(json.dumps(recorded_script))
    ledger = CostLedger(limit_usd=Decimal("50"))
    video = PlannedVideo(title="El filtro", summary="Pruebas primero.", minutes=3)

    write_script(client, ledger, "video", DOCUMENT, video, position=1, total=1)

    system = " ".join(client.requests[0]["system"][0]["text"].split())
    assert "protagonist names the anecdote's protagonist once for the whole video" in system
    assert "matching the name the anecdote gives them" in system
    assert (
        "mood: the protagonist's face in this moment: neutral, puzzled, focused or happy" in system
    )
    assert "companion: robot when an agent or a tool acts" in system
    assert f"1 to {MAX_TASKS} items" in system
    assert f"1 to {MAX_CODE_LINES} lines of at most {MAX_CODE_CHARS} characters" in system
    assert f"0 to {MAX_REVIEW_LINES} lines" in system
    assert "image_prompt" not in system
    assert "image prompt" not in system


# Code checks every scene


def test_a_recorded_script_keeps_its_scenes_and_protagonist(fake_bedrock, recorded_script):
    client = fake_bedrock(json.dumps(recorded_script))
    ledger = CostLedger(limit_usd=Decimal("50"))
    video = PlannedVideo(title="El filtro", summary="Pruebas primero.", minutes=3)

    written = write_script(client, ledger, "video", DOCUMENT, video, position=1, total=1)

    assert written["protagonist"] == recorded_script["protagonist"] == "female"
    for beat in LINE_BEATS:
        stored = [m["scene"] for m in written["cycles"][0][beat]["moments"]]
        asked = [m["scene"] for m in recorded_script["cycles"][0][beat]["moments"]]
        assert stored == asked


@pytest.mark.parametrize("kind", list(PANELS))
def test_a_scene_within_its_limits_is_drawn_as_written(kind):
    asked = scene(kind, mood="puzzled", companion="robot")

    assert drawn_scene(copy.deepcopy(asked), moment(shown=asked)) == asked


over = " ".join(["palabra"] * (MAX_PANEL_WORDS + 1))
long_text = " ".join(["palabra"] * (MAX_PANEL_TEXT_WORDS + 1))
item = {"text": "Una tarea", "state": "pending"}


@pytest.mark.parametrize(
    "kind, fields",
    [
        ("tasks", {"items": []}),
        ("tasks", {"items": [item] * (MAX_TASKS + 1)}),
        ("tasks", {"items": [{"text": over, "state": "done"}]}),
        ("tasks", {"items": [{"text": " ", "state": "done"}]}),
        ("tasks", {"items": [{"text": "Una tarea", "state": "maybe"}]}),
        ("tasks", {"title": over}),
        ("code", {"lines": []}),
        ("code", {"lines": ["x = 1"] * (MAX_CODE_LINES + 1)}),
        ("code", {"lines": ["x" * (MAX_CODE_CHARS + 1)]}),
        ("code", {"lines": ["  ", ""]}),
        ("result", {"title": ""}),
        ("result", {"title": over}),
        ("result", {"text": long_text}),
        ("result", {"outcome": "maybe"}),
        ("message", {"text": ""}),
        ("message", {"text": long_text}),
        ("message", {"title": ""}),
        ("review", {"title": ""}),
        ("review", {"lines": ["+ x"] * (MAX_REVIEW_LINES + 1)}),
        ("review", {"text": long_text}),
        ("review", {"kind": "chart"}),
    ],
)
def test_a_scene_that_breaks_its_panel_falls_back_to_a_task_list_restating_its_moment(kind, fields):
    broken = scene(kind, mood="happy", companion="teammate", **fields)
    card = headline_card("Primero la prueba que falla")

    drawn = drawn_scene(broken, moment(card=card, shown=broken))

    assert drawn == {
        "mood": "happy",
        "companion": "teammate",
        "panel": panel(
            "tasks", items=[{"text": "Primero la prueba que falla", "state": "pending"}]
        ),
    }


def test_a_fallback_without_a_card_restates_the_first_sentence_of_its_narration():
    narration = "Clara abre su portátil y busca la tarea de hoy en la lista. Luego duda."

    drawn = drawn_scene(None, moment(narration=narration))

    words = "Clara abre su portátil y busca la tarea de hoy en la lista".split()
    restated = " ".join(words[:MAX_PANEL_WORDS])
    assert drawn == {
        "mood": "neutral",
        "companion": "none",
        "panel": panel("tasks", items=[{"text": restated, "state": "pending"}]),
    }


def test_a_scene_with_an_unknown_mood_or_companion_keeps_its_panel_with_safe_defaults():
    asked = scene("code", mood="angry", companion="dog")

    drawn = drawn_scene(copy.deepcopy(asked), moment(shown=asked))

    assert drawn == {**asked, "mood": "neutral", "companion": "none"}


def test_the_script_step_stores_the_fallback_for_a_broken_scene(fake_bedrock, recorded_script):
    broken = copy.deepcopy(recorded_script)
    first = broken["cycles"][0]["anecdote"]["moments"][0]
    first["scene"]["panel"] = panel("code", lines=[])
    client = fake_bedrock(json.dumps(broken))
    ledger = CostLedger(limit_usd=Decimal("50"))
    video = PlannedVideo(title="El filtro", summary="Pruebas primero.", minutes=3)

    written = write_script(client, ledger, "video", DOCUMENT, video, position=1, total=1)

    stored = written["cycles"][0]["anecdote"]["moments"][0]["scene"]
    restated = first["card"]["title"] or first["card"]["text"]
    assert stored["panel"] == panel(
        "tasks", items=[{"text": " ".join(restated.split()[:MAX_PANEL_WORDS]), "state": "pending"}]
    )
    assert len(client.requests) == 1


# Render props draw scenes as their own shot kind


def test_plan_attaches_each_scene_moment_its_scene_with_the_characters_resolved(recorded_script):
    script = copy.deepcopy(recorded_script)
    moments = script["cycles"][0]["anecdote"]["moments"]
    moments[0]["scene"]["companion"] = "teammate"
    moments[3]["scene"]["companion"] = "robot"
    for index in (1, 2, 4, 5):
        moments[index]["card"] = None
        moments[index]["scene"]["companion"] = "none"

    shown = {
        s.key: s.scene
        for s in plan_segments(script)
        if s.key.startswith("c1-anecdote-") and s.scene
    }

    assert shown
    companions = {(scene["protagonist"], scene["companion"]) for scene in shown.values()}
    assert companions == {("female", "male"), ("female", "robot"), ("female", "")}
    for drawn in shown.values():
        assert set(drawn) == {"protagonist", "companion", "mood", "panel"}


def test_plan_gives_the_other_human_as_teammate_of_a_male_protagonist(recorded_script):
    script = copy.deepcopy(recorded_script)
    script["protagonist"] = "male"
    script["cycles"][0]["anecdote"]["moments"][0]["scene"]["companion"] = "teammate"

    first = next(s for s in plan_segments(script) if s.scene)

    assert (first.scene["protagonist"], first.scene["companion"]) == ("male", "female")


def test_render_props_draw_scene_moments_as_scene_shots(recorded_script):
    segments = plan_segments(recorded_script)
    durations = {segment.key: 3.0 for segment in segments}
    visuals = {segment.visual: f"videos/v/visuals/{segment.visual}.png" for segment in segments}

    props = render_props(segments, durations, visuals, "videos/v/audio")

    shots = [shot for shot in props["shots"] if shot["kind"] == "scene"]
    assert len(shots) == len(scene_moments(recorded_script))
    for shot in shots:
        assert set(shot) == {"kind", "from", "frames", "scene"}
        assert shot["scene"]["protagonist"] == "female"
        assert shot["scene"]["companion"] in {"", "robot", "male"}
    assert not [s for s in props["shots"] if s["kind"] == "image" and "illustration" in s["image"]]


def test_an_old_stored_script_without_scenes_still_plans_with_fallback_scenes(recorded):
    old = json.loads(recorded("script_mistral_large_3"))
    del old["protagonist"]
    for cycle in old["cycles"]:
        for beat in LINE_BEATS:
            for moment in cycle[beat]["moments"]:
                moment["image_prompt"] = moment.pop("scene") and "A developer at her desk"

    drawn = [s.scene for s in plan_segments(old) if s.scene]

    assert drawn
    assert all(scene["protagonist"] == "female" for scene in drawn)
    assert all(scene["panel"]["kind"] == "tasks" for scene in drawn)
    assert all(scene["panel"]["items"][0]["text"].strip() for scene in drawn)


def test_the_ffmpeg_render_refuses_a_vector_scene_it_cannot_draw(recorded_script, tmp_path):
    segments = plan_segments(recorded_script)
    timeline = build_timeline(segments, {segment.key: 3.0 for segment in segments})
    stored = {s.visual: tmp_path / "x.png" for s in segments if not s.scene}

    with pytest.raises(RenderError, match="vector scene illustration-1-anecdote-0"):
        render_video(timeline, stored, {}, tmp_path / "video.mp4")
