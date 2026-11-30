"""Prompts live in pipeline/prompts/<name>.md, and the step configuration hashes those files."""

import contextlib
import json
import re
import shutil
from decimal import Decimal
from pathlib import Path

import jsonschema
import pytest
from conftest import PLAN_PASSED

from video_guide import catalog, config, prompts
from video_guide.cost import CostLedger
from video_guide.model_call import ModelResponseInvalid
from video_guide.quotes import quote_in_document
from video_guide.scenes import MAX_CODE_CHARS
from video_guide.schemas import PLAN_CRITERIA, SCRIPT_CRITERIA, script_schema
from video_guide.script import FINDING_KEYS, write_script
from video_guide.series import PlannedVideo, plan_series
from video_guide.stage import StageError
from video_guide.step_config import step_config

PIPELINE = Path(__file__).parents[1]
PLAN_PROMPTS = ("plan", "plan-feedback", "plan-evaluator")
PASSED = PLAN_PASSED
ONE_VIDEO = json.dumps({"videos": [{"title": "T", "summary": "S", "minutes": 4}]})
HEADER_FIELDS = ("name", "description", "inputs", "outputs", "version")
# Names of model families and their makers, which only a file under prompts/models/ may hold.
MODEL_NAMES = re.compile(r"\b(mistral|claude|anthropic|gpt|openai|llama|nova|gemini)\b", re.I)
COMPACT_RULE = (
    "Write the JSON compact, on one line: no spaces, tabs or line breaks between its parts."
)


def headed(prompt: str, body: str, **fields: str) -> str:
    """A prompt file: its header, with every field unless one is given as empty, then its body."""
    values = {"name": prompt, "description": "D", "inputs": "none", "outputs": "O", "version": "1"}
    values.update(fields)
    lines = [f"{key}: {value}" for key, value in values.items() if value]
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def body_of(path: Path) -> str:
    return path.read_text().split("\n---\n", 1)[1].strip()


def prompt_names() -> list[str]:
    files = prompts.PROMPTS.rglob("*.md")
    return sorted(str(path.relative_to(prompts.PROMPTS).with_suffix("")) for path in files)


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
    assert prompts.load_prompt(name) == body_of(PIPELINE / "prompts" / f"{name}.md")
    assert prompts.load_prompt(name)


def test_the_plan_prompt_holds_the_placeholders_the_code_fills():
    text = prompts.load_prompt("plan")

    evaluator = prompts.load_prompt("plan-evaluator")

    for placeholder in ("{max_videos}", "{min_minutes}", "{max_minutes}"):
        assert placeholder in text
        # The evaluator judges the plan within the limits the planner was given.
        assert placeholder in evaluator
    assert "{feedback}" in prompts.load_prompt("plan-feedback")


def test_the_plan_prompt_holds_the_catalog_placeholders_the_code_fills():
    text = prompts.load_prompt("plan")

    assert "{settings}" in text and "{protagonists}" in text


def rubric(name: str) -> dict[str, str]:
    """Each criterion of a rubric, by its id, with its text: the `### <id>` sections of its
    `## Criteria` section, in order."""
    text = prompts.load_prompt(name)
    criteria = re.search(r"^## Criteria\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert criteria, f"{name}.md has no ## Criteria section"
    sections = re.split(r"^### ", criteria[1], flags=re.M)[1:]
    return {section.split("\n", 1)[0].strip(): section for section in sections}


def bullets_under(label: str, section: str) -> list[str]:
    """The `- ` lines right under a `<label>:` line of a criterion."""
    found = re.search(rf"^{re.escape(label)}:\n((?:- .*\n?(?:  .*\n?)*)+)", section, re.M)
    return re.findall(r"^- .*", found[1], re.M) if found else []


@pytest.mark.parametrize(
    ("name", "criteria"),
    [("plan-evaluator", PLAN_CRITERIA), ("script-evaluator", SCRIPT_CRITERIA)],
    ids=["plan-evaluator", "script-evaluator"],
)
def test_each_rubric_criterion_is_a_question_with_a_do_and_a_dont_list(name, criteria):
    sections = rubric(name)

    # Exactly the ids the schema accepts, in its order: code scores them by id.
    assert list(sections) == criteria
    for criterion, section in sections.items():
        question = re.search(r"^Question: (.+)$", section, re.M)
        assert question and question[1].endswith("?"), f"{name}.md {criterion}: no question"
        assert bullets_under("Do", section), f"{name}.md {criterion}: no Do list"
        assert bullets_under("Don't", section), f"{name}.md {criterion}: no Don't list"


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
        headed(
            "plan",
            "Plan at most {max_videos}, {min_minutes} to {max_minutes}."
            "\n{settings}\n{protagonists}",
        )
    )
    (edited / "plan-evaluator.md").write_text(
        headed("plan-evaluator", "Check {max_videos}, {min_minutes} to {max_minutes}.")
    )
    client = fake_bedrock(ONE_VIDEO, PASSED)

    plan_series(client, CostLedger(Decimal(50)), "doc", "Text", config.DEMO_LIMITS)

    # The file as written; the evaluator's then followed by the family's rules for evaluators.
    assert client.requests[0]["system"][0]["text"] == (
        f"Plan at most 1, 3 to 4.\n{catalog.setting_lines()}\n{', '.join(catalog.PROTAGONISTS)}"
    )
    assert client.requests[1]["system"][0]["text"] == prompts.with_model_rules(
        "Check 1, 3 to 4.", prompts.EVALUATOR
    )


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
    text = "first: Say {this}.\n\nsecond: Say that: twice.\n"
    (edited / "keyed.md").write_text(headed("keyed", text))

    assert prompts.load_keyed("keyed", ("first", "second")) == {
        "first": "Say {this}.",
        "second": "Say that: twice.",
    }


