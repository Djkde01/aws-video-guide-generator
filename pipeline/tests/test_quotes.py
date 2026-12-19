import json
from decimal import Decimal

import pytest
from conftest import script_review
from test_handlers import DOCUMENT as HANDLER_DOCUMENT
from test_handlers import (
    PLANNED,
    SCRIPT_PASSED,
    fake_aws,
    script_without_findings,
    store_plan,
    video_state,
)

from video_guide.cost import CostLedger
from video_guide.handlers import steps
from video_guide.quotes import quote_in_document
from video_guide.render import plan_segments
from video_guide.script import ScriptRejected, transcript, write_script
from video_guide.series import PlannedVideo

DOCUMENT = """Each layer   has a
single owner.

A criterion closes only when its gate passes."""


def test_an_exact_quote_is_found():
    assert quote_in_document("A criterion closes only when its gate passes.", DOCUMENT)


def test_a_quote_differing_only_in_whitespace_is_found():
    assert quote_in_document("Each layer has a single  owner.", DOCUMENT)


@pytest.mark.parametrize(
    "quote",
    [
        "Each layer has two owners.",
        "each layer has a single owner.",
        "Each layer has a single owner!",
        "",
        "   ",
    ],
)
def test_an_invented_changed_or_blank_quote_is_not_found(quote):
    assert not quote_in_document(quote, DOCUMENT)


@pytest.mark.parametrize("quote", ["e", ".", "single owner", "ayer has a"])
def test_a_fragment_too_short_or_cut_inside_a_word_is_not_found(quote):
    assert not quote_in_document(quote, DOCUMENT)


def test_a_quote_ending_in_punctuation_at_the_end_of_the_document_is_found():
    assert quote_in_document("when its gate passes.", DOCUMENT)


# AC-script-quotes: a concept's quote is optional, verified when present, and a video has one.

SCRIPT_DOCUMENT = "Tests come first in this guide, and every change keeps its evidence."


def written(fake_bedrock, recorded, change):
    """The recorded 5-minute script, changed, and its client after the script step's loop."""
    script = json.loads(recorded("script_cycles"))
    change(script["cycles"])
    client = fake_bedrock(*[json.dumps(script)] * 3)
    planned = PlannedVideo(title="El ciclo", summary="De la prueba al commit.", minutes=5)
    result = write_script(
        client, CostLedger(Decimal(50)), "v", SCRIPT_DOCUMENT, planned, position=1, total=1
    )
    return client, result


def quotes(cycles):
    return [cycle["concept"]["quote"] for cycle in cycles]


def test_a_concept_without_a_quote_is_accepted(fake_bedrock, recorded):
    # Most concepts of the recorded script have none; cycles 1 and 4 have one each.
    client, result = written(fake_bedrock, recorded, lambda cycles: None)

    assert quotes(result.script["cycles"]).count("") == 7
    assert (len(client.requests), result.findings) == (1, [])


def test_a_script_with_no_quote_at_all_is_refused(fake_bedrock, recorded):
    def unquoted(cycles):
        for cycle in cycles:
            cycle["concept"]["quote"] = " "

    with pytest.raises(ScriptRejected) as refused:
        written(fake_bedrock, recorded, unquoted)

    assert refused.value.rule == "quote_none"
    assert any("No concept has a quote" in message for message in refused.value.messages)


# AC-quote-source-checked: a quote names the source the document gives for it, copied as written,
# else the video's planned title, since no document title reaches the script step.


def sourced(cycle, source, quote=None):
    def change(cycles):
        cycles[cycle]["concept"]["source"] = source
        if quote is not None:
            cycles[cycle]["concept"]["quote"] = quote

    return change


def source_of(result, cycle):
    return result.script["cycles"][cycle]["concept"]["source"]


def test_source_the_document_names_is_kept(fake_bedrock, recorded):
    _, result = written(fake_bedrock, recorded, sourced(0, "this guide"))

    assert source_of(result, 0) == "this guide"


@pytest.mark.parametrize("source", ["Kent Beck", "", "   "])
def test_source_the_document_never_names_becomes_the_video_title(fake_bedrock, recorded, source):
    _, result = written(fake_bedrock, recorded, sourced(0, source))

    assert source_of(result, 0) == "El ciclo"


def test_source_of_a_concept_without_a_quote_is_empty(fake_bedrock, recorded):
    _, result = written(fake_bedrock, recorded, sourced(1, "this guide", quote=""))

    assert source_of(result, 1) == ""


# AC-quote-dropped: a quote still not found after the last rewrite is dropped, not blocking.

