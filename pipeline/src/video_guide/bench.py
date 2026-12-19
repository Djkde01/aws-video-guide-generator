"""Measure the script step on its own: how often each rule rejects it, and what it costs.

The bench runs write_script itself, several times per fixed document, so its numbers describe the
step the pipeline runs, and comparing two reports compares two configurations.
"""

import json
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
from video_guide.quotes import quote_in_document
from video_guide.series import PlannedVideo

LedgerFor = Callable[[str], AbstractContextManager[CostLedger]]


@dataclass(frozen=True)
class BenchCase:
    name: str
    document_text: str
    video: PlannedVideo


class _Rejections(logging.Handler):
    """Collects every blocking rule the first answer of write_script breaks."""

    def __init__(self) -> None:
        super().__init__()
        self.rules: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        rule = getattr(record, "rule", None)
        if rule:
            self.rules.append(rule)


class _CountingClient:
    """Counts the model calls of one run, the output tokens of its evaluator calls, and the
    quotes its script answers gave that the document does not hold."""

    def __init__(self, client: Any, document_text: str) -> None:
        self.client = client
        self.document_text = document_text
        self.calls = 0
        self.review_tokens: list[int] = []
        self.answers = 0
        self.unfound: list[dict] = []

    def converse(self, **request: Any) -> Any:
        self.calls += 1
        response = self.client.converse(**request)
        # The schema names script.write_script and script.review_script send.
        name = request["outputConfig"]["textFormat"]["structure"]["jsonSchema"]["name"]
        if name == "script_review":
            # The usage call_structured records as cost.
            self.review_tokens.append(response["usage"]["outputTokens"])
        elif name == "video_script":
            self.answers += 1
            self._keep_unfound(response)
        return response

    def _keep_unfound(self, response: Any) -> None:
        """The answer's quotes as the model wrote them, before the script step cleans them."""
        text = "".join(block.get("text", "") for block in response["output"]["message"]["content"])
        try:
            concepts = [cycle["concept"] for cycle in json.loads(text)["cycles"]]
        except (ValueError, KeyError, TypeError):
            return  # An answer outside its schema; write_script reports it.
        for concept in concepts:
            quote = concept.get("quote") or ""
            if quote.strip() and not quote_in_document(quote, self.document_text):
                self.unfound.append(
                    {"answer": self.answers, "quote": quote, "source": concept.get("source", "")}
                )


def _tokens(counts: list[int]) -> dict | None:
    if not counts:
        return None
    return {
        "calls": len(counts),
        "min": min(counts),
        "mean": sum(counts) / len(counts),
        "max": max(counts),
    }


def _rates(counts: Counter, runs: int) -> dict[str, float]:
    return {rule: count / runs for rule, count in sorted(counts.items())}