def test_a_keyed_prompt_missing_a_key_fails_when_it_loads(edited):
    (edited / "keyed.md").write_text(headed("keyed", "first: Say this.\n"))

    with pytest.raises(ValueError, match="keyed.md has no second"):
        prompts.load_keyed("keyed", ("first", "second"))


def test_a_keyed_prompt_line_without_a_key_fails_when_it_loads(edited):
    (edited / "keyed.md").write_text(headed("keyed", "first: Say this.\nA line with no key\n"))

    with pytest.raises(ValueError, match="A line with no key"):
        prompts.load_keyed("keyed", ("first",))


def test_the_script_findings_file_holds_every_key_the_code_looks_up():
    fragments = prompts.load_keyed("script-findings", FINDING_KEYS)

    assert set(fragments) == set(FINDING_KEYS)
    assert all(fragments.values())


@pytest.mark.parametrize("name", SCRIPT_PROMPTS)
def test_each_script_prompt_is_a_file_in_the_prompts_directory(name):
    assert prompts.load_prompt(name) == body_of(PIPELINE / "prompts" / f"{name}.md")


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


def sent_script_prompt(fake_bedrock, setting: str) -> str:
    client = fake_bedrock(json.dumps({"cycles": []}))
    video = PlannedVideo(title="T", summary="S", minutes=5, setting=setting)
    with contextlib.suppress(ModelResponseInvalid):
        write_script(client, CostLedger(Decimal(50)), "v", "D", video, position=1, total=1)
    return client.requests[0]["system"][0]["text"]


def test_the_script_prompt_describes_each_state_of_a_prop_the_catalog_describes(
    fake_bedrock, monkeypatch
):
    # The Script step reads what each state looks like and means, not only its id (owner,
    # 2026-11-27: "darle al step encargado de ello un mejor contexto").
    settings = json.loads(json.dumps(catalog.CATALOG["settings"]))
    lab = next(setting for setting in settings if setting["id"] == "lab")
    coil = lab["props"][0]
    coil["state_descriptions"] = {state: f"What {state} shows." for state in coil["states"]}
    lab["props"][1].pop("state_descriptions", None)
    monkeypatch.setitem(catalog.CATALOG, "settings", settings)

    sent = sent_script_prompt(fake_bedrock, "lab")

    assert f"  - {coil['id']}: {coil['description']}\n" in sent
    for state in coil["states"]:
        assert f"    - {state}: What {state} shows.\n" in sent
    # A prop the catalog gives no state descriptions keeps its states as ids.
    other = lab["props"][1]
    states = ", ".join(other["states"])
    assert f"  - {other['id']}: {other['description']} States: {states}." in sent


@pytest.mark.parametrize("setting", catalog.SETTINGS)
def test_the_script_prompt_keeps_the_label_rule_of_its_setting_only(fake_bedrock, setting):
    # The generic setting's props are symbols, exempt from one label per prop (owner,
    # 2026-11-28); every other setting's props are the things they draw.
    text = prompts.load_prompt("script")
    blocks = {
        tag: re.findall(rf"<{tag}>\n(.*?)</{tag}>", text, re.S)
        for tag in ("thing_props", "symbol_props")
    }
    sent = sent_script_prompt(fake_bedrock, setting)

    kept, dropped = ("symbol_props", "thing_props")[:: 1 if setting == "generic" else -1]
    assert blocks[kept] and blocks[dropped]
    assert "_props>" not in sent
    labels = catalog.MAX_LABEL_CHARS
    assert all(block.replace("{label_chars}", str(labels)) in sent for block in blocks[kept])
    assert not any(block.split("\n")[0] in sent for block in blocks[dropped])


