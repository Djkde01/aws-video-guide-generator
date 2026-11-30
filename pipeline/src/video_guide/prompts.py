"""Every model prompt is a file at pipeline/prompts/<name>.md, so the owner reviews it as text.

Each file opens with a header between two `---` lines, one `field: value` per line: name,
description, inputs, outputs and version. The loader checks it and never sends it to the model.
The rules of one model family live apart, in prompts/models/<family>.md, and follow every system
prompt sent to that family, so a base prompt never names a model. Each call names its role: text
in a <writer> or <evaluator> block reaches only that role's calls, text outside any block every
call.

The loader looks two levels above this package: pipeline/prompts/ in the repository, and
/prompts/ in the Lambda image, where the package sits at /app/video_guide.
"""

import re
from pathlib import Path

from video_guide import config

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
MODELS = PROMPTS / "models"
HEADER_FIELDS = ("name", "description", "inputs", "outputs", "version")
# A cross-region inference profile names its region before the model's maker.
REGION_PREFIXES = {"us", "eu", "apac", "global"}
# Who a model call is: a writer of a plan or script, or an evaluator of one.
WRITER, EVALUATOR = "writer", "evaluator"
ROLES = (WRITER, EVALUATOR)


def _read(name: str) -> tuple[dict[str, str], str]:
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    header, closed, body = text.removeprefix("---\n").partition("\n---\n")
    if not text.startswith("---\n") or not closed:
        raise ValueError(f"{name}.md has no header")
    fields = {}
    for line in header.splitlines():
        field, colon, value = line.partition(": ")
        if not colon:
            raise ValueError(f"{name}.md header has a line with no field: {line}")
        fields[field] = value.strip()
    if missing := [field for field in HEADER_FIELDS if not fields.get(field)]:
        raise ValueError(f"{name}.md header has no {', '.join(missing)}")
    if fields["name"] != name:
        raise ValueError(f"{name}.md header names {fields['name']}")
    return fields, body.strip()


def load_prompt(name: str) -> str:
    """The prompt's text without its header."""
    return _read(name)[1]


def prompt_header(name: str) -> dict[str, str]:
    return _read(name)[0]


def model_family(model_id: str) -> str:
    parts = model_id.split(".")
    return parts[1] if parts[0] in REGION_PREFIXES and len(parts) > 1 else parts[0]


def model_rules_name() -> str:
    return f"models/{model_family(config.SCRIPT_MODEL_ID)}"


def model_rules(role: str) -> str:
    """The rules of the configured model's family for this role, or nothing when it has none."""
    if role not in ROLES:
        raise ValueError(f"No model call has the role {role}")
    name = model_rules_name()
    if not (PROMPTS / f"{name}.md").is_file():
        return ""
    rules = load_prompt(name)
    for tag in ROLES:
        keep = r"\1" if tag == role else ""
        rules = re.sub(rf"<{tag}>\n?(.*?)</{tag}>\n?", keep, rules, flags=re.DOTALL)
    return rules.strip()


def with_model_rules(system: str, role: str) -> str:
    rules = model_rules(role)
    return f"{system}\n\n{rules}" if rules else system


def prompt_versions(names: tuple[str, ...]) -> dict[str, str]:
    """The version of each prompt named, and of the model rules file when there is one."""
    rules = model_rules_name()
    used = (*names, rules) if (PROMPTS / f"{rules}.md").is_file() else names
    return {name: prompt_header(name)["version"] for name in used}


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
    """Replace each {name} given, and nothing else, so an example's JSON braces stay as written.

    One pass over the template: a value is never scanned again, so a {name} in it stays text.
    """
    for name in values:
        if f"{{{name}}}" not in template:
            raise ValueError(f"The prompt has no {{{name}}} placeholder")
    if not values:
        return template
    names = "|".join(map(re.escape, values))
    return re.sub(rf"\{{({names})\}}", lambda found: str(values[found[1]]), template)