def _bench_case(
    client: Any,
    ledger_for: LedgerFor,
    case: BenchCase,
    runs: int,
    budget_usd: Decimal,
    on_run: Callable[[dict], None],
) -> tuple[dict | None, str | None]:
    """The case's report, or None when no run finished, and why the bench stopped, if it did.

    on_run gets the case's report so far after each finished run.
    """
    target = case.video.minutes * script.WORDS_PER_MINUTE
    first, failed = Counter(), Counter()
    deviations, cycles, calls, rounds = [], [], [], []
    cost = Decimal(0)
    done = dropped = passed = 0
    unfound: list[dict] = []
    # Criteria met over criteria answered, over accepted scripts whose review could be read.
    score = {"met": 0, "total": 0}
    # Accepted scripts whose review did not match its schema, by the reason it gave.
    unread: Counter = Counter()
    # Script answers outside their schema, by the reason given (where and why, never the text).
    invalid: Counter = Counter()
    # Each criterion's answers over the accepted scripts whose review could be read.
    answers: dict[str, Counter] = {name: Counter() for name in script.SCRIPT_CRITERIA}
    # The output tokens of every evaluator call, read or not, retries included, to judge its
    # max_tokens by.
    review_tokens: list[int] = []
    # Runs whose review was cut at max_tokens and asked again: a script is evaluated once, so a
    # second evaluator call in one run is that retry (model_call.call_evaluator).
    retried = 0
    stopped = None

    def report() -> dict:
        return {
            "name": case.name,
            "minutes": case.video.minutes,
            "runs": done,
            "accepted": len(cycles),
            "first_answer_rejected": dict(sorted(first.items())),
            "rejection_rate": _rates(first, done),
            "failed": dict(sorted(failed.items())),
            # Quotes still not in the document after the last rewrite, emptied in accepted scripts.
            "quotes_dropped": dropped,
            # Every quote a script answer gave that is not in the document, rewrites included.
            "quotes_not_found": unfound,
            "words": {
                "target": target,
                "mean_deviation": round(sum(deviations) / len(deviations), 3),
                "worst_deviation": max(deviations, key=abs),
            }
            if deviations
            else None,
            "cycles": {"mean": sum(cycles) / len(cycles), "min": min(cycles), "max": max(cycles)}
            if cycles
            else None,
            "calls_per_script": sum(calls) / done,
            # Over accepted scripts only: a rejected one never reached a verdict to keep.
            "evaluator_passed": passed,
            "evaluator_score": dict(score),
            "evaluator_unread": dict(sorted(unread.items())),
            "invalid_reasons": dict(sorted(invalid.items())),
            "evaluator_retried": retried,
            "evaluator_criteria": {
                name: {kind: count[kind] for kind in ("met", "unmet")}
                for name, count in answers.items()
            },
            "evaluator_output_tokens": _tokens(review_tokens),
            "rounds_per_script": sum(rounds) / len(rounds) if rounds else None,
            "cost_usd": str(cost),
        }

    rejections = _Rejections()
    script.LOGGER.addHandler(rejections)
    try:
        for run in range(1, runs + 1):
            owner_id = f"bench-{case.name}-{run}"
            counting = _CountingClient(client, case.document_text)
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
                except ModelResponseInvalid as error:
                    failed["invalid_response"] += 1
                    invalid[f"{error} (stop: {error.stop_reason})"] += 1
                    written = None
                except Exception as error:  # noqa: BLE001 - keep the runs already paid for
                    stopped = f"{case.name} run {run}: {type(error).__name__}: {error}"
                cost += ledger.video_total(owner_id)
            if stopped:
                break
            done += 1
            first.update(rejections.rules)
            calls.append(counting.calls)
            unfound.extend({"run": run, **quote} for quote in counting.unfound)
            review_tokens.extend(counting.review_tokens)
            retried += len(counting.review_tokens) > 1
            if written is not None:
                dropped += len(written.quotes_dropped)
                passed += written.passed
                for key in score:
                    score[key] += written.score[key] if written.score else 0
                for result in written.criteria:
                    answers[result["id"]]["met" if result["met"] else "unmet"] += 1
                unread.update(
                    finding["message"]
                    for finding in written.findings
                    if finding["rule"] == "evaluator_invalid"
                )
                rounds.append(written.rounds)
                words = sum(len(s.split()) for s in script.narrated_segments(written.script))
                deviations.append(round((words - target) / target, 3))
                cycles.append(len(written.script["cycles"]))
            on_run(report())
    finally:
        script.LOGGER.removeHandler(rejections)
    return (report() if done else None), stopped


def _total_tokens(documents: list[dict]) -> dict | None:
    sized = [d["evaluator_output_tokens"] for d in documents if d.get("evaluator_output_tokens")]
    if not sized:
        return None
    calls = sum(tokens["calls"] for tokens in sized)
    return {
        "calls": calls,
        "min": min(tokens["min"] for tokens in sized),
        "mean": sum(tokens["mean"] * tokens["calls"] for tokens in sized) / calls,
        "max": max(tokens["max"] for tokens in sized),
    }


def _total(documents: list[dict], max_usd: Decimal, stopped: str | None) -> dict:
    accepted = sum(document["accepted"] for document in documents)
    rounds = sum((d["rounds_per_script"] or 0) * d["accepted"] for d in documents)
    return {
        "runs": sum(document["runs"] for document in documents),
        "cost_usd": str(sum((Decimal(document["cost_usd"]) for document in documents), Decimal(0))),
        "evaluator_passed": sum(document["evaluator_passed"] for document in documents),
        "evaluator_score": {
            key: sum(document["evaluator_score"][key] for document in documents)
            for key in ("met", "total")
        },
        "evaluator_unread": sum(
            sum(document.get("evaluator_unread", {}).values()) for document in documents
        ),
        "evaluator_retried": sum(d.get("evaluator_retried", 0) for d in documents),
        "rounds_per_script": rounds / accepted if accepted else None,
        "evaluator_output_tokens": _total_tokens(documents),
        "evaluator_max_tokens": script.EVALUATOR_MAX_TOKENS,
        "max_usd": str(max_usd),
        "stopped": stopped,
        "documents": documents,
    }


