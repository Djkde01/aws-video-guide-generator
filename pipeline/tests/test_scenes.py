"""Vector scenes: the script asks each situation for props of its video's setting, code checks
them, and the render props draw them in that setting."""

import copy
import json
from decimal import Decimal
from pathlib import Path

import pytest
from test_handlers import DOCUMENT as HANDLER_DOCUMENT
from test_handlers import (
    PLANNED,
    SCRIPT_PASSED,
    fake_aws,
    store_plan,
    video_state,
)
from test_handlers import recorded_script as handler_script

from video_guide.catalog import (
    CATALOG,
    MAX_LABEL_CHARS,
    MAX_PROPS,
    POSES,
    PROTAGONISTS,
    SETTINGS,
    props_in,
)
from video_guide.cost import CostLedger
from video_guide.handlers import steps
from video_guide.render import lay_out, plan_segments
from video_guide.render_props import render_props
from video_guide.scenes import (
    MAX_CODE_CHARS,
    MAX_CODE_LINES,
    MAX_PANEL_TEXT_WORDS,
    MAX_PANEL_WORDS,
    MAX_REVIEW_LINES,
    MAX_TASKS,
    PANEL_SETTING,
    default_props,
    drawn_scene,
)
from video_guide.schemas import script_schema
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


def prop(id, state, label=""):
    return {"id": id, "state": state, "label": label}


LAB_PROPS = [prop("coil", "on", "Bobina con corriente"), prop("dewar", "cold", "Helio líquido")]


def scene(props=None, mood="focused", companion="none", **fields):
    return {"mood": mood, "companion": companion, "props": LAB_PROPS if props is None else props,
            **fields}  # fmt: skip


def scene_schema(setting):
    beats = script_schema(setting)["properties"]["cycles"]["items"]["properties"]
    return beats["situation"]["properties"]["scene"]


@pytest.fixture
def recorded_script(recorded):
    return json.loads(recorded("script_cycles"))


def written(fake_bedrock, script, setting="generic", protagonist="female"):
    client = fake_bedrock(json.dumps(script))
    video = PlannedVideo("El ciclo", "Pruebas primero.", 5, setting, protagonist)
    ledger = CostLedger(limit_usd=Decimal("50"))
    return client, write_script(client, ledger, "v", DOCUMENT, video, position=1, total=1).script


def in_lab(script):
    """The recorded script as the model would write it for a video set in the lab."""
    lab = copy.deepcopy(script)
    for cycle in lab["cycles"]:
        cycle["situation"]["scene"]["props"] = copy.deepcopy(LAB_PROPS)
    return lab


# The schema


@pytest.mark.parametrize("setting", SETTINGS)
def test_setting_schema_lists_only_the_props_and_states_of_the_videos_setting(setting):
    shown = scene_schema(setting)
    named = shown["properties"]["props"]["items"]

    ids = [p["id"] for p in props_in(setting)]
    assert named["properties"]["id"]["enum"] == ids
    states = list(dict.fromkeys(state for p in props_in(setting) for state in p["states"]))
    assert named["properties"]["state"]["enum"] == states
    assert named["properties"]["label"] == {"type": "string"}
    assert named["required"] == ["id", "state", "label"]
    assert shown["properties"]["pose"]["enum"] == POSES
    assert shown["required"] == ["mood", "companion", "props"]
    assert shown["properties"]["mood"]["enum"] == ["neutral", "puzzled", "focused", "happy"]
    assert shown["properties"]["companion"]["enum"] == ["none", "robot", "teammate"]
    others = {p["id"] for s in SETTINGS if s != setting for p in props_in(s)}
    assert not others & set(json.dumps(shown).replace('"', " ").split())


@pytest.mark.parametrize("setting", SETTINGS)
def test_setting_schema_offers_the_panel_only_in_the_office(setting):
    shown = scene_schema(setting)

    assert ("panel" in shown["properties"]) == (setting == PANEL_SETTING == "office")
    if setting == PANEL_SETTING:
        kinds = shown["properties"]["panel"]["properties"]["kind"]["enum"]
        assert kinds == ["tasks", "code", "result", "message", "review"]


@pytest.mark.parametrize("setting", SETTINGS)
def test_setting_schema_names_no_setting_protagonist_or_array_bound(setting):
    shown = json.dumps(script_schema(setting)["properties"]["cycles"]["items"])

    for word in ('"setting"', '"protagonist"', "image_prompt", "minItems", "maxItems"):
        assert word not in shown
    assert "setting" not in script_schema(setting)["properties"]


