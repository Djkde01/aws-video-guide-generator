"""Prompts live in pipeline/prompts/<name>.md, and the step configuration hashes those files."""

import contextlib
import json
import re
import shutil
from decimal import Decimal
from pathlib import Path

import jsonschema
import pytest

from video_guide import catalog, config, prompts
from video_guide.cost import CostLedger
from video_guide.model_call import ModelResponseInvalid
from video_guide.quotes import quote_in_document
from video_guide.scenes import MAX_CODE_CHARS
from video_guide.schemas import script_schema
from video_guide.script import FINDING_KEYS, write_script
from video_guide.series import PlannedVideo, plan_series
from video_guide.stage import StageError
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

    evaluator = prompts.load_prompt("plan-evaluator")

    for placeholder in ("{max_videos}", "{min_minutes}", "{max_minutes}"):
        assert placeholder in text
        # The evaluator judges the plan within the limits the planner was given.
        assert placeholder in evaluator
    assert "{feedback}" in prompts.load_prompt("plan-feedback")


def test_fill_replaces_only_the_named_placeholders_and_leaves_json_braces():
    template = 'At most {max_videos} videos. Example: {"videos": [{"minutes": 4}]}'

    assert prompts.fill(template, max_videos=2) == (
        'At most 2 videos. Example: {"videos": [{"minutes": 4}]}'
    )