INVENTED = "every change keeps two owners"


def invented(cycles):
    cycles[3]["concept"]["quote"] = INVENTED


def only_invented(cycles):
    """No verified quote left: cycle 1's is emptied, and cycle 4's is invented."""
    cycles[0]["concept"]["quote"] = ""
    invented(cycles)


def test_a_quote_not_in_the_document_still_asks_each_rewrite_for_a_new_one(fake_bedrock, recorded):
    client, _ = written(fake_bedrock, recorded, invented)

    # The first answer and its two rewrites, each rewrite asked with the finding.
    assert len(client.requests) == 3
    for request in client.requests[1:]:
        feedback = request["messages"][-1]["content"][0]["text"]
        assert "Cycle 4 concept quote" in feedback


def test_a_quote_still_not_found_after_the_last_rewrite_is_dropped_and_the_script_kept(
    fake_bedrock, recorded
):
    _, result = written(fake_bedrock, recorded, invented)

    assert quotes(result.script["cycles"])[0] == "Tests come first in this guide"
    assert quotes(result.script["cycles"])[3] == ""
    assert result.quotes_dropped == [4]
    assert result.rounds == 3
    assert not any(finding["rule"].startswith("quote") for finding in result.findings)
    assert INVENTED not in transcript(result.script)


def test_a_rewrite_for_remarks_that_invents_a_quote_keeps_the_evaluated_script(
    fake_bedrock, recorded
):
    first = json.loads(recorded("script_cycles"))
    rewrite = json.loads(recorded("script_cycles"))
    rewrite["cycles"][3]["concept"]["point"] = "The rewrite's point."
    invented(rewrite["cycles"])
    remark = {"cycle": 4, "beat": "concept", "evidence": "Say why it matters."}
    # The first script passes its checks but not the evaluator; its one rewrite invents a quote.
    client = fake_bedrock(
        *(json.dumps(answer) for answer in (first, rewrite)),
        reviews=[script_review({"concept_fits_situation": remark})],
    )
    planned = PlannedVideo(title="El ciclo", summary="De la prueba al commit.", minutes=5)

    result = write_script(
        client, CostLedger(Decimal(50)), "v", SCRIPT_DOCUMENT, planned, position=1, total=1
    )

    # Only the rewrites for a blocking check drop a quote; this one is simply not kept.
    assert (result.rounds, result.kept_round, result.passed, result.quotes_dropped) == (
        2,
        1,
        False,
        [],
    )
    assert result.script["cycles"][3]["concept"] == first["cycles"][3]["concept"]


def test_a_concept_whose_quote_was_dropped_shows_no_quote_card(fake_bedrock, recorded):
    _, result = written(fake_bedrock, recorded, invented)

    shown = [segment.visual for segment in plan_segments(result.script)]

    assert not any(visual.startswith("card-4-quote") for visual in shown)


def test_a_script_left_with_no_verified_quote_still_fails(fake_bedrock, recorded):
    with pytest.raises(ScriptRejected) as refused:
        written(fake_bedrock, recorded, only_invented)

    assert refused.value.rule == "quote_not_found"
    assert any("Cycle 4 concept quote" in message for message in refused.value.messages)


def test_the_script_fragment_records_a_dropped_quote_by_cycle_number_only(monkeypatch):
    aws = fake_aws(monkeypatch)
    store_plan(aws["s3"], PLANNED)
    script = script_without_findings()
    invented(script["cycles"])
    aws["bedrock-runtime"].texts = [json.dumps(script)] * 3 + [SCRIPT_PASSED]
    aws["s3"].objects["documents/doc1/text.txt"] = HANDLER_DOCUMENT.encode()

    steps.script(video_state(), None)

    fragment = json.loads(aws["s3"].objects["videos/doc1-1/meta/script.json"])
    stored = json.loads(aws["s3"].objects["videos/doc1-1/script.json"])
    assert fragment["data"]["quotes_dropped"] == [4]
    assert stored["cycles"][3]["concept"]["quote"] == ""
    assert not any(INVENTED.encode() in value for value in aws["s3"].objects.values())


def test_a_rejected_script_names_its_rules_and_never_the_quote_in_its_error(fake_bedrock, recorded):
    with pytest.raises(ScriptRejected) as refused:
        written(fake_bedrock, recorded, only_invented)

    # The error's text reaches CloudWatch and the execution's cause: docs/SECURITY.md.
    assert "quote_not_found" in str(refused.value)
    assert "every change keeps two owners" not in str(refused.value)
    assert "every change keeps two owners" in "; ".join(refused.value.messages)
