"""Which model, parameters and prompt each step used, so two runs compare step by step.

The prompts are hashed from their templates, so a hash names a configuration and never holds
document text. The plan step's come from its files in pipeline/prompts/.
"""

import hashlib

from video_guide import config, quotes, script, series
from video_guide.prompts import load_prompt


def _sha256(*texts: str) -> str:
    return hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()


def step_config() -> dict:
    text_model = {"model_id": config.SCRIPT_MODEL_ID, "temperature": config.SCRIPT_TEMPERATURE}
    return {
        "plan": {
            **text_model,
            "max_tokens": series.MAX_OUTPUT_TOKENS,
            "evaluator_max_tokens": series.EVALUATOR_MAX_TOKENS,
            "max_reruns": series.MAX_RERUNS,
            "prompt_sha256": _sha256(
                *(load_prompt(name) for name in ("plan", "plan-feedback", "plan-evaluator"))
            ),
        },
        "script": {
            **text_model,
            "max_tokens": script.MAX_OUTPUT_TOKENS,
            "prompt_sha256": _sha256(
                script.SYSTEM_PROMPT,
                script.SERIES_OPENER_RULE,
                script.OPENER_RULE,
                script.REWRITE_REQUEST,
                quotes.RETRY_PROMPT,
            ),
        },
        "narrate": {
            "voice": config.NARRATION_VOICE,
            "engine": config.NARRATION_ENGINE,
            "language": config.NARRATION_LANGUAGE,
        },
    }
