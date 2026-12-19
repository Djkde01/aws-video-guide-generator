import contextlib
import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from conftest import SCRIPT_PASSED, Cut, FakeBedrockClient, schema_name, script_review
from test_script import DOCUMENT, video, with_words

from video_guide import config, script
from video_guide.bench import BenchCase, bench_script, check_report, report_markdown
from video_guide.cost import CostLedger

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
    base = json.loads(recorded("script_cycles"))
    short = json.loads(recorded("script_cycles"))
    for cycle in short["cycles"]:
        cycle["concept"]["narration"] = " ".join(cycle["concept"]["narration"].split()[:10])
    return with_words(base, 850), short


def test_the_bench_reports_rejections_per_rule_words_cycles_calls_and_cost(fake_bedrock, recorded):
    good, short = scripts(recorded)
    # Run 1 passes at once. Run 2 is short, and its rewrite passes. The evaluator passes both.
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
    assert document["cycles"] == {"mean": 9, "min": 9, "max": 9}
    # Run 1 writes once and is evaluated once; run 2 writes twice and is evaluated once.
    assert document["calls_per_script"] == 2.5
    assert len(client.review_requests) == 2
    assert Decimal(document["cost_usd"]) == 5 * USD_PER_CALL
    assert report["runs"] == 2
    assert Decimal(report["cost_usd"]) == 5 * USD_PER_CALL
    # Each run's spend is recorded under the id its ledger was opened for, so it gets stored.
    assert [ledger.video_total(owner_id) for owner_id, ledger in opened] == [
        2 * USD_PER_CALL,
        3 * USD_PER_CALL,
    ]


def test_a_script_rejected_after_its_two_rewrites_counts_as_failed(fake_bedrock, recorded):
    _, short = scripts(recorded)
    client = fake_bedrock(*[json.dumps(short)] * 3)
    case = BenchCase(name="guide", document_text=DOCUMENT, video=video(5))

    report = bench_script(client, new_ledger, [case], runs=1)

    [document] = report["documents"]
    assert document["accepted"] == 0
    assert document["first_answer_rejected"] == {"word_total": 1}
    assert document["failed"] == {"word_total": 1}
    assert document["words"] is None
    assert document["cycles"] is None
    assert document["calls_per_script"] == 3


def test_a_script_kept_with_a_dropped_quote_counts_as_accepted_with_its_drop(
    fake_bedrock, recorded
):
    good, _ = scripts(recorded)
    good["cycles"][3]["concept"]["quote"] = "every change keeps two owners"
    client = fake_bedrock(*[json.dumps(good)] * 3)
    case = BenchCase(name="guide", document_text=DOCUMENT, video=video(5))

    report = bench_script(client, new_ledger, [case], runs=1)

    [document] = report["documents"]
    assert document["accepted"] == 1
    assert document["failed"] == {}
    assert document["quotes_dropped"] == 1


def test_the_bench_keeps_each_quote_an_answer_gave_that_is_not_in_the_document(
    fake_bedrock, recorded
):
    good, _ = scripts(recorded)
    good["cycles"][3]["concept"]["quote"] = "every change keeps two owners"
    good["cycles"][3]["concept"]["source"] = "The guide"
    client = fake_bedrock(*[json.dumps(good)] * 3)
    case = BenchCase(name="guide", document_text=DOCUMENT, video=video(5))

    report = bench_script(client, new_ledger, [case], runs=1)

    [document] = report["documents"]
    # The first answer and both rewrites gave it; the quotes the document holds are not listed.
    assert document["quotes_not_found"] == [
        {
            "run": 1,
            "answer": answer,
            "quote": "every change keeps two owners",
            "source": "The guide",
        }
        for answer in (1, 2, 3)
    ]


