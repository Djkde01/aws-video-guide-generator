"""The single path from Bedrock and Polly usage to USD, and the spend guard."""

from collections import defaultdict
from collections.abc import Callable
from decimal import Decimal

from video_guide import config

MILLION = Decimal(1_000_000)


class SpendLimitExceeded(Exception):
    """A call would pass the spend limit, so it was refused before reaching AWS."""


class CostLedger:
    def __init__(self, limit_usd: Decimal, spent_usd: Decimal = Decimal(0)):
        self.limit_usd = limit_usd
        self.spent_usd = spent_usd
        self._per_video: defaultdict[str, Decimal] = defaultdict(Decimal)

    def guarded[T](self, estimated_usd: Decimal, call: Callable[[], T]) -> T:
        """Run an AWS call, unless recorded spend plus its estimate would pass the limit."""
        if self.spent_usd + estimated_usd > self.limit_usd:
            raise SpendLimitExceeded(
                f"{self.spent_usd} USD spent plus {estimated_usd} USD estimated "
                f"passes the limit of {self.limit_usd} USD"
            )
        return call()

    def tokens_usd(self, input_tokens: int, output_tokens: int) -> Decimal:
        return (
            input_tokens * config.SCRIPT_INPUT_USD_PER_MILLION_TOKENS
            + output_tokens * config.SCRIPT_OUTPUT_USD_PER_MILLION_TOKENS
        ) / MILLION

    def record_tokens(self, video_id: str, input_tokens: int, output_tokens: int) -> Decimal:
        return self._record(video_id, self.tokens_usd(input_tokens, output_tokens))

    def record_images(self, video_id: str, option: str, count: int) -> Decimal:
        return self._record(video_id, count * config.IMAGE_USD[option])

    def record_characters(self, video_id: str, characters: int) -> Decimal:
        return self._record(
            video_id, characters * config.NARRATION_USD_PER_MILLION_CHARACTERS / MILLION
        )

    def video_total(self, video_id: str) -> Decimal:
        return self._per_video.get(video_id, Decimal(0))

    def _record(self, video_id: str, usd: Decimal) -> Decimal:
        self._per_video[video_id] += usd
        self.spent_usd += usd
        return usd
