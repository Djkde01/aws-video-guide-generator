"""Model IDs, unit prices and limits, in one place."""

from decimal import Decimal

from video_guide.limits import Limits

REGION = "us-west-2"
SCRIPT_MODEL_ID = "mistral.mistral-large-3-675b-instruct"
SCRIPT_TEMPERATURE = 0.3

# Verified on 2026-11-04. See docs/PERFORMANCE.md.
SCRIPT_INPUT_USD_PER_MILLION_TOKENS = Decimal("0.50")
SCRIPT_OUTPUT_USD_PER_MILLION_TOKENS = Decimal("1.50")
IMAGE_USD = {"core": Decimal("0.04"), "style_guide": Decimal("0.07")}
NARRATION_USD_PER_MILLION_CHARACTERS = Decimal("30")

IMAGE_OPTION = "core"
IMAGE_MODEL_ID = "stability.stable-image-core-v1:1"
# The owner picked this style from samples on 2026-11-05, and dropped "sketchnote" the same day:
# it and "notebook paper" filled scenes with made-up handwriting. It leads the prompt, because
# Core ignored a style placed after a long subject and drew photographs.
IMAGE_STYLE = (
    "Hand-drawn illustration, black ink line drawing with light watercolor wash, "
    "warm muted palette, on a plain off-white background"
)
IMAGE_NEGATIVE_PROMPT = (
    "photo, photorealistic, realistic skin, 3D render, text, letters, words, writing, "
    "handwriting, notes, captions, labels, logo, brand, watermark"
)
# The owner picked Pedro, a generative es-US voice, from samples on 2026-11-05.
NARRATION_VOICE = "Pedro"
NARRATION_ENGINE = "generative"
NARRATION_LANGUAGE = "es-US"
SPEND_LIMIT_USD = Decimal("50")

# The agreed limit is about 50 pages, so a slightly longer document still passes.
MAX_DOCUMENT_PAGES = 60
MAX_TEXT_CHARACTERS = MAX_DOCUMENT_PAGES * 3_000
MAX_DOCUMENT_BYTES = 25 * 1024 * 1024

DEFAULT_LIMITS = Limits(max_videos=5, min_minutes=3, max_minutes=10)
DEMO_LIMITS = Limits(max_videos=1, min_minutes=3, max_minutes=4)
