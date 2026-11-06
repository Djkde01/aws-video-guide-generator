"""Plan what is read over which image, and compose it all into an MP4 with ffmpeg.

Each beat is read in zones of a few seconds, and each zone shows something new: the next stage
or highlight of a visual, a new scene, or the next lines of a card. A beat read over
illustrations shows a scene alone, then a card that reveals its lines, every few zones.
Segment keys and visual ids are built here from counters, so model text never reaches ffmpeg.
"""

import subprocess
import tempfile
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from video_guide.maps import parts_of, stages_of
from video_guide.narration import zones
from video_guide.script import LINE_BEATS, ZONES_PER_IMAGE, beat_text

WIDTH, HEIGHT, FPS = 1920, 1080, 24
ZOOM_RANGE = 0.1
AUDIO_SAMPLE_RATE = 24_000
ENCODE = ("-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", str(FPS))


class RenderError(Exception):
    pass


@dataclass(frozen=True)
class Segment:
    """One piece of text to synthesize, and the image on screen while it is read."""

    key: str
    text: str
    visual: str
    zooms: bool = False


@dataclass(frozen=True)
class Shot:
    visual: str
    start: float
    seconds: float
    zoom: str | None


@dataclass(frozen=True)
class AudioSlot:
    """One segment's audio. Past the audio's own end, the slot is silence."""

    key: str
    seconds: float


@dataclass(frozen=True)
class Timeline:
    shots: list[Shot]
    audio: list[AudioSlot]


def _spread(index: int, count: int, total: int) -> int:
    """Which of total reveals zone index of count shows: in order, and ending on the last."""
    return (index + 1) * total // count - 1 if total >= count else min(index, total - 1)


def _map_segments(number: int, beat: str, text: str, visual: dict) -> list[Segment]:
    """Stages come first. When a long beat runs out of them, its parts are marked in turn."""
    stages = stages_of(visual)
    parts = len(parts_of(visual))
    pieces = zones(text)
    segments = []
    for index, piece in enumerate(pieces):
        if len(pieces) <= len(stages):
            shown = str(stages[_spread(index, len(pieces), len(stages))])
        elif index < len(stages):
            shown = str(stages[index])
        else:
            shown = f"h{(index - len(stages)) % parts}"
        segments.append(
            Segment(f"c{number}-{beat}-zone{index + 1}", piece, f"map-{number}-{beat}-{shown}")
        )
    return segments


def card_stages(
    number: int, beat: str, text: str, lines: list[str]
) -> list[tuple[str, dict[str, int]] | None]:
    """For each zone of a beat: None where a scene shows, or the key of its card and its lines.

    The first zone of every few shows a new scene alone. The zones after it show a card, each
    with the next lines, and a scene's card holds all of its lines so they appear in stages
    without moving. A beat with fewer lines than card zones keeps its scene on for the rest.
    """
    count = len(zones(text))
    cards = [index for index in range(count) if index % ZONES_PER_IMAGE][: len(lines)]
    stages: list[tuple[str, dict[str, int]] | None] = [None] * count
    if not cards:
        return stages
    bounds = [position * len(lines) // len(cards) for position in range(len(cards) + 1)]
    for _, positions in groupby(range(len(cards)), key=lambda p: cards[p] // ZONES_PER_IMAGE):
        page = list(positions)
        first, last = bounds[page[0]], bounds[page[-1] + 1]
        for position in page:
            spec = {"first": first, "last": last, "shown": bounds[position + 1] - 1}
            stages[cards[position]] = (f"card-{number}-{beat}-{position}", spec)
    return stages


def scene_visual(number: int, beat: str, index: int) -> str:
    """The id of a beat's illustration, the same for the step that draws it and for render."""
    return f"illustration-{number}-{beat}-{index}"


def _line_segments(number: int, beat: str, text: str, lines: list[str]) -> list[Segment]:
    segments = []
    for index, (piece, card) in enumerate(
        zip(zones(text), card_stages(number, beat, text, lines), strict=True)
    ):
        key = f"c{number}-{beat}-zone{index + 1}"
        if card:
            segments.append(Segment(key, piece, card[0]))
        else:
            scene = scene_visual(number, beat, index // ZONES_PER_IMAGE)
            segments.append(Segment(key, piece, scene, True))
    return segments


def plan_segments(script: dict) -> list[Segment]:
    """Every narrated text in the transcript's order, with the visual of its beat."""
    segments = []
    if script["opener"].strip():
        segments.append(Segment("opener", script["opener"], "opener"))
    for number, cycle in enumerate(script["cycles"], start=1):
        for beat in ("anecdote", "concept", "connection", "expansion"):
            text = beat_text(cycle, beat)
            if beat in LINE_BEATS:
                segments += _line_segments(number, beat, text, cycle[beat]["lines"])
            else:
                segments += _map_segments(number, beat, text, cycle[beat]["map"])
    segments.append(Segment("closing", script["closing"], "closing"))
    return segments


def build_timeline(segments: list[Segment], durations: dict[str, float]) -> Timeline:
    """Audio sets the timing: each image holds while its segments are read."""
    shots: list[Shot] = []
    audio: list[AudioSlot] = []
    start = 0.0
    for (visual, zooms), grouped in groupby(segments, key=lambda s: (s.visual, s.zooms)):
        group = list(grouped)
        slots = [AudioSlot(segment.key, durations[segment.key]) for segment in group]
        hold = sum(slot.seconds for slot in slots)
        audio += slots
        shots.append(Shot(visual, start, hold, "in" if zooms else None))
        start += hold
    return Timeline(shots, audio)


def _run(*args: str | Path) -> None:
    try:
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, args)],
            check=True,
            capture_output=True,
        )
    except subprocess.CalledProcessError as error:
        reason = error.stderr.decode("utf-8", "replace")[:500]
        raise RenderError(f"ffmpeg could not render the video: {reason}") from error


