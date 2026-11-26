"""Plan what is read over which image: the zones of narration and what shows while each is read.

Each beat is read in zones of a few seconds, and each anchor, the phrase that names a map part or
a summary concept, opens a zone of its own. A situation shows its vector scene. A concept shows
its map when it names two or more parts, revealing a stage once the narration has named every
part of it and then marking its parts in turn; otherwise a card naming it, and its quote, if it
has one, on its last zone. A consequence shows a statement card, the summary a card listing its
concepts, and the call to action a statement card of its own. Cards are built here, so each fits
its template, and two cards in a row never share one. Segment keys and visual ids are built here
from counters, so model text never reaches them. render_props turns the plan into what the
Remotion composition in video/ draws.
"""

from dataclasses import dataclass

from video_guide.maps import card_steps, parts_of, stages_of
from video_guide.narration import anchor_zones, zones
from video_guide.scenes import scene_props
from video_guide.script import (
    BEATS,
    MAX_DETAIL_WORDS,
    MAX_HEADING_WORDS,
    MAX_STATEMENT_WORDS,
    shows_map,
    summary_concepts,
)


@dataclass(frozen=True)
class Segment:
    """One zone of narration, the image on screen while it is read, and the card it shows.

    card is the card drawn on that image and how many of its steps are revealed, or None.
    scene is the vector scene a situation shows, as video/ draws it, or None.
    map is the map, its caption, the stage shown and the part marked (or None), or None.
    """

    key: str
    text: str
    visual: str
    zooms: bool = False
    card: tuple[dict, int] | None = None
    scene: dict | None = None
    map: tuple[dict, str, int, int | None] | None = None


def _card(template: str, **fields: object) -> dict:
    """A card of this template, with every field it does not fill empty."""
    empty = {"title": "", "subtitle": "", "text": "", "source": ""}
    lists = {"bullets": [], "anchors": [], "sections": [], "numbers": []}
    return {"template": template, **empty, **lists, **fields}


def statement(text: str) -> dict:
    """A statement card of this text."""
    return _card("statement", text=text)


def _concept_card(concept: dict) -> dict:
    """The concept's name, and the few words that restate it while they fit the card."""
    point = concept["point"] if len(concept["point"].split()) <= MAX_DETAIL_WORDS else ""
    title = " ".join(concept["name"].split()[:MAX_HEADING_WORDS])
    return _card("hierarchy", title=title, text=point)


def _spread(index: int, count: int, total: int) -> int:
    """Which of total reveals zone index of count shows: in order, and ending on the last."""
    return (index + 1) * total // count - 1 if total >= count else min(index, total - 1)


def _keyed(prefix: str, text: str, anchors: list[str] = ()) -> list[tuple[str, str]]:
    return [(f"{prefix}-zone{i + 1}", piece) for i, piece in enumerate(zones(text, anchors))]


def _map_anchors(concept: dict) -> list[str]:
    return [part["anchor"] for part in parts_of(concept["map"])] if shows_map(concept) else []


def _cycle_zones(number: int, cycle: dict) -> dict[str, list[tuple[str, str]]]:
    return {
        beat: _keyed(
            f"c{number}-{beat}",
            cycle[beat]["narration"],
            _map_anchors(cycle[beat]) if beat == "concept" else [],
        )
        for beat in BEATS
    }


def narrated_zones(script: dict) -> list[tuple[str, str]]:
    """Every zone read aloud, as its audio key and text, in the transcript's order.

    The keys do not depend on the visuals, so the narration can be recorded before they exist.
    """
    result = [("opener", script["opener"])] if script["opener"].strip() else []
    for number, cycle in enumerate(script["cycles"], start=1):
        result += [zone for beat in BEATS for zone in _cycle_zones(number, cycle)[beat]]
    _, anchors = summary_concepts(script)
    result += _keyed("summary", script["closing"]["summary"], anchors)
    return [*result, ("cta", script["closing"]["cta"])]


