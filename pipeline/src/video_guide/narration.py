"""Synthesize one narrated segment with Polly, and measure its real duration.

Generative voices have no speech marks, so the audio duration is the timing.
"""

import math
import re
import subprocess
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import accumulate, pairwise
from pathlib import Path
from typing import Any

from video_guide import config
from video_guide.cost import CostLedger

MAX_CHARACTERS = 3_000


@dataclass(frozen=True)
class NarratedSegment:
    key: str
    duration_seconds: float
    characters: int


def _fit(piece: str) -> list[str]:
    """Break one sentence over the limit between words, or inside a word as a last resort."""
    chunks: list[str] = []
    while len(piece) > MAX_CHARACTERS:
        cut = piece.rfind(" ", 0, MAX_CHARACTERS + 1)
        cut = cut if cut > 0 else MAX_CHARACTERS
        chunks.append(piece[:cut])
        piece = piece[cut:].lstrip()
    return [*chunks, piece]


def sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.!?…])\s+", text.strip())


EMPHASIS = re.compile(r"\*+([^*\n]+)\*+")
# English words Spanish does not use. Two in a sentence is a passage, not a technical term.
ENGLISH_WORD = re.compile(
    r"\b(the|and|of|with|when|only|that|this|is|are|from|for|its|at)\b", re.IGNORECASE
)
ENGLISH_WORDS_IN_A_PASSAGE = 2


def spoken(text: str) -> str:
    """Emphasis marks go, and so do passages in another language, which the voice reads badly.

    The model keeps citing the document that way despite the rule, and the quote is on screen.
    Every narration the model writes passes through here, the quote retry's included.
    """
    kept = [
        sentence
        for sentence in sentences(EMPHASIS.sub(r"\1", text))
        if len(ENGLISH_WORD.findall(sentence)) < ENGLISH_WORDS_IN_A_PASSAGE
    ]
    return " ".join(kept)


# Pedro read a zone full of acronyms at 0.486 seconds a word, so 20 words stay under 10 seconds.
MAX_ZONE_WORDS = 20
CLAUSE_END = re.compile(r"(?<=[,;:])\s+")


def _pieces(sentence: str) -> list[str]:
    """A long sentence breaks at its commas, and between words where a clause is still too long."""
    if len(sentence.split()) <= MAX_ZONE_WORDS:
        return [sentence]
    pieces = []
    for clause in CLAUSE_END.split(sentence):
        words = clause.split()
        count = math.ceil(len(words) / MAX_ZONE_WORDS)
        pieces += [
            " ".join(words[index * len(words) // count : (index + 1) * len(words) // count])
            for index in range(count)
        ]
    return pieces


def _packed(text: str) -> list[str]:
    """Split text into pieces of at most MAX_ZONE_WORDS, short sentences sharing a piece."""
    result: list[str] = []
    current: list[str] = []
    for sentence in sentences(text):
        for piece in _pieces(sentence):
            words = piece.split()
            if current and len(current) + len(words) > MAX_ZONE_WORDS:
                result.append(" ".join(current))
                current = []
            current += words
    return [*result, " ".join(current)] if current else result


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def anchor_at(text: str, anchor: str) -> int | None:
    """The word of text where anchor is first read, or None when it is not read.

    Words are compared without case, spacing or punctuation, so "La prueba," matches "la prueba".
    """
    wanted = _words(anchor)
    flat = [(word, index) for index, token in enumerate(text.split()) for word in _words(token)]
    for start in range(len(flat) - len(wanted) + 1 if wanted else 0):
        if [word for word, _ in flat[start : start + len(wanted)]] == wanted:
            return flat[start][1]
    return None


CLAUSE_CLOSE = re.compile(r"[.!?…,;:][\"'»”)]*$")


def _opens(text: str, anchor: str) -> int | None:
    """The word where the zone that reads anchor starts: the start of the clause it is read in.

    Each zone is its own audio, so a zone cut mid-clause pauses the voice mid-phrase, as in
    "Ella intenta correr [pause] pruebas manualmente" in the run of 2026-11-19.
    """
    at = anchor_at(text, anchor)
    if at is None:
        return None
    words = text.split()
    while at > 0 and not CLAUSE_CLOSE.search(words[at - 1]):
        at -= 1
    return at


def zones(text: str, anchors: Iterable[str] = ()) -> list[str]:
    """Split narration into pieces of at most MAX_ZONE_WORDS, each read under one visual.

    Each anchor read in the text opens a zone of its own at the start of its clause, so what it
    names appears with the clause that says it, and the voice never pauses mid-clause. Between
    anchors, short sentences share a piece, so a beat needs no more visual changes than its
    length asks.
    """
    words = text.split()
    cuts = {0, len(words)} | {at for anchor in anchors if (at := _opens(text, anchor)) is not None}
    return [
        zone
        for start, end in pairwise(sorted(cuts))
        for zone in _packed(" ".join(words[start:end]))
    ]


def anchor_zones(text: str, anchors: list[str]) -> list[int]:
    """The zone of zones(text, anchors) each anchor opens. One never read opens the last zone."""
    pieces = zones(text, anchors)
    starts = list(accumulate((len(piece.split()) for piece in pieces), initial=0))
    return [
        starts.index(at) if (at := _opens(text, anchor)) is not None else len(pieces) - 1
        for anchor in anchors
    ]


def split_text(text: str) -> list[str]:
    parts: list[str] = []
    current = ""
    for sentence in sentences(text):
        for piece in _fit(sentence):
            joined = f"{current} {piece}" if current else piece
            if len(joined) <= MAX_CHARACTERS:
                current = joined
            else:
                parts.append(current)
                current = piece
    return [*parts, current]


def media_seconds(path: Path | str) -> float:
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(probe.stdout)


def _duration_seconds(audio: bytes) -> float:
    with tempfile.NamedTemporaryFile(suffix=".mp3") as file:
        file.write(audio)
        file.flush()
        return media_seconds(file.name)


def narrate_segment(
    polly: Any, s3: Any, ledger: CostLedger, video_id: str, bucket: str, key: str, text: str
) -> NarratedSegment:
    audio = b""
    characters = 0
    for part in split_text(text):
        estimate = len(part) * config.NARRATION_USD_PER_MILLION_CHARACTERS / 1_000_000
        response = ledger.guarded(
            estimate,
            lambda part=part: polly.synthesize_speech(
                Engine=config.NARRATION_ENGINE,
                LanguageCode=config.NARRATION_LANGUAGE,
                OutputFormat="mp3",
                Text=part,
                VoiceId=config.NARRATION_VOICE,
            ),
        )
        used = int(response["RequestCharacters"])
        ledger.record_characters(video_id, used)
        characters += used
        audio += response["AudioStream"].read()
    s3.put_object(Bucket=bucket, Key=key, Body=audio, ContentType="audio/mpeg")
    return NarratedSegment(key, _duration_seconds(audio), characters)


def narration_of(beat: dict) -> str:
    """What a beat reads aloud: its moments' narrations in order, or its one narration.

    Scripts stored before every beat had moments read a map beat as one narration.
    """
    if "moments" in beat:
        return " ".join(m["narration"] for m in beat["moments"] if m["narration"].strip())
    return beat["narration"]