def bench_script(
    client: Any,
    ledger_for: LedgerFor,
    cases: Iterable[BenchCase],
    runs: int,
    max_usd: Decimal = Decimal("0.5"),
    on_report: Callable[[dict], None] = lambda report: None,
) -> dict:
    """Bench every case, spending at most max_usd in all.

    An error other than a rejection stops the bench, and the report keeps every finished run.
    on_report gets the report so far, marked "partial", after each finished run, so a caller that
    stores it loses at most the run in flight when the process is stopped.
    """
    documents, stopped = [], None
    for case in cases:
        spent = sum((Decimal(d["cost_usd"]) for d in documents), Decimal(0))
        document, stopped = _bench_case(
            client,
            ledger_for,
            case,
            runs,
            max_usd - spent,
            lambda so_far: on_report(
                {**_total([*documents, so_far], max_usd, None), "partial": True}
            ),
        )
        if document:
            documents.append(document)
        if stopped:
            break
    return _total(documents, max_usd, stopped)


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
    # A report from before the evaluator fields says nothing of them, rather than 0 passed.
    evaluated = ""
    if "evaluator_passed" in report:
        accepted = sum(d["accepted"] for d in report["documents"])
        rounds = report["rounds_per_script"]
        evaluated = f"Evaluator passed {report['evaluator_passed']} of {accepted} accepted " + (
            f"scripts, {rounds:.1f} rounds per script" if rounds is not None else "scripts"
        )
        # A report from before the score says nothing of it.
        score = report.get("evaluator_score")
        evaluated += f", {score['met']} of {score['total']} criteria met." if score else "."
        # A report from before the output tokens says nothing of them.
        tokens = report.get("evaluator_output_tokens")
        if tokens:
            evaluated += (
                f"\nEvaluator output tokens: min {tokens['min']}, mean {tokens['mean']:.0f}, "
                f"max {tokens['max']} over {tokens['calls']} calls, "
                f"ceiling {report['evaluator_max_tokens']}."
            )
        if report.get("evaluator_retried"):
            evaluated += (
                f"\n{report['evaluator_retried']} review(s) were cut at max_tokens and asked again."
            )
        # The reasons, each said once with how many reviews gave it, name what to fix.
        for document in report["documents"]:
            for name, count in document.get("evaluator_criteria", {}).items():
                evaluated += (
                    f"\n- {document['name']}, {name}: {count['met']} met, {count['unmet']} unmet"
                )
        if report.get("evaluator_unread"):
            evaluated += f"\n{report['evaluator_unread']} review(s) could not be read:"
            for document in report["documents"]:
                for reason, count in document.get("evaluator_unread", {}).items():
                    evaluated += f"\n- {document['name']}, {count}: {reason}"
    for document in report["documents"]:
        for reason, count in document.get("invalid_reasons", {}).items():
            evaluated += f"\n- {document['name']}, {count} invalid script answer(s): {reason}"
    lines = [
        f"Runs: {report['runs']}. Cost: {report['cost_usd']} USD.",
        evaluated,
        f"Stopped early, at {report['stopped']}." if report.get("stopped") else "",
        "Partial: the bench is still running, or was stopped mid-run."
        if report.get("partial")
        else "",
        "",
        "| Document | Accepted | First answer rejected | Failed | Words off target "
        "(mean, worst) | Cycles (mean, min, max) | Quotes dropped | Calls per script | "
        "Evaluator passed | Rounds per script | Criteria met | Cost USD |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for d in report["documents"]:
        words = (
            d["words"]
            and f"{d['words']['mean_deviation']:+.0%}, {d['words']['worst_deviation']:+.0%}"
        )
        counts = d["cycles"] and (
            f"{d['cycles']['mean']:.1f}, {d['cycles']['min']}, {d['cycles']['max']}"
        )
        rejected = ", ".join(f"{rule} {rate:.0%}" for rule, rate in d["rejection_rate"].items())
        failed = ", ".join(f"{rule} {count}" for rule, count in d["failed"].items())
        passed = f"{d['evaluator_passed']}/{d['accepted']}" if "evaluator_passed" in d else None
        rounds = d.get("rounds_per_script")
        score = d.get("evaluator_score")
        met = f"{score['met']}/{score['total']}" if score else "n/a"
        lines.append(
            f"| {d['name']} | {d['accepted']}/{d['runs']} | {rejected or 'none'} | "
            f"{failed or 'none'} | {words or 'n/a'} | {counts or 'n/a'} | "
            f"{d.get('quotes_dropped', 0)} | "
            f"{d['calls_per_script']:.1f} | "
            f"{passed or 'n/a'} | {'n/a' if rounds is None else f'{rounds:.1f}'} | "
            f"{met} | "
            f"{d['cost_usd']} |"
        )
    return "\n".join(lines) + "\n"