def test_the_bench_reports_how_many_scripts_the_evaluator_passed_and_their_rounds(
    fake_bedrock, recorded
):
    good, short = scripts(recorded)
    unmet = {"cycle": 1, "beat": "situation", "evidence": "x"}
    failed = script_review({"situation_pictured": unmet})
    # Run 1 passes its one review. Runs 2 and 3 meet 4 of its 5 criteria, and keep the rewrite
    # the unmet one asked.
    # Run 4 is short in every answer, so it is rejected and never reviewed.
    client = fake_bedrock(
        *[json.dumps(good)] * 5,
        *[json.dumps(short)] * 3,
        reviews=[SCRIPT_PASSED, failed, failed],
    )
    cases = [
        BenchCase(name="guide", document_text=DOCUMENT, video=video(5)),
        BenchCase(name="other", document_text=DOCUMENT, video=video(5)),
    ]

    report = bench_script(client, new_ledger, cases, runs=2)

    guide, other = report["documents"]
    assert guide["accepted"] == 2
    assert guide["evaluator_passed"] == 1
    # Each criterion's answers over the accepted scripts, so a reader sees which one fails.
    assert guide["evaluator_criteria"]["situation_pictured"] == {"met": 1, "unmet": 1}
    assert guide["evaluator_criteria"]["natural_spanish"] == {"met": 2, "unmet": 0}
    assert guide["rounds_per_script"] == 1.5
    # The criteria met over every criterion of the accepted scripts' reviews.
    assert guide["evaluator_score"] == {"met": 9, "total": 10}
    assert other["accepted"] == 1
    assert other["evaluator_passed"] == 0
    assert other["rounds_per_script"] == 2
    assert other["evaluator_score"] == {"met": 4, "total": 5}
    # Overall, over the 3 accepted scripts: the rejected one was never reviewed.
    assert report["evaluator_passed"] == 1
    assert report["evaluator_score"] == {"met": 13, "total": 15}
    assert report["rounds_per_script"] == pytest.approx(5 / 3)
    # Each script is reviewed at most once.
    assert len(client.review_requests) == 3
    table = report_markdown(report)
    assert (
        "Evaluator passed 1 of 3 accepted scripts, 1.7 rounds per script, 13 of 15 criteria met."
        in table
    )
    assert "| Evaluator passed | Rounds per script | Criteria met | Cost USD |" in table
    assert "| 1/2 | 1.5 | 9/10 |" in table
    assert "| 0/1 | 2.0 | 4/5 |" in table


class SizedReviews(FakeBedrockClient):
    """Answers each evaluator call with the next of these output token counts."""

    def __init__(self, *texts, review_tokens, **options):
        super().__init__(*texts, **options)
        self.review_tokens = list(review_tokens)

    def converse(self, **request):
        response = super().converse(**request)
        if schema_name(request) == "script_review":
            response["usage"]["outputTokens"] = self.review_tokens.pop(0)
        return response


def test_the_bench_reports_the_evaluator_output_tokens_next_to_its_ceiling(recorded):
    good, _ = scripts(recorded)
    client = SizedReviews(*[json.dumps(good)] * 3, review_tokens=[300, 600, 900])
    cases = [
        BenchCase(name="guide", document_text=DOCUMENT, video=video(5)),
        BenchCase(name="other", document_text=DOCUMENT, video=video(5)),
    ]

    report = bench_script(client, new_ledger, cases, runs=2)

    guide, other = report["documents"]
    # From the usage each evaluator response returns, never the script calls' 500.
    assert guide["evaluator_output_tokens"] == {"calls": 2, "min": 300, "mean": 450, "max": 600}
    assert other["evaluator_output_tokens"] == {"calls": 1, "min": 900, "mean": 900, "max": 900}
    assert report["evaluator_output_tokens"] == {"calls": 3, "min": 300, "mean": 600, "max": 900}
    assert report["evaluator_max_tokens"] == script.EVALUATOR_MAX_TOKENS
    assert (
        f"Evaluator output tokens: min 300, mean 600, max 900 over 3 calls, "
        f"ceiling {script.EVALUATOR_MAX_TOKENS}." in report_markdown(report)
    )


def test_the_bench_counts_the_reviews_asked_again_and_the_tokens_of_every_attempt(recorded):
    good, _ = scripts(recorded)
    # Run 1's review is cut at max_tokens, then read; run 2's is read at once.
    client = SizedReviews(
        *[json.dumps(good)] * 2,
        reviews=[Cut("{"), SCRIPT_PASSED, SCRIPT_PASSED],
        review_tokens=[800, 300, 400],
    )
    case = BenchCase(name="guide", document_text=DOCUMENT, video=video(5))

    report = bench_script(client, new_ledger, [case], runs=2)

    [document] = report["documents"]
    assert document["evaluator_retried"] == 1
    assert document["evaluator_output_tokens"] == {
        "calls": 3, "min": 300, "mean": 500, "max": 800,
    }  # fmt: skip
    assert report["evaluator_retried"] == 1
    # Each clause on its own line, never run on after the line before it.
    assert "\n1 review(s) were cut at max_tokens and asked again.\n" in report_markdown(report)


def test_a_report_from_before_the_score_still_reads_and_checks():
    report = {
        "runs": 1,
        "cost_usd": "0.01",
        "evaluator_passed": 1,
        "rounds_per_script": 1.0,
        "documents": [
            {
                "name": "guide",
                "runs": 1,
                "accepted": 1,
                "rejection_rate": {},
                "failed": {},
                "words": None,
                "cycles": None,
                "calls_per_script": 2.0,
                "evaluator_passed": 1,
                "rounds_per_script": 1.0,
                "cost_usd": "0.01",
            }
        ],
    }

    assert "| 1/1 | 1.0 | n/a | 0.01 |" in report_markdown(report)
    assert check_report(report, max_usd=Decimal("0.5"), min_runs=1) == []