def test_script_catalog_state_descriptions_describe_exactly_each_props_states():
    # Guards the descriptions once they are merged into video/src/settings.json.
    for setting in catalog.CATALOG["settings"]:
        for prop in setting["props"]:
            described = prop.get("state_descriptions")
            if described is not None:
                assert list(described) == prop["states"], prop["id"]
                assert all(text.strip() for text in described.values()), prop["id"]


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
    (edited / "script-evaluator.md").write_text(headed("script-evaluator", "Check the script."))
    answer = json.loads(recorded("script_cycles"))
    document = " ".join(cycle["concept"]["quote"] for cycle in answer["cycles"])
    client = fake_bedrock(*[json.dumps(answer)] * 3)
    video = PlannedVideo(title="T", summary="S", minutes=5)

    with contextlib.suppress(StageError):
        write_script(client, CostLedger(Decimal(50)), "v", document, video, position=1, total=1)

    sent = client.requests[0]["system"][0]["text"]
    assert sent.startswith("You are a scriptwriter of narrated explainer videos in Spanish.")
    assert "{" + "min_cycles}" not in sent and "{" + "max_cycles}" not in sent
    assert client.review_requests
    checked = prompts.with_model_rules("Check the script.", prompts.EVALUATOR)
    assert all(r["system"][0]["text"] == checked for r in client.review_requests)


@pytest.mark.parametrize("total", [1, 3])
def test_the_script_request_fills_the_opener_rule_from_its_files(edited, fake_bedrock, total):
    (edited / "script-opener.md").write_text(headed("script-opener", "Open with a hook."))
    (edited / "script-opener-series.md").write_text(headed("script-opener-series", "Name the set."))
    client = fake_bedrock(*[json.dumps({"cycles": []})] * 3)
    video = PlannedVideo(title="T", summary="S", minutes=5)

    with contextlib.suppress(ModelResponseInvalid):
        write_script(client, CostLedger(Decimal(50)), "v", "D", video, position=1, total=total)

    sent = client.requests[0]["system"][0]["text"]
    rule = "Open with a hook. Name the set." if total > 1 else "Open with a hook."
    assert f"- {rule}\n" in sent
    assert ("Name the set." in sent) == (total > 1)


def test_header_every_prompt_file_has_every_field():
    names = prompt_names()

    assert "models/mistral" in names
    for name in names:
        header = prompts.prompt_header(name)
        assert all(header.get(field) for field in HEADER_FIELDS), name
        assert header["name"] == name


@pytest.mark.parametrize("name", prompt_names())
def test_header_is_never_sent_to_the_model(name):
    text = prompts.load_prompt(name)

    assert text == body_of(prompts.PROMPTS / f"{name}.md")
    assert not text.startswith("---")
    assert not re.search(r"^version: ", text, re.MULTILINE)


@pytest.mark.parametrize("name", prompt_names())
def test_header_names_every_placeholder_of_its_body_as_an_input(name):
    inputs = prompts.prompt_header(name)["inputs"]

    for placeholder in re.findall(r"\{([a-z_]+)\}", prompts.load_prompt(name)):
        assert re.search(rf"\b{placeholder}\b", inputs), f"{name}.md: {placeholder} not in inputs"


@pytest.mark.parametrize("field", HEADER_FIELDS)
def test_header_missing_a_field_fails_when_the_prompt_loads(edited, field):
    (edited / "plan.md").write_text(headed("plan", "Plan.", **{field: ""}))

    with pytest.raises(ValueError, match=f"plan.md header has no {field}"):
        prompts.load_prompt("plan")


def test_header_missing_fails_when_the_prompt_loads(edited):
    (edited / "plan.md").write_text("Plan with no header.")

    with pytest.raises(ValueError, match="plan.md has no header"):
        prompts.load_prompt("plan")


def test_header_naming_another_prompt_fails_when_the_prompt_loads(edited):
    (edited / "plan.md").write_text(headed("script", "Plan."))

    with pytest.raises(ValueError, match="plan.md header names script"):
        prompts.load_prompt("plan")


@pytest.mark.parametrize(
    ("model_id", "family"),
    [
        ("mistral.mistral-large-3-675b-instruct", "mistral"),
        # A cross-region inference profile names its region first.
        ("us.anthropic.claude-sonnet-4-5-20250929-v1:0", "anthropic"),
    ],
)
def test_model_rules_family_comes_from_the_model_id(model_id, family):
    assert prompts.model_family(model_id) == family


def test_model_rules_of_the_configured_family_follow_every_system_prompt(edited, fake_bedrock):
    (edited / "models" / "mistral.md").write_text(headed("models/mistral", "Answer in JSON only."))
    client = fake_bedrock(ONE_VIDEO, PASSED)

    plan_series(client, CostLedger(Decimal(50)), "doc", "Text", config.DEMO_LIMITS)

    assert len(client.requests) == 2
    for request in client.requests:
        system = request["system"][0]["text"]
        assert system.endswith("\n\nAnswer in JSON only.")
        assert system.count("Answer in JSON only.") == 1