def _render_shot(shot: Shot, image: Path, frames: int, output: Path) -> None:
    video_filter = f"scale={WIDTH}:{HEIGHT}" if shot.zoom is None else _zoom_filter(frames)
    _run(
        "-loop", "1", "-framerate", str(FPS), "-i", image,
        "-vf", video_filter, "-frames:v", str(frames), *ENCODE, output,
    )  # fmt: skip


def _zoom_filter(frames: int) -> str:
    inset = f"(0.5-0.5/(1+{ZOOM_RANGE}*in/{frames}))"
    return (
        # Core returns 7:4 for a 16:9 request, so crop first instead of stretching.
        "crop='min(iw,ih*16/9)':'min(ih,iw*9/16)',"
        f"scale={WIDTH}:{HEIGHT}:flags=lanczos,"
        # zoompan moves in whole pixels, which shows as steps on a slow zoom. This interpolates.
        f"perspective=x0='W*{inset}':y0='H*{inset}':x1='W*(1-{inset})':y1='H*{inset}'"
        f":x2='W*{inset}':y2='H*(1-{inset})':x3='W*(1-{inset})':y3='H*(1-{inset})'"
        ":interpolation=linear:eval=frame"
    )


def render_video(
    timeline: Timeline, visuals: dict[str, Path], audio: dict[str, Path], output: Path
) -> None:
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        parts = []
        for index, shot in enumerate(timeline.shots):
            # Counting frames from the start keeps rounding from adding up along the video.
            frames = round((shot.start + shot.seconds) * FPS) - round(shot.start * FPS)
            part = work / f"shot-{index}.mp4"
            _render_shot(shot, visuals[shot.visual], frames, part)
            parts.append(part)
        listing = work / "shots.txt"
        listing.write_text("".join(f"file '{part}'\n" for part in parts))

        inputs = [item for slot in timeline.audio for item in ("-i", audio[slot.key])]
        # Each slot is cut and padded to its exact length, so no segment drifts from its image.
        chains = "".join(
            f"[{index}:a]aresample={AUDIO_SAMPLE_RATE},aformat=channel_layouts=mono,"
            f"atrim=end={slot.seconds:.3f},apad=whole_dur={slot.seconds:.3f}[a{index}];"
            for index, slot in enumerate(timeline.audio, start=1)
        )
        labels = "".join(f"[a{index}]" for index in range(1, len(timeline.audio) + 1))
        _run(
            "-f", "concat", "-safe", "0", "-i", listing, *inputs,
            "-filter_complex", f"{chains}{labels}concat=n={len(timeline.audio)}:v=0:a=1[audio]",
            "-map", "0:v", "-map", "[audio]", "-c:v", "copy", "-c:a", "aac",
            "-movflags", "+faststart", output,
        )  # fmt: skip
