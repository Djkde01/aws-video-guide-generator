"""Measure the script step on its own: how often each rule rejects it, and what it costs.

The bench runs write_script itself, several times per fixed document, so its numbers describe the
step the pipeline runs, and comparing two reports compares two configurations.
"""

import logging
from collections import Counter
from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from video_guide import script
from video_guide.cost import CostLedger
from video_guide.model_call import ModelResponseInvalid
from video_guide.series import PlannedVideo

LedgerFor = Callable[[str], AbstractContextManager[CostLedger]]


@dataclass(frozen=True)
class BenchCase:
    name: str
    document_text: str
    video: PlannedVideo


class _Rejections(logging.Handler):
    """Collects the rule of each first answer that write_script rejects and rewrites."""

    def __init__(self) -> None:
        super().__init__()
        self.rules: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        rule = getattr(record, "rule", None)
        if rule:
            self.rules.append(rule)


class _CountingClient:
    """Counts the model calls of one run."""

    def __init__(self, client: Any) -> None:
        self.client = client
        self.calls = 0

    def converse(self, **request: Any) -> Any:
        self.calls += 1
        return self.client.converse(**request)


def _templates(written: dict) -> int:
    return len(
        {
            moment["card"]["template"]
            for cycle in written["cycles"]
            for beat in script.LINE_BEATS
            for moment in cycle[beat]["moments"]
            if moment["card"]
        }
    )


def _rates(counts: Counter, runs: int) -> dict[str, float]:
    return {rule: count / runs for rule, count in sorted(counts.items())}


def _bench_case(client: Any, ledger_for: LedgerFor, case: BenchCase, runs: int) -> dict:
    target = case.video.minutes * script.WORDS_PER_MINUTE
    first, failed = Counter(), Counter()
    deviations, variety, calls = [], [], []
    cost = Decimal(0)
    rejections = _Rejections()
    script.LOGGER.addHandler(rejections)
    try:
        for run in range(1, runs + 1):
            owner_id = f"bench-{case.name}-{run}"
            counting = _CountingClient(client)
            rejections.rules.clear()
            with ledger_for(owner_id) as ledger:
                try:
                    written = script.write_script(
                        counting,
                        ledger,
                        owner_id,
                        case.document_text,
                        case.video,
                        position=1,
                        total=1,
                    )
                except script.ScriptRejected as rejection:
                    failed[rejection.rule] += 1
                    written = None
                except ModelResponseInvalid:
                    failed["invalid_response"] += 1
                    written = None
                cost += ledger.video_total(owner_id)
            first.update(rejections.rules)
            calls.append(counting.calls)
            if written is not None:
                words = sum(len(s.split()) for s in script.narrated_segments(written))
                deviations.append(round((words - target) / target, 3))
                variety.append(_templates(written))
    finally:
        script.LOGGER.removeHandler(rejections)
    return {
        "name": case.name,
        "minutes": case.video.minutes,
        "runs": runs,
        "accepted": len(variety),
        "first_answer_rejected": dict(sorted(first.items())),
        "rejection_rate": _rates(first, runs),
        "failed": dict(sorted(failed.items())),
        "words": {
            "target": target,
            "mean_deviation": round(sum(deviations) / len(deviations), 3),
            "worst_deviation": max(deviations, key=abs),
        }
        if deviations
        else None,
        "templates": {"mean_distinct": sum(variety) / len(variety), "min_distinct": min(variety)}
        if variety
        else None,
        "calls_per_script": sum(calls) / runs,
        "cost_usd": str(cost),
    }


def bench_script(client: Any, ledger_for: LedgerFor, cases: Iterable[BenchCase], runs: int) -> dict:
    documents = [_bench_case(client, ledger_for, case, runs) for case in cases]
    return {
        "runs": sum(document["runs"] for document in documents),
        "cost_usd": str(sum((Decimal(document["cost_usd"]) for document in documents), Decimal(0))),
        "documents": documents,
    }


def check_report(report: dict, *, max_usd: Decimal, min_runs: int) -> list[str]:
    """What keeps a stored report from counting as a real bench, or [] when nothing does."""
    problems = []
    if report["runs"] < min_runs:
        problems.append(f"The bench holds {report['runs']} runs, fewer than {min_runs}")
    if Decimal(report["cost_usd"]) >= max_usd:
        problems.append(f"The bench cost {report['cost_usd']} USD, not under {max_usd} USD")
    return problems


def report_markdown(report: dict) -> str:
    """A short table of the report, for reading next to the JSON."""
    lines = [
        f"Runs: {report['runs']}. Cost: {report['cost_usd']} USD.",
        "",
        "| Document | Accepted | First answer rejected | Failed | Words off target "
        "(mean, worst) | Templates (mean, min) | Calls per script | Cost USD |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for d in report["documents"]:
        words = (
            d["words"]
            and f"{d['words']['mean_deviation']:+.0%}, {d['words']['worst_deviation']:+.0%}"
        )
        variety = (
            d["templates"]
            and f"{d['templates']['mean_distinct']:.1f}, {d['templates']['min_distinct']}"
        )
        rejected = ", ".join(f"{rule} {rate:.0%}" for rule, rate in d["rejection_rate"].items())
        failed = ", ".join(f"{rule} {count}" for rule, count in d["failed"].items())
        lines.append(
            f"| {d['name']} | {d['accepted']}/{d['runs']} | {rejected or 'none'} | "
            f"{failed or 'none'} | {words or 'n/a'} | {variety or 'n/a'} | "
            f"{d['calls_per_script']:.1f} | {d['cost_usd']} |"
        )
    return "\n".join(lines) + "\n"