def _card_segments(shot: str, keyed: list[tuple[str, str]], card: dict, anchors=()) -> list:
    """Hold one card over these zones. Bullets show from the zones their anchors open; other
    parts reveal across the zones, ending on the full card."""
    text = " ".join(piece for _, piece in keyed)
    opens = anchor_zones(text, list(anchors))
    segments = []
    for zone, (key, piece) in enumerate(keyed):
        if anchors:
            step = sum(at <= zone for at in opens)
        else:
            step = _spread(zone, len(keyed), card_steps(card))
        segments.append(Segment(key, piece, f"card-{shot}-{step}", card=(card, step)))
    return segments


def _map_segments(number: int, concept: dict, keyed: list[tuple[str, str]]) -> list[Segment]:
    """A stage shows from the zone where the last of its parts, or of an earlier stage's, is named.

    Before the first part is named, stage 0 shows nothing. Once every stage shows, the zones left
    mark the parts in turn.
    """
    visual = concept["map"]
    # The quote is read on screen in its own language, never aloud.
    caption = concept["quote"]
    parts = parts_of(visual)
    opens = anchor_zones(concept["narration"], _map_anchors(concept))
    named = {
        stage: max(at for part, at in zip(parts, opens, strict=True) if part["stage"] <= stage)
        for stage in stages_of(visual)
    }
    segments = []
    for index, (key, piece) in enumerate(keyed):
        stage = max((stage for stage, at in named.items() if at <= index), default=0)
        past = index - max(named.values())
        highlight = (past - 1) % len(parts) if past > 0 else None
        shown = stage if highlight is None else f"h{highlight}"
        shows = (visual, caption, stage, highlight)
        segments.append(Segment(key, piece, f"map-{number}-concept-{shown}", map=shows))
    return segments


def _concept_segments(number: int, concept: dict, keyed: list[tuple[str, str]]) -> list[Segment]:
    if shows_map(concept):
        return _map_segments(number, concept, keyed)
    named = keyed[:-1] if concept["quote"].strip() and len(keyed) > 1 else keyed
    segments = _card_segments(f"{number}-concept", named, _concept_card(concept))
    if len(named) < len(keyed):
        quote = _card("quote", text=concept["quote"], source=concept["name"])
        segments += _card_segments(f"{number}-quote", keyed[-1:], quote)
    return segments


def plan_segments(script: dict) -> list[Segment]:
    """Every narrated zone in the transcript's order, with what shows while it is read.

    The opener and the call to action are read over a statement card of their own text.
    """
    segments = []
    if script["opener"].strip():
        opener = script["opener"]
        segments.append(Segment("opener", opener, "opener", card=(statement(opener), 0)))
    for number, cycle in enumerate(script["cycles"], start=1):
        keyed = _cycle_zones(number, cycle)
        situation = cycle["situation"]
        drawn = scene_props(situation["scene"], situation)
        segments += [
            Segment(key, piece, f"illustration-{number}", True, scene=drawn)
            for key, piece in keyed["situation"]
        ]
        segments += _concept_segments(number, cycle["concept"], keyed["concept"])
        said = cycle["consequence"]
        # Cut to what one reads at a glance; the opener and call to action are one zone already.
        line = (said["statement"].strip() or said["narration"]).split()[:MAX_STATEMENT_WORDS]
        consequence = statement(" ".join(line))
        segments += _card_segments(f"{number}-consequence", keyed["consequence"], consequence)
    concepts, anchors = summary_concepts(script)
    summary = _card("hierarchy", bullets=concepts, anchors=anchors)
    keyed = _keyed("summary", script["closing"]["summary"], anchors)
    segments += _card_segments("summary", keyed, summary, anchors)
    cta = script["closing"]["cta"]
    segments.append(Segment("cta", cta, "cta", card=(statement(cta), 0)))
    return segments
