"""The model's outputs as Pydantic models: each one generates the JSON schema sent to Bedrock and
validates the answer (model_call.call_structured).

Bedrock structured output requires additionalProperties: false on every object, and refuses
string length and numeric range keywords (minLength, maxLength, minimum, maximum), $ref and more
than 12 optional properties; array bounds (minItems, maxItems) are sent. So a limit Bedrock
refuses lives in its model as a validator, and bedrock_schema leaves it out of the schema sent
(LEFT_OUT). Limits that ask a rewrite of one part, such as word counts, stay code checks
(script.py).

Field order is the order the model writes them, and it matters: see Situation.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, create_model

from video_guide.catalog import CATALOG

# What a schema sent to Bedrock may hold, in the order it is written: the keywords the
# hand-written schemas sent, which Bedrock accepted.
SENT_KEYWORDS = (
    "type",
    "enum",
    "properties",
    "minItems",
    "items",
    "maxItems",
    "required",
    "additionalProperties",
)
# What Pydantic writes that is never sent: names, defaults, and the limits Bedrock refuses.
LEFT_OUT = {"title", "default", "const", "$defs", "minLength", "maxLength", "minimum", "maximum"}


class Closed(BaseModel):
    """An object of a model answer: no field it does not name, and no type coerced."""

    model_config = ConfigDict(extra="forbid", strict=True)


def _whole(value: object) -> object:
    return int(value) if isinstance(value, float) and value.is_integer() else value


# An integer as JSON Schema counts it, which the hand-written schemas validated with: 5.0 is one,
# "5" is not.
Integer = Annotated[int, BeforeValidator(_whole)]


def bedrock_schema(model: type[BaseModel]) -> dict:
    """The schema sent for a model: nested models inlined, and only the keywords Bedrock takes.

    A keyword neither sent nor known to be left out fails here, so a new field type never sends
    a schema Bedrock refuses, nor silently drops a constraint.
    """
    full = model.model_json_schema()
    defs = full.get("$defs", {})

    def sent(node: dict) -> dict:
        if "$ref" in node:
            return sent(defs[node["$ref"].rsplit("/", 1)[1]])
        unknown = set(node) - set(SENT_KEYWORDS) - LEFT_OUT
        if unknown:
            raise ValueError(f"{model.__name__} uses {', '.join(sorted(unknown))}")
        if "const" in node and "enum" not in node:
            node = {**node, "enum": [node["const"]]}
        out = {}
        for key in SENT_KEYWORDS:
            if key not in node:
                continue
            value = node[key]
            if key == "properties":
                value = {name: sent(child) for name, child in value.items()}
            elif key == "items":
                value = sent(value)
            out[key] = value
        return out

    return sent(full)


def _one_of(values: list) -> object:
    return Literal[tuple(values)]


def _setting(catalog: dict, name: str) -> dict:
    """A setting of the catalog; an unknown one is its fallback, as catalog.props_in."""
    by_id = {setting["id"]: setting for setting in catalog["settings"]}
    return by_id.get(name, by_id[catalog["fallback"]])


# setting and protagonist are optional: a plan without them falls back in code (series.py).
def series_model(catalog: dict = CATALOG) -> type[Closed]:
    """The plan of a series, choosing among the catalog's settings and protagonists."""
    video = create_model(
        "PlannedVideoAnswer",
        __base__=Closed,
        title=(str, ...),
        summary=(str, ...),
        minutes=(Integer, ...),
        setting=(_one_of([s["id"] for s in catalog["settings"]]), None),
        protagonist=(_one_of(catalog["protagonists"]), None),
    )
    return create_model("SeriesAnswer", __base__=Closed, videos=(list[video], ...))


