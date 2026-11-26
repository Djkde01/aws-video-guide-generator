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

# The owner picked Pedro, a generative es-US voice, from samples on 2026-11-05.
NARRATION_VOICE = "Pedro"
NARRATION_ENGINE = "generative"
NARRATION_LANGUAGE = "es-US"
# Zones one Narrate synthesizes at once: half of Polly's 8 transactions per second, so one
# video stays under the quota while calls take half a second or more. See docs/PERFORMANCE.md.
NARRATE_WORKERS = 4
SPEND_LIMIT_USD = Decimal("50")

# The agreed limit is about 50 pages, so a slightly longer document still passes.
MAX_DOCUMENT_PAGES = 60
MAX_TEXT_CHARACTERS = MAX_DOCUMENT_PAGES * 3_000
MAX_DOCUMENT_BYTES = 25 * 1024 * 1024

DEFAULT_LIMITS = Limits(max_videos=5, min_minutes=3, max_minutes=10)
DEMO_LIMITS = Limits(max_videos=1, min_minutes=3, max_minutes=4)
# The longest video Assemble lets through to the render, in frames at 30 fps: the product's
# longest video, with the 30% its script's words may run over the target (script.WORD_TOLERANCE).
# See docs/PERFORMANCE.md.
MAX_VIDEO_FRAMES = DEFAULT_LIMITS.max_minutes * 60 * 30 * 13 // 10
# Frames each Render invocation draws: a minute of video, about a third of the Lambda's budget at
# the slowest measured render rate. See docs/PERFORMANCE.md.
CHUNK_FRAMES = 60 * 30
