import io
import pathlib
from decimal import Decimal

import pytest

from video_guide import config
from video_guide.cost import CostLedger, SpendLimitExceeded
from video_guide.narration import (
    MAX_ZONE_WORDS,
    anchor_at,
    anchor_zones,
    narrate_segment,
    split_text,
    zones,
)

# Polly allows 3,000 characters per call. Stated here so a change to the code cannot pass.
MAX_CHARACTERS = 3_000
AUDIO = (pathlib.Path(__file__).parent / "fixtures" / "one_second.mp3").read_bytes()


class FakePolly:
    def __init__(self):
        self.requests = []

    def synthesize_speech(self, **request):
        self.requests.append(request)
        return {
            "AudioStream": io.BytesIO(AUDIO),
            "RequestCharacters": len(request["Text"]),
        }


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[Key] = Body


def narrate(text, polly=None, s3=None, costs=None):
    return narrate_segment(
        polly or FakePolly(),
        s3 or FakeS3(),
        costs or CostLedger(limit_usd=Decimal("50")),
        "video",
        "bucket",
        "videos/video/audio/segment-1.mp3",
        text,
    )


def long_text():
    return " ".join(f"Esta es la oración número {n} de un segmento largo." for n in range(200))


def test_a_short_segment_stays_whole():
    assert split_text("Una oración. Otra oración.") == ["Una oración. Otra oración."]


def test_a_long_segment_splits_under_the_limit_at_sentence_boundaries():
    parts = split_text(long_text())

    assert len(parts) > 1
    assert all(len(part) <= MAX_CHARACTERS for part in parts)
    assert all(part.endswith(".") for part in parts)
    assert " ".join(parts) == long_text()


def test_a_sentence_over_the_limit_splits_between_words():
    sentence = " ".join(["palabra"] * 1_000)

    parts = split_text(sentence)

    assert all(len(part) <= MAX_CHARACTERS for part in parts)
    assert " ".join(parts) == sentence


def test_a_word_over_the_limit_still_fits():
    assert all(len(part) <= MAX_CHARACTERS for part in split_text("a" * 7_000))


def test_each_request_uses_the_chosen_voice_and_stays_under_the_limit():
    polly = FakePolly()

    narrate(long_text(), polly)

    assert len(polly.requests) > 1
    for request in polly.requests:
        assert len(request["Text"]) <= MAX_CHARACTERS
        assert request["VoiceId"] == config.NARRATION_VOICE == "Pedro"
        assert request["Engine"] == "generative"
        assert request["LanguageCode"] == "es-US"


def test_the_result_carries_its_key_measured_duration_and_usage():
    polly = FakePolly()
    s3 = FakeS3()

    result = narrate(long_text(), polly, s3)

    parts = len(polly.requests)
    assert result.key == "videos/video/audio/segment-1.mp3"
    assert result.duration_seconds == pytest.approx(parts, abs=0.2 * parts)
    assert result.characters == sum(len(r["Text"]) for r in polly.requests)
    assert s3.objects[result.key] == AUDIO * parts


def test_characters_are_charged_through_the_cost_path():
    costs = CostLedger(limit_usd=Decimal("50"))

    result = narrate("Una oración corta.", costs=costs)

    assert costs.video_total("video") == result.characters * Decimal("30") / 1_000_000


def test_characters_are_charged_even_when_reading_the_audio_fails():
    class BrokenStream:
        def read(self):
            raise OSError("connection lost")

    class BrokenPolly(FakePolly):
        def synthesize_speech(self, **request):
            return {"AudioStream": BrokenStream(), "RequestCharacters": len(request["Text"])}

    costs = CostLedger(limit_usd=Decimal("50"))

    with pytest.raises(OSError):
        narrate("Una oración corta.", BrokenPolly(), costs=costs)

    assert costs.video_total("video") > 0


