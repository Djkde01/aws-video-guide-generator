"""Plan what is read over which image, and compose it all into an MP4 with ffmpeg.

Segment keys and visual ids are built here from counters, so model text never reaches ffmpeg.
"""

import math
import subprocess
import tempfile
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from video_guide.maps import stages_of
from video_guide.narration import sentences

WIDTH, HEIGHT, FPS = 1920, 1080, 24
MIN_HOLD_SECONDS, MAX_HOLD_SECONDS = 30.0, 120.0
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


def _zones(narration: str, stages: list[int]) -> list[tuple[str, int]]:
    """Share the sentences among the stages, always ending on the stage with the full map."""
    # ponytail: stages follow sentence count, because the script does not tie a stage to its
    # words. Add a stage to each sentence in the schema if reveals land on the wrong words.
    parts = sentences(narration)
    count = min(len(parts), len(stages))
    return [
        (
            " ".join(parts[index * len(parts) // count : (index + 1) * len(parts) // count]),
            stages[(index + 1) * len(stages) // count - 1],
        )
        for index in range(count)
    ]


def _map_segments(number: int, beat: str, narration: str, visual: dict) -> list[Segment]:
    stages = stages_of(visual)
    return [
        Segment(f"c{number}-{beat}-zone{index}", text, f"map-{number}-{beat}-{stage}")
        for index, (text, stage) in enumerate(_zones(narration, stages), start=1)
    ]


def plan_segments(script: dict) -> list[Segment]:
    """Every narrated text in the transcript's order, with the visual of its beat."""
    segments = []
    if script["opener"].strip():
        segments.append(Segment("opener", script["opener"], "illustration-1", True))
    for number, cycle in enumerate(script["cycles"], start=1):
        illustration = f"illustration-{number}"
        concept = _map_segments(
            number, "concept", cycle["concept"]["narration"], cycle["concept"]["map"]
        )
        expansion = _map_segments(
            number, "expansion", cycle["expansion"]["narration"], cycle["expansion"]["map"]
        )
        segments += [
            Segment(f"c{number}-anecdote", cycle["anecdote"]["narration"], illustration, True),
            *concept,
            Segment(f"c{number}-connection", cycle["connection"]["narration"], illustration, True),
            *expansion,
        ]
        if cycle["expansion"]["next_link"].strip():
            segments.append(
                Segment(
                    f"c{number}-expansion-link",
                    cycle["expansion"]["next_link"],
                    expansion[-1].visual,
                )
            )
    segments.append(Segment("closing", script["closing"], "closing"))
    return segments


def build_timeline(segments: list[Segment], durations: dict[str, float]) -> Timeline:
    """Audio sets the timing. Only an image outside the hold limits changes it."""
    shots: list[Shot] = []
    audio: list[AudioSlot] = []
    start = 0.0
    for (visual, zooms), group in groupby(segments, key=lambda s: (s.visual, s.zooms)):
        slots = [AudioSlot(segment.key, durations[segment.key]) for segment in group]
        hold = sum(slot.seconds for slot in slots)
        if zooms and hold < MIN_HOLD_SECONDS:
            # Silence keeps the image up to its minimum, and the next beat starts on time.
            slots[-1] = AudioSlot(slots[-1].key, slots[-1].seconds + MIN_HOLD_SECONDS - hold)
            hold = MIN_HOLD_SECONDS
        audio += slots
        if not zooms:
            shots.append(Shot(visual, start, hold, None))
        else:
            # Past the maximum the only image left is this one, so the zoom turns back.
            parts = math.ceil(hold / MAX_HOLD_SECONDS)
            shots += [
                Shot(visual, start + index * hold / parts, hold / parts, ("in", "out")[index % 2])
                for index in range(parts)
            ]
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
    if shot.zoom is None:
        _run(
            "-loop", "1", "-framerate", str(FPS), "-i", image,
            "-vf", f"scale={WIDTH}:{HEIGHT}", "-frames:v", str(frames), *ENCODE, output,
        )  # fmt: skip
        return
    progress = f"in/{frames}" if shot.zoom == "in" else f"(1-in/{frames})"
    inset = f"(0.5-0.5/(1+{ZOOM_RANGE}*{progress}))"
    video_filter = (
        # Core returns 7:4 for a 16:9 request, so crop first instead of stretching.
        "crop='min(iw,ih*16/9)':'min(ih,iw*9/16)',"
        f"scale={WIDTH}:{HEIGHT}:flags=lanczos,"
        # zoompan moves in whole pixels, which shows as steps on a slow zoom. This interpolates.
        f"perspective=x0='W*{inset}':y0='H*{inset}':x1='W*(1-{inset})':y1='H*{inset}'"
        f":x2='W*{inset}':y2='H*(1-{inset})':x3='W*(1-{inset})':y3='H*(1-{inset})'"
        ":interpolation=linear:eval=frame"
    )
    _run(
        "-loop", "1", "-framerate", str(FPS), "-i", image,
        "-vf", video_filter, "-frames:v", str(frames), *ENCODE, output,
    )  # fmt: skip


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
