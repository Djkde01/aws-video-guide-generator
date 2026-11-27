"""JSON schemas for model output.

Bedrock structured output requires additionalProperties: false on every object, and
does not support numeric or length constraints, so limits are checked in code.
"""

from video_guide.catalog import POSES, PROTAGONISTS, SETTINGS, props_in

# setting and protagonist are optional: a plan without them falls back in code (series.py).
SERIES_SCHEMA = {
    "type": "object",
    "properties": {
        "videos": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "summary": {"type": "string"},
                    "minutes": {"type": "integer"},
                    "setting": {"type": "string", "enum": SETTINGS},
                    "protagonist": {"type": "string", "enum": PROTAGONISTS},
                },
                "required": ["title", "summary", "minutes"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["videos"],
    "additionalProperties": False,
}

# The plan evaluator's answer: pass, or one remark per problem. video is the position of the video
# it concerns, or 0 for the series as a whole.
PLAN_REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "pass": {"type": "boolean"},
        "remarks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "video": {"type": "integer"},
                    "change": {"type": "string"},
                },
                "required": ["video", "change"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["pass", "remarks"],
    "additionalProperties": False,
}

# The map of a concept that names two or more parts. Every field is required, so the model always
# states its kind, and the fields of the other kinds stay empty. maps.visual_problem checks that.
# A node's or row's anchor is a phrase copied from the concept's narration, where it is named.
VISUAL_KINDS = ["graph", "steps", "table"]
VISUAL_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": VISUAL_KINDS},
        "nodes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "label": {"type": "string"},
                    "stage": {"type": "integer"},
                    "anchor": {"type": "string"},
                },
                "required": ["id", "label", "stage", "anchor"],
                "additionalProperties": False,
            },
        },
        "edges": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "target": {"type": "string"},
                },
                "required": ["source", "target"],
                "additionalProperties": False,
            },
        },
        "columns": {"type": "array", "items": {"type": "string"}},
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "cells": {"type": "array", "items": {"type": "string"}},
                    "stage": {"type": "integer"},
                    "anchor": {"type": "string"},
                },
                "required": ["cells", "stage", "anchor"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["kind", "nodes", "edges", "columns", "rows"],
    "additionalProperties": False,
}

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
PANEL_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": PANEL_KINDS},
        "title": {"type": "string"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "state": {"type": "string", "enum": TASK_STATES},
                },
                "required": ["text", "state"],
                "additionalProperties": False,
            },
        },
        "lines": {"type": "array", "items": {"type": "string"}},
        "outcome": {"type": "string", "enum": OUTCOMES},
        "text": {"type": "string"},
    },
    "required": ["kind", "title", "items", "lines", "outcome", "text"],
    "additionalProperties": False,
}


def scene_schema(setting: str) -> dict:
    """The scene the model may write in this setting: only its props, and their states.

    A state is not tied to its prop here, which would take one schema per prop; code gives a prop
    a state it does not have its first one.
    """
    props = props_in(setting)
    states = list(dict.fromkeys(state for prop in props for state in prop["states"]))
    properties = {
        "mood": {"type": "string", "enum": MOODS},
        "companion": {"type": "string", "enum": COMPANIONS},
        "pose": {"type": "string", "enum": POSES},
        "props": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "enum": [prop["id"] for prop in props]},
                    "state": {"type": "string", "enum": states},
                    "label": {"type": "string"},
                },
                "required": ["id", "state", "label"],
                "additionalProperties": False,
            },
        },
    }
    if setting == PANEL_SETTING:
        properties["panel"] = PANEL_SCHEMA
    return {
        "type": "object",
        "properties": properties,
        "required": ["mood", "companion", "props"],
        "additionalProperties": False,
    }


CLOSING_KINDS = ["action", "achievement"]


def script_schema(setting: str) -> dict:
    """The script of a video set in this setting."""
    return {
        "type": "object",
        "properties": {
            "opener": {"type": "string"},
            # Code checks that each is explained where the narration first says it.
            "terms": {"type": "array", "items": {"type": "string"}},
            "cycles": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    # With narration as the only field, Mistral Large 3 often kept writing that
                    # string until max_tokens. A field after it ended that in 5 of 5 runs, so no
                    # narration is the last field of its beat.
                    "properties": {
                        "situation": {
                            "type": "object",
                            "properties": {
                                "narration": {"type": "string"},
                                "scene": scene_schema(setting),
                            },
                            "required": ["narration", "scene"],
                            "additionalProperties": False,
                        },
                        # The narration first, so each map part's anchor is copied from it.
                        "concept": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "narration": {"type": "string"},
                                "point": {"type": "string"},
                                "map": VISUAL_SCHEMA,
                                "quote": {"type": "string"},
                            },
                            "required": ["name", "narration", "point", "map", "quote"],
                            "additionalProperties": False,
                        },
                        "consequence": {
                            "type": "object",
                            "properties": {
                                "narration": {"type": "string"},
                                "statement": {"type": "string"},
                            },
                            "required": ["narration", "statement"],
                            "additionalProperties": False,
                        },
                    },
                    "required": ["situation", "concept", "consequence"],
                    "additionalProperties": False,
                },
            },
            # concepts lists the cycles' concept names the summary names, which its card shows.
            # kind says what the last line, cta, is: an action the document offers the viewer, or
            # an achievement line naming what the viewer now knows. It comes first, so the model
            # decides before it writes the line.
            "closing": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "concepts": {"type": "array", "items": {"type": "string"}},
                    "kind": {"type": "string", "enum": CLOSING_KINDS},
                    "cta": {"type": "string"},
                },
                "required": ["summary", "concepts", "kind", "cta"],
                "additionalProperties": False,
            },
        },
        "required": ["opener", "terms", "cycles", "closing"],
        "additionalProperties": False,
    }


# The script evaluator's answer: pass, or one remark per problem. cycle is the number of the
# cycle it concerns, or 0 for the opener or the closing; beat names the part it concerns.
SCRIPT_REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "pass": {"type": "boolean"},
        "remarks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "cycle": {"type": "integer"},
                    "beat": {
                        "type": "string",
                        "enum": [
                            "opener",
                            "situation",
                            "concept",
                            "consequence",
                            "closing",
                        ],
                    },
                    "change": {"type": "string"},
                },
                "required": ["cycle", "beat", "change"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["pass", "remarks"],
    "additionalProperties": False,
}
