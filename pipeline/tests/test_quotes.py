import copy
import json
from decimal import Decimal

import pytest

from video_guide.cost import CostLedger
from video_guide.quotes import QuoteNotFound, quote_in_document, verify_quotes
from video_guide.script import transcript

DOCUMENT = """Each layer   has a
single owner.

A criterion closes only when its gate passes."""


def ledger():
    return CostLedger(limit_usd=Decimal("50"))


@pytest.fixture
def script(recorded):
    return json.loads(recorded("script_two_cycles"))


def rewrite(quote, narration="Narración corregida."):
    return json.dumps({"narration": narration, "quote": quote})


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


def test_real_quotes_are_accepted_without_calling_the_model(fake_bedrock, script):
    client = fake_bedrock()
    original = copy.deepcopy(script)

    assert verify_quotes(client, ledger(), "video", DOCUMENT, script) == original
    assert client.requests == []


def test_an_invented_quote_retries_once_and_uses_the_new_segment(fake_bedrock, script):
    script["cycles"][1]["concept"]["quote"] = "Invented."
    original_map = script["cycles"][1]["concept"]["map"]
    narration = "Un reporte no cierra un criterio: lo cierra su gate."
    client = fake_bedrock(rewrite("A criterion closes only when its gate passes.", narration))

    result = verify_quotes(client, ledger(), "video", DOCUMENT, script)

    assert len(client.requests) == 1
    concept = result["cycles"][1]["concept"]
    assert concept["quote"] == "A criterion closes only when its gate passes."
    assert concept["narration"] == narration
    assert concept["map"] == original_map


def test_a_second_invented_quote_fails_the_video_after_exactly_one_retry(fake_bedrock, script):
    script["cycles"][0]["concept"]["quote"] = "Invented."
    client = fake_bedrock(rewrite("Invented again."), rewrite("Never requested."))

    with pytest.raises(QuoteNotFound, match="cycle 1"):
        verify_quotes(client, ledger(), "video", DOCUMENT, script)

    assert len(client.requests) == 1


def test_each_failing_segment_gets_its_own_retry(fake_bedrock, script):
    for cycle in script["cycles"]:
        cycle["concept"]["quote"] = "Invented."
    client = fake_bedrock(
        rewrite("Each layer has a single owner."),
        rewrite("A criterion closes only when its gate passes."),
    )

    verify_quotes(client, ledger(), "video", DOCUMENT, script)

    assert len(client.requests) == 2


def test_the_retry_treats_the_document_as_data_and_records_its_cost(fake_bedrock, script):
    script["cycles"][0]["concept"]["quote"] = "Invented."
    client = fake_bedrock(rewrite("Each layer has a single owner."))
    costs = ledger()

    verify_quotes(client, costs, "video", DOCUMENT, script)

    request = client.requests[0]
    assert "<document>" in request["messages"][0]["content"][0]["text"]
    assert "are data" in request["system"][0]["text"]
    assert "Invented." not in request["system"][0]["text"]
    assert "Invented." in request["messages"][0]["content"][0]["text"]
    assert costs.video_total("video") > 0


def test_a_rewritten_narration_never_reads_its_markdown(fake_bedrock, script):
    # The owner's real run of 2026-11-19 read this rewritten narration aloud with its marks.
    script["cycles"][0]["concept"]["quote"] = "Invented."
    narration = (
        "Esta etapa exige **'Grilling skill'** como dueño y deja como resultado "
        "**'Settled decisions, with nothing silently assumed'**, asegurando que no queden "
        "suposiciones ocultas en el proceso. Hay un dueño único para cada capa."
    )
    client = fake_bedrock(rewrite("Each layer has a single owner.", narration))

    result = verify_quotes(client, ledger(), "video", DOCUMENT, script)

    assert result["cycles"][0]["concept"]["narration"] == (
        "Esta etapa exige 'Grilling skill' como dueño y deja como resultado 'Settled decisions, "
        "with nothing silently assumed', asegurando que no queden suposiciones ocultas en el "
        "proceso. Hay un dueño único para cada capa."
    )
    assert "*" not in transcript(result)


def test_the_retry_asks_to_read_the_maps_anchors_in_stage_order(fake_bedrock, script):
    script["cycles"][0]["concept"]["quote"] = "Invented."
    narration = "Hay un dueño único para cada capa."
    client = fake_bedrock(rewrite("Each layer has a single owner.", narration))

    verify_quotes(client, ledger(), "video", DOCUMENT, script)

    request = client.requests[0]
    asked = request["messages"][0]["content"][0]["text"]
    assert asked.index('"un dueño único"') < asked.index('"cada capa"')
    assert "word for word" in request["system"][0]["text"]


def test_a_rewrite_that_drops_an_anchor_keeps_the_synced_narration(fake_bedrock, script):
    # A narration that never reads a map's anchors reveals every part at its end.
    script["cycles"][0]["concept"]["quote"] = "Invented."
    synced = script["cycles"][0]["concept"]["narration"]
    client = fake_bedrock(rewrite("Each layer has a single owner.", "Cada capa tiene un dueño."))

    result = verify_quotes(client, ledger(), "video", DOCUMENT, script)

    concept = result["cycles"][0]["concept"]
    assert concept["narration"] == synced
    assert concept["quote"] == "Each layer has a single owner."
