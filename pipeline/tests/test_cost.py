import threading
import time
from decimal import Decimal

import pytest

from video_guide.cost import CostLedger, SpendLimitExceeded


def test_computed_token_image_and_character_usage_per_video():
    ledger = CostLedger(limit_usd=Decimal("50"))

    assert ledger.record_tokens("v1", input_tokens=1_000, output_tokens=2_000) == Decimal("0.0035")
    assert ledger.record_images("v1", "core", count=4) == Decimal("0.16")
    assert ledger.record_characters("v1", 3_000) == Decimal("0.09")
    ledger.record_images("v2", "style_guide", count=1)

    assert ledger.video_total("v1") == Decimal("0.2535")
    assert ledger.video_total("v2") == Decimal("0.07")
    assert ledger.video_total("unknown") == Decimal("0")
    assert ledger.spent_usd == Decimal("0.3235")


class SlowDecimal(Decimal):
    """A total whose addition yields to other threads, so an unlocked update loses another's."""

    def __add__(self, other):
        time.sleep(0.001)
        return SlowDecimal(Decimal.__add__(self, other))


def test_records_from_threads_sharing_one_ledger_add_up_to_every_record():
    costs = CostLedger(limit_usd=Decimal("50"), spent_usd=SlowDecimal(0))

    threads = [threading.Thread(target=costs.record_characters, args=("v", 1000)) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert costs.spent_usd == costs.video_total("v") == Decimal("0.24")


def test_computed_rejects_an_unknown_image_option():
    ledger = CostLedger(limit_usd=Decimal("50"))

    with pytest.raises(KeyError):
        ledger.record_images("v1", "premium", count=1)


def test_guard_refuses_a_call_that_would_pass_the_limit_before_reaching_aws():
    ledger = CostLedger(limit_usd=Decimal("1"), spent_usd=Decimal("0.95"))
    calls = []

    with pytest.raises(SpendLimitExceeded, match="1"):
        ledger.guarded(Decimal("0.06"), lambda: calls.append("aws"))

    assert calls == []
    assert ledger.spent_usd == Decimal("0.95")


def test_guard_allows_a_call_that_reaches_the_limit_exactly():
    ledger = CostLedger(limit_usd=Decimal("1"), spent_usd=Decimal("0.95"))

    assert ledger.guarded(Decimal("0.05"), lambda: "response") == "response"


def test_guard_counts_recorded_usage_toward_the_limit():
    ledger = CostLedger(limit_usd=Decimal("0.10"))
    ledger.record_characters("v1", 3_000)

    with pytest.raises(SpendLimitExceeded):
        ledger.guarded(Decimal("0.02"), lambda: "response")