# Code checks every scene against the video's setting


def test_setting_props_within_the_catalog_are_kept_as_written():
    asked = scene(pose="point")

    assert drawn_scene(copy.deepcopy(asked), "lab") == asked


def test_setting_a_prop_outside_the_videos_setting_is_dropped():
    asked = scene([prop("computer", "on", "Pantalla"), *LAB_PROPS, prop("box", "open")])

    assert drawn_scene(asked, "lab")["props"] == LAB_PROPS


def first_state(setting, id):
    return next(p["states"][0] for p in props_in(setting) if p["id"] == id)


def test_setting_an_unknown_state_becomes_the_props_first_state():
    drawn = drawn_scene(scene([prop("coil", "burning", "Bobina"), prop("gauge", "")]), "lab")

    assert drawn["props"] == [
        prop("coil", first_state("lab", "coil"), "Bobina"),
        prop("gauge", first_state("lab", "gauge")),
    ]


@pytest.mark.parametrize(
    "label, shown",
    [
        ("Helio líquido muy frío y caro", "Helio líquido muy frío y"),
        ("  Bobina \n con   corriente ", "Bobina con corriente"),
        ("x" * (MAX_LABEL_CHARS + 1), ""),
        ("", ""),
    ],
)
def test_setting_a_label_over_the_limit_is_cut_at_a_word(label, shown):
    [drawn] = drawn_scene(scene([prop("coil", "on", label)]), "lab")["props"]

    assert drawn["label"] == shown
    assert len(drawn["label"]) <= MAX_LABEL_CHARS == 24


def test_setting_props_over_the_limit_or_repeated_are_dropped():
    named = [prop(p["id"], p["states"][1]) for p in props_in("lab")]

    drawn = drawn_scene(scene([named[0], named[0], *named]), "lab")

    assert drawn["props"] == named[:MAX_PROPS]
    assert MAX_PROPS == 3


@pytest.mark.parametrize("props", [[], [prop("computer", "on")], None, "coil", [None, 3]])
def test_setting_a_scene_left_with_no_props_gets_the_settings_default_props(props):
    asked = {"mood": "happy", "companion": "robot", "props": props}

    drawn = drawn_scene(asked, "clinic")

    defaults = [prop(p["id"], p["states"][0]) for p in props_in("clinic")[:MAX_PROPS]]
    assert drawn["props"] == default_props("clinic") == defaults
    assert (drawn["mood"], drawn["companion"]) == ("happy", "robot")


def test_setting_no_scene_at_all_is_a_neutral_figure_with_the_default_props():
    assert drawn_scene(None, "site") == {
        "mood": "neutral",
        "companion": "none",
        "props": default_props("site"),
    }


def test_setting_an_unknown_pose_is_removed_so_the_mood_decides():
    assert "pose" not in drawn_scene(scene(pose="dance"), "lab")
    assert drawn_scene(scene(pose="cheer"), "lab")["pose"] == "cheer"


def test_setting_an_unknown_mood_or_companion_becomes_neutral_or_none():
    drawn = drawn_scene(scene(mood="angry", companion="dog"), "lab")

    assert (drawn["mood"], drawn["companion"]) == ("neutral", "none")


@pytest.mark.parametrize("kind", list(PANELS))
def test_setting_the_office_keeps_a_panel_within_its_limits(kind):
    asked = scene([prop("computer", "on")], mood="puzzled", companion="robot", panel=PANELS[kind])

    assert drawn_scene(copy.deepcopy(asked), "office") == asked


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
def test_setting_the_office_drops_a_panel_that_breaks_its_kind_so_its_props_show(kind, fields):
    office = [prop("papers", "draft", "Borrador")]
    broken = scene(office, mood="happy", companion="teammate", panel={**PANELS[kind], **fields})

    assert drawn_scene(broken, "office") == scene(office, mood="happy", companion="teammate")


@pytest.mark.parametrize("setting", [s for s in SETTINGS if s != PANEL_SETTING])
def test_setting_a_panel_outside_the_office_is_dropped(setting):
    drawn = drawn_scene(scene([], panel=PANELS["tasks"]), setting)

    assert "panel" not in drawn
    assert drawn["props"] == default_props(setting)


HOSTILE = ["__proto__", "constructor", "toString", "../x", "../../video/src/settings.json",
           "https://example.com/x.svg", "", None, 3, ["coil"], {"id": "coil"}]  # fmt: skip


