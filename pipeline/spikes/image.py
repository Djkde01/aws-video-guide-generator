"""Generate the same four prompts with Stable Image Core and Style Guide, for the owner to compare.

Style Guide needs a reference image, so it uses the first Core image. That is what a fixed style
would look like in the product: one reference image shipped with the pipeline.
"""

import base64
import json
import struct

from aws_session import OUTPUT, open_session, tracked_spend

from video_guide import config

CORE = "stability.stable-image-core-v1:1"
STYLE_GUIDE = "us.stability.stable-image-style-guide-v1:0"
SEED = 42
STYLE = "Flat editorial illustration, warm muted palette, clean simple shapes, soft light, no text"
PROMPTS = {
    "board": "A developer looking at a wall full of unassigned sticky notes in a small office",
    "report": "A developer reading a printed report covered in green check marks, looking doubtful",
    "handoff": "Two colleagues passing a glowing baton across a long table with laptops",
    "bridge": "A small team building a wooden bridge between two cliffs, one plank at a time",
}


def png_size(data: bytes) -> tuple[int, int]:
    return struct.unpack(">II", data[16:24])


def generate(client, ledger, model_id, option, body):
    response = ledger.guarded(
        config.IMAGE_USD[option],
        lambda: client.invoke_model(modelId=model_id, body=json.dumps(body)),
    )
    ledger.record_images(f"spike-image-{option}", option, 1)
    payload = json.loads(response["body"].read())
    return base64.b64decode(payload["images"][0]), payload["finish_reasons"][0]


def main() -> None:
    client = open_session().client("bedrock-runtime")
    image_dir = OUTPUT / "images"
    image_dir.mkdir(parents=True, exist_ok=True)
    results = []
    reference = None
    with tracked_spend() as ledger:
        for name, subject in PROMPTS.items():
            prompt = f"{subject}. {STYLE}."
            shared = {
                "prompt": prompt,
                "aspect_ratio": "16:9",
                "output_format": "png",
                "seed": SEED,
            }
            core, core_filter = generate(client, ledger, CORE, "core", shared)
            reference = reference or base64.b64encode(core).decode()
            guided, guided_filter = generate(
                client, ledger, STYLE_GUIDE, "style_guide", {**shared, "image": reference}
            )
            for option, data, finish_reason in (
                ("core", core, core_filter),
                ("style_guide", guided, guided_filter),
            ):
                (image_dir / f"{name}-{option}.png").write_bytes(data)
                width, height = png_size(data)
                results.append(
                    {
                        "prompt": name,
                        "option": option,
                        "width": width,
                        "height": height,
                        "finish_reason": finish_reason,
                    }
                )
        usd = {o: str(ledger.video_total(f"spike-image-{o}")) for o in config.IMAGE_USD}
    result = {"usd": usd, "images": results}
    (OUTPUT / "image-result.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
