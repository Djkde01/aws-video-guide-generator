"""Generate the anecdote illustrations with the one fixed style, stored in S3 by key."""

import base64
import json
from typing import Any

from video_guide import config
from video_guide.cost import CostLedger

REWORDED_PREFIX = "A calm, harmless, everyday scene, suitable for all audiences:"


class ImageFiltered(Exception):
    """An image was filtered twice, and there is no previous image to reuse."""


class ImageFailed(Exception):
    """The model reported an inference error. Step Functions may retry it."""


def _generate(client: Any, ledger: CostLedger, video_id: str, subject: str) -> bytes | None:
    """Return the image, or None when it was filtered."""
    response = ledger.guarded(
        config.IMAGE_USD[config.IMAGE_OPTION],
        lambda: client.invoke_model(
            modelId=config.IMAGE_MODEL_ID,
            body=json.dumps(
                {
                    # The model draws unreadable text, so the scene asks for none.
                    "prompt": f"{config.IMAGE_STYLE}, showing: {subject}. Drawn by hand, not a "
                    "photograph, with no words, letters or signs anywhere.",
                    "negative_prompt": config.IMAGE_NEGATIVE_PROMPT,
                    "aspect_ratio": "16:9",
                    "output_format": "png",
                }
            ),
        ),
    )
    ledger.record_images(video_id, config.IMAGE_OPTION, 1)
    payload = json.loads(response["body"].read())
    finish_reason = payload["finish_reasons"][0]
    if finish_reason is None:
        return base64.b64decode(payload["images"][0])
    if finish_reason.startswith("Filter reason"):
        return None
    raise ImageFailed(finish_reason)


def illustrate_script(
    client: Any, s3: Any, ledger: CostLedger, video_id: str, bucket: str, script: dict
) -> list[str]:
    """Return one image key per cycle. A filtered cycle may hold the previous cycle's key."""
    keys: list[str] = []
    for number, cycle in enumerate(script["cycles"], start=1):
        subject = cycle["anecdote"]["image_prompt"]
        image = _generate(client, ledger, video_id, subject)
        if image is None:
            image = _generate(client, ledger, video_id, f"{REWORDED_PREFIX} {subject}")
        if image is None:
            if not keys:
                raise ImageFiltered(f"The image for cycle {number} was filtered twice")
            keys.append(keys[-1])
            continue
        key = f"videos/{video_id}/images/cycle-{number}.png"
        s3.put_object(Bucket=bucket, Key=key, Body=image, ContentType="image/png")
        keys.append(key)
    return keys
