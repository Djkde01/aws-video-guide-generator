import json
import re
from decimal import Decimal
from pathlib import Path

import pytest
from conftest import PLAN_PASSED as PASSED
from conftest import Cut, plan_review

from video_guide import config
from video_guide.cost import CostLedger, SpendLimitExceeded
from video_guide.limits import Limits
from video_guide.model_call import ModelResponseInvalid
from video_guide.prompts import EVALUATOR, fill, load_prompt, with_model_rules
from video_guide.schemas import PLAN_CRITERIA, PLAN_REVIEW_SCHEMA, SERIES_SCHEMA
from video_guide.series import plan_series
from video_guide.stage import StageError


def ledger():
    return CostLedger(limit_usd=Decimal("50"))


def videos(*minutes):
    return json.dumps(
        {
            "videos": [
                {"title": f"T{i}", "summary": "S", "minutes": m} for i, m in enumerate(minutes)
            ]
        }
    )


def plan(fake_bedrock, response, limits=config.DEFAULT_LIMITS):
    return plan_series(fake_bedrock(response, PASSED), ledger(), "doc", "Document text", limits)


def review(*remarks):
    """A review leaving one criterion unmet per remark, in the rubric's order, the rest met."""
    return plan_review(dict(zip(PLAN_CRITERIA, remarks, strict=False)))


def unmet_of(result):
    """The unmet criteria the evaluator wrote evidence for, as the remarks review takes."""
    return [
        {"video": c["video"], "evidence": c["evidence"]}
        for c in result.criteria
        if not c["met"]
    ]


def schema_of(request):
    return json.loads(request["outputConfig"]["textFormat"]["structure"]["jsonSchema"]["schema"])


def last_message(request):
    return request["messages"][-1]["content"][0]["text"]


def test_a_recorded_plan_within_limits_is_kept(fake_bedrock, recorded):
    result = plan(fake_bedrock, recorded("series_three_videos"))

    assert [v.minutes for v in result.videos] == [5, 6, 4]
    assert result.videos[1].title == "El ciclo de cada tarea"


def test_more_videos_than_the_maximum_keep_the_first_ones(fake_bedrock):
    result = plan(fake_bedrock, videos(5, 5, 5, 5, 5, 5, 5))

    assert [v.title for v in result.videos] == ["T0", "T1", "T2", "T3", "T4"]


@pytest.mark.parametrize("asked, kept", [(1, 3), (3, 3), (10, 10), (45, 10), (-2, 3)])
def test_minutes_are_clamped_to_the_limits(fake_bedrock, asked, kept):
    assert plan(fake_bedrock, videos(asked)).videos[0].minutes == kept


def test_the_demo_configuration_yields_one_video_of_up_to_four_minutes(fake_bedrock, recorded):
    result = plan(fake_bedrock, recorded("series_three_videos"), config.DEMO_LIMITS)

    assert len(result.videos) == 1
    assert result.videos[0].minutes == 4


def test_the_default_and_demo_limits_are_the_agreed_values():
    assert config.DEFAULT_LIMITS == Limits(max_videos=5, min_minutes=3, max_minutes=10)
    assert config.DEMO_LIMITS == Limits(max_videos=1, min_minutes=3, max_minutes=4)


@pytest.mark.parametrize(
    "response",
    [
        json.dumps({"videos": []}),
        json.dumps({"videos": [{"title": "T", "summary": " ", "minutes": 5}]}),
        json.dumps({"videos": [{"title": " ", "summary": "S", "minutes": 5}]}),
    ],
    ids=["no videos", "blank summary", "blank title"],
)
def test_a_plan_failing_its_code_checks_three_times_raises_a_stage_error(fake_bedrock, response):
    client = fake_bedrock(response, response, response)

    with pytest.raises(StageError) as raised:
        plan_series(client, ledger(), "doc", "Document text", config.DEFAULT_LIMITS)

    assert raised.value.stage == "plan"
    assert len(client.requests) == 3
    # The evaluator never sees a plan that failed its code checks.
    assert all(schema_of(request) == SERIES_SCHEMA for request in client.requests)


