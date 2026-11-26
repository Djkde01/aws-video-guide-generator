"""Which model, parameters and prompt each step used, so two runs compare step by step.

The prompts are hashed from their templates, so a hash names a configuration and never holds
document text. They come from their files in pipeline/prompts/.
"""

import hashlib
import json

from video_guide import config, script, series
from video_guide.catalog import CATALOG, setting_lines
from video_guide.prompts import load_prompt

SCRIPT_PROMPTS = (
    "script",
    "script-feedback",
    "script-evaluator",
    "script-opener",
    "script-opener-series",
    "script-findings",
)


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
            # The settings the plan prompt lists are part of it.
            "prompt_sha256": _sha256(
                *(load_prompt(name) for name in ("plan", "plan-feedback", "plan-evaluator")),
                setting_lines(),
            ),
        },
        "script": {
            **text_model,
            "max_tokens": script.MAX_OUTPUT_TOKENS,
            "evaluator_max_tokens": script.EVALUATOR_MAX_TOKENS,
            "max_rewrites": script.MAX_REWRITES,
            # The script prompt describes the video's setting, its props, the poses and the limits.
            "prompt_sha256": _sha256(
                *(load_prompt(name) for name in SCRIPT_PROMPTS),
                json.dumps(CATALOG, sort_keys=True, ensure_ascii=False),
            ),
        },
        "narrate": {
            "voice": config.NARRATION_VOICE,
            "engine": config.NARRATION_ENGINE,
            "language": config.NARRATION_LANGUAGE,
        },
    }
