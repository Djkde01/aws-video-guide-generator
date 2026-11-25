"""Prompts live in pipeline/prompts/<name>.md, and the step configuration hashes those files."""

import json
import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from video_guide import config, prompts
from video_guide.cost import CostLedger
from video_guide.series import plan_series
from video_guide.step_config import step_config

PIPELINE = Path(__file__).parents[1]
PLAN_PROMPTS = ("plan", "plan-feedback", "plan-evaluator")
PASSED = json.dumps({"pass": True, "remarks": []})
ONE_VIDEO = json.dumps({"videos": [{"title": "T", "summary": "S", "minutes": 4}]})


@pytest.fixture
def edited(tmp_path, monkeypatch):
    """A copy of the prompts directory the loader reads instead, so a test can edit it."""
    copy = tmp_path / "prompts"
    shutil.copytree(prompts.PROMPTS, copy)
    monkeypatch.setattr(prompts, "PROMPTS", copy)
    return copy


@pytest.mark.parametrize("name", PLAN_PROMPTS)
def test_each_plan_prompt_is_a_file_in_the_prompts_directory(name):
    assert prompts.PROMPTS == PIPELINE / "prompts"
    assert prompts.load_prompt(name) == (PIPELINE / "prompts" / f"{name}.md").read_text().strip()
    assert prompts.load_prompt(name)


def test_the_plan_prompt_holds_the_placeholders_the_code_fills():
    text = prompts.load_prompt("plan")

    for placeholder in ("{max_videos}", "{min_minutes}", "{max_minutes}"):
        assert placeholder in text
    assert "{feedback}" in prompts.load_prompt("plan-feedback")


def test_fill_replaces_only_the_named_placeholders_and_leaves_json_braces():
    template = 'At most {max_videos} videos. Example: {"videos": [{"minutes": 4}]}'

    assert prompts.fill(template, max_videos=2) == (
        'At most 2 videos. Example: {"videos": [{"minutes": 4}]}'
    )


def test_fill_refuses_a_template_missing_a_placeholder():
    with pytest.raises(ValueError, match="max_videos"):
        prompts.fill("No placeholder here.", max_videos=2)


def test_an_unknown_prompt_name_is_refused():
    with pytest.raises(FileNotFoundError):
        prompts.load_prompt("no-such-stage")


@pytest.mark.parametrize("name", PLAN_PROMPTS)
def test_editing_a_plan_prompt_file_changes_the_plan_hash_and_no_other(edited, name):
    before = step_config()

    with (edited / f"{name}.md").open("a") as file:
        file.write("\nOne more line.")
    after = step_config()

    assert after["plan"]["prompt_sha256"] != before["plan"]["prompt_sha256"]
    assert after["script"] == before["script"]


def test_the_plan_request_sends_the_prompt_file_as_written(edited, fake_bedrock):
    (edited / "plan.md").write_text("Plan at most {max_videos}, {min_minutes} to {max_minutes}.")
    (edited / "plan-evaluator.md").write_text("Check the plan.")
    client = fake_bedrock(ONE_VIDEO, PASSED)

    plan_series(client, CostLedger(Decimal(50)), "doc", "Text", config.DEMO_LIMITS)

    assert client.requests[0]["system"][0]["text"] == "Plan at most 1, 3 to 4."
    assert client.requests[1]["system"][0]["text"] == "Check the plan."


def test_the_image_copies_the_prompts_where_the_loader_looks():
    # The package sits at /app/video_guide in the image, so the loader looks in /prompts.
    dockerfile = (PIPELINE / "Dockerfile").read_text()

    assert "COPY src/video_guide ./video_guide" in dockerfile
    assert "WORKDIR /app" in dockerfile
    assert "COPY prompts/ /prompts/" in dockerfile
    assert Path("/app/video_guide/prompts.py").parents[2] / "prompts" == Path("/prompts")
    assert prompts.PROMPTS == Path(prompts.__file__).resolve().parents[2] / "prompts"
