"""Vector scenes: the script asks each situation for one, code checks it, render props draw it."""

import copy
import json
from decimal import Decimal

import pytest

from video_guide.cost import CostLedger
from video_guide.render import lay_out, plan_segments
from video_guide.render_props import render_props
from video_guide.scenes import (
    FIGURE,
    MAX_CODE_CHARS,
    MAX_CODE_LINES,
    MAX_PANEL_TEXT_WORDS,
    MAX_PANEL_WORDS,
    MAX_REVIEW_LINES,
    MAX_TASKS,
    drawn_scene,
)
from video_guide.schemas import SCRIPT_SCHEMA
from video_guide.script import write_script
from video_guide.series import PlannedVideo

DOCUMENT = "Tests come first in this guide, and every change keeps its evidence."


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


def situation(narration="Abres tu portátil. Lees la tarea con calma.", shown=None):
    return {"narration": narration, "scene": shown or scene()}


@pytest.fixture
def recorded_script(recorded):
    return json.loads(recorded("script_cycles"))


def written(fake_bedrock, script):
    client = fake_bedrock(json.dumps(script))
    video = PlannedVideo(title="El ciclo", summary="Pruebas primero.", minutes=5)
    ledger = CostLedger(limit_usd=Decimal("50"))
    return client, write_script(client, ledger, "v", DOCUMENT, video, position=1, total=1).script


# The schema


def test_schema_asks_each_situation_for_a_scene_and_names_no_protagonist():
    beats = SCRIPT_SCHEMA["properties"]["cycles"]["items"]["properties"]
    shown = beats["situation"]["properties"]["scene"]

    assert beats["situation"]["required"] == ["narration", "scene"]
    assert shown["required"] == ["mood", "companion", "panel"]
    assert shown["properties"]["mood"]["enum"] == ["neutral", "puzzled", "focused", "happy"]
    assert shown["properties"]["companion"]["enum"] == ["none", "robot", "teammate"]
    kinds = shown["properties"]["panel"]["properties"]["kind"]["enum"]
    assert kinds == ["tasks", "code", "result", "message", "review"]
    assert "protagonist" not in json.dumps(SCRIPT_SCHEMA)
    assert "image_prompt" not in json.dumps(SCRIPT_SCHEMA)


def test_schema_adds_no_array_bound_bedrock_does_not_document():
    shown = SCRIPT_SCHEMA["properties"]["cycles"]["items"]["properties"]["situation"]

    assert "minItems" not in json.dumps(shown)
    assert "maxItems" not in json.dumps(shown)


# Code checks every scene


def test_a_recorded_script_keeps_its_scenes(fake_bedrock, recorded_script):
    _, script = written(fake_bedrock, recorded_script)

    stored = [cycle["situation"]["scene"] for cycle in script["cycles"]]
    assert stored == [cycle["situation"]["scene"] for cycle in recorded_script["cycles"]]


@pytest.mark.parametrize("kind", list(PANELS))
def test_a_scene_within_its_limits_is_drawn_as_written(kind):
    asked = scene(kind, mood="puzzled", companion="robot")

    assert drawn_scene(copy.deepcopy(asked), situation()) == asked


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
def test_a_scene_that_breaks_its_panel_falls_back_to_a_task_list_restating_its_situation(
    kind, fields
):
    broken = scene(kind, mood="happy", companion="teammate", **fields)

    drawn = drawn_scene(broken, situation("Primero la prueba que falla. Luego el código."))

    assert drawn == {
        "mood": "happy",
        "companion": "teammate",
        "panel": panel(
            "tasks", items=[{"text": "Primero la prueba que falla.", "state": "pending"}]
        ),
    }


def test_a_fallback_restates_the_first_sentence_of_its_situation():
    narration = "Abres tu portátil y buscas la tarea de hoy en la lista. Luego dudas."

    drawn = drawn_scene(None, situation(narration))

    words = "Abres tu portátil y buscas la tarea de hoy en la lista".split()
    restated = " ".join(words[:MAX_PANEL_WORDS])
    assert drawn == {
        "mood": "neutral",
        "companion": "none",
        "panel": panel("tasks", items=[{"text": restated, "state": "pending"}]),
    }


def test_a_scene_with_an_unknown_mood_or_companion_keeps_its_panel_with_safe_defaults():
    asked = scene("code", mood="angry", companion="dog")

    drawn = drawn_scene(copy.deepcopy(asked), situation())

    assert drawn == {**asked, "mood": "neutral", "companion": "none"}


def test_the_script_step_stores_the_fallback_for_a_broken_scene(fake_bedrock, recorded_script):
    broken = copy.deepcopy(recorded_script)
    broken["cycles"][0]["situation"]["scene"]["panel"] = panel("code", lines=[])

    client, script = written(fake_bedrock, broken)

    restated = broken["cycles"][0]["situation"]["narration"].split()[:MAX_PANEL_WORDS]
    assert script["cycles"][0]["situation"]["scene"]["panel"] == panel(
        "tasks", items=[{"text": " ".join(restated), "state": "pending"}]
    )
    assert len(client.requests) == 1


# Render props draw scenes as their own shot kind


def test_plan_shows_one_fixed_figure_and_resolves_each_companion(recorded_script):
    shown = {s.visual: s.scene for s in plan_segments(recorded_script) if s.scene}

    assert len(shown) == len(recorded_script["cycles"])
    companions = {(scene["protagonist"], scene["companion"]) for scene in shown.values()}
    # The teammate is the other human that video/ draws.
    assert companions == {(FIGURE, ""), (FIGURE, "robot"), (FIGURE, "male")}
    for drawn in shown.values():
        assert set(drawn) == {"protagonist", "companion", "mood", "panel"}


def test_render_props_draw_one_scene_shot_per_situation(recorded_script):
    segments = plan_segments(recorded_script)
    durations = {segment.key: 3.0 for segment in segments}

    props = render_props(segments, durations, lay_out(recorded_script), "videos/v/audio")

    shots = [shot for shot in props["shots"] if shot["kind"] == "scene"]
    assert len(shots) == len(recorded_script["cycles"])
    for shot in shots:
        assert set(shot) == {"kind", "from", "frames", "scene"}
        assert shot["scene"]["protagonist"] == FIGURE
