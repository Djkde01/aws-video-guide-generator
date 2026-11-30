"""AC-pydantic-source and AC-pydantic-bedrock-limits: Pydantic models are the single source of each
model output. They generate the JSON schema sent to Bedrock and validate the answer.

schemas_before.json holds the hand-written schemas as they were sent before the models, with the
catalog they were built from, so the generated schemas are compared to what Bedrock accepted.
"""

import json
from decimal import Decimal

import pytest
from conftest import FIXTURES, FakeBedrockClient, script_review

from video_guide import schemas
from video_guide.cost import CostLedger
from video_guide.model_call import ModelResponseInvalid, call_structured
from video_guide.prompts import WRITER

BEFORE = json.loads((FIXTURES / "schemas_before.json").read_text())
CATALOG = BEFORE["catalog"]
SETTINGS = [setting["id"] for setting in CATALOG["settings"]]


def property_orders(schema: dict, path: str = "") -> list[tuple[str, list[str]]]:
    """Every object's property names in order, by where the object sits."""
    found = []
    if "properties" in schema:
        found.append((path, list(schema["properties"])))
        for name, child in schema["properties"].items():
            found += property_orders(child, f"{path}/{name}")
    if "items" in schema:
        found += property_orders(schema["items"], f"{path}[]")
    return found


def same_as_before(generated: dict, before: dict) -> None:
    assert generated == before
    assert property_orders(generated) == property_orders(before)
    # Byte for byte, as json.dumps sends it: keyword order included.
    assert json.dumps(generated) == json.dumps(before)


def every_generated_schema() -> list[tuple[str, dict]]:
    found = [
        ("series_plan", schemas.bedrock_schema(schemas.series_model(CATALOG))),
        ("visual", schemas.bedrock_schema(schemas.Visual)),
        ("plan_review", schemas.PLAN_REVIEW_SCHEMA),
        ("script_review", schemas.SCRIPT_REVIEW_SCHEMA),
    ]
    for setting in SETTINGS:
        model = schemas.script_model(setting, catalog=CATALOG)
        found.append((setting, schemas.bedrock_schema(model)))
        bounded = schemas.script_model(setting, min_cycles=6, max_cycles=21, catalog=CATALOG)
        found.append((f"{setting} bounded", schemas.bedrock_schema(bounded)))
    return found


def call(model, text):
    return call_structured(
        FakeBedrockClient(text),
        CostLedger(limit_usd=Decimal("50")),
        "doc",
        system="s",
        user="u",
        model=model,
        schema_name="test",
        max_tokens=100,
        role=WRITER,
    )


# AC-pydantic-source


def test_pydantic_source_the_series_schema_is_the_one_sent_before():
    same_as_before(schemas.bedrock_schema(schemas.series_model(CATALOG)), BEFORE["series_plan"])


def test_pydantic_source_the_visual_schema_is_the_one_sent_before():
    same_as_before(schemas.bedrock_schema(schemas.Visual), BEFORE["visual"])


@pytest.mark.parametrize("setting", SETTINGS)
def test_pydantic_source_the_script_schema_of_every_setting_is_the_one_sent_before(setting):
    generated = schemas.bedrock_schema(schemas.script_model(setting, catalog=CATALOG))
    same_as_before(generated, BEFORE["video_script"][setting])


def test_pydantic_source_the_bounded_script_schema_is_the_one_write_script_sent_before():
    sent = BEFORE["video_script_sent_office_4min"]
    model = schemas.script_model(
        "office", min_cycles=sent["min_cycles"], max_cycles=sent["max_cycles"], catalog=CATALOG
    )
    same_as_before(schemas.bedrock_schema(model), sent["schema"])


def test_pydantic_source_the_recorded_answers_validate_and_come_back_unchanged():
    for name, model in (
        ("script_cycles", schemas.script_model("generic")),
        ("series_three_videos", schemas.series_model()),
    ):
        text = (FIXTURES / f"{name}.json").read_text()
        result = call(model, text)
        # The answer is stored as the model wrote it: no defaults, no reordering.
        assert json.dumps(result, ensure_ascii=False) == json.dumps(
            json.loads(text), ensure_ascii=False
        )


def test_pydantic_source_an_answer_outside_its_model_names_where_and_why_not_its_text():
    answer = {"videos": [{"title": "SECRET", "summary": "SECRET", "minutes": "SECRET"}]}
    with pytest.raises(ModelResponseInvalid, match=r"test: videos/0/minutes") as raised:
        call(schemas.series_model(), json.dumps(answer))
    assert "SECRET" not in str(raised.value)


def test_pydantic_source_a_wrong_type_is_never_coerced():
    # jsonschema refused "5" for an integer; the models keep refusing it.
    answer = {"videos": [{"title": "t", "summary": "s", "minutes": "5"}]}
    with pytest.raises(ModelResponseInvalid):
        call(schemas.series_model(), json.dumps(answer))


def test_pydantic_source_an_extra_field_is_refused():
    answer = {"videos": [{"title": "t", "summary": "s", "minutes": 5, "extra": 1}]}
    with pytest.raises(ModelResponseInvalid, match="extra"):
        call(schemas.series_model(), json.dumps(answer))


