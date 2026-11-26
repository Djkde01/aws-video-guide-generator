"""The closed catalog of settings and figures, read from the file video/ draws them from.

video/src/settings.json is the single source: video/ draws what it lists, and the pipeline
describes it to the model and checks what the model chose against it. The Plan stage picks one
setting and one protagonist per video; anything outside the catalog becomes its fallback.
"""

import json
from pathlib import Path


def located(module: Path) -> Path:
    """Where the catalog sits seen from a module of this package.

    Two levels above the package, as the prompts, then video/src/: pipeline/../video/src/ in the
    repository, and /video/src/ in the Lambda image, where the package sits at /app/video_guide
    and the parent of / is / itself. The Dockerfile copies the file there.
    """
    return module.parents[2].parent / "video" / "src" / "settings.json"


CATALOG_FILE = located(Path(__file__).resolve())
CATALOG = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
SETTINGS = [setting["id"] for setting in CATALOG["settings"]]
FALLBACK_SETTING = CATALOG["fallback"]
# The people a scene can draw as its protagonist; the first one is the default.
PROTAGONISTS = CATALOG["protagonists"]
POSES = [pose["id"] for pose in CATALOG["poses"]]
# How many props one scene shows, and how long a prop's label may be.
MAX_PROPS = CATALOG["limits"]["props_per_scene"]
MAX_LABEL_CHARS = CATALOG["limits"]["label_chars"]


def setting_of(name: object) -> str:
    return name if name in SETTINGS else FALLBACK_SETTING


def protagonist_of(name: object) -> str:
    return name if name in PROTAGONISTS else PROTAGONISTS[0]


def setting_lines() -> str:
    """One line per setting, `id: description`, for a prompt."""
    return "\n".join(f"{s['id']}: {s['description']}" for s in CATALOG["settings"])


def _setting(name: str) -> dict:
    return next(s for s in CATALOG["settings"] if s["id"] == setting_of(name))


def props_in(setting: str) -> list[dict]:
    """The props a setting holds, in the catalog's order; an unknown setting is the fallback."""
    return _setting(setting)["props"]


def setting_description(setting: str) -> str:
    return _setting(setting)["description"]


def prop_lines(setting: str) -> str:
    """One line per prop of a setting, `id: description States: a, b.`, for a prompt."""
    return "\n".join(
        f"  - {p['id']}: {p['description']} States: {', '.join(p['states'])}."
        for p in props_in(setting)
    )


def pose_lines() -> str:
    return "\n".join(f"  - {pose['id']}: {pose['description']}" for pose in CATALOG["poses"])