def test_the_bench_counts_reviews_it_could_not_read_by_their_reason(fake_bedrock, recorded):
    good, _ = scripts(recorded)
    # The review answers no criterion in the asked shape, so the script is kept without a score.
    client = fake_bedrock(json.dumps(good), reviews=[json.dumps({"criteria": [{"id": "x"}]})])
    case = BenchCase(name="guide", document_text=DOCUMENT, video=video(5))

    report = bench_script(client, new_ledger, [case], runs=1)

    [document] = report["documents"]
    assert document["accepted"] == 1
    assert document["evaluator_score"] == {"met": 0, "total": 0}
    [(reason, count)] = document["evaluator_unread"].items()
    assert count == 1
    assert "did not match its schema" in reason
    assert report["evaluator_unread"] == 1
    assert "unmet\n1 review(s) could not be read:\n- guide, 1: " in report_markdown(report)


def test_a_bench_that_accepts_nothing_states_no_rounds(fake_bedrock, recorded):
    _, short = scripts(recorded)
    client = fake_bedrock(*[json.dumps(short)] * 3)
    case = BenchCase(name="guide", document_text=DOCUMENT, video=video(5))

    report = bench_script(client, new_ledger, [case], runs=1)

    [document] = report["documents"]
    assert document["evaluator_passed"] == 0
    assert document["rounds_per_script"] is None
    assert report["evaluator_passed"] == 0
    assert report["rounds_per_script"] is None
    assert document["evaluator_score"] == {"met": 0, "total": 0}
    assert "| 0/0 | n/a | 0/0 |" in report_markdown(report)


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
    # The script and its evaluator.
    assert document["calls_per_script"] == 2
    assert report["runs"] == 1
    assert Decimal(report["cost_usd"]) == 2 * USD_PER_CALL
    assert report["stopped"].startswith("guide run 2: IndexError")


def test_the_bench_hands_over_the_report_so_far_after_every_finished_run(fake_bedrock, recorded):
    good, _ = scripts(recorded)
    client = fake_bedrock(*[json.dumps(good)] * 4)
    cases = [
        BenchCase(name="guide", document_text=DOCUMENT, video=video(5)),
        BenchCase(name="other", document_text=DOCUMENT, video=video(5)),
    ]
    reports = []

    report = bench_script(client, new_ledger, cases, runs=2, on_report=reports.append)

    # Once per finished run, the case in progress included.
    assert [r["runs"] for r in reports] == [1, 2, 3, 4]
    assert [[d["name"] for d in r["documents"]] for r in reports] == [
        ["guide"],
        ["guide"],
        ["guide", "other"],
        ["guide", "other"],
    ]
    assert all(r["partial"] for r in reports)
    assert Decimal(reports[0]["cost_usd"]) == 2 * USD_PER_CALL
    assert "Partial: the bench is still running, or was stopped mid-run." in report_markdown(
        reports[0]
    )
    # The finished report is the same as without the callback, and does not say partial.
    assert "partial" not in report
    assert {key: value for key, value in reports[-1].items() if key != "partial"} == report
    assert "Partial" not in report_markdown(report)


class _KilledAfter:
    """Lets a number of model calls through, then stops the process as a time limit would."""

    def __init__(self, client, calls):
        self.client = client
        self.calls = calls

    def converse(self, **request):
        if not self.calls:
            raise KeyboardInterrupt
        self.calls -= 1
        return self.client.converse(**request)


def test_a_bench_killed_mid_run_has_already_handed_over_every_finished_run(
    fake_bedrock, recorded
):
    good, _ = scripts(recorded)
    # Each run writes once and is evaluated once, so 4 calls finish 2 runs.
    client = _KilledAfter(fake_bedrock(*[json.dumps(good)] * 3), calls=4)
    case = BenchCase(name="guide", document_text=DOCUMENT, video=video(5))
    reports = []

    with pytest.raises(KeyboardInterrupt):
        bench_script(client, new_ledger, [case], runs=3, on_report=reports.append)

    last = reports[-1]
    assert last["runs"] == 2
    assert last["partial"] is True
    assert Decimal(last["cost_usd"]) == 4 * USD_PER_CALL
    # The check already refuses a partial report that holds fewer runs than asked for.
    assert check_report(last, max_usd=Decimal("0.5"), min_runs=3) == [
        "The bench holds 2 runs, fewer than 3"
    ]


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


def test_the_bench_says_why_a_script_answer_was_invalid(fake_bedrock, recorded):
    # The script answer is not a script at all, so the run fails with its reason kept.
    client = fake_bedrock(json.dumps({"opener": "x"}))
    case = BenchCase(name="guide", document_text=DOCUMENT, video=video(5))

    report = bench_script(client, new_ledger, [case], runs=1)

    [document] = report["documents"]
    assert document["failed"] == {"invalid_response": 1}
    [(reason, count)] = document["invalid_reasons"].items()
    assert count == 1
    assert "(stop: " in reason
    assert "invalid script answer" in report_markdown(report)