def test_minutes_written_as_a_whole_float_become_an_integer(fake_bedrock):
    assert plan(fake_bedrock, videos(5.0)).videos[0].minutes.__class__ is int


@pytest.mark.parametrize(
    "response", ["not json", json.dumps({"videos": [{"title": "T"}]}), json.dumps({"other": 1})]
)
def test_a_response_outside_the_schema_is_rejected(fake_bedrock, response):
    with pytest.raises(ModelResponseInvalid):
        plan(fake_bedrock, response)


def test_a_response_cut_at_the_token_limit_is_rejected(fake_bedrock):
    client = fake_bedrock(videos(5), stop_reason="max_tokens")

    with pytest.raises(ModelResponseInvalid, match="max_tokens") as cut:
        plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    # The cause is typed, and only an evaluator's answer is asked again: the plan's is not.
    assert cut.value.stop_reason == "max_tokens"
    assert len(client.requests) == 1


def test_a_response_outside_the_schema_names_no_cut(fake_bedrock):
    with pytest.raises(ModelResponseInvalid) as invalid:
        plan(fake_bedrock, "not json")

    assert invalid.value.stop_reason == "end_turn"


def test_the_request_states_the_limits_and_uses_the_series_schema(fake_bedrock):
    client = fake_bedrock(videos(4), PASSED)

    plan_series(client, ledger(), "doc", "Document text", config.DEMO_LIMITS)

    request = client.requests[0]
    assert "at most 1 video" in request["system"][0]["text"]
    assert "3 and 4 minutes" in request["system"][0]["text"]
    assert request["modelId"] == config.SCRIPT_MODEL_ID
    assert request["inferenceConfig"]["maxTokens"] > 0
    json_schema = request["outputConfig"]["textFormat"]["structure"]["jsonSchema"]
    assert json.loads(json_schema["schema"]) == SERIES_SCHEMA


def test_every_call_the_evaluator_included_records_its_cost_under_the_document(fake_bedrock):
    costs = ledger()
    client = fake_bedrock(
        videos(4), review({"video": 1, "evidence": "Narrow it"}), videos(4),
        input_tokens=1_000, output_tokens=2_000,
    )  # fmt: skip

    plan_series(client, costs, "doc", "Text", config.DEFAULT_LIMITS)

    assert len(client.requests) == 3
    assert costs.video_total("doc") == 3 * Decimal("0.0035")


def test_a_call_over_the_spend_limit_never_reaches_the_model(fake_bedrock):
    costs = CostLedger(limit_usd=Decimal("0.001"))
    client = fake_bedrock(videos(4), PASSED)

    with pytest.raises(SpendLimitExceeded):
        plan_series(client, costs, "doc", "Text", config.DEFAULT_LIMITS)

    assert client.requests == []


def test_every_object_in_the_schema_closes_its_properties():
    assert SERIES_SCHEMA["additionalProperties"] is False
    assert SERIES_SCHEMA["properties"]["videos"]["items"]["additionalProperties"] is False


def test_an_evaluator_call_over_the_spend_limit_never_reaches_the_model(fake_bedrock):
    # The plan call spends past the limit, so the evaluator's guard refuses its call.
    costs = CostLedger(limit_usd=Decimal("0.01"))
    client = fake_bedrock(videos(4), PASSED, input_tokens=100_000)

    with pytest.raises(SpendLimitExceeded):
        plan_series(client, costs, "doc", "Text", config.DEFAULT_LIMITS)

    assert len(client.requests) == 1


