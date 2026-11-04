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