def test_a_call_over_the_spend_limit_never_reaches_polly():
    polly = FakePolly()

    with pytest.raises(SpendLimitExceeded):
        narrate(long_text(), polly, costs=CostLedger(limit_usd=Decimal("0.0001")))

    assert polly.requests == []


def test_pacing_zones_keep_every_word_in_order():
    text = "Primero leemos el documento. Después probamos, medimos y decidimos. Fin."

    assert " ".join(zones(text)).split() == text.split()


def test_pacing_short_sentences_share_a_zone():
    assert zones("Uno dos. Tres cuatro. Cinco.") == ["Uno dos. Tres cuatro. Cinco."]


def test_pacing_a_long_sentence_splits_at_its_commas():
    first = " ".join(["uno"] * 15) + ","
    second = " ".join(["dos"] * 15) + "."

    assert zones(f"{first} {second}") == [first, second]


@pytest.mark.parametrize(
    "text",
    [
        " ".join(["palabra"] * 61) + ".",
        "Corta. " + ", ".join(" ".join(["muy"] * 9) for _ in range(7)) + ". Otra corta.",
    ],
)
def test_pacing_no_zone_passes_the_word_limit(text):
    parts = zones(text)

    assert max(len(part.split()) for part in parts) <= MAX_ZONE_WORDS
    assert " ".join(parts).split() == text.split()


def test_pacing_blank_text_has_no_zones():
    assert zones("  ") == []


def test_pacing_a_full_zone_read_at_the_slowest_measured_pace_fits_10_seconds():
    # Pedro read a zone full of acronyms such as DWP and RDD at 0.486 seconds a word in
    # demo-run-6, which held a 24-word zone for 11.2 seconds.
    assert MAX_ZONE_WORDS * 0.486 <= 10


ANCHORED = (
    "Primero hablamos del plan con calma, y luego de la prueba que falla. Al final, el commit."
)


def test_anchor_zones_are_cut_at_the_clause_of_each_anchor_so_it_opens_its_own_zone():
    # AC-anchor-reveal: case, spacing and punctuation do not matter to the match.
    pieces = zones(ANCHORED, ["La  prueba", "el COMMIT."])

    assert pieces == [
        "Primero hablamos del plan con calma,",
        "y luego de la prueba que falla. Al final,",
        "el commit.",
    ]
    assert anchor_zones(ANCHORED, ["La  prueba", "el COMMIT."]) == [1, 2]


def test_anchor_an_anchor_at_the_start_opens_the_first_zone():
    assert anchor_zones(ANCHORED, ["primero hablamos"]) == [0]
    assert zones(ANCHORED, ["primero hablamos"]) == zones(ANCHORED)


def test_anchor_a_long_stretch_between_anchors_still_splits_at_the_word_limit():
    text = " ".join(["palabra"] * 50) + ", y al fin el cierre."

    pieces = zones(text, ["el cierre"])

    assert pieces[-1] == "y al fin el cierre."
    assert max(len(piece.split()) for piece in pieces) <= MAX_ZONE_WORDS
    assert " ".join(pieces).split() == text.split()


def test_anchor_is_found_at_its_first_word_or_not_at_all():
    assert anchor_at(ANCHORED, "prueba que falla") == 10
    assert anchor_at(ANCHORED, "una prueba") is None
    assert anchor_at(ANCHORED, "") is None


def test_anchor_a_zone_starts_at_the_clause_its_anchor_is_read_in():
    # Moment 5 of the anecdote of the run of 2026-11-19, with its card's anchors.
    text = (
        "Ella intenta correr pruebas manualmente, pero los agentes ya modificaron el código. "
        "No hay garantía de que las pruebas actuales reflejen el estado real."
    )
    anchors = ["pruebas manualmente", "estado real"]

    assert zones(text, anchors) == [
        "Ella intenta correr pruebas manualmente, pero los agentes ya modificaron el código.",
        "No hay garantía de que las pruebas actuales reflejen el estado real.",
    ]
    assert anchor_zones(text, anchors) == [0, 1]