@pytest.mark.parametrize("name", HOSTILE)
def test_setting_hostile_names_select_nothing_outside_the_catalog(name):
    asked = {
        "mood": name,
        "companion": name,
        "pose": name,
        "props": [{"id": name, "state": "on", "label": "x"}, {"id": "coil", "state": name,
                                                              "label": name}],
        "panel": name,
    }  # fmt: skip

    drawn = drawn_scene(asked, "lab")

    # The coil is the only prop it names in the lab, in its first state; a label is only ever text.
    label = name if isinstance(name, str) and len(name) <= MAX_LABEL_CHARS else ""
    assert drawn == {"mood": "neutral", "companion": "none", "props": [prop("coil", "off", label)]}
    catalog = {p["id"]: p["states"] for s in CATALOG["settings"] for p in s["props"]}
    assert all(p["id"] in catalog and p["state"] in catalog[p["id"]] for p in drawn["props"])


def test_setting_a_500_character_label_reaches_the_render_only_as_cut_text():
    label = "<svg onload=x> " + "a" * 485
    assert len(label) == 500

    drawn = drawn_scene(scene([prop("coil", "on", label)]), "lab")

    assert drawn["props"][0]["label"] == "<svg onload=x>"


# The script step checks scenes against the video's setting, never asking for a rewrite


def test_setting_a_recorded_script_keeps_its_scenes(fake_bedrock, recorded_script):
    _, script = written(fake_bedrock, recorded_script)

    stored = [cycle["situation"]["scene"] for cycle in script["cycles"]]
    unmarked = [{k: v for k, v in scene.items() if k != "repeats"} for scene in stored]
    assert unmarked == [cycle["situation"]["scene"] for cycle in recorded_script["cycles"]]


def test_setting_the_script_step_checks_each_scene_against_the_plans_setting(
    fake_bedrock, recorded_script
):
    # What the lab's schema still lets through: a state of another prop, no props, too many props,
    # and a label too long.
    answer = in_lab(recorded_script)
    coil = next(p for p in props_in("lab") if p["id"] == "coil")
    other = next(s for p in props_in("lab") for s in p["states"] if s not in coil["states"])
    first_label = LAB_PROPS[0]["label"]
    answer["cycles"][0]["situation"]["scene"]["props"] = [prop("coil", other, first_label)]
    answer["cycles"][1]["situation"]["scene"]["props"] = []
    every = [prop(p["id"], p["states"][1]) for p in props_in("lab")]
    answer["cycles"][2]["situation"]["scene"]["props"] = every
    answer["cycles"][3]["situation"]["scene"]["props"] = [prop("flask", "full", "x " * 20)]

    client, script = written(fake_bedrock, answer, setting="lab", protagonist="male")

    scenes = [cycle["situation"]["scene"] for cycle in script["cycles"]]
    assert scenes[0]["props"] == [prop("coil", coil["states"][0], LAB_PROPS[0]["label"])]
    assert scenes[1]["props"] == default_props("lab")
    assert scenes[2]["props"] == every[:MAX_PROPS]
    assert scenes[3]["props"] == [prop("flask", "full", " ".join(["x"] * 12))]
    assert all(s["props"] == LAB_PROPS for s in scenes[4:])
    # Scenes never reject a script nor ask for a rewrite.
    assert len(client.requests) == 1
    # The setting and protagonist come from the plan, and are stored with the script for Assemble.
    assert (script["setting"], script["protagonist"]) == ("lab", "male")


def test_setting_the_script_request_asks_only_for_the_props_of_the_plans_setting(
    fake_bedrock, recorded_script
):
    client, _ = written(fake_bedrock, in_lab(recorded_script), setting="lab")

    request = client.requests[0]
    sent = json.loads(request["outputConfig"]["textFormat"]["structure"]["jsonSchema"]["schema"])
    assert sent["properties"]["cycles"]["items"]["properties"]["situation"]["properties"][
        "scene"
    ] == {**scene_schema("lab")}
    system = request["system"][0]["text"]
    for p in props_in("lab"):
        assert p["id"] in system
    assert "computer" not in system and "{" + "setting}" not in system


# Render props draw scenes in the video's setting