def test_a_plan_that_passes_its_checks_goes_to_the_evaluator_once(fake_bedrock):
    client = fake_bedrock(videos(4, 5), PASSED)

    result = plan_series(client, ledger(), "doc", "El documento.", config.DEFAULT_LIMITS)

    assert [video.minutes for video in result.videos] == [4, 5]
    assert unmet_of(result) == []
    assert result.rounds == 1
    assert result.passed is True
    evaluator = client.requests[1]
    assert schema_of(evaluator) == PLAN_REVIEW_SCHEMA
    # The evaluator is told the limits the planner was given, so it never asks past them.
    assert evaluator["system"][0]["text"] == with_model_rules(
        fill(load_prompt("plan-evaluator"), max_videos=5, min_minutes=3, max_minutes=10),
        EVALUATOR,
    )
    # The evaluator reads the document and the plan, each as data.
    sent = last_message(evaluator)
    assert "<document>\nEl documento.\n</document>" in sent
    plan_block = sent[sent.index("<plan>") : sent.index("</plan>")]
    assert '"title": "T1"' in plan_block and '"minutes": 5' in plan_block


def test_a_remark_reruns_the_plan_with_that_feedback(fake_bedrock):
    remark = {"video": 2, "evidence": "El video 2 repite el tema del video 1."}
    client = fake_bedrock(videos(4, 5), review(remark), videos(4))

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert [schema_of(request) for request in client.requests] == [
        SERIES_SCHEMA, PLAN_REVIEW_SCHEMA, SERIES_SCHEMA,
    ]  # fmt: skip
    rerun = client.requests[2]
    # The rerun holds the first plan as the model's answer, then the remark as feedback.
    assert rerun["messages"][1]["content"][0]["text"] == videos(4, 5)
    assert "El video 2 repite el tema del video 1." in last_message(rerun)
    assert "<feedback>" in last_message(rerun)
    assert len(result.videos) == 1
    # The rerun is kept unevaluated; the remarks are what the evaluator said of the first plan.
    assert (unmet_of(result), result.rounds) == ([remark], 2)
    assert (result.passed, result.revised) == (False, True)


def test_a_failed_code_check_reruns_with_its_reason_and_skips_the_evaluator(fake_bedrock):
    client = fake_bedrock(json.dumps({"videos": []}), videos(4), PASSED)

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert [schema_of(request) for request in client.requests] == [
        SERIES_SCHEMA, SERIES_SCHEMA, PLAN_REVIEW_SCHEMA,
    ]  # fmt: skip
    assert "no videos" in last_message(client.requests[1])
    assert result.rounds == 2


# AC-evaluator-one-round: the evaluator reads one plan, and its remarks rerun it once, unevaluated.

REMARK = {"video": 1, "evidence": "Acota el tema."}


def test_one_round_a_plan_the_evaluator_passes_is_kept_with_no_rerun(fake_bedrock):
    client = fake_bedrock(videos(4), PASSED)

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert len(client.requests) == 2
    assert (result.passed, result.rounds, result.revised, unmet_of(result)) == (True, 1, False, [])


def test_one_round_remarks_rerun_the_plan_once_and_the_rerun_is_never_evaluated(fake_bedrock):
    client = fake_bedrock(videos(4), review(REMARK), videos(6), review(REMARK))

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert [schema_of(request) for request in client.requests] == [
        SERIES_SCHEMA, PLAN_REVIEW_SCHEMA, SERIES_SCHEMA,
    ]  # fmt: skip
    assert [video.minutes for video in result.videos] == [6]
    assert (result.passed, result.rounds, result.revised, unmet_of(result)) == (
        False,
        2,
        True,
        [REMARK],
    )


def test_one_round_a_rerun_failing_its_code_checks_keeps_the_evaluated_plan(fake_bedrock):
    client = fake_bedrock(videos(4), review(REMARK), json.dumps({"videos": []}))

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert len(client.requests) == 3
    assert [video.minutes for video in result.videos] == [4]
    assert (result.passed, result.rounds, result.revised, unmet_of(result)) == (
        False,
        2,
        False,
        [REMARK],
    )


