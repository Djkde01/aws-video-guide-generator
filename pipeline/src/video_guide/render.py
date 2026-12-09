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
from itertools import pairwise

from video_guide.catalog import protagonist_of, setting_of
from video_guide.maps import MIN_TEXT_PX, MapError, card_steps, map_layout, parts_of, stages_of
from video_guide.narration import anchor_zones, zones
from video_guide.scenes import scene_props
from video_guide.script import (
    BEATS,
    MAX_DETAIL_WORDS,
    MAX_HEADING_WORDS,
    MAX_STATEMENT_WORDS,
    aligned,
    shows_map,
    summary_concepts,
)
from video_guide.stage import StageError

# A concept card holds at most this many bullets, the most the owner's sketch draws.
MAX_BULLETS = 3


@dataclass(frozen=True)
class Segment:
    """One zone of narration, the image on screen while it is read, and the card it shows.

    card is the card drawn on that image and how many of its steps are revealed, or None.
    scene is the vector scene a situation shows, as video/ draws it, or None.
    map is the map, its caption, the stage shown and the part marked (or None), or None.
    chain is True when map is the video's chain of concepts, its stage the cycle whose node shows.
    """

    key: str
    text: str
    visual: str
    card: tuple[dict, int] | None = None
    scene: dict | None = None
    map: tuple[dict, str, int, int | None] | None = None
    chain: bool = False


def _card(template: str, **fields: object) -> dict:
    """A card of this template, with every field it does not fill empty."""
    empty = {"title": "", "subtitle": "", "text": "", "source": ""}
    lists = {"bullets": [], "anchors": [], "sections": [], "numbers": []}
    return {"template": template, **empty, **lists, **fields}


def statement(text: str) -> dict:
    """A statement card of this text."""
    return _card("statement", text=text)


def concept_bullets(concept: dict) -> list[str]:
    """The bullets a concept card shows: at most MAX_BULLETS, empty ones dropped, none on a map.

    Bedrock refuses length keywords in a schema, so code keeps the limit. A script stored before
    bullets has none.
    """
    if shows_map(concept):
        return []
    return [bullet for bullet in concept.get("bullets", []) if bullet.strip()][:MAX_BULLETS]


def _bullet_anchors(concept: dict) -> list[str]:
    """Where the narration reads each bullet; one it never reads gets a phrase between its
    neighbours, so it still shows in order."""
    bullets = concept_bullets(concept)
    return aligned(concept["narration"], bullets, in_order=True)[0] if bullets else []


def _concept_card(concept: dict) -> dict:
    """The concept's name, its subtitle, the few words that restate it while they fit the card,
    and its bullets."""
    point = concept["point"] if len(concept["point"].split()) <= MAX_DETAIL_WORDS else ""
    title = " ".join(concept["name"].split()[:MAX_HEADING_WORDS])
    subtitle = " ".join(concept.get("subtitle", "").split()[:MAX_HEADING_WORDS])
    bullets = concept_bullets(concept)
    return _card("hierarchy", title=title, subtitle=subtitle, text=point, bullets=bullets)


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
            _map_anchors(cycle[beat]) or _bullet_anchors(cycle[beat]) if beat == "concept" else [],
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


def _concept_segments(
    number: int, concept: dict, keyed: list[tuple[str, str]], chain: dict | None
) -> list[Segment]:
    if shows_map(concept):
        return _map_segments(number, concept, keyed)
    named = keyed[:-1] if concept["quote"].strip() and len(keyed) > 1 else keyed
    if chain:
        shows = (chain, "", number, None)
        segments = [
            Segment(key, piece, f"chain-{number}-0", map=shows, chain=True) for key, piece in named
        ]
    else:
        card, anchors = _concept_card(concept), _bullet_anchors(concept)
        segments = _card_segments(f"{number}-concept", named, card, anchors)
    if len(named) < len(keyed):
        # A script stored before sources named the concept instead.
        source = concept.get("source", concept["name"])
        quote = _card("quote", text=concept["quote"], source=source)
        segments += _card_segments(f"{number}-quote", keyed[-1:], quote)
    return segments


def chain_map(script: dict) -> dict | None:
    """One graph of the video's concepts, their names chained in cycle order, or None.

    A concept with no map of its own shows it instead of its card. There is none for a single
    cycle, or when every concept shows its own map, steps or table.
    """
    cycles = script["cycles"]
    if len(cycles) < 2 or all(shows_map(cycle["concept"]) for cycle in cycles):
        return None
    nodes = [
        {"id": f"c{number}", "label": cycle["concept"]["name"], "stage": number, "anchor": ""}
        for number, cycle in enumerate(cycles, start=1)
    ]
    edges = [{"source": a["id"], "target": b["id"]} for a, b in pairwise(nodes)]
    return {"kind": "graph", "nodes": nodes, "edges": edges, "columns": [], "rows": []}


def plan_segments(script: dict, chained: bool = False) -> list[Segment]:
    """Every narrated zone in the transcript's order, with what shows while it is read.

    The opener and the call to action are read over a statement card of their own text. Chained,
    a concept with no map of its own shows the video's chain of concepts instead of its card.
    Every scene is drawn in the setting and with the protagonist the Script stage stored from the
    plan; a script stored before settings existed has neither, and gets the catalog's fallbacks.
    """
    chain = chain_map(script) if chained else None
    setting = setting_of(script.get("setting"))
    protagonist = protagonist_of(script.get("protagonist"))
    segments = []
    if script["opener"].strip():
        opener = script["opener"]
        segments.append(Segment("opener", opener, "opener", card=(statement(opener), 0)))
    for number, cycle in enumerate(script["cycles"], start=1):
        keyed = _cycle_zones(number, cycle)
        situation = cycle["situation"]
        drawn = scene_props(situation["scene"], setting, protagonist)
        segments += [
            Segment(key, piece, f"illustration-{number}", scene=drawn)
            for key, piece in keyed["situation"]
        ]
        segments += _concept_segments(number, cycle["concept"], keyed["concept"], chain)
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


def _legible(layout: dict) -> bool:
    return all(line["size"] >= MIN_TEXT_PX for node in layout["nodes"] for line in node["lines"])


def lay_out(script: dict) -> dict:
    """The Graphviz layout of every concept graph the video shows, keyed c<cycle>-concept, and of
    its chain of concepts under "chain": None when there is none, or its text would be smaller
    than the map components draw, so concepts keep their cards.

    A concept's graph Graphviz or the visual checks refuse is the script's fault, so it raises
    StageError; a missing dot binary raises FileNotFoundError as it is, which is the image's.
    """
    layouts = {}
    for number, cycle in enumerate(script["cycles"], start=1):
        concept = cycle["concept"]
        if not shows_map(concept) or concept["map"]["kind"] != "graph":
            continue
        try:
            layouts[f"c{number}-concept"] = map_layout(concept["map"], concept["quote"])
        except MapError as error:
            raise StageError("layout", f"The map of cycle {number} cannot be laid out.") from error
    chain = chain_map(script)
    try:
        laid = map_layout(chain) if chain else None
    except MapError:
        # The names still read on their cards.
        laid = None
    layouts["chain"] = laid if laid and _legible(laid) else None
    return layouts
