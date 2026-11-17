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


def _bench_case(
    client: Any, ledger_for: LedgerFor, case: BenchCase, runs: int, budget_usd: Decimal
) -> tuple[dict | None, str | None]:
    """The case's report, or None when no run finished, and why the bench stopped, if it did."""
    target = case.video.minutes * script.WORDS_PER_MINUTE
    first, failed = Counter(), Counter()
    deviations, variety, calls = [], [], []
    cost = Decimal(0)
    done = 0
    stopped = None
    rejections = _Rejections()
    script.LOGGER.addHandler(rejections)
    try:
        for run in range(1, runs + 1):
            owner_id = f"bench-{case.name}-{run}"
            counting = _CountingClient(client)
            rejections.rules.clear()
            with ledger_for(owner_id) as ledger:
                # The guard refuses any call whose estimate would pass the bench's own budget.
                ledger.limit_usd = min(ledger.limit_usd, ledger.spent_usd + budget_usd - cost)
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
                except Exception as error:  # noqa: BLE001 - keep the runs already paid for
                    stopped = f"{case.name} run {run}: {type(error).__name__}: {error}"
                cost += ledger.video_total(owner_id)
            if stopped:
                break
            done += 1
            first.update(rejections.rules)
            calls.append(counting.calls)
            if written is not None:
                words = sum(len(s.split()) for s in script.narrated_segments(written))
                deviations.append(round((words - target) / target, 3))
                variety.append(_templates(written))
    finally:
        script.LOGGER.removeHandler(rejections)
    if not done:
        return None, stopped
    return {
        "name": case.name,
        "minutes": case.video.minutes,
        "runs": done,
        "accepted": len(variety),
        "first_answer_rejected": dict(sorted(first.items())),
        "rejection_rate": _rates(first, done),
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
        "calls_per_script": sum(calls) / done,
        "cost_usd": str(cost),
    }, stopped


def bench_script(
    client: Any,
    ledger_for: LedgerFor,
    cases: Iterable[BenchCase],
    runs: int,
    max_usd: Decimal = Decimal("0.5"),
) -> dict:
    """Bench every case, spending at most max_usd in all.

    An error other than a rejection stops the bench, and the report keeps every finished run.
    """
    documents, stopped = [], None
    for case in cases:
        spent = sum((Decimal(d["cost_usd"]) for d in documents), Decimal(0))
        document, stopped = _bench_case(client, ledger_for, case, runs, max_usd - spent)
        if document:
            documents.append(document)
        if stopped:
            break
    return {
        "runs": sum(document["runs"] for document in documents),
        "cost_usd": str(sum((Decimal(document["cost_usd"]) for document in documents), Decimal(0))),
        "max_usd": str(max_usd),
        "stopped": stopped,
        "documents": documents,
    }


def check_report(
    report: dict, *, max_usd: Decimal, min_runs: int, min_accepted: int = 0
) -> list[str]:
    """What keeps a stored report from counting as a real bench, or [] when nothing does."""
    problems = []
    if report["runs"] < min_runs:
        problems.append(f"The bench holds {report['runs']} runs, fewer than {min_runs}")
    accepted = sum(document["accepted"] for document in report.get("documents", []))
    if accepted < min_accepted:
        problems.append(f"The bench accepted {accepted} scripts, fewer than {min_accepted}")
    if Decimal(report["cost_usd"]) >= max_usd:
        problems.append(f"The bench cost {report['cost_usd']} USD, not under {max_usd} USD")
    if report.get("stopped"):
        problems.append(f"The bench stopped early, at {report['stopped']}")
    return problems


def report_markdown(report: dict) -> str:
    """A short table of the report, for reading next to the JSON."""
    lines = [
        f"Runs: {report['runs']}. Cost: {report['cost_usd']} USD.",
        f"Stopped early, at {report['stopped']}." if report.get("stopped") else "",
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