def test_one_round_an_invalid_rerun_answer_keeps_the_evaluated_plan_and_records_it(fake_bedrock):
    client = fake_bedrock(videos(4), review(REMARK), "not json")

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert len(client.requests) == 3
    assert [video.minutes for video in result.videos] == [4]
    assert (result.passed, result.rounds, result.revised) == (False, 1, False)
    assert [finding["rule"] for finding in result.findings] == ["rerun_invalid"]
    assert "did not match its schema" in result.findings[0]["message"]


def test_one_round_an_invalid_evaluator_answer_keeps_the_plan_and_records_why(fake_bedrock):
    # The answer's text may quote the document, so the finding says where and why, never it.
    client = fake_bedrock(videos(4), json.dumps({"distinct_topics": {"evidence": "MODEL-TEXT"}}))

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert len(client.requests) == 2
    assert [video.minutes for video in result.videos] == [4]
    assert (result.passed, result.rounds, unmet_of(result)) == (False, 1, [])
    [finding] = result.findings
    assert finding["rule"] == "evaluator_invalid"
    assert "plan_review" in finding["message"]
    assert "MODEL-TEXT" not in finding["message"]


def test_one_round_a_plan_read_and_kept_records_no_finding(fake_bedrock):
    client = fake_bedrock(videos(4), PASSED)

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert result.findings == []


def test_one_round_a_review_cut_at_max_tokens_is_asked_once_more_and_read(fake_bedrock):
    client = fake_bedrock(videos(4), Cut('{"rubric": {'), PASSED)
    spent = ledger()

    result = plan_series(client, spent, "doc", "Text", config.DEFAULT_LIMITS)

    assert [schema_of(request) for request in client.requests] == [
        SERIES_SCHEMA, PLAN_REVIEW_SCHEMA, PLAN_REVIEW_SCHEMA,
    ]  # fmt: skip
    # The same request again, and every attempt is spend.
    assert client.requests[2] == client.requests[1]
    assert spent.video_total("doc") == 3 * spent.tokens_usd(1_000, 500)
    assert (result.passed, result.score, result.rounds) == (True, {"met": 4, "total": 4}, 1)


def test_one_round_a_review_cut_twice_keeps_the_plan_with_no_score(fake_bedrock):
    client = fake_bedrock(videos(4), Cut("{"), Cut("{"))

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert len(client.requests) == 3
    assert [video.minutes for video in result.videos] == [4]
    assert (result.passed, result.score, result.criteria) == (False, None, [])
    assert [finding["rule"] for finding in result.findings] == ["evaluator_invalid"]
    assert "max_tokens" in result.findings[0]["message"]


def test_one_round_a_plan_makes_at_most_4_plan_calls_and_2_evaluator_calls(fake_bedrock):
    # Two reruns for its code checks, the evaluator on the plan that passes them, asked once more
    # when its answer is cut at max_tokens, then one rerun.
    empty = json.dumps({"videos": []})
    client = fake_bedrock(empty, empty, videos(4), Cut("{"), review(REMARK), videos(5), PASSED)

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert [schema_of(request) for request in client.requests] == [
        SERIES_SCHEMA, SERIES_SCHEMA, SERIES_SCHEMA, PLAN_REVIEW_SCHEMA, PLAN_REVIEW_SCHEMA,
        SERIES_SCHEMA,
    ]  # fmt: skip
    assert [video.minutes for video in result.videos] == [5]
    assert (result.rounds, result.revised) == (4, True)


# AC-evaluator-binary: the review answers each rubric criterion with 1 or 0 and one line of
# evidence; code computes the score, and any unmet criterion reruns the plan once.


def test_binary_score_every_criterion_met_passes_with_the_full_score(fake_bedrock):
    client = fake_bedrock(videos(4), plan_review())

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert len(client.requests) == 2
    assert (result.passed, result.score) == (True, {"met": 4, "total": 4})
    assert [(c["id"], c["met"]) for c in result.criteria] == [(c, 1) for c in PLAN_CRITERIA]