def test_fill_never_rewrites_a_placeholder_inside_a_value():
    # A value is model or evaluator output, so a name in it stays text, whatever order it fills.
    template = "Fix {feedback} in {parts}. Example: {\"parts\": 1}"

    assert prompts.fill(template, feedback="the {parts} part", parts="cycle 2") == (
        'Fix the {parts} part in cycle 2. Example: {"parts": 1}'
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


def test_editing_a_setting_description_changes_the_plan_and_script_hashes(monkeypatch):
    # The plan prompt lists the settings, and the script prompt describes the video's own.
    before = step_config()

    settings = [dict(setting) for setting in catalog.CATALOG["settings"]]
    settings[0]["description"] += " More."
    monkeypatch.setitem(catalog.CATALOG, "settings", settings)
    after = step_config()

    assert after["plan"]["prompt_sha256"] != before["plan"]["prompt_sha256"]
    assert after["script"]["prompt_sha256"] != before["script"]["prompt_sha256"]


@pytest.mark.parametrize("edit", ["prop", "pose", "limit"])
def test_editing_a_prop_a_pose_or_a_limit_changes_the_script_hash_and_no_other(monkeypatch, edit):
    # The script prompt lists the setting's props, the poses and the limits.
    before = step_config()

    edited_catalog = json.loads(json.dumps(catalog.CATALOG))
    if edit == "prop":
        edited_catalog["settings"][1]["props"][0]["description"] += " More."
    elif edit == "pose":
        edited_catalog["poses"][0]["description"] += " More."
    else:
        edited_catalog["limits"]["label_chars"] += 1
    for key, value in edited_catalog.items():
        monkeypatch.setitem(catalog.CATALOG, key, value)
    after = step_config()

    assert after["script"]["prompt_sha256"] != before["script"]["prompt_sha256"]
    assert after["plan"] == before["plan"]


def test_the_plan_request_sends_the_prompt_file_as_written(edited, fake_bedrock):
    (edited / "plan.md").write_text(
        "Plan at most {max_videos}, {min_minutes} to {max_minutes}.\n{settings}\n{protagonists}"
    )
    (edited / "plan-evaluator.md").write_text("Check {max_videos}, {min_minutes} to {max_minutes}.")
    client = fake_bedrock(ONE_VIDEO, PASSED)

    plan_series(client, CostLedger(Decimal(50)), "doc", "Text", config.DEMO_LIMITS)

    assert client.requests[0]["system"][0]["text"] == (
        f"Plan at most 1, 3 to 4.\n{catalog.setting_lines()}\n{', '.join(catalog.PROTAGONISTS)}"
    )
    assert client.requests[1]["system"][0]["text"] == "Check 1, 3 to 4."


def test_the_image_copies_the_prompts_where_the_loader_looks():
    # The package sits at /app/video_guide in the image, so the loader looks in /prompts.
    dockerfile = (PIPELINE / "Dockerfile").read_text()

    assert "COPY src/video_guide ./video_guide" in dockerfile
    assert "WORKDIR /app" in dockerfile
    assert "COPY prompts/ /prompts/" in dockerfile
    assert Path("/app/video_guide/prompts.py").parents[2] / "prompts" == Path("/prompts")
    assert prompts.PROMPTS == Path(prompts.__file__).resolve().parents[2] / "prompts"


SCRIPT_PROMPTS = (
    "script",
    "script-feedback",
    "script-evaluator",
    "script-opener",
    "script-opener-series",
    "script-findings",
)


def test_a_keyed_prompt_reads_one_text_per_key(edited):
    (edited / "keyed.md").write_text("first: Say {this}.\n\nsecond: Say that: twice.\n")

    assert prompts.load_keyed("keyed", ("first", "second")) == {
        "first": "Say {this}.",
        "second": "Say that: twice.",
    }


def test_a_keyed_prompt_missing_a_key_fails_when_it_loads(edited):
    (edited / "keyed.md").write_text("first: Say this.\n")

    with pytest.raises(ValueError, match="keyed.md has no second"):
        prompts.load_keyed("keyed", ("first", "second"))


def test_a_keyed_prompt_line_without_a_key_fails_when_it_loads(edited):
    (edited / "keyed.md").write_text("first: Say this.\nA line with no key\n")

    with pytest.raises(ValueError, match="A line with no key"):
        prompts.load_keyed("keyed", ("first",))


def test_the_script_findings_file_holds_every_key_the_code_looks_up():
    fragments = prompts.load_keyed("script-findings", FINDING_KEYS)

    assert set(fragments) == set(FINDING_KEYS)
    assert all(fragments.values())


@pytest.mark.parametrize("name", SCRIPT_PROMPTS)
def test_each_script_prompt_is_a_file_in_the_prompts_directory(name):
    assert prompts.load_prompt(name) == (PIPELINE / "prompts" / f"{name}.md").read_text().strip()


def test_the_script_prompts_hold_the_placeholders_the_code_fills():
    text = prompts.load_prompt("script")

    for placeholder in ("{position}", "{total}", "{min_cycles}", "{max_cycles}", "{words}"):
        assert placeholder in text
    for placeholder in ("{min_cycle_words}", "{short_cycle_words}", "{max_cycle_words}"):
        assert placeholder in text
    assert "{opener_rule}" in text and "{zone_words}" in text
    feedback = prompts.load_prompt("script-feedback")
    assert "{feedback}" in feedback and "{parts}" in feedback


@pytest.mark.parametrize("setting", catalog.SETTINGS)
def test_the_script_prompt_asks_for_the_panel_only_in_the_office(fake_bedrock, setting):
    client = fake_bedrock(json.dumps({"cycles": []}))
    video = PlannedVideo(title="T", summary="S", minutes=5, setting=setting)

    with contextlib.suppress(ModelResponseInvalid):
        write_script(client, CostLedger(Decimal(50)), "v", "D", video, position=1, total=1)

    sent = client.requests[0]["system"][0]["text"]
    assert "office_panel>" not in sent and not re.search(r"\{[a-z_]+\}", sent.split("<example")[0])
    assert all(f"{p['id']}:" in sent for p in catalog.props_in(setting))
    # The panel's own limits are filled only where its rule is kept.
    assert (f"{MAX_CODE_CHARS} characters" in sent) == (setting == "office")


def test_the_script_example_is_two_chained_cycles_the_script_schema_accepts():
    text = prompts.load_prompt("script")
    example = re.search(r"<example_script>\n(.*)\n</example_script>", text, re.DOTALL)[1]
    written = json.loads(example)

    # Its document is about an MRI magnet, so the video is set in the lab.
    jsonschema.validate(written, script_schema("lab"))
    assert len(written["cycles"]) == 2
    assert "<example_document>" in text
    # Its quote comes from its own document, as a real script's must.
    document = re.search(r"<example_document>\n(.*)\n</example_document>", text, re.DOTALL)[1]
    quotes = [c["concept"]["quote"] for c in written["cycles"] if c["concept"]["quote"]]
    assert quotes and all(quote_in_document(quote, document) for quote in quotes)


@pytest.mark.parametrize("name", SCRIPT_PROMPTS)
def test_editing_a_script_prompt_file_changes_the_script_hash_and_no_other(edited, name):
    before = step_config()

    with (edited / f"{name}.md").open("a") as file:
        file.write("\nOne more line.")
    after = step_config()

    assert after["script"]["prompt_sha256"] != before["script"]["prompt_sha256"]
    assert after["plan"] == before["plan"]


def test_the_script_requests_send_the_prompt_files_as_written(edited, fake_bedrock, recorded):
    (edited / "script-evaluator.md").write_text("Check the script.")
    answer = json.loads(recorded("script_cycles"))
    document = " ".join(cycle["concept"]["quote"] for cycle in answer["cycles"])
    client = fake_bedrock(*[json.dumps(answer)] * 3)
    video = PlannedVideo(title="T", summary="S", minutes=5)

    with contextlib.suppress(StageError):
        write_script(client, CostLedger(Decimal(50)), "v", document, video, position=1, total=1)

    sent = client.requests[0]["system"][0]["text"]
    assert sent.startswith("You write the script of a narrated explainer video from a document.")
    assert "{" + "min_cycles}" not in sent and "{" + "max_cycles}" not in sent
    assert client.review_requests
    assert all(r["system"][0]["text"] == "Check the script." for r in client.review_requests)


@pytest.mark.parametrize("total", [1, 3])
def test_the_script_request_fills_the_opener_rule_from_its_files(edited, fake_bedrock, total):
    (edited / "script-opener.md").write_text("Open with a hook.")
    (edited / "script-opener-series.md").write_text("Name the set.")
    client = fake_bedrock(*[json.dumps({"cycles": []})] * 3)
    video = PlannedVideo(title="T", summary="S", minutes=5)

    with contextlib.suppress(ModelResponseInvalid):
        write_script(client, CostLedger(Decimal(50)), "v", "D", video, position=1, total=total)

    sent = client.requests[0]["system"][0]["text"]
    rule = "Open with a hook. Name the set." if total > 1 else "Open with a hook."
    assert f"- {rule}\n" in sent
    assert ("Name the set." in sent) == (total > 1)
