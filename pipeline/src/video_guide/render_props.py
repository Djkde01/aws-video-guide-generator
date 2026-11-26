"""The render props: everything the Remotion composition in video/ draws, in frames.

Python keeps planning what shows and for how long; video/ only draws it.
"""

from itertools import groupby, pairwise

from video_guide import config
from video_guide.maps import card_steps, parts_of
from video_guide.render import Segment
from video_guide.stage import StageError

FPS = 30
WIDTH, HEIGHT = 1920, 1080
# Parts of a card that arrive in the same zone follow each other this many frames apart.
PART_STAGGER = 9
# A chain node of an earlier concept is revealed this long before its shot, so it is fully drawn
# when the shot starts: past the 12-frame fade and the 21 frames an edge takes (video/src/maps.tsx).
SHOWN_BEFORE = -30


def _shot_of(segment: Segment) -> str:
    """Every step of one card moment, and of one map beat, is one shot, held while parts reveal."""
    return segment.visual.rsplit("-", 1)[0] if segment.card or segment.map else segment.visual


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


def _layout(segment: Segment, layouts: dict) -> dict | None:
    """The stored layout of the graph this zone shows, by the concept its key names."""
    if segment.chain:
        return layouts["chain"]
    if segment.map[0]["kind"] != "graph":
        return None
    concept = segment.key.rsplit("-", 1)[0]
    if concept not in layouts:
        cycle = concept.split("-", 1)[0].removeprefix("c")
        raise StageError("assemble", f"The map of cycle {cycle} has no stored layout.")
    return layouts[concept]


def _map_shot(zones: list[tuple[Segment, int]], start: int, frames: int, layouts: dict) -> dict:
    """A map, table or steps held over its beat, with the frame each part shows from.

    A part shows from the first zone whose stage reaches it, as the PNG stages did, and the parts
    of one stage show together. Once all are shown, each marked part stays marked for its zone.
    """
    visual, caption = zones[0][0].map[:2]
    if zones[0][0].chain:
        # Earlier concepts are already drawn, this cycle's shows with its narration, and later
        # ones are revealed past the shot's end, so they never show in it.
        cycle = zones[0][0].map[2]
        reveals = [
            SHOWN_BEFORE if node["stage"] < cycle else 0 if node["stage"] == cycle else frames
            for node in visual["nodes"]
        ]
        return {"kind": "map", "from": start, "frames": frames, "map": visual, "caption": caption,
                "layout": _layout(zones[0][0], layouts), "reveals": reveals,
                "highlights": []}  # fmt: skip
    reveals = [
        next((at for segment, at in zones if segment.map[2] >= part["stage"]), zones[-1][1]) - start
        for part in parts_of(visual)
    ]
    highlights = [
        {"at": at - start, "part": segment.map[3]}
        for segment, at in zones
        if segment.map[3] is not None
    ]
    layout = _layout(zones[0][0], layouts)
    return {"kind": "map", "from": start, "frames": frames, "map": visual, "caption": caption,
            "layout": layout, "reveals": reveals, "highlights": highlights}  # fmt: skip


def render_props(
    segments: list[Segment], durations: dict[str, float], layouts: dict, audio_prefix: str
) -> dict:
    """The props of these zones. layouts is the Map layout stage's layout.json: no Graphviz here."""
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
        elif first.map:
            shots.append(_map_shot([(segment, edges[index]) for index, segment in indexed],
                                   start, frames, layouts))  # fmt: skip
        else:
            raise ValueError(f"The zone {first.key} shows no card, scene or map")
    return {"fps": FPS, "width": WIDTH, "height": HEIGHT, "durationInFrames": edges[-1],
            "shots": shots, "audio": audio}  # fmt: skip


def chunk_ranges(frames: int) -> list[dict]:
    """The frame ranges the render fans out, to inclusive as Remotion's frameRange takes it.

    Every chunk has the same length but the last, as combineChunks needs to join them.
    """
    length = config.CHUNK_FRAMES
    return [
        {"index": index, "from": start, "to": min(start + length, frames) - 1}
        for index, start in enumerate(range(0, frames, length))
    ]
