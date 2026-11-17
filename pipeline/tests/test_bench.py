import contextlib
import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

from test_script import DOCUMENT, video, with_spoken_words

from video_guide import config
from video_guide.bench import BenchCase, bench_script, check_report
from video_guide.cost import CostLedger
from video_guide.script import LINE_BEATS

BENCH_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "bench_script.py"

# Each fake call reads 1,000 tokens and writes 500.
USD_PER_CALL = (
    1_000 * config.SCRIPT_INPUT_USD_PER_MILLION_TOKENS
    + 500 * config.SCRIPT_OUTPUT_USD_PER_MILLION_TOKENS
) / 1_000_000


def new_ledger(_owner_id):
    return contextlib.nullcontext(CostLedger(limit_usd=Decimal("50")))


def scripts(recorded):
    """A script that passes at 5 minutes, and one far too short for them."""
    base = json.loads(recorded("script_two_cycles"))
    return with_spoken_words(base, 850), with_spoken_words(base, 400)


def templates(script):
    return {
        moment["card"]["template"]
        for cycle in script["cycles"]
        for beat in LINE_BEATS
        for moment in cycle[beat]["moments"]
        if moment["card"]
    }


def test_the_bench_reports_rejections_per_rule_words_templates_calls_and_cost(
    fake_bedrock, recorded
):
    good, short = scripts(recorded)
    # Run 1 passes at once. Run 2 is short, and its rewrite passes.
    client = fake_bedrock(*(json.dumps(answer) for answer in (good, short, good)))
    case = BenchCase(name="guide", document_text=DOCUMENT, video=video(5))

    opened = []

    def recording_ledger(owner_id):
        ledger = CostLedger(limit_usd=Decimal("50"))
        opened.append((owner_id, ledger))
        return contextlib.nullcontext(ledger)

    report = bench_script(client, recording_ledger, [case], runs=2)

    [document] = report["documents"]
    assert document["name"] == "guide"
    assert document["runs"] == 2
    assert document["accepted"] == 2
    assert document["first_answer_rejected"] == {"word_total": 1}
    assert document["rejection_rate"] == {"word_total": 0.5}
    assert document["failed"] == {}
    assert document["words"] == {"target": 850, "mean_deviation": 0.0, "worst_deviation": 0.0}
    assert document["templates"] == {
        "mean_distinct": len(templates(good)),
        "min_distinct": len(templates(good)),
    }
    assert document["calls_per_script"] == 1.5
    assert Decimal(document["cost_usd"]) == 3 * USD_PER_CALL
    assert report["runs"] == 2
    assert Decimal(report["cost_usd"]) == 3 * USD_PER_CALL
    # Each run's spend is recorded under the id its ledger was opened for, so it gets stored.
    assert [ledger.video_total(owner_id) for owner_id, ledger in opened] == [
        USD_PER_CALL,
        2 * USD_PER_CALL,
    ]


def test_a_script_rejected_again_after_its_rewrite_counts_as_failed(fake_bedrock, recorded):
    _, short = scripts(recorded)
    client = fake_bedrock(json.dumps(short), json.dumps(short))
    case = BenchCase(name="guide", document_text=DOCUMENT, video=video(5))

    report = bench_script(client, new_ledger, [case], runs=1)

    [document] = report["documents"]
    assert document["accepted"] == 0
    assert document["first_answer_rejected"] == {"word_total": 1}
    assert document["failed"] == {"word_total": 1}
    assert document["words"] is None
    assert document["templates"] is None
    assert document["calls_per_script"] == 2


def test_the_check_passes_a_report_with_enough_runs_under_the_limit():
    assert check_report({"runs": 10, "cost_usd": "0.31"}, max_usd=Decimal("0.5"), min_runs=10) == []


def test_the_check_names_too_few_runs_and_too_much_spend():
    problems = check_report({"runs": 9, "cost_usd": "0.50"}, max_usd=Decimal("0.5"), min_runs=10)

    assert problems == [
        "The bench holds 9 runs, fewer than 10",
        "The bench cost 0.50 USD, not under 0.5 USD",
    ]