def test_binary_score_an_unmet_criterion_reruns_once_with_its_evidence(fake_bedrock):
    unmet = {"distinct_topics": {"video": 2, "evidence": "El video 2 repite el tema del 1."}}
    client = fake_bedrock(videos(4, 5), plan_review(unmet), videos(4))

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert [schema_of(request) for request in client.requests] == [
        SERIES_SCHEMA, PLAN_REVIEW_SCHEMA, SERIES_SCHEMA,
    ]  # fmt: skip
    feedback = last_message(client.requests[2])
    assert "Video 2 (distinct_topics): El video 2 repite el tema del 1." in feedback
    # The other criteria were met, so the feedback names only the unmet one.
    assert "Se cumple" not in feedback
    # Still one round: the rerun is kept and never evaluated; the score is of the plan it read.
    assert (result.passed, result.revised, result.score) == (False, True, {"met": 3, "total": 4})
    assert {"id": "distinct_topics", "video": 2, "met": 0} == {
        key: value
        for key, value in result.criteria[1].items()
        if key != "evidence"
    }


def test_binary_score_the_review_answers_each_rubric_criterion_by_its_id_and_writes_no_total():
    assert list(PLAN_REVIEW_SCHEMA["properties"]) == PLAN_CRITERIA
    for answer in PLAN_REVIEW_SCHEMA["properties"].values():
        assert answer["properties"]["met"] == {"type": "integer", "enum": [0, 1]}
        assert list(answer["properties"]) == ["video", "evidence", "met"]
    # The rubric holds one section per id, in the schema's order.
    assert re.findall(r"^### (\w+)$", load_prompt("plan-evaluator"), re.M) == PLAN_CRITERIA


def test_binary_score_a_review_leaving_out_a_criterion_keeps_the_plan_with_no_score(fake_bedrock):
    answer = json.loads(plan_review())
    del answer["title_names_topic"]
    client = fake_bedrock(videos(4), json.dumps(answer))

    result = plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)

    assert len(client.requests) == 2
    assert [video.minutes for video in result.videos] == [4]
    assert (result.passed, result.score, result.criteria) == (False, None, [])
    assert result.revised is False


def test_the_evaluator_schema_closes_its_objects():
    assert PLAN_REVIEW_SCHEMA["additionalProperties"] is False
    assert PLAN_REVIEW_SCHEMA["required"] == PLAN_CRITERIA
    for answer in PLAN_REVIEW_SCHEMA["properties"].values():
        assert answer["additionalProperties"] is False
        assert answer["required"] == ["video", "evidence", "met"]


# The catalog of settings the video package draws, read here apart from the pipeline's own reader.
SETTINGS_FILE = Path(__file__).resolve().parents[2] / "video" / "src" / "settings.json"
SETTINGS_CATALOG = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
SETTING_IDS = [setting["id"] for setting in SETTINGS_CATALOG["settings"]]


def staged(*chosen):
    """A plan whose videos choose these (setting, protagonist) pairs; None leaves a field out."""
    planned = []
    for position, (setting, protagonist) in enumerate(chosen):
        video = {"title": f"T{position}", "summary": "S", "minutes": 5}
        video |= {"setting": setting} if setting else {}
        video |= {"protagonist": protagonist} if protagonist else {}
        planned.append(video)
    return json.dumps({"videos": planned})


