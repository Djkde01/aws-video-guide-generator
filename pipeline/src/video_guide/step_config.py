"""Which model, parameters and prompt each step used, so two runs compare step by step.

The prompts are hashed from their templates, so a hash names a configuration and never holds
document text. They come from their files in pipeline/prompts/, and each one's header version is
recorded beside the hash, the model rules file of the configured family included.
"""

import hashlib
import json

from video_guide import config, script, series
from video_guide.catalog import CATALOG, setting_lines
from video_guide.prompts import ROLES, load_prompt, model_rules, prompt_versions

PLAN_PROMPTS = ("plan", "plan-feedback", "plan-evaluator")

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


def _rules() -> tuple[str, ...]:
    """The model rules each role of a step receives, labeled with the role, for its hash.

    Both the plan and the script step make writer and evaluator calls. A role that receives no
    text adds nothing, so empty rules leave the hash as it was before rules existed; the label
    makes a rule moved from one role to another a new hash.
    """
    return tuple(f"{role}: {rules}" for role in ROLES if (rules := model_rules(role)))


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
                *(load_prompt(name) for name in PLAN_PROMPTS), setting_lines(), *_rules()
            ),
            "prompts": prompt_versions(PLAN_PROMPTS),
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
                *_rules(),
            ),
            "prompts": prompt_versions(SCRIPT_PROMPTS),
        },
        "narrate": {
            "voice": config.NARRATION_VOICE,
            "engine": config.NARRATION_ENGINE,
            "language": config.NARRATION_LANGUAGE,
        },
    }