# An evaluator answers each numbered problem of its rubric (prompts/plan-evaluator.md and
# script-evaluator.md) in a property named by its id, in the rubric's order: met is 1 when no part
# clearly has that problem, else 0, with one line of evidence. It writes no total and no verdict:
# code computes both (verdict). Each answer says where its evidence points, so an unmet criterion
# asks a rewrite of that part only; the location comes before the evidence, and the evidence before
# met.
PLAN_CRITERIA = [
    "topic_in_document",
    "distinct_topics",
    "length_fits_material",
    "title_names_topic",
]
SCRIPT_CRITERIA = [
    "situation_pictured",
    "concept_fits_situation",
    "consequence_follows",
    "cycles_connect",
    "natural_spanish",
]
Met = Literal[0, 1]
# One line a human reads to know what failed, so never empty.
Evidence = Annotated[str, Field(min_length=1)]


# video is the position of the video the evidence concerns, or 0 for the series as a whole.
class PlanCriterion(Closed):
    video: Integer = Field(ge=0)
    evidence: Evidence
    met: Met


def _review_model(name: str, criteria: list[str], answer: type[Closed]) -> type[Closed]:
    """One required property per criterion, so the model answers each exactly once.

    A list of entries keyed by a free id let it answer per part instead: unbounded, it wrote
    entries until max_tokens in 7 of 9 reviews of the bench of 2026-11-29, and capped at one per
    criterion, it spent all 5 on one criterion in 1 of 2 runs.
    """
    return create_model(name, __base__=Closed, **{c: (answer, ...) for c in criteria})


def verdict(review: dict, criteria: list[str]) -> dict:
    """passed, score and each criterion's result, in the rubric's order, from a review."""
    # met as a plain 0 or 1: the model's JSON may say true, which its model takes as 1.
    results = [{"id": c, **review[c], "met": int(review[c]["met"])} for c in criteria]
    met = sum(result["met"] for result in results)
    return {
        "passed": met == len(criteria),
        "score": {"met": met, "total": len(criteria)},
        "criteria": results,
    }


def unmet_with_evidence(results: list[dict]) -> list[dict]:
    """The unmet criteria, each with the evidence a rewrite acts on."""
    return [result for result in results if not result["met"]]


# The map of a concept that names two or more parts. Every field is required, so the model always
# states its kind, and the fields of the other kinds stay empty. maps.visual_problem checks that.
# A node's or row's anchor is a phrase copied from the concept's narration, where it is named.
VISUAL_KINDS = ["graph", "steps", "table"]


class Node(Closed):
    id: str
    label: str
    stage: Integer
    anchor: str


class Edge(Closed):
    source: str
    target: str


class Row(Closed):
    cells: list[str]
    stage: Integer
    anchor: str


class Visual(Closed):
    kind: _one_of(VISUAL_KINDS)
    nodes: list[Node]
    edges: list[Edge]
    columns: list[str]
    rows: list[Row]


# The vector scene of a situation, in its video's setting: the figure's mood, an optional companion,
# an optional pose from the catalog, and the setting's props it shows, each in a state and with a
# short label. Only the office may also show a panel, a screen of real text: there every panel field
# is required, so the model always states its kind and leaves the fields of the others empty.
# scenes.drawn_scene checks all of it against the catalog and the panel's kind.
MOODS = ["neutral", "puzzled", "focused", "happy"]
# teammate is the human who is not the protagonist.
COMPANIONS = ["none", "robot", "teammate"]
PANEL_SETTING = "office"
PANEL_KINDS = ["tasks", "code", "result", "message", "review"]
TASK_STATES = ["done", "failed", "pending"]
OUTCOMES = ["success", "failure", "warning"]


class PanelItem(Closed):
    text: str
    state: _one_of(TASK_STATES)


class Panel(Closed):
    kind: _one_of(PANEL_KINDS)
    title: str
    items: list[PanelItem]
    lines: list[str]
    outcome: _one_of(OUTCOMES)
    text: str


