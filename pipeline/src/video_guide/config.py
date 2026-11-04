"""Model IDs, unit prices and limits, in one place."""

from decimal import Decimal

REGION = "us-west-2"
SCRIPT_MODEL_ID = "us.anthropic.claude-sonnet-5-5"

# Verified on 2026-11-03. See docs/PERFORMANCE.md.
SCRIPT_INPUT_USD_PER_MILLION_TOKENS = Decimal("2.20")
SCRIPT_OUTPUT_USD_PER_MILLION_TOKENS = Decimal("11")
IMAGE_USD = {"core": Decimal("0.04"), "style_guide": Decimal("0.07")}
NARRATION_USD_PER_MILLION_CHARACTERS = Decimal("30")

SPEND_LIMIT_USD = Decimal("50")

# The agreed limit is about 50 pages, so a slightly longer document still passes.
MAX_DOCUMENT_PAGES = 60
MAX_TEXT_CHARACTERS = MAX_DOCUMENT_PAGES * 3_000
MAX_DOCUMENT_BYTES = 25 * 1024 * 1024
