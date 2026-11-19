"""Plan what is read over which image, and compose it all into an MP4 with ffmpeg.

Each beat is read in zones of a few seconds, and each part's anchor, the phrase that names it,
opens a zone of its own. A map beat shows a stage once the narration has named every part of it,
then marks its parts in turn. A beat read over illustrations is written as moments of about 7 to 10
seconds, and each moment is one full frame: its scene, or its card, for as long as it is read.
Segment keys and visual ids are built here from counters, so model text never reaches ffmpeg.
"""

import subprocess
import tempfile
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from video_guide.maps import card_steps, parts_of, stages_of
from video_guide.narration import anchor_zones, zones
from video_guide.scenes import protagonist_of, scene_props
from video_guide.script import LINE_BEATS, beat_text, shows_scene, statement

WIDTH, HEIGHT, FPS = 1920, 1080, 24
ZOOM_RANGE = 0.1
AUDIO_SAMPLE_RATE = 24_000
ENCODE = ("-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", str(FPS))
BEATS = ("anecdote", "concept", "connection", "expansion")


class RenderError(Exception):
    pass


@dataclass(frozen=True)
class Segment:
    """One zone of narration, the image on screen while it is read, and the card it shows.

    card is the card drawn on that image and how many of its steps are revealed, or None.
    scene is the vector scene a scene moment shows, as video/ draws it, or None.
    map is the map, its caption, the stage shown and the part marked (or None), or None.
    """

    key: str
    text: str
    visual: str
    zooms: bool = False
    card: tuple[dict, int] | None = None
    scene: dict | None = None
    map: tuple[dict, str, int, int | None] | None = None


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


def _bullet_anchors(index: int, moment: dict) -> list[str]:
    """The anchors of the bullets a moment's card reveals, or none when it shows no bullets."""
    shows_bullets = not shows_scene(index, moment) and moment["card"]["template"] == "hierarchy"
    return moment["card"]["anchors"] if shows_bullets else []


def _map_anchors(cycle: dict, beat: str) -> list[str]:
    return [part["anchor"] for part in parts_of(cycle[beat]["map"])]


def _moment_zones(number: int, beat: str, cycle: dict) -> list[list[tuple[str, str]]]:
    """The zones of each moment of an illustrated beat, numbered across the beat.

    Each moment is split on its own, so no zone is read across two frames.
    """
    result, count = [], 0
    for index, moment in enumerate(cycle[beat]["moments"]):
        pieces = zones(moment["narration"], _bullet_anchors(index, moment))
        result.append(
            [(f"c{number}-{beat}-zone{count + i + 1}", piece) for i, piece in enumerate(pieces)]
        )
        count += len(pieces)
    return result


def _beat_zones(number: int, beat: str, cycle: dict) -> list[tuple[str, str]]:
    if beat in LINE_BEATS:
        return [zone for moment in _moment_zones(number, beat, cycle) for zone in moment]
    pieces = zones(beat_text(cycle, beat), _map_anchors(cycle, beat))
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
    """A stage shows from the zone where the last of its parts, or of an earlier stage's, is named.

    Before the first part is named, stage 0 shows nothing. Once every stage shows, the zones left
    mark the parts in turn.
    """
    visual = cycle[beat]["map"]
    # The quote is read on screen in its own language, never aloud.
    caption = cycle[beat].get("quote", "")
    parts = parts_of(visual)
    opens = anchor_zones(beat_text(cycle, beat), _map_anchors(cycle, beat))
    named = {
        stage: max(at for part, at in zip(parts, opens, strict=True) if part["stage"] <= stage)
        for stage in stages_of(visual)
    }
    segments = []
    for index, (key, piece) in enumerate(_beat_zones(number, beat, cycle)):
        stage = max((stage for stage, at in named.items() if at <= index), default=0)
        past = index - max(named.values())
        highlight = (past - 1) % len(parts) if past > 0 else None
        shown = stage if highlight is None else f"h{highlight}"
        shows = (visual, caption, stage, highlight)
        segments.append(Segment(key, piece, f"map-{number}-{beat}-{shown}", map=shows))
    return segments


def scene_visual(number: int, beat: str, index: int) -> str:
    """The id of a beat's illustration, the same for the step that draws it and for render."""
    return f"illustration-{number}-{beat}-{index}"


def _line_segments(number: int, beat: str, cycle: dict, protagonist: str) -> list[Segment]:
    """Show each moment of a beat as one full frame, while its zones are read.

    A scene moment shows its illustration, zooming slowly. A card moment holds its card still.
    Its bullets show from the zones their anchors open; other parts reveal across its zones,
    ending on the full card.
    """
    segments: list[Segment] = []
    for index, (moment, pieces) in enumerate(
        zip(cycle[beat]["moments"], _moment_zones(number, beat, cycle), strict=True)
    ):
        if shows_scene(index, moment):
            scene = scene_visual(number, beat, index)
            drawn = scene_props(moment.get("scene"), moment, protagonist)
            segments += [Segment(key, piece, scene, True, scene=drawn) for key, piece in pieces]
            continue
        card, total = moment["card"], card_steps(moment["card"])
        anchors = _bullet_anchors(index, moment)
        opens = anchor_zones(moment["narration"], anchors)
        for zone, (key, piece) in enumerate(pieces):
            step = sum(at <= zone for at in opens) if anchors else _spread(zone, len(pieces), total)
            visual = f"card-{number}-{beat}-{index}-{step}"
            segments.append(Segment(key, piece, visual, card=(card, step)))
    return segments


def plan_segments(script: dict) -> list[Segment]:
    """Every narrated zone in the transcript's order, with what shows while it is read.

    The opener and the closing are read over a statement card of their own text.
    """
    segments = []
    protagonist = protagonist_of(script)
    if script["opener"].strip():
        opener = script["opener"]
        segments.append(Segment("opener", opener, "opener", card=(statement(opener), 0)))
    for number, cycle in enumerate(script["cycles"], start=1):
        for beat in BEATS:
            if beat in LINE_BEATS:
                segments += _line_segments(number, beat, cycle, protagonist)
            else:
                segments += _map_segments(number, beat, cycle)
    closing = script["closing"]
    segments.append(Segment("closing", closing, "closing", card=(statement(closing), 0)))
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
    missing = [shot.visual for shot in timeline.shots if shot.visual not in visuals]
    if missing:
        # ponytail: the ffmpeg path goes once the Remotion render step is wired (T-remotion-deploy).
        raise RenderError(f"ffmpeg cannot draw the vector scene {missing[0]}; Remotion renders it")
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
