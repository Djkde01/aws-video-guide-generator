"""Generate the scenes of the illustrated beats with the one fixed style, stored in S3 by key."""

import base64
import json
from typing import Any

from video_guide import config
from video_guide.cost import CostLedger
from video_guide.render import scene_visual
from video_guide.script import LINE_BEATS, beat_text, scenes_needed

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
                    # The model draws unreadable text, so the scene asks for none. The script
                    # model names a screen in 30 of 31 scenes, and one facing the viewer drew
                    # made-up text even when asked to be blank.
                    "prompt": f"{config.IMAGE_STYLE}, showing: {subject}. Any screen faces away "
                    "from the viewer, and every page, board and sign is blank. Drawn by hand, "
                    "not a photograph, with no words, letters or signs anywhere.",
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
    """Return the image key of each scene the render shows, by visual, in order.

    Only the scenes the narration needs are drawn, so extra prompts never cost. A filtered scene
    may hold the previous scene's key.
    """
    keys: dict[str, str] = {}
    for number, cycle in enumerate(script["cycles"], start=1):
        for beat in LINE_BEATS:
            needed = scenes_needed(beat_text(cycle, beat))
            for index, subject in enumerate(cycle[beat]["image_prompts"][:needed]):
                visual = scene_visual(number, beat, index)
                image = _generate(client, ledger, video_id, subject)
                if image is None:
                    image = _generate(client, ledger, video_id, f"{REWORDED_PREFIX} {subject}")
                if image is None:
                    if not keys:
                        raise ImageFiltered(
                            f"The image for cycle {number} {beat} scene {index + 1} was "
                            "filtered twice"
                        )
                    keys[visual] = list(keys.values())[-1]
                    continue
                key = f"videos/{video_id}/images/{visual}.png"
                s3.put_object(Bucket=bucket, Key=key, Body=image, ContentType="image/png")
                keys[visual] = key
    return keys
