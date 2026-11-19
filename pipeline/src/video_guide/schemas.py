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

# One visual per concept and expansion beat. Every field is required, so the model always
# states its kind, and the fields of the other kinds stay empty. maps.visual_problem checks that.
# A node's or row's anchor is a phrase copied from the beat's narration, where it is named.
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

# The on-screen card of a moment. Every field is required, so the model always states its
# template and leaves the fields of the others empty. script.shown_card checks it against its
# template. anchors holds one phrase per bullet, copied from the moment's narration that names it.
CARD_TEMPLATES = ["statement", "hierarchy", "sections", "number", "comparison", "quote"]
CARD_SCHEMA = {
    "type": "object",
    "properties": {
        "template": {"type": "string", "enum": CARD_TEMPLATES},
        "title": {"type": "string"},
        "subtitle": {"type": "string"},
        "text": {"type": "string"},
        "bullets": {"type": "array", "items": {"type": "string"}},
        "anchors": {"type": "array", "items": {"type": "string"}},
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"heading": {"type": "string"}, "text": {"type": "string"}},
                "required": ["heading", "text"],
                "additionalProperties": False,
            },
        },
        "numbers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"value": {"type": "string"}, "label": {"type": "string"}},
                "required": ["value", "label"],
                "additionalProperties": False,
            },
        },
        "source": {"type": "string"},
    },
    "required": [
        "template",
        "title",
        "subtitle",
        "text",
        "bullets",
        "anchors",
        "sections",
        "numbers",
        "source",
    ],
    "additionalProperties": False,
}
# The vector scene of a moment: the protagonist's mood, an optional companion, and one panel.
# Every panel field is required, so the model always states its kind and leaves the fields of
# the others empty. scenes.drawn_scene checks it against its kind.
PROTAGONISTS = ["female", "male"]
MOODS = ["neutral", "puzzled", "focused", "happy"]
# teammate is the human who is not the protagonist.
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
# One moment of an illustrated beat: a sentence or two, the card that restates them, and the
# scene that shows them. The beat is read as its moments' narrations, in order.
MOMENTS_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "narration": {"type": "string"},
            "card": CARD_SCHEMA,
            "scene": SCENE_SCHEMA,
        },
        "required": ["narration", "card", "scene"],
        "additionalProperties": False,
    },
}

SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "opener": {"type": "string"},
        # Named once, before the cycles, so every scene shows the same person.
        "protagonist": {"type": "string", "enum": PROTAGONISTS},
        "cycles": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "anecdote": {
                        "type": "object",
                        "properties": {"moments": MOMENTS_SCHEMA},
                        "required": ["moments"],
                        "additionalProperties": False,
                    },
                    "concept": {
                        "type": "object",
                        "properties": {
                            "narration": {"type": "string"},
                            "quote": {"type": "string"},
                            "map": VISUAL_SCHEMA,
                        },
                        "required": ["narration", "quote", "map"],
                        "additionalProperties": False,
                    },
                    # With narration as the only field, Mistral Large 3 often kept writing
                    # that string until max_tokens. A field after it ended that in 5 of 5 runs,
                    # so a moment's narration comes before its card.
                    "connection": {
                        "type": "object",
                        "properties": {
                            "moments": MOMENTS_SCHEMA,
                            "anecdote_callback": {"type": "string"},
                        },
                        "required": ["moments", "anecdote_callback"],
                        "additionalProperties": False,
                    },
                    "expansion": {
                        "type": "object",
                        "properties": {
                            "narration": {"type": "string"},
                            "map": VISUAL_SCHEMA,
                            "next_link": {"type": "string"},
                        },
                        "required": ["narration", "map", "next_link"],
                        "additionalProperties": False,
                    },
                },
                "required": ["anecdote", "concept", "connection", "expansion"],
                "additionalProperties": False,
            },
        },
        "closing": {"type": "string"},
    },
    "required": ["opener", "protagonist", "cycles", "closing"],
    "additionalProperties": False,
}

QUOTE_RETRY_SCHEMA = {
    "type": "object",
    "properties": {
        "narration": {"type": "string"},
        "quote": {"type": "string"},
    },
    "required": ["narration", "quote"],
    "additionalProperties": False,
}
