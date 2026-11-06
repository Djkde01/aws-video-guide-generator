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
                },
                "required": ["id", "label", "stage"],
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
                },
                "required": ["cells", "stage"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["kind", "nodes", "edges", "columns", "rows"],
    "additionalProperties": False,
}

# Short on-screen lines shown over an illustration as its beat is read.
LINES_SCHEMA = {"type": "array", "items": {"type": "string"}}
# The scenes drawn behind those lines, in order, one every few zones.
IMAGE_PROMPTS_SCHEMA = {"type": "array", "items": {"type": "string"}}

SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "opener": {"type": "string"},
        "cycles": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "anecdote": {
                        "type": "object",
                        "properties": {
                            "narration": {"type": "string"},
                            "lines": LINES_SCHEMA,
                            "image_prompts": IMAGE_PROMPTS_SCHEMA,
                        },
                        "required": ["narration", "lines", "image_prompts"],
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
                    # that string until max_tokens. A field after it ended that in 5 of 5 runs.
                    "connection": {
                        "type": "object",
                        "properties": {
                            "narration": {"type": "string"},
                            "lines": LINES_SCHEMA,
                            "image_prompts": IMAGE_PROMPTS_SCHEMA,
                            "anecdote_callback": {"type": "string"},
                        },
                        "required": ["narration", "lines", "image_prompts", "anecdote_callback"],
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
    "required": ["opener", "cycles", "closing"],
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