def test_pydantic_source_an_extra_key_is_named_by_where_it_sits_never_by_its_text():
    # A key is model text too, and may quote the document.
    answer = {**json.loads(script_review()), "SECRET DOC TEXT": 1}
    with pytest.raises(ModelResponseInvalid, match=r"test: <extra> \(") as raised:
        call(schemas.ScriptReview, json.dumps(answer))
    assert "SECRET" not in str(raised.value)
    # Nor through the error it was raised from, which a traceback prints with its input.
    assert raised.value.__cause__ is None and raised.value.__suppress_context__
    nested = json.loads(script_review())
    nested["natural_spanish"]["SECRET"] = 1
    with pytest.raises(ModelResponseInvalid, match="natural_spanish/<extra>") as raised:
        call(schemas.ScriptReview, json.dumps(nested))
    assert "SECRET" not in str(raised.value)


def test_pydantic_source_text_that_is_not_json_is_refused():
    with pytest.raises(ModelResponseInvalid, match="test"):
        call(schemas.series_model(), "not json")


# AC-pydantic-bedrock-limits

# The keywords the hand-written schemas sent, which Bedrock accepted.
SENT_BEFORE = {
    "type",
    "enum",
    "properties",
    "items",
    "minItems",
    "maxItems",
    "required",
    "additionalProperties",
}
MAX_OPTIONAL = 12


def walk(schema: dict):
    yield schema
    for child in schema.get("properties", {}).values():
        yield from walk(child)
    if "items" in schema:
        yield from walk(schema["items"])


@pytest.mark.parametrize("name,schema", every_generated_schema())
def test_bedrock_limits_every_object_is_closed_and_uses_only_keywords_sent_before(name, schema):
    for node in walk(schema):
        assert set(node) <= SENT_BEFORE, name
        if node.get("type") == "object":
            assert node["additionalProperties"] is False, name


@pytest.mark.parametrize("name,schema", every_generated_schema())
def test_bedrock_limits_no_schema_has_more_than_12_optional_properties(name, schema):
    objects = [node for node in walk(schema) if "properties" in node]
    optional = sum(len(node["properties"]) - len(node["required"]) for node in objects)
    assert optional <= MAX_OPTIONAL, name


def test_bedrock_limits_a_limit_bedrock_refuses_is_left_out_of_the_schema_and_still_checked():
    # A cycle number is never negative, 0 being the opener or the closing, and the evidence a
    # human reads to know what failed is never empty.
    sent = json.dumps(schemas.SCRIPT_REVIEW_SCHEMA)
    assert "minimum" not in sent and "minLength" not in sent
    review = json.loads(script_review())
    call(schemas.ScriptReview, json.dumps(review))
    for limit, where in (({"cycle": -1}, "cycle"), ({"evidence": ""}, "evidence")):
        over = {**review, "natural_spanish": {**review["natural_spanish"], **limit}}
        with pytest.raises(ModelResponseInvalid, match=f"natural_spanish/{where}"):
            call(schemas.ScriptReview, json.dumps(over))


def test_bedrock_limits_a_cycle_count_over_the_bounds_is_refused():
    answer = json.loads((FIXTURES / "script_cycles.json").read_text())
    count = len(answer["cycles"])
    with pytest.raises(ModelResponseInvalid, match="cycles"):
        call(schemas.script_model("generic", max_cycles=count - 1), json.dumps(answer))
    call(schemas.script_model("generic", max_cycles=count), json.dumps(answer))


def test_bedrock_limits_a_keyword_outside_the_sent_set_fails_the_generation():
    from pydantic import Field

    from video_guide.schemas import Closed

    class Patterned(Closed):
        code: str = Field(pattern="^a$")

    with pytest.raises(ValueError, match="pattern"):
        schemas.bedrock_schema(Patterned)


REVIEWS = [
    ("plan_review", schemas.PLAN_REVIEW_SCHEMA, schemas.PLAN_CRITERIA, ["video"]),
    ("script_review", schemas.SCRIPT_REVIEW_SCHEMA, schemas.SCRIPT_CRITERIA, ["cycle", "beat"]),
]


@pytest.mark.parametrize("name,schema,criteria,where", REVIEWS, ids=[r[0] for r in REVIEWS])
def test_bedrock_limits_a_review_answers_each_criterion_once_by_its_id(
    name, schema, criteria, where
):
    # A list keyed by a free id let the evaluator spend its entries on one criterion in a bench of
    # 2026-11-29. One required property per criterion, in the rubric's order, holds one answer each.
    assert list(schema["properties"]) == criteria
    assert schema["required"] == criteria
    assert schema["additionalProperties"] is False
    for criterion in criteria:
        answer = schema["properties"][criterion]
        # The location first, then the evidence, then met: a field after a string ends it.
        assert list(answer["properties"]) == [*where, "evidence", "met"], criterion
        assert answer["required"] == list(answer["properties"]), criterion
        assert answer["additionalProperties"] is False, criterion
        assert answer["properties"]["met"] == {"type": "integer", "enum": [0, 1]}, criterion


@pytest.mark.parametrize("name,schema,criteria,where", REVIEWS, ids=[r[0] for r in REVIEWS])
def test_bedrock_limits_a_review_has_no_optional_property(name, schema, criteria, where):
    for node in walk(schema):
        if "properties" in node:
            assert node["required"] == list(node["properties"]), name


def test_bedrock_limits_a_review_leaving_out_a_criterion_or_naming_its_id_is_refused():
    review = json.loads(script_review())
    left_out = {key: value for key, value in review.items() if key != "natural_spanish"}
    with pytest.raises(ModelResponseInvalid, match="natural_spanish"):
        call(schemas.ScriptReview, json.dumps(left_out))
    named = {**review, "natural_spanish": {"id": "natural_spanish", **review["natural_spanish"]}}
    with pytest.raises(ModelResponseInvalid, match="natural_spanish/<extra>"):
        call(schemas.ScriptReview, json.dumps(named))
