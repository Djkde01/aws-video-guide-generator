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

CONCEPT_MAP_SCHEMA = {
    "type": "object",
    "properties": {
        "nodes": {
            "type": "array",
            "minItems": 1,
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
    },
    "required": ["nodes", "edges"],
    "additionalProperties": False,
}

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
                            "image_prompt": {"type": "string"},
                        },
                        "required": ["narration", "image_prompt"],
                        "additionalProperties": False,
                    },
                    "concept": {
                        "type": "object",
                        "properties": {
                            "narration": {"type": "string"},
                            "quote": {"type": "string"},
                            "map": CONCEPT_MAP_SCHEMA,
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
                            "anecdote_callback": {"type": "string"},
                        },
                        "required": ["narration", "anecdote_callback"],
                        "additionalProperties": False,
                    },
                    "expansion": {
                        "type": "object",
                        "properties": {
                            "narration": {"type": "string"},
                            "map": CONCEPT_MAP_SCHEMA,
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
    },
    "required": ["opener", "cycles"],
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
