import json
from decimal import Decimal

import pytest

from video_guide.cost import CostLedger
from video_guide.quotes import quote_in_document
from video_guide.script import ScriptRejected, write_script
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


def test_a_quote_not_in_the_document_is_a_blocking_finding(fake_bedrock, recorded):
    def invented(cycles):
        cycles[3]["concept"]["quote"] = "every change keeps two owners"

    with pytest.raises(ScriptRejected) as refused:
        written(fake_bedrock, recorded, invented)

    assert refused.value.rule == "quote_not_found"
    assert any("Cycle 4 concept quote" in message for message in refused.value.messages)


def test_a_rejected_script_names_its_rules_and_never_the_quote_in_its_error(
    fake_bedrock, recorded
):
    def invented(cycles):
        cycles[3]["concept"]["quote"] = "every change keeps two owners"

    with pytest.raises(ScriptRejected) as refused:
        written(fake_bedrock, recorded, invented)

    # The error's text reaches CloudWatch and the execution's cause: docs/SECURITY.md.
    assert "quote_not_found" in str(refused.value)
    assert "every change keeps two owners" not in str(refused.value)
    assert "every change keeps two owners" in "; ".join(refused.value.messages)