def test_setting_every_scene_shot_of_a_video_carries_its_setting_and_protagonist(
    fake_bedrock, recorded_script
):
    _, script = written(fake_bedrock, in_lab(recorded_script), setting="lab", protagonist="male")
    segments = plan_segments(script)
    durations = {segment.key: 3.0 for segment in segments}

    props = render_props(segments, durations, lay_out(script), "videos/v/audio")

    shots = [shot for shot in props["shots"] if shot["kind"] == "scene"]
    assert len(shots) == len(script["cycles"])
    for shot, cycle in zip(shots, script["cycles"], strict=True):
        drawn, asked = shot["scene"], cycle["situation"]["scene"]
        assert set(shot) == {"kind", "from", "frames", "scene"}
        assert (drawn["setting"], drawn["protagonist"]) == ("lab", "male")
        # The shot is the render plan's (render.py), checked in its own tests.
        assert set(drawn) - {"pose", "shot"} == {
            "setting",
            "protagonist",
            "companion",
            "mood",
            "props",
        }
        assert drawn["props"] == asked["props"] == LAB_PROPS
        assert drawn.get("pose") == asked.get("pose")
    # The teammate is the human who is not the protagonist.
    companions = {shot["scene"]["companion"] for shot in shots}
    assert companions == {"", "robot", "female"}


def test_setting_a_script_stored_before_settings_still_plans_in_the_fallback_setting(
    recorded_script,
):
    old = copy.deepcopy(recorded_script)
    for cycle in old["cycles"]:
        cycle["situation"]["scene"] = {"mood": "focused", "companion": "teammate",
                                       "panel": PANELS["tasks"]}  # fmt: skip

    shown = [s.scene for s in plan_segments(old) if s.scene]

    assert shown
    for drawn in shown:
        drawn.pop("shot", None)
        assert drawn == {
            "setting": CATALOG["fallback"],
            "protagonist": PROTAGONISTS[0],
            "companion": PROTAGONISTS[1],
            "mood": "focused",
            "props": default_props(CATALOG["fallback"]),
        }


def test_setting_a_stored_office_script_draws_its_panel(recorded_script):
    office = {**copy.deepcopy(recorded_script), "setting": "office", "protagonist": "female"}
    office["cycles"][0]["situation"]["scene"] = scene([prop("computer", "on")],
                                                      panel=PANELS["code"])  # fmt: skip

    first = next(s.scene for s in plan_segments(office) if s.scene)

    assert first["setting"] == "office"
    assert first["panel"] == PANELS["code"]


# The schema offers the states the catalog file lists, read when the test runs


CATALOG_FILE = Path(__file__).resolve().parents[2] / "video" / "src" / "settings.json"


def test_state_the_schema_offers_each_setting_exactly_the_props_and_states_of_the_catalog_file():
    catalog = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))

    for setting in catalog["settings"]:
        named = scene_schema(setting["id"])["properties"]["props"]["items"]["properties"]
        listed = [state for p in setting["props"] for state in p["states"]]
        assert named["id"]["enum"] == [p["id"] for p in setting["props"]]
        assert sorted(named["state"]["enum"]) == sorted(set(listed)), setting["id"]


# A scene that shows the same props in the same states as the one before is kept and marked, so
# the render gives it another shot. States are read from the catalog, which video/ may extend.


def lab_prop(number, state=0, label=""):
    """The lab's prop at this position in the catalog, in its state at this position."""
    found = props_in("lab")[number]
    return prop(found["id"], found["states"][state], label)


def with_scenes(script, *props):
    """The script with each cycle's scene showing these props, in order."""
    marked = copy.deepcopy(script)
    for cycle, shown in zip(marked["cycles"], props, strict=True):
        cycle["situation"]["scene"]["props"] = shown
    return marked


REPEATING = [
    [lab_prop(0, 0, "Bobina"), lab_prop(1, 0, "Helio")],
    # The same props in the same states, listed in another order with other labels.
    [lab_prop(1, 0, ""), lab_prop(0, 0, "")],
    [lab_prop(0, 1, "Bobina"), lab_prop(1, 0, "Helio")],
    [lab_prop(0, 1), lab_prop(1, 0), lab_prop(2, 0)],
    [lab_prop(2, 0, "Fuente")],
    [lab_prop(2, 0, "")],
    [lab_prop(0, 0), lab_prop(1, 0)],
    [lab_prop(0, 0), lab_prop(1, 1)],
    [lab_prop(0, 0), lab_prop(1, 0)],
]


def test_repeat_a_scene_like_the_one_before_is_kept_and_marked_and_no_other_is(
    fake_bedrock, recorded_script
):
    answer = with_scenes(recorded_script, *REPEATING)

    client, script = written(fake_bedrock, answer, setting="lab")

    scenes = [cycle["situation"]["scene"] for cycle in script["cycles"]]
    assert [number for number, s in enumerate(scenes, start=1) if s.get("repeats")] == [2, 6]
    assert all("repeats" not in s for s in scenes if not s.get("repeats"))
    assert all(s["repeats"] is True for s in scenes if "repeats" in s)
    # Kept as written: a repeat never rejects a script, never asks a rewrite, and is no finding.
    assert [s["props"] for s in scenes] == REPEATING
    assert len(client.requests) == 1


