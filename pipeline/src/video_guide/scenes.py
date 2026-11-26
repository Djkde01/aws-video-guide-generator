"""Check the vector scene of each situation, and resolve its characters for the render.

A scene is one fixed figure at the desk, an optional companion, and one panel the script model
fills. video/src/scenes.tsx draws it. A scene that breaks its panel falls back to a task list
that restates its situation, so a frame never shows text that overflows or makes no sense.
"""

from video_guide.narration import sentences
from video_guide.schemas import COMPANIONS, MOODS, OUTCOMES, PROTAGONISTS, TASK_STATES

# What fits the panel at its font sizes: titles, task items and senders.
MAX_PANEL_WORDS = 8
# A result's detail, a message and a review comment.
MAX_PANEL_TEXT_WORDS = 15
MAX_TASKS = 4
MAX_CODE_LINES = 5
MAX_REVIEW_LINES = 3
# A monospaced line this long fills the panel's width.
MAX_CODE_CHARS = 40
# The narration speaks to the viewer, and no script names a character, so every scene shows the
# same person: the female figure scenes.tsx draws, which scripts without one already defaulted to.
FIGURE = PROTAGONISTS[0]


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


def _restated(narration: str) -> str:
    """The situation in a few words: the start of its narration."""
    return " ".join(next(iter(sentences(narration)), "").split()[:MAX_PANEL_WORDS])


def drawn_scene(scene: dict | None, situation: dict) -> dict:
    """The scene as it may be drawn.

    An unknown mood or companion becomes neutral or none. A panel that breaks its kind, or no
    scene at all, shows a task list that restates the situation.
    """
    scene = scene or {}
    mood = scene.get("mood") if scene.get("mood") in MOODS else "neutral"
    companion = scene.get("companion") if scene.get("companion") in COMPANIONS else "none"
    panel = scene.get("panel")
    try:
        fits = _fits(panel)
    except (KeyError, TypeError):
        fits = False
    if not fits:
        panel = {
            "kind": "tasks",
            "title": "",
            "items": [{"text": _restated(situation["narration"]), "state": "pending"}],
            "lines": [],
            "outcome": "success",
            "text": "",
        }
    return {"mood": mood, "companion": companion, "panel": panel}


def scene_props(scene: dict | None, situation: dict) -> dict:
    """What video/ draws for a scene: the characters by look, and at most one companion."""
    drawn = drawn_scene(scene, situation)
    teammate = next(human for human in PROTAGONISTS if human != FIGURE)
    companion = {"robot": "robot", "teammate": teammate, "none": ""}[drawn["companion"]]
    return {
        "protagonist": FIGURE,
        "companion": companion,
        "mood": drawn["mood"],
        "panel": drawn["panel"],
    }