def test_the_stored_plan_carries_each_videos_setting_and_protagonist(monkeypatch):
    from test_handlers import PLAN_PASSED, PLAN_STATE, fake_aws

    from video_guide.handlers import steps
    from video_guide.stage import planned_video

    aws = fake_aws(monkeypatch)
    aws["bedrock-runtime"].texts = [staged(("lab", "male"), ("clinic", "female")), PLAN_PASSED]
    aws["s3"].objects["documents/doc1/text.txt"] = b"Imanes superconductores y resonancia."

    steps.plan(PLAN_STATE, None)

    stored = json.loads(aws["s3"].objects["documents/doc1/plan.json"])["videos"]
    assert [(v["setting"], v["protagonist"]) for v in stored] == [
        ("lab", "male"),
        ("clinic", "female"),
    ]
    second = planned_video(aws["s3"], "documents/doc1/plan.json", "doc1-2", "script")
    assert (second["setting"], second["protagonist"]) == ("clinic", "female")
    # The fragment keeps the fields the API reads, and no more.
    fragment = json.loads(aws["s3"].objects["documents/doc1/meta/plan.json"])["data"]
    assert [sorted(v) for v in fragment["videos"]] == [
        ["position", "title", "total", "video_id"]
    ] * 2


def test_a_missing_setting_or_protagonist_falls_back_to_generic_and_the_first_figure(fake_bedrock):
    result = plan(fake_bedrock, staged(("site", None), (None, "male"), (None, None)))

    first_figure = SETTINGS_CATALOG["protagonists"][0]
    assert [(v.setting, v.protagonist) for v in result.videos] == [
        ("site", first_figure),
        ("generic", "male"),
        ("generic", first_figure),
    ]


def test_an_unknown_setting_or_protagonist_in_a_stored_plan_reads_as_the_fallback(monkeypatch):
    from test_handlers import PLANNED, fake_aws, store_plan

    from video_guide.stage import planned_video

    s3 = fake_aws(monkeypatch)["s3"]
    # A plan stored before settings existed, and one naming a setting the catalog no longer holds.
    store_plan(
        s3, PLANNED, {**PLANNED, "video_id": "doc1-2", "setting": "spaceship", "protagonist": "cat"}
    )

    for video_id in ("doc1-1", "doc1-2"):
        video = planned_video(s3, "documents/doc1/plan.json", video_id, "script")
        assert (video["setting"], video["protagonist"]) == (
            "generic",
            SETTINGS_CATALOG["protagonists"][0],
        )


def test_the_schema_offers_exactly_the_catalogs_settings_and_protagonists(fake_bedrock):
    chosen = SERIES_SCHEMA["properties"]["videos"]["items"]["properties"]

    assert chosen["setting"] == {"type": "string", "enum": SETTING_IDS}
    assert chosen["protagonist"] == {"type": "string", "enum": SETTINGS_CATALOG["protagonists"]}
    # A missing one falls back in code, so neither is required; one outside the catalog cannot pass.
    assert {"setting", "protagonist"}.isdisjoint(
        SERIES_SCHEMA["properties"]["videos"]["items"]["required"]
    )
    with pytest.raises(ModelResponseInvalid):
        plan(fake_bedrock, staged(("spaceship", "female")))


def test_the_plan_prompt_lists_every_setting_with_its_description(fake_bedrock):
    client = fake_bedrock(staged(("lab", "male")), PASSED)

    plan_series(client, ledger(), "doc", "Document text", config.DEFAULT_LIMITS)

    system = client.requests[0]["system"][0]["text"]
    for setting in SETTINGS_CATALOG["settings"]:
        assert f"{setting['id']}: {setting['description']}" in system
    for protagonist in SETTINGS_CATALOG["protagonists"]:
        assert protagonist in system
    assert "{" + "settings" + "}" not in system


def test_the_pipeline_reads_the_setting_catalog_the_video_package_draws():
    from video_guide import catalog

    # In the repository, the very file video/ imports.
    assert catalog.CATALOG_FILE.samefile(SETTINGS_FILE)
    assert catalog.SETTINGS == SETTING_IDS
    # In the Lambda image the package sits at /app/video_guide; the Dockerfile copies the file to
    # where the reader looks from there.
    in_image = catalog.located(Path("/app/video_guide/catalog.py"))
    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text(encoding="utf-8")
    copied = [
        line.split()[-1]
        for line in dockerfile.splitlines()
        if "settings.json" in line and line.startswith("COPY")
    ]
    assert copied == [str(in_image)]
