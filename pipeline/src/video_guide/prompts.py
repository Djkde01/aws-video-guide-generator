"""Every model prompt is a file at pipeline/prompts/<name>.md, so the owner reviews it as text.

The loader looks two levels above this package: pipeline/prompts/ in the repository, and
/prompts/ in the Lambda image, where the package sits at /app/video_guide.
"""

from pathlib import Path

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


def load_prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8").strip()


def load_keyed(name: str, keys: tuple[str, ...]) -> dict[str, str]:
    """Read a file of `key: text` lines, failing at once on a line with no key or a missing key."""
    texts = {}
    for line in filter(None, load_prompt(name).splitlines()):
        key, colon, text = line.partition(": ")
        if not colon or " " in key:
            raise ValueError(f"{name}.md has a line with no key: {line}")
        texts[key] = text
    if missing := [key for key in keys if key not in texts]:
        raise ValueError(f"{name}.md has no {', '.join(missing)}")
    return texts


def fill(template: str, **values: object) -> str:
    """Replace each {name} given, and nothing else, so an example's JSON braces stay as written."""
    for name, value in values.items():
        placeholder = f"{{{name}}}"
        if placeholder not in template:
            raise ValueError(f"The prompt has no {placeholder} placeholder")
        template = template.replace(placeholder, str(value))
    return template
