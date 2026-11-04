import json
from decimal import Decimal

import pytest

from video_guide import config
from video_guide.cost import CostLedger, SpendLimitExceeded
from video_guide.limits import Limits
from video_guide.model_call import ModelResponseInvalid
from video_guide.schemas import SERIES_SCHEMA
from video_guide.series import SeriesPlanRejected, plan_series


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
    return plan_series(fake_bedrock(response), ledger(), "doc", "Document text", limits)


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


def test_a_plan_with_no_videos_is_rejected(fake_bedrock):
    with pytest.raises(SeriesPlanRejected):
        plan(fake_bedrock, json.dumps({"videos": []}))


def test_a_video_with_a_blank_summary_is_rejected(fake_bedrock):
    response = json.dumps({"videos": [{"title": "T", "summary": " ", "minutes": 5}]})

    with pytest.raises(SeriesPlanRejected):
        plan(fake_bedrock, response)


def test_minutes_written_as_a_whole_float_become_an_integer(fake_bedrock):
    assert plan(fake_bedrock, videos(5.0)).videos[0].minutes.__class__ is int


def test_a_video_with_a_blank_title_is_rejected(fake_bedrock):
    response = json.dumps({"videos": [{"title": " ", "summary": "S", "minutes": 5}]})

    with pytest.raises(SeriesPlanRejected):
        plan(fake_bedrock, response)


@pytest.mark.parametrize(
    "response", ["not json", json.dumps({"videos": [{"title": "T"}]}), json.dumps({"other": 1})]
)
def test_a_response_outside_the_schema_is_rejected(fake_bedrock, response):
    with pytest.raises(ModelResponseInvalid):
        plan(fake_bedrock, response)


def test_a_response_cut_at_the_token_limit_is_rejected(fake_bedrock):
    client = fake_bedrock(videos(5), stop_reason="max_tokens")

    with pytest.raises(ModelResponseInvalid, match="max_tokens"):
        plan_series(client, ledger(), "doc", "Text", config.DEFAULT_LIMITS)


def test_the_request_states_the_limits_and_uses_the_series_schema(fake_bedrock):
    client = fake_bedrock(videos(4))

    plan_series(client, ledger(), "doc", "Document text", config.DEMO_LIMITS)

    request = client.requests[0]
    assert "at most 1 video" in request["system"][0]["text"]
    assert "3 and 4 minutes" in request["system"][0]["text"]
    assert request["modelId"] == config.SCRIPT_MODEL_ID
    assert request["inferenceConfig"]["maxTokens"] > 0
    json_schema = request["outputConfig"]["textFormat"]["structure"]["jsonSchema"]
    assert json.loads(json_schema["schema"]) == SERIES_SCHEMA


def test_the_call_records_its_cost_under_the_document(fake_bedrock):
    costs = ledger()
    client = fake_bedrock(videos(4), input_tokens=1_000, output_tokens=2_000)

    plan_series(client, costs, "doc", "Text", config.DEFAULT_LIMITS)

    assert costs.video_total("doc") == Decimal("0.0035")


def test_a_call_over_the_spend_limit_never_reaches_the_model(fake_bedrock):
    costs = CostLedger(limit_usd=Decimal("0.001"))
    client = fake_bedrock(videos(4))

    with pytest.raises(SpendLimitExceeded):
        plan_series(client, costs, "doc", "Text", config.DEFAULT_LIMITS)

    assert client.requests == []


def test_every_object_in_the_schema_closes_its_properties():
    assert SERIES_SCHEMA["additionalProperties"] is False
    assert SERIES_SCHEMA["properties"]["videos"]["items"]["additionalProperties"] is False