RELABELED = [
    [lab_prop(1, 1, "Helio líquido"), lab_prop(0, 1, "Bobina")],
    [lab_prop(1, 1, "Recipiente aislado")],
    [lab_prop(1, 2, ""), lab_prop(0, 2, "Bobina")],
    [lab_prop(2, 1, "Fuente"), lab_prop(1, 0, "Refrigerador especial")],
    [lab_prop(0, 0, "Imán")],
    *([lab_prop(3, 0)] for _ in range(4)),
]


def test_label_a_generic_script_keeps_each_scenes_own_labels(fake_bedrock, recorded_script):
    # The generic setting's props are symbols, so a label says what a prop stands for in its
    # scene (owner, 2026-11-28). The recorded script gives its box a new label in 4 scenes.
    client, script = written(fake_bedrock, recorded_script, setting="generic")

    scenes = [cycle["situation"]["scene"] for cycle in script["cycles"]]
    recorded = [cycle["situation"]["scene"]["props"] for cycle in recorded_script["cycles"]]
    assert [s["props"] for s in scenes] == recorded
    assert not any("relabeled" in s for s in scenes)
    assert len(client.requests) == 1


def test_label_a_prop_keeps_its_first_label_in_every_scene_and_is_marked_where_it_changed(
    fake_bedrock, recorded_script
):
    # Owner, 2026-11-28: the real run drew one dewar as "Helio líquido", "Recipiente aislado"
    # and "Refrigerador especial", one drawing for three things.
    answer = with_scenes(recorded_script, *RELABELED)

    client, script = written(fake_bedrock, answer, setting="lab")

    scenes = [cycle["situation"]["scene"] for cycle in script["cycles"]]
    labels = [[(p["id"], p["label"]) for p in s["props"]] for s in scenes[:5]]
    dewar, coil, supply = (props_in("lab")[n]["id"] for n in (1, 0, 2))
    assert labels == [
        [(dewar, "Helio líquido"), (coil, "Bobina")],
        [(dewar, "Helio líquido")],
        # An empty label stays empty: the prop speaks for itself there.
        [(dewar, ""), (coil, "Bobina")],
        [(supply, "Fuente"), (dewar, "Helio líquido")],
        [(coil, "Bobina")],
    ]
    # Ids and states stay as written; only the labels that named another thing are marked.
    assert [[(p["id"], p["state"]) for p in s["props"]] for s in scenes] == [
        [(p["id"], p["state"]) for p in shown] for shown in RELABELED
    ]
    assert [n for n, s in enumerate(scenes, start=1) if s.get("relabeled")] == [2, 4, 5]
    assert all(s["relabeled"] is True for s in scenes if "relabeled" in s)
    # Never a finding, a rejection or a rewrite.
    assert len(client.requests) == 1


def test_repeat_a_scene_left_with_the_settings_defaults_repeats_a_scene_showing_them(
    fake_bedrock, recorded_script
):
    answer = with_scenes(recorded_script, [], *([lab_prop(0, 1)] for _ in range(8)))
    answer["cycles"][1]["situation"]["scene"]["props"] = default_props("lab")

    _, script = written(fake_bedrock, answer, setting="lab")

    marks = [bool(cycle["situation"]["scene"].get("repeats")) for cycle in script["cycles"]]
    assert marks == [False, True, False, True, True, True, True, True, True]


def test_repeat_the_recorded_script_marks_its_one_repeat_and_its_fragment_counts_it(monkeypatch):
    aws = fake_aws(monkeypatch)
    store_plan(aws["s3"], PLANNED)
    aws["s3"].objects["documents/doc1/text.txt"] = HANDLER_DOCUMENT.encode()
    aws["bedrock-runtime"].texts = [json.dumps(handler_script()), SCRIPT_PASSED]

    state = steps.script(video_state(), None)

    stored = json.loads(aws["s3"].objects[state["script_key"]])
    # Cycle 5 shows the closed box and the sign in the same states as cycle 4, with other labels.
    scenes = [cycle["situation"]["scene"] for cycle in stored["cycles"]]
    assert [number for number, s in enumerate(scenes, start=1) if s.get("repeats")] == [5]
    data = json.loads(aws["s3"].objects["videos/doc1-1/meta/script.json"])["data"]
    assert data["scene_repeats"] == 1
    assert data["findings"] == []