def scene_model(setting: str, catalog: dict = CATALOG) -> type[Closed]:
    """The scene the model may write in this setting: only its props, and their states.

    A state is not tied to its prop here, which would take one model per prop; code gives a prop
    a state it does not have its first one.
    """
    props = _setting(catalog, setting)["props"]
    states = list(dict.fromkeys(state for prop in props for state in prop["states"]))
    prop = create_model(
        "PropAnswer",
        __base__=Closed,
        id=(_one_of([p["id"] for p in props]), ...),
        state=(_one_of(states), ...),
        label=(str, ...),
    )
    fields = {
        "mood": (_one_of(MOODS), ...),
        "companion": (_one_of(COMPANIONS), ...),
        "pose": (_one_of([pose["id"] for pose in catalog["poses"]]), None),
        "props": (list[prop], ...),
    }
    if setting == PANEL_SETTING:
        fields["panel"] = (Panel, None)
    return create_model("SceneAnswer", __base__=Closed, **fields)


CLOSING_KINDS = ["action", "achievement"]


# The narration first, so each map part's anchor is copied from it.
class Concept(Closed):
    name: str
    narration: str
    point: str
    # Optional: a subtitle under the name, and bullets copied from the narration when the concept
    # lists its parts; code keeps at most 3 non-empty ones (render.concept_bullets).
    subtitle: str
    bullets: list[str]
    map: Visual
    quote: str
    # Who or what the document says the quote is from, copied as written, or empty; code keeps it
    # only when the document names it (quotes.quote_source).
    source: str


class Consequence(Closed):
    narration: str
    statement: str


# concepts lists the cycles' concept names the summary names, which its card shows. kind says what
# the last line, cta, is: an action the document offers the viewer, or an achievement line naming
# what the viewer now knows. It comes first, so the model decides before it writes the line.
class Closing(Closed):
    summary: str
    concepts: list[str]
    kind: _one_of(CLOSING_KINDS)
    cta: str


def script_model(
    setting: str,
    *,
    min_cycles: int = 1,
    max_cycles: int | None = None,
    catalog: dict = CATALOG,
) -> type[Closed]:
    """The script of a video set in this setting, with between min_cycles and max_cycles cycles."""
    # With narration as the only field, Mistral Large 3 often kept writing that string until
    # max_tokens. A field after it ended that in 5 of 5 runs, so no narration is the last field
    # of its beat.
    situation = create_model(
        "Situation",
        __base__=Closed,
        narration=(str, ...),
        scene=(scene_model(setting, catalog), ...),
    )
    cycle = create_model(
        "Cycle",
        __base__=Closed,
        situation=(situation, ...),
        concept=(Concept, ...),
        consequence=(Consequence, ...),
    )
    return create_model(
        "ScriptAnswer",
        __base__=Closed,
        opener=(str, ...),
        # Code checks that each is explained where the narration first says it.
        terms=(list[str], ...),
        cycles=(list[cycle], Field(min_length=min_cycles, max_length=max_cycles)),
        closing=(Closing, ...),
    )


def script_schema(setting: str) -> dict:
    """The schema of a script in this setting, before write_script bounds its cycles."""
    return bedrock_schema(script_model(setting))


REVIEW_BEATS = ["opener", "situation", "concept", "consequence", "closing"]


# cycle is the number of the cycle the evidence concerns, or 0 for the opener or the closing;
# beat names the part it concerns.
class ScriptCriterion(Closed):
    cycle: Integer = Field(ge=0)
    beat: _one_of(REVIEW_BEATS)
    evidence: Evidence
    met: Met


PlanReview = _review_model("PlanReview", PLAN_CRITERIA, PlanCriterion)
ScriptReview = _review_model("ScriptReview", SCRIPT_CRITERIA, ScriptCriterion)


SERIES_SCHEMA = bedrock_schema(series_model())
PLAN_REVIEW_SCHEMA = bedrock_schema(PlanReview)
SCRIPT_REVIEW_SCHEMA = bedrock_schema(ScriptReview)
