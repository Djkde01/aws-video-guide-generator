"""Every model prompt is a file at pipeline/prompts/<name>.md, so the owner reviews it as text.

The loader looks two levels above this package: pipeline/prompts/ in the repository, and
/prompts/ in the Lambda image, where the package sits at /app/video_guide.
"""

from pathlib import Path

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


def load_prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8").strip()


def fill(template: str, **values: object) -> str:
    """Replace each {name} given, and nothing else, so an example's JSON braces stay as written."""
    for name, value in values.items():
        placeholder = f"{{{name}}}"
        if placeholder not in template:
            raise ValueError(f"The prompt has no {placeholder} placeholder")
        template = template.replace(placeholder, str(value))
    return template
