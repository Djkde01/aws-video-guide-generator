"""JSON schemas for model output.

Bedrock structured output requires additionalProperties: false on every object, and
does not support numeric or length constraints, so limits are checked in code.
"""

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

# The vector scene of a situation: the figure's mood, an optional companion, and one panel.
# Every panel field is required, so the model always states its kind and leaves the fields of
# the others empty. scenes.drawn_scene checks it against its kind.
PROTAGONISTS = ["female", "male"]
MOODS = ["neutral", "puzzled", "focused", "happy"]
# teammate is the human who is not the figure.
COMPANIONS = ["none", "robot", "teammate"]
PANEL_KINDS = ["tasks", "code", "result", "message", "review"]
TASK_STATES = ["done", "failed", "pending"]
OUTCOMES = ["success", "failure", "warning"]
SCENE_SCHEMA = {
    "type": "object",
    "properties": {
        "mood": {"type": "string", "enum": MOODS},
        "companion": {"type": "string", "enum": COMPANIONS},
        "panel": {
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
        },
    },
    "required": ["mood", "companion", "panel"],
    "additionalProperties": False,
}
SCRIPT_SCHEMA = {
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
                # With narration as the only field, Mistral Large 3 often kept writing that string
                # until max_tokens. A field after it ended that in 5 of 5 runs, so no narration is
                # the last field of its beat.
                "properties": {
                    "situation": {
                        "type": "object",
                        "properties": {"narration": {"type": "string"}, "scene": SCENE_SCHEMA},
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
        "closing": {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "concepts": {"type": "array", "items": {"type": "string"}},
                "cta": {"type": "string"},
            },
            "required": ["summary", "concepts", "cta"],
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
