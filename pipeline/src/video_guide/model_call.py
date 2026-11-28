"""One structured model call: guarded by spend, recorded as cost, validated by its model."""

import json
import re
from typing import Any

from pydantic import BaseModel, ValidationError

from video_guide import config
from video_guide.cost import CostLedger
from video_guide.prompts import with_model_rules
from video_guide.schemas import bedrock_schema

# Tokens are estimated at this many characters each, on the cautious side, for the spend guard.
CHARACTERS_PER_TOKEN = 3


class ModelResponseInvalid(Exception):
    """The model returned something outside its schema, or was cut off."""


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
    history: tuple[tuple[str, str], ...] = (),
) -> dict:
    """Ask once. Each history entry is an earlier answer and the reply to it, sent after user.

    The configured model family's rules follow the system prompt, here, where every call passes.
    The model's schema is sent, and the model validates the answer, which comes back as written.
    """
    schema = bedrock_schema(model)
    system = with_model_rules(system)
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

    if response["stopReason"] != "end_turn":
        raise ModelResponseInvalid(f"The model stopped with {response['stopReason']}")
    text = "".join(block.get("text", "") for block in response["output"]["message"]["content"])
    try:
        model.model_validate_json(text)
    except ValidationError as error:
        # Not chained: the validation error's text holds the answer, which a traceback prints.
        raise ModelResponseInvalid(
            f"The response does not match {schema_name}: {_problems(error)}"
        ) from None
    return json.loads(text)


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
