"""Check the vector scene of each situation against its video's setting, and resolve it for render.

A scene is the protagonist in the video's setting, an optional companion, an optional pose, and a
few of the setting's props, each in one of its states and with a short label; video/src/scenes.tsx
draws it. The office may show a panel of real text instead of its props. The setting and the
protagonist come from the plan, never from the script. Code fixes a scene and never rejects one:
what the catalog does not hold is dropped, and a scene left with no props shows the setting's
default ones. Ids, states and poses only ever select from the catalog: what is stored and drawn is
the catalog's own string, found by comparing, so a name the model wrote never becomes a key, a
path or a lookup. A label is text, cut to its limit.
"""

from video_guide.catalog import (
    MAX_LABEL_CHARS,
    MAX_PROPS,
    POSES,
    PROTAGONISTS,
    props_in,
)
from video_guide.schemas import COMPANIONS, MOODS, OUTCOMES, PANEL_SETTING, TASK_STATES

# What fits the panel at its font sizes: titles, task items and senders.
MAX_PANEL_WORDS = 8
# A result's detail, a message and a review comment.
MAX_PANEL_TEXT_WORDS = 15
MAX_TASKS = 4
MAX_CODE_LINES = 5
MAX_REVIEW_LINES = 3
# A monospaced line this long fills the panel's width.
MAX_CODE_CHARS = 40
# The setting whose props are symbols, not the things they draw: a label says what a prop stands
# for in its scene, so it may change between scenes (owner, 2026-11-28).
SYMBOL_SETTING = "generic"


def _words(text: str, limit: int, required: bool) -> bool:
    count = len(text.split())
    return (count > 0 or not required) and count <= limit


def _code(lines: list[str], most: int, required: bool) -> bool:
    shown = [line for line in lines if line.strip()]
    return (
        (bool(shown) or not required)
        and len(lines) <= most
        and all(len(line) <= MAX_CODE_CHARS for line in lines)
    )


def _fits(panel: dict) -> bool:
    """Whether a panel fills its kind within its limits."""
    kind, title, text = panel["kind"], panel["title"], panel["text"]
    if kind == "tasks":
        items = panel["items"]
        return (
            _words(title, MAX_PANEL_WORDS, required=False)
            and 1 <= len(items) <= MAX_TASKS
            and all(
                _words(item["text"], MAX_PANEL_WORDS, required=True)
                and item["state"] in TASK_STATES
                for item in items
            )
        )
    if kind == "code":
        return _words(title, MAX_PANEL_WORDS, required=False) and _code(
            panel["lines"], MAX_CODE_LINES, required=True
        )
    if kind == "result":
        return (
            _words(title, MAX_PANEL_WORDS, required=True)
            and _words(text, MAX_PANEL_TEXT_WORDS, required=False)
            and panel["outcome"] in OUTCOMES
        )
    if kind == "message":
        return _words(title, MAX_PANEL_WORDS, required=True) and _words(
            text, MAX_PANEL_TEXT_WORDS, required=True
        )
    if kind == "review":
        return (
            _words(title, MAX_PANEL_WORDS, required=True)
            and _words(text, MAX_PANEL_TEXT_WORDS, required=False)
            and _code(panel["lines"], MAX_REVIEW_LINES, required=False)
        )
    return False


def _panel(panel: object) -> bool:
    try:
        return _fits(panel)
    except (KeyError, TypeError, AttributeError):
        return False


def _label(text: object) -> str:
    """The label as text on one line, cut after the last word that fits; none fits, no label."""
    kept = ""
    for word in text.split() if isinstance(text, str) else []:
        longer = f"{kept} {word}" if kept else word
        if len(longer) > MAX_LABEL_CHARS:
            break
        kept = longer
    return kept


def default_props(setting: str) -> list[dict]:
    """What a scene shows when it names none: the setting's first props, in their first state."""
    return [
        {"id": prop["id"], "state": prop["states"][0], "label": ""}
        for prop in props_in(setting)[:MAX_PROPS]
    ]


def _props(named: object, setting: str) -> list[dict]:
    """The props of the setting a scene names, once each, up to the limit, else the defaults."""
    kept = []
    for wanted in named if isinstance(named, list) else []:
        if not isinstance(wanted, dict):
            continue
        prop = next((p for p in props_in(setting) if p["id"] == wanted.get("id")), None)
        if prop is None or any(p["id"] == prop["id"] for p in kept):
            continue
        state = next((s for s in prop["states"] if s == wanted.get("state")), prop["states"][0])
        kept.append({"id": prop["id"], "state": state, "label": _label(wanted.get("label"))})
    return kept[:MAX_PROPS] or default_props(setting)


def _one_of(value: object, names: list[str], default: str | None) -> str | None:
    return next((name for name in names if name == value), default)


def drawn_scene(scene: dict | None, setting: str) -> dict:
    """The scene as it may be drawn in its video's setting.

    An unknown mood or companion becomes neutral or none, and an unknown pose is left out, so the
    mood picks one. A panel stays only in the office, and only while it fits its kind.
    """
    scene = scene if isinstance(scene, dict) else {}
    drawn = {
        "mood": _one_of(scene.get("mood"), MOODS, "neutral"),
        "companion": _one_of(scene.get("companion"), COMPANIONS, "none"),
    }
    if pose := _one_of(scene.get("pose"), POSES, None):
        drawn["pose"] = pose
    drawn["props"] = _props(scene.get("props"), setting)
    if setting == PANEL_SETTING and _panel(scene.get("panel")):
        drawn["panel"] = scene["panel"]
    return drawn


def _shown(scene: dict) -> set[tuple[str, str]]:
    return {(prop["id"], prop["state"]) for prop in scene["props"]}


def mark_repeats(scenes: list[dict]) -> None:
    """Mark each drawn scene that shows the props and states of the one before with repeats.

    In any order, and whatever their labels. A repeat is kept as written and never rejects a
    script: the render plan gives it another shot. The real run of 2026-11-26 showed 4 of 10
    scenes with the same two props in the same states.
    """
    for before, scene in zip(scenes, scenes[1:], strict=False):
        if _shown(scene) == _shown(before):
            scene["repeats"] = True


def same_labels(scenes: list[dict], setting: str) -> None:
    """Give each prop, in every drawn scene, the first label the video gave it, except in
    SYMBOL_SETTING, whose labels are left as written.

    A prop is one thing for the whole video: the real run of 2026-11-28 drew one dewar as "Helio
    líquido", "Recipiente aislado" and "Refrigerador especial" (owner). A scene with a label
    replaced is marked relabeled; an empty label stays empty, since the prop speaks for itself
    there. Like a repeat, it never rejects a script and asks no rewrite.
    """
    if setting == SYMBOL_SETTING:
        return
    named: dict[str, str] = {}
    for scene in scenes:
        for prop in scene["props"]:
            if prop["label"] and prop["label"] != named.setdefault(prop["id"], prop["label"]):
                prop["label"] = named[prop["id"]]
                scene["relabeled"] = True


def scene_props(scene: dict | None, setting: str, protagonist: str) -> dict:
    """What video/ draws for a scene: always its setting and protagonist, and at most one companion.

    The teammate is the human who is not the protagonist.
    """
    drawn = drawn_scene(scene, setting)
    teammate = next(human for human in PROTAGONISTS if human != protagonist)
    companion = {"robot": "robot", "teammate": teammate, "none": ""}[drawn.pop("companion")]
    return {"setting": setting, "protagonist": protagonist, "companion": companion, **drawn}
