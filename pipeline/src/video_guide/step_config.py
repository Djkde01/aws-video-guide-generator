"""Which model, parameters and prompt each step used, so two runs compare step by step.

The prompts are hashed from their templates, so a hash names a configuration and never holds
document text.
"""

import hashlib

from video_guide import config, images, quotes, script, series


def _sha256(*texts: str) -> str:
    return hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()


def step_config() -> dict:
    text_model = {"model_id": config.SCRIPT_MODEL_ID, "temperature": config.SCRIPT_TEMPERATURE}
    return {
        "plan": {
            **text_model,
            "max_tokens": series.MAX_OUTPUT_TOKENS,
            "prompt_sha256": _sha256(series.SYSTEM_PROMPT),
        },
        "script": {
            **text_model,
            "max_tokens": script.MAX_OUTPUT_TOKENS,
            "prompt_sha256": _sha256(
                script.SYSTEM_PROMPT,
                script.SERIES_OPENER_RULE,
                script.SINGLE_OPENER_RULE,
                script.REWRITE_REQUEST,
                quotes.RETRY_PROMPT,
            ),
        },
        "illustrate": {
            "model_id": config.IMAGE_MODEL_ID,
            "option": config.IMAGE_OPTION,
            "rewrite_model_id": config.SCRIPT_MODEL_ID,
            "prompt_sha256": _sha256(
                config.IMAGE_STYLE,
                images.SCENE_RULES,
                config.IMAGE_NEGATIVE_PROMPT,
                images.REWRITE_SYSTEM,
                images.REWORDED_PREFIX,
            ),
        },
        "narrate": {
            "voice": config.NARRATION_VOICE,
            "engine": config.NARRATION_ENGINE,
            "language": config.NARRATION_LANGUAGE,
        },
    }
