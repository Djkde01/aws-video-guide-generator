"""docs/TUNING.md names every tuned number of the pipeline, the render Lambdas and the workflow.

A constant added to code without a row, or changed without its row, fails here, so the table
never drifts from the code it explains.
"""

import ast
import dataclasses
import importlib
import pathlib
import pkgutil
import re
from collections import Counter
from decimal import Decimal

from botocore.config import Config

import video_guide

ROOT = pathlib.Path(__file__).parents[2]
TUNING = ROOT / "docs" / "TUNING.md"
STACK = ROOT / "infra" / "lib" / "video-guide-stack.ts"
SOURCES = ("measured", "quota", "chosen", "fixed")
ROW = re.compile(r"^\| `([^`]+)` \| `([^`]+)` \| (\w+) \| ([^|]+?) \| ([^|]*?) \|$", re.MULTILINE)
NUMBER = (int, float, Decimal)
NESTED = (*NUMBER, dict, tuple)
# A constant of a JavaScript or TypeScript file: a number, or a number written as a string.
FILE_CONSTANT = re.compile(r'^(?:export )?const ([A-Z][A-Z0-9_]*) = ("?[\d_.]+"?);$', re.MULTILINE)
# Workflow settings written inline in the stack, as `key: value` with a digit in the value.
STACK_SETTING = re.compile(
    r"\b(timeout|memorySize|storageGiB|maxAttempts|interval|backoffRate|passwordLength"
    r'|RENDER_CONCURRENCY|MAX_VIDEOS|MIN_MINUTES|MAX_MINUTES)"?\s*:\s*([^,}\n]*\d[^,}\n]*)'
)


def rows() -> dict[str, tuple[str, str, str, str]]:
    found = ROW.findall(TUNING.read_text(encoding="utf-8"))
    keys = [key for key, *_ in found]
    assert len(keys) == len(set(keys)), "a constant has two rows"
    return {key: tuple(rest) for key, *rest in found}


def _leaves(name: str, value):
    """The numbers a constant holds, each under its dotted path."""
    if isinstance(value, bool):
        return
    if isinstance(value, NUMBER) or (
        isinstance(value, tuple) and value and all(isinstance(v, NUMBER) for v in value)
    ):
        yield name, value
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        for field in dataclasses.fields(value):
            yield from _leaves(f"{name}.{field.name}", getattr(value, field.name))
    elif isinstance(value, Config):
        yield from _leaves(name, value._user_provided_options)
    elif isinstance(value, dict) and all(isinstance(v, NESTED) for v in value.values()):
        for key, item in value.items():
            yield from _leaves(f"{name}.{key}", item)


def _module_names(tree: ast.Module):
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
        for target in targets:
            for name in target.elts if isinstance(target, ast.Tuple) else [target]:
                # A private name is a step of a derivation; its public result has the row.
                if isinstance(name, ast.Name) and name.id.isupper() and not name.id.startswith("_"):
                    yield name.id


def python_constants() -> dict[str, str]:
    found = {}
    for module_info in pkgutil.walk_packages(video_guide.__path__, "video_guide."):
        module = importlib.import_module(module_info.name)
        tree = ast.parse(pathlib.Path(module.__file__).read_text(encoding="utf-8"))
        short = module_info.name.removeprefix("video_guide.")
        for name in _module_names(tree):
            for path, value in _leaves(f"{short}.{name}", getattr(module, name)):
                found[path] = str(value)
    return found


def file_constants() -> dict[str, str]:
    found = {}
    for path in [*sorted((ROOT / "video" / "lambda").glob("*.mjs")), STACK]:
        for name, value in FILE_CONSTANT.findall(path.read_text(encoding="utf-8")):
            found[f"{path.name}:{name}"] = value.replace("_", "").strip('"')
    return found


def stack_settings() -> Counter:
    text = STACK.read_text(encoding="utf-8")
    return Counter(f"{key}: {value.strip()}" for key, value in STACK_SETTING.findall(text))


def test_tuning_doc_names_every_constant_with_its_value():
    documented = rows()
    code = {**python_constants(), **file_constants()}

    missing = sorted(set(code) - set(documented))
    assert not missing, f"constants with no row in docs/TUNING.md: {missing}"
    differ = {key: (documented[key][0], value) for key, value in code.items()}
    differ = {key: pair for key, pair in differ.items() if pair[0] != pair[1]}
    assert not differ, f"rows whose value differs from the code (doc, code): {differ}"


def test_tuning_doc_names_every_inline_workflow_setting():
    documented = Counter(value for key, (value, *_) in rows().items() if key.startswith("stack "))
    text = STACK.read_text(encoding="utf-8")

    missing = stack_settings() - documented
    assert not missing, f"workflow settings with no row in docs/TUNING.md: {sorted(missing)}"
    stale = [value for value, count in documented.items() if text.count(value) < count]
    assert not stale, f"workflow rows not found in the stack: {stale}"


def test_tuning_doc_rows_name_their_source_and_evidence():
    for key, (_, source, evidence, recommendation) in rows().items():
        assert source in SOURCES, f"{key}: source {source!r} is not one of {SOURCES}"
        assert evidence.strip(), f"{key}: no evidence"
        if source == "measured":
            assert re.search(r"\d{4}-\d{2}-\d{2}", evidence), f"{key}: a measurement needs a date"
        if source == "chosen":
            assert recommendation.strip(), f"{key}: a chosen value needs a recommendation"


def test_tuning_doc_rows_name_only_constants_of_the_code():
    code = {**python_constants(), **file_constants()}

    unknown = [key for key in rows() if not key.startswith("stack ") and key not in code]
    assert not unknown, f"rows naming no constant of the code: {unknown}"
