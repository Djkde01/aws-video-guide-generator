"""The render props: everything the Remotion composition in video/ draws, in frames.

Python keeps planning what shows and for how long; video/ only draws it.
"""

from itertools import groupby, pairwise

from video_guide.maps import card_steps
from video_guide.render import Segment

FPS = 30
WIDTH, HEIGHT = 1920, 1080
# Parts of a card that arrive in the same zone follow each other this many frames apart.
PART_STAGGER = 9


def _shot_of(segment: Segment) -> str:
    """Every step of one card moment is one shot, held while its parts reveal."""
    return segment.visual.rsplit("-", 1)[0] if segment.card else segment.visual


def _reveals(zones: list[tuple[Segment, int]], start: int, frames: int, parts: int) -> list[int]:
    """The frame each part of a card appears at, counted from the shot's start.

    A part shows from the first zone whose step reaches it.
    """
    reveals: list[int] = []
    for part in range(parts):
        at = next((zone for segment, zone in zones if segment.card[1] >= part), zones[-1][1])
        at -= start
        if reveals and at <= reveals[-1]:
            at = reveals[-1] + PART_STAGGER
        reveals.append(min(at, frames - 1))
    return reveals


def render_props(
    segments: list[Segment], durations: dict[str, float], visuals: dict[str, str], audio_prefix: str
) -> dict:
    # Counting frames from the start keeps rounding from adding up along the video.
    edges = [0]
    seconds = 0.0
    for segment in segments:
        seconds += durations[segment.key]
        # A zone shorter than half a frame still gets one, since Remotion rejects empty sequences.
        edges.append(max(round(seconds * FPS), edges[-1] + 1))
    audio = [
        {"src": f"{audio_prefix}/{segment.key}.mp3", "from": begin, "frames": end - begin}
        for segment, (begin, end) in zip(segments, pairwise(edges), strict=True)
    ]

    shots = []
    for _, grouped in groupby(enumerate(segments), key=lambda item: _shot_of(item[1])):
        indexed = list(grouped)
        start = edges[indexed[0][0]]
        frames = edges[indexed[-1][0] + 1] - start
        first = indexed[0][1]
        if first.card:
            card = first.card[0]
            zones = [(segment, edges[index]) for index, segment in indexed]
            reveals = _reveals(zones, start, frames, card_steps(card))
            shots.append({"kind": "card", "from": start, "frames": frames, "card": card,
                          "reveals": reveals})  # fmt: skip
        elif first.scene:
            # A vector scene is drawn by video/, so it needs no stored image.
            shots.append({"kind": "scene", "from": start, "frames": frames, "scene": first.scene})
        else:
            shots.append({"kind": "image", "from": start, "frames": frames,
                          "image": visuals[first.visual], "zoom": first.zooms})  # fmt: skip
    return {"fps": FPS, "width": WIDTH, "height": HEIGHT, "durationInFrames": edges[-1],
            "shots": shots, "audio": audio}  # fmt: skip
