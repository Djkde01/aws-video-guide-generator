"""Check the vector scene of each moment, and resolve its characters for the render.

A scene is the protagonist at the desk, an optional companion, and one panel the script model
fills. video/src/scenes.tsx draws it. A scene that breaks its panel falls back to a task list
that restates its moment, so a frame never shows text that overflows or makes no sense.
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


def _restated(moment: dict) -> str:
    """The moment in a few words: its card's headline, or the start of its narration."""
    card = moment.get("card")
    headline = card and card["template"] != "quote" and (card["title"] or card["text"]).strip()
    said = headline or next(iter(sentences(moment["narration"])), "")
    return " ".join(said.split()[:MAX_PANEL_WORDS])


def drawn_scene(scene: dict | None, moment: dict) -> dict:
    """The scene as it may be drawn.

    An unknown mood or companion becomes neutral or none. A panel that breaks its kind, or a
    moment with no scene at all, as in scripts stored before scenes, shows a task list that
    restates the moment.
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
            "items": [{"text": _restated(moment), "state": "pending"}],
            "lines": [],
            "outcome": "success",
            "text": "",
        }
    return {"mood": mood, "companion": companion, "panel": panel}


def protagonist_of(script: dict) -> str:
    """The video's human protagonist. Scripts stored before scenes default to the female one."""
    protagonist = script.get("protagonist")
    return protagonist if protagonist in PROTAGONISTS else PROTAGONISTS[0]


def scene_props(scene: dict | None, moment: dict, protagonist: str) -> dict:
    """What video/ draws for a scene: the characters by look, and at most one companion."""
    drawn = drawn_scene(scene, moment)
    teammate = next(human for human in PROTAGONISTS if human != protagonist)
    companion = {"robot": "robot", "teammate": teammate, "none": ""}[drawn["companion"]]
    return {
        "protagonist": protagonist,
        "companion": companion,
        "mood": drawn["mood"],
        "panel": drawn["panel"],
    }
