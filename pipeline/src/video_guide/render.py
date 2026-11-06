"""Plan what is read over which image, and compose it all into an MP4 with ffmpeg.

Each beat is read in zones of a few seconds, and each zone shows something new: the next stage
or highlight of a visual, or the next on-screen line over an illustration, framed anew at each
cut. A beat read over illustrations moves to its next scene every few zones.
Segment keys and visual ids are built here from counters, so model text never reaches ffmpeg.
"""

import subprocess
import tempfile
from dataclasses import dataclass, replace
from itertools import groupby, pairwise
from pathlib import Path

from video_guide.maps import LINES_PER_PAGE, parts_of, stages_of
from video_guide.narration import zones
from video_guide.script import LINE_BEATS, ZONES_PER_IMAGE, beat_text

WIDTH, HEIGHT, FPS = 1920, 1080, 24
# Where the panel of on-screen lines sits over an illustration: the bottom-left corner.
PANEL_MARGIN = 60
ZOOM_RANGE = 0.1
# Where each cut on an illustration looks: the anchor across and down the frame, from 0 to 1,
# and how far it starts zoomed in. A wide shot, then a close-up on each side, in turn.
FRAMINGS = ((0.5, 0.5, 0.0), (0.15, 0.35, 0.3), (0.85, 0.35, 0.3))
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
    overlay: str | None = None


@dataclass(frozen=True)
class Shot:
    """framing indexes FRAMINGS, so consecutive cuts on one image look at it differently."""

    visual: str
    start: float
    seconds: float
    zoom: str | None
    overlay: str | None = None
    framing: int = 0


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


def line_panels(
    number: int, beat: str, text: str, lines: list[str]
) -> list[tuple[str, dict[str, int]] | None]:
    """For each zone of a beat, the key of its panel of on-screen lines and how to draw it.

    Every line is shown, in order. With a line or more per zone, each zone adds the next line to
    its page. With more lines than zones, each zone shows its own group of lines. Past the last
    line, a long beat marks its lines in turn.
    """
    count = len(zones(text))
    if not lines:
        return [None] * count
    prefix = f"lines-{number}-{beat}"
    if len(lines) > count:
        # ponytail: a group grows past a page when lines far outnumber zones. The prompt asks
        # for lines in proportion to the beat's length, so that stays rare.
        bounds = [index * len(lines) // count for index in range(count + 1)]
        return [
            (f"{prefix}-g{index}", {"first": first, "last": last, "shown": last - 1})
            for index, (first, last) in enumerate(pairwise(bounds))
        ]
    panels: list[tuple[str, dict[str, int]] | None] = []
    for index in range(count):
        line = index if index < len(lines) else (index - len(lines)) % len(lines)
        first = line // LINES_PER_PAGE * LINES_PER_PAGE
        last = min(first + LINES_PER_PAGE, len(lines))
        if index < len(lines):
            panels.append((f"{prefix}-{line}", {"first": first, "last": last, "shown": line}))
        else:
            spec = {"first": first, "last": last, "shown": last - 1, "highlight": line}
            panels.append((f"{prefix}-r{line}", spec))
    return panels


def scene_visual(number: int, beat: str, index: int) -> str:
    """The id of a beat's illustration, the same for the step that draws it and for render."""
    return f"illustration-{number}-{beat}-{index}"


def _line_segments(number: int, beat: str, text: str, lines: list[str]) -> list[Segment]:
    return [
        Segment(
            f"c{number}-{beat}-zone{index + 1}",
            piece,
            scene_visual(number, beat, index // ZONES_PER_IMAGE),
            True,
            panel[0] if panel else None,
        )
        for index, (piece, panel) in enumerate(
            zip(zones(text), line_panels(number, beat, text, lines), strict=True)
        )
    ]


def plan_segments(script: dict) -> list[Segment]:
    """Every narrated text in the transcript's order, with the visual of its beat."""
    segments = []
    if script["opener"].strip():
        segments.append(Segment("opener", script["opener"], scene_visual(1, "anecdote", 0), True))
    for number, cycle in enumerate(script["cycles"], start=1):
        for beat in ("anecdote", "concept", "connection", "expansion"):
            text = beat_text(cycle, beat)
            if beat in LINE_BEATS:
                segments += _line_segments(number, beat, text, cycle[beat]["lines"])
            else:
                segments += _map_segments(number, beat, text, cycle[beat]["map"])
    segments.append(Segment("closing", script["closing"], "closing"))
    return segments


def _zoom_shots(
    visual: str, start: float, segments: list[Segment], slots: list[AudioSlot]
) -> list[Shot]:
    """Cut where the on-screen line changes, and frame the image anew at each cut."""
    shots: list[Shot] = []
    elapsed = 0.0
    for segment, slot in zip(segments, slots, strict=True):
        if shots and shots[-1].overlay == segment.overlay:
            shots[-1] = replace(shots[-1], seconds=shots[-1].seconds + slot.seconds)
        else:
            count = len(shots)
            zoom, framing = ("in", "out")[count % 2], count % len(FRAMINGS)
            shot = Shot(visual, start + elapsed, slot.seconds, zoom, segment.overlay, framing)
            shots.append(shot)
        elapsed += slot.seconds
    return shots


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
        if zooms:
            shots += _zoom_shots(visual, start, group, slots)
        else:
            shots.append(Shot(visual, start, hold, None))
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


def _render_shot(shot: Shot, image: Path, overlay: Path | None, frames: int, output: Path) -> None:
    video_filter = f"scale={WIDTH}:{HEIGHT}" if shot.zoom is None else _zoom_filter(shot, frames)
    inputs: list[str | Path] = ["-loop", "1", "-framerate", str(FPS), "-i", image]
    if overlay is None:
        filters = ["-vf", video_filter]
    else:
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", overlay]
        position = f"{PANEL_MARGIN}:main_h-overlay_h-{PANEL_MARGIN}"
        filters = ["-filter_complex", f"[0:v]{video_filter}[base];[base][1:v]overlay={position}"]
    _run(*inputs, *filters, "-frames:v", str(frames), *ENCODE, output)


def _zoom_filter(shot: Shot, frames: int) -> str:
    across, down, zoomed = FRAMINGS[shot.framing]
    progress = f"(in/{frames})" if shot.zoom == "in" else f"(1-in/{frames})"
    # The part of the image on screen, as a share of it, placed by the framing's anchor.
    size = f"(1/(1+{zoomed}+{ZOOM_RANGE}*{progress}))"
    left, top = f"({across}*(1-{size}))", f"({down}*(1-{size}))"
    right, bottom = f"({left}+{size})", f"({top}+{size})"
    return (
        # Core returns 7:4 for a 16:9 request, so crop first instead of stretching.
        "crop='min(iw,ih*16/9)':'min(ih,iw*9/16)',"
        f"scale={WIDTH}:{HEIGHT}:flags=lanczos,"
        # zoompan moves in whole pixels, which shows as steps on a slow zoom. This interpolates.
        f"perspective=x0='W*{left}':y0='H*{top}':x1='W*{right}':y1='H*{top}'"
        f":x2='W*{left}':y2='H*{bottom}':x3='W*{right}':y3='H*{bottom}'"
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
            overlay = visuals[shot.overlay] if shot.overlay else None
            _render_shot(shot, visuals[shot.visual], overlay, frames, part)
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