def test_model_rules_of_a_family_with_no_file_add_nothing(edited, fake_bedrock, monkeypatch):
    (edited / "models" / "mistral.md").write_text(headed("models/mistral", "Answer in JSON only."))
    monkeypatch.setattr(config, "SCRIPT_MODEL_ID", "us.anthropic.claude-sonnet-4-5-20250929-v1:0")
    client = fake_bedrock(ONE_VIDEO, PASSED)

    plan_series(client, CostLedger(Decimal(50)), "doc", "Text", config.DEMO_LIMITS)

    assert all("Answer in JSON only." not in r["system"][0]["text"] for r in client.requests)


def test_model_rules_for_mistral_ask_only_the_evaluators_for_compact_json(fake_bedrock, recorded):
    # On 2026-11-29 the rule cut evaluator answers from 11 of 20 to 3 of 20, but with it the
    # script writer's answer was cut at its ceiling in 2 of 7 calls, and in 0 of 10 without it.
    plan = fake_bedrock(ONE_VIDEO, PASSED)
    plan_series(plan, CostLedger(Decimal(50)), "doc", "Text", config.DEMO_LIMITS)
    answer = json.loads(recorded("script_cycles"))
    document = " ".join(cycle["concept"]["quote"] for cycle in answer["cycles"])
    written = fake_bedrock(*[json.dumps(answer)] * 3)
    video = PlannedVideo(title="T", summary="S", minutes=5)
    with contextlib.suppress(StageError):
        write_script(written, CostLedger(Decimal(50)), "v", document, video, position=1, total=1)

    assert prompts.model_rules(prompts.EVALUATOR) == COMPACT_RULE
    assert prompts.model_rules(prompts.WRITER) == ""
    assert prompts.prompt_header("models/mistral")["version"] == "1.2.0"
    writers = [plan.requests[0], *written.requests]
    evaluators = [plan.requests[1], *written.review_requests]
    assert written.review_requests
    for request in writers:
        assert COMPACT_RULE not in request["system"][0]["text"]
    for request in evaluators:
        assert request["system"][0]["text"].endswith(f"\n\n{COMPACT_RULE}")
    for request in writers + evaluators:
        assert not re.search(r"</?(writer|evaluator)>", request["system"][0]["text"])


def test_model_rules_keep_each_tagged_block_for_its_role_and_untagged_text_for_all(edited):
    rules = "All.\n<writer>\nW.\n</writer>\n<evaluator>\nE.\n</evaluator>\n"
    (edited / "models" / "mistral.md").write_text(headed("models/mistral", rules))

    assert prompts.with_model_rules("S", prompts.WRITER) == "S\n\nAll.\nW."
    assert prompts.with_model_rules("S", prompts.EVALUATOR) == "S\n\nAll.\nE."


def test_model_rules_a_role_with_no_text_adds_nothing(edited):
    (edited / "models" / "mistral.md").write_text(
        headed("models/mistral", "<evaluator>\nE.\n</evaluator>\n")
    )

    assert prompts.with_model_rules("S", prompts.WRITER) == "S"


def test_model_rules_an_unknown_role_fails(edited):
    with pytest.raises(ValueError, match="narrator"):
        prompts.with_model_rules("S", "narrator")


def test_model_rules_moved_to_another_role_change_both_prompt_hashes(edited):
    before = step_config()

    (edited / "models" / "mistral.md").write_text(headed("models/mistral", COMPACT_RULE))
    after = step_config()

    assert after["plan"]["prompt_sha256"] != before["plan"]["prompt_sha256"]
    assert after["script"]["prompt_sha256"] != before["script"]["prompt_sha256"]


def test_model_rules_base_prompts_name_no_model():
    for name in prompt_names():
        if not name.startswith("models/"):
            assert not MODEL_NAMES.search(prompts.load_prompt(name)), name


def test_model_rules_are_part_of_both_prompt_hashes(edited):
    before = step_config()

    (edited / "models" / "mistral.md").write_text(headed("models/mistral", "Answer in JSON only."))
    after = step_config()

    assert after["plan"]["prompt_sha256"] != before["plan"]["prompt_sha256"]
    assert after["script"]["prompt_sha256"] != before["script"]["prompt_sha256"]


def test_model_rules_reach_the_image_with_the_prompts():
    # COPY prompts/ /prompts/ copies the models/ subdirectory with the rest.
    assert "COPY prompts/ /prompts/" in (PIPELINE / "Dockerfile").read_text()
    assert prompts.MODELS == prompts.PROMPTS / "models"
    assert (PIPELINE / "prompts" / "models" / "mistral.md").is_file()
