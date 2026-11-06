"""Synthesize one narrated segment with Polly, and measure its real duration.

Generative voices have no speech marks, so the audio duration is the timing.
"""

import math
import re
import subprocess
import tempfile
from dataclasses import dataclass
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


def zones(text: str) -> list[str]:
    """Split narration into pieces of at most MAX_ZONE_WORDS, each read under one visual.

    Short sentences share a piece, so a beat needs no more visual changes than its length asks.
    """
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