def test_an_unexpected_error_stops_the_bench_and_keeps_the_runs_already_paid_for(
    fake_bedrock, recorded
):
    good, _ = scripts(recorded)
    # Run 1 passes. Run 2 finds no answer left, as a throttled or failing call would.
    client = fake_bedrock(json.dumps(good))
    cases = [
        BenchCase(name="guide", document_text=DOCUMENT, video=video(5)),
        BenchCase(name="other", document_text=DOCUMENT, video=video(5)),
    ]

    report = bench_script(client, new_ledger, cases, runs=3)

    [document] = report["documents"]
    assert document["runs"] == 1
    assert document["accepted"] == 1
    assert document["calls_per_script"] == 1
    assert report["runs"] == 1
    assert Decimal(report["cost_usd"]) == USD_PER_CALL
    assert report["stopped"].startswith("guide run 2: IndexError")


def test_the_bench_refuses_a_call_that_would_pass_its_own_spend_cap(fake_bedrock, recorded):
    good, _ = scripts(recorded)
    client = fake_bedrock(json.dumps(good))
    case = BenchCase(name="guide", document_text=DOCUMENT, video=video(5))

    report = bench_script(client, new_ledger, [case], runs=1, max_usd=USD_PER_CALL / 2)

    assert client.requests == []
    assert report["runs"] == 0
    assert report["documents"] == []
    assert Decimal(report["cost_usd"]) == 0
    assert report["stopped"].startswith("guide run 1: SpendLimitExceeded")


def test_the_bench_keeps_the_ledger_limit_when_it_is_lower_than_the_cap(fake_bedrock, recorded):
    good, _ = scripts(recorded)
    client = fake_bedrock(json.dumps(good))
    case = BenchCase(name="guide", document_text=DOCUMENT, video=video(5))

    def spent_ledger(_owner_id):
        return contextlib.nullcontext(CostLedger(limit_usd=Decimal("49"), spent_usd=Decimal("49")))

    report = bench_script(client, spent_ledger, [case], runs=1, max_usd=Decimal("0.5"))

    assert client.requests == []
    assert report["stopped"].startswith("guide run 1: SpendLimitExceeded")


def test_the_bench_script_rejects_fewer_than_one_run():
    result = subprocess.run(
        [sys.executable, str(BENCH_SCRIPT), "--bucket", "unused", "--runs", "0"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "--runs must be at least 1" in result.stderr


def test_the_check_names_a_bench_that_stopped_early():
    problems = check_report(
        {"runs": 10, "cost_usd": "0.31", "stopped": "guide run 4: ClientError: throttled"},
        max_usd=Decimal("0.5"),
        min_runs=10,
    )

    assert problems == ["The bench stopped early, at guide run 4: ClientError: throttled"]


def test_the_check_names_a_bench_that_accepts_too_few_scripts():
    report = {
        "runs": 10,
        "cost_usd": "0.31",
        "documents": [{"accepted": 3}, {"accepted": 2}],
    }

    assert check_report(report, max_usd=Decimal("0.5"), min_runs=10, min_accepted=6) == [
        "The bench accepted 5 scripts, fewer than 6"
    ]
    assert check_report(report, max_usd=Decimal("0.5"), min_runs=10, min_accepted=5) == []


def test_the_bench_check_command_fails_a_report_with_too_few_accepted(tmp_path):
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"runs": 10, "cost_usd": "0.31", "documents": [{"accepted": 1}]}))
    command = [sys.executable, str(BENCH_SCRIPT.with_name("check_bench.py")), "--report"]
    limits = ["--max-usd", "0.5", "--min-runs", "10"]

    failed = subprocess.run(
        [*command, str(report), *limits, "--min-accepted", "6"], capture_output=True, text=True
    )
    passed = subprocess.run([*command, str(report), *limits], capture_output=True, text=True)

    assert failed.returncode == 1
    assert "The bench accepted 1 scripts, fewer than 6" in failed.stderr
    assert passed.returncode == 0
