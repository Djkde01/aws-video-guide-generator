"""Plan what is read over which image, and compose it all into an MP4 with ffmpeg.

Each beat is read in zones of a few seconds. A map beat shows the next stage or highlight of its
visual in each zone. A beat read over illustrations changes its full frame every 7 to 10 seconds
of real narration: a scene opens it, then cards follow, and a new scene comes every 3 changes.
Segment keys and visual ids are built here from counters, so model text never reaches ffmpeg.
"""

import subprocess
import tempfile
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from video_guide.maps import card_steps, parts_of, stages_of
from video_guide.narration import zones
from video_guide.script import LINE_BEATS, beat_text, statement

WIDTH, HEIGHT, FPS = 1920, 1080, 24
ZOOM_RANGE = 0.1
AUDIO_SAMPLE_RATE = 24_000
ENCODE = ("-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", str(FPS))
BEATS = ("anecdote", "concept", "connection", "expansion")
# A full-frame change holds this long, in seconds of real narration, whenever the zones allow it.
MIN_FRAME_SECONDS, MAX_FRAME_SECONDS = 7.0, 10.0
# Cards shown between two scenes, so a scene comes every 3 changes.
CARDS_PER_SCENE = 2


class RenderError(Exception):
    pass


@dataclass(frozen=True)
class Segment:
    """One zone of narration, the image on screen while it is read, and the card it shows.

    card is the card drawn on that image and how many of its steps are revealed, or None.
    """

    key: str
    text: str
    visual: str
    zooms: bool = False
    card: tuple[dict, int] | None = None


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


def _beat_zones(number: int, beat: str, cycle: dict) -> list[tuple[str, str]]:
    pieces = zones(beat_text(cycle, beat))
    return [(f"c{number}-{beat}-zone{index + 1}", piece) for index, piece in enumerate(pieces)]


def narrated_zones(script: dict) -> list[tuple[str, str]]:
    """Every zone read aloud, as its audio key and text, in the transcript's order.

    The keys do not depend on the visuals, so the narration can be recorded before they exist.
    """
    result = [("opener", script["opener"])] if script["opener"].strip() else []
    for number, cycle in enumerate(script["cycles"], start=1):
        for beat in BEATS:
            result += _beat_zones(number, beat, cycle)
    return [*result, ("closing", script["closing"])]


def _map_segments(number: int, beat: str, cycle: dict) -> list[Segment]:
    """Stages come first. When a long beat runs out of them, its parts are marked in turn."""
    visual = cycle[beat]["map"]
    stages = stages_of(visual)
    parts = len(parts_of(visual))
    pieces = _beat_zones(number, beat, cycle)
    segments = []
    for index, (key, piece) in enumerate(pieces):
        if len(pieces) <= len(stages):
            shown = str(stages[_spread(index, len(pieces), len(stages))])
        elif index < len(stages):
            shown = str(stages[index])
        else:
            shown = f"h{(index - len(stages)) % parts}"
        segments.append(Segment(key, piece, f"map-{number}-{beat}-{shown}"))
    return segments


def frames(seconds: list[float]) -> list[range]:
    """Split zones, in order and never inside one, into frames of 7 to 10 seconds where possible.

    The split keeps the total seconds outside that window to the minimum.
    """

    def off(held: float) -> float:
        return max(0.0, MIN_FRAME_SECONDS - held) + max(0.0, held - MAX_FRAME_SECONDS)

    # best[end] is the least time off for the zones before end, and where its last frame starts.
    best: list[tuple[float, int]] = [(0.0, 0)]
    for end in range(1, len(seconds) + 1):
        best.append(
            min((best[start][0] + off(sum(seconds[start:end])), start) for start in range(end))
        )
    bounds, end = [], len(seconds)
    while end:
        start = best[end][1]
        bounds.append(range(start, end))
        end = start
    return bounds[::-1]


def scene_visual(number: int, beat: str, index: int) -> str:
    """The id of a beat's illustration, the same for the step that draws it and for render."""
    return f"illustration-{number}-{beat}-{index}"


def _line_segments(
    number: int, beat: str, cycle: dict, durations: dict[str, float]
) -> list[Segment]:
    """Show each frame of a beat as a scene or a card.

    A scene opens the beat, and a new one follows every 2 cards. A sections card shows one more
    section per frame, and finishes its sections before the next scene. The other parts of a
    card reveal over the zones of its one frame. When the cards run out, a frame shows the next
    scene, and when the scenes run out too, it holds the frame before it. Cards past the frames
    of the beat are never shown.
    """
    pieces = _beat_zones(number, beat, cycle)
    cards, prompts = cycle[beat]["cards"], cycle[beat]["image_prompts"]
    segments: list[Segment] = []
    next_card = next_scene = cards_since_scene = 0
    open_sections: tuple[int, int] | None = None
    for frame in frames([durations[key] for key, _ in pieces]):
        frame_pieces = [pieces[index] for index in frame]
        count = len(frame_pieces)
        scene_due = not segments or cards_since_scene >= CARDS_PER_SCENE or next_card == len(cards)
        if open_sections:
            position, step = open_sections
            steps = [step] * count
        elif scene_due and next_scene < len(prompts):
            scene = scene_visual(number, beat, next_scene)
            next_scene += 1
            cards_since_scene = 0
            segments += [Segment(key, piece, scene, True) for key, piece in frame_pieces]
            continue
        elif next_card < len(cards):
            # A card also shows when a scene is due and every prompt has been shown.
            position = next_card
            next_card += 1
            total = card_steps(cards[position])
            sections = cards[position]["template"] == "sections"
            steps = [0] * count if sections else [_spread(i, count, total) for i in range(count)]
        else:
            last = segments[-1]
            segments += [
                Segment(key, piece, last.visual, last.zooms, last.card)
                for key, piece in frame_pieces
            ]
            continue
        if cards[position]["template"] == "sections":
            following = steps[0] + 1
            more = following < card_steps(cards[position])
            open_sections = (position, following) if more else None
        cards_since_scene += 1
        segments += [
            Segment(
                key, piece, f"card-{number}-{beat}-{position}-{step}", card=(cards[position], step)
            )
            for (key, piece), step in zip(frame_pieces, steps, strict=True)
        ]
    return segments


def plan_segments(script: dict, durations: dict[str, float]) -> list[Segment]:
    """Every narrated zone in the transcript's order, with what shows while it is read.

    durations holds the real seconds of each zone's audio, by key, as narrated_zones names them.
    The opener and the closing are read over a statement card of their own text.
    """
    segments = []
    if script["opener"].strip():
        opener = script["opener"]
        segments.append(Segment("opener", opener, "opener", card=(statement(opener), 0)))
    for number, cycle in enumerate(script["cycles"], start=1):
        for beat in BEATS:
            if beat in LINE_BEATS:
                segments += _line_segments(number, beat, cycle, durations)
            else:
                segments += _map_segments(number, beat, cycle)
    closing = script["closing"]
    segments.append(Segment("closing", closing, "closing", card=(statement(closing), 0)))
    return segments


def scenes_shown(script: dict, durations: dict[str, float]) -> set[str]:
    """The illustrations the plan shows, so only those are drawn."""
    return {
        segment.visual
        for number, cycle in enumerate(script["cycles"], start=1)
        for beat in LINE_BEATS
        for segment in _line_segments(number, beat, cycle, durations)
        if segment.zooms
    }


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
