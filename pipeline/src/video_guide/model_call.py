"""One structured model call: guarded by spend, recorded as cost, validated by its model."""

import json
import re
from typing import Any

from pydantic import BaseModel, ValidationError

from video_guide import config
from video_guide.cost import CostLedger
from video_guide.prompts import EVALUATOR, with_model_rules
from video_guide.schemas import bedrock_schema

# Tokens are estimated at this many characters each, on the cautious side, for the spend guard.
CHARACTERS_PER_TOKEN = 3
# An evaluator answer cut at max_tokens is asked again this many times. Chosen by the owner on
# 2026-11-29: with 15% of calls cut, one retry leaves about 2% unread.
EVALUATOR_RETRIES = 1


class ModelResponseInvalid(Exception):
    """The model returned something outside its schema, or was cut off.

    stop_reason is why the model stopped, as Bedrock names it: max_tokens for a cut answer.
    """

    def __init__(self, message: str, stop_reason: str) -> None:
        super().__init__(message)
        self.stop_reason = stop_reason


def unusable(rule: str, error: ModelResponseInvalid) -> dict:
    """A model answer that did not match its schema, recorded as a finding instead of failing.

    The message says where and why, never the answer's text (_problems)."""
    return {"rule": rule, "message": f"The model's answer did not match its schema. {error}"}


def data_block(tag: str, text: str) -> str:
    """Wrap untrusted text as data. The text cannot close the block early."""
    # ponytail: repeated passes are quadratic on deep nesting, about 9 s at the 180,000 character
    # limit. It is bounded, and only a hostile document pays it. Scan once if that ever matters.
    closing = re.compile(rf"<\s*/\s*{tag}\b[^<>]*>", re.IGNORECASE)
    while closing.search(text):
        text = closing.sub("", text)
    return f"<{tag}>\n{text}\n</{tag}>"


def document_block(document_text: str) -> str:
    return data_block("document", document_text)


def call_structured(
    client: Any,
    ledger: CostLedger,
    cost_key: str,
    *,
    system: str,
    user: str,
    model: type[BaseModel],
    schema_name: str,
    max_tokens: int,
    role: str,
    history: tuple[tuple[str, str], ...] = (),
) -> dict:
    """Ask once. Each history entry is an earlier answer and the reply to it, sent after user.

    The configured model family's rules for the call's role (prompts.ROLES) follow the system
    prompt, here, where every call passes; the role has no default, so no call gets them by
    accident.
    The model's schema is sent, and the model validates the answer, which comes back as written.
    """
    schema = bedrock_schema(model)
    system = with_model_rules(system, role)
    messages = [{"role": "user", "content": [{"text": user}]}]
    for answer, reply in history:
        messages.append({"role": "assistant", "content": [{"text": answer}]})
        messages.append({"role": "user", "content": [{"text": reply}]})
    sent = system + "".join(block["content"][0]["text"] for block in messages)
    estimated_input = len(sent) // CHARACTERS_PER_TOKEN
    response = ledger.guarded(
        ledger.tokens_usd(estimated_input, max_tokens),
        lambda: client.converse(
            modelId=config.SCRIPT_MODEL_ID,
            system=[{"text": system}],
            messages=messages,
            inferenceConfig={"maxTokens": max_tokens, "temperature": config.SCRIPT_TEMPERATURE},
            outputConfig={
                "textFormat": {
                    "type": "json_schema",
                    "structure": {
                        "jsonSchema": {"schema": json.dumps(schema), "name": schema_name},
                    },
                }
            },
        ),
    )
    usage = response["usage"]
    ledger.record_tokens(cost_key, usage["inputTokens"], usage["outputTokens"])

    stop_reason = response["stopReason"]
    if stop_reason != "end_turn":
        raise ModelResponseInvalid(f"The model stopped with {stop_reason}", stop_reason)
    text = "".join(block.get("text", "") for block in response["output"]["message"]["content"])
    try:
        model.model_validate_json(text)
    except ValidationError as error:
        # Not chained: the validation error's text holds the answer, which a traceback prints.
        raise ModelResponseInvalid(
            f"The response does not match {schema_name}: {_problems(error)}", stop_reason
        ) from None
    return json.loads(text)


def call_evaluator(client: Any, ledger: CostLedger, cost_key: str, **request: Any) -> dict:
    """call_structured, asked again with the same request, at most EVALUATOR_RETRIES times, while
    the answer is cut at max_tokens. Any other invalid answer is never asked again.

    On 2026-11-29 a cut evaluator answer was whitespace after its first entry, up to the ceiling:
    a runaway, not a long answer. Each attempt is guarded and recorded as cost like any call.
    """
    for _ in range(EVALUATOR_RETRIES):
        try:
            return call_structured(client, ledger, cost_key, **request, role=EVALUATOR)
        except ModelResponseInvalid as error:
            if error.stop_reason != "max_tokens":
                raise
    return call_structured(client, ledger, cost_key, **request, role=EVALUATOR)


def _problems(error: ValidationError) -> str:
    """Where and why an answer fails its model, never the answer's text: it may quote the
    document, and this message reaches the logs and the fragments.

    A key the model added is its text too, so it reads as <extra>; the path above it is made of
    the model's field names and positions.
    """
    problems = error.errors(include_input=False, include_url=False, include_context=False)

    def where(problem: dict) -> str:
        steps = [str(step) for step in problem["loc"]]
        if problem["type"] == "extra_forbidden":
            steps[-1] = "<extra>"
        return "/".join(steps) or "top"

    return "; ".join(f"{where(problem)} ({problem['msg']})" for problem in problems[:3])
