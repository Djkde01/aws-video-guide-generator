"""Render a beat's visual stage by stage with Graphviz, and the on-screen cards of a beat.

A visual is a concept map (graph), numbered steps, or a table. Hidden parts stay in the layout,
so what is already shown never moves: nodes through style=invis, table rows through text in the
cell's own color. Once every stage is shown, a highlight marks one node or row at a time.
A card fills the frame with one of six templates, and reveals its parts the same way.
Ids, labels, cells and card text are model output: ids never reach the DOT source, and the rest
is escaped.
"""

import html
import json
import re
import subprocess
import textwrap
from pathlib import Path

import jsonschema

from video_guide.schemas import VISUAL_SCHEMA

WIDTH, HEIGHT = 1920, 1080
POINTS_PER_INCH = 72
CAPTION_CHARACTERS_PER_LINE = 72
BACKGROUND = "#fbf3e4"
ACCENT = "#e9a15b"
CELL_BACKGROUND = "#fff9ee"
TEXT_COLOR = "#4a3a28"
HIGHLIGHT = "#b5562f"
HIGHLIGHT_CELL = "#f2c48d"
# Fully transparent, so a hidden part keeps its place on the card.
HIDDEN = "#00000000"
# The one font of every text on screen, made for low vision and read well from far away.
FONT = "Atkinson Hyperlegible"
# Subtitles, headings and numbers. Darker than ACCENT, so it reads at 4.6:1 on the background.
CARD_ACCENT = "#a8591f"
# Space around a card's text, in points, and the point sizes of its parts at 1920 wide.
CARD_MARGIN = 150
TITLE_SIZE, SUBTITLE_SIZE, BODY_SIZE, SOURCE_SIZE = 110, 72, 60, 52
STATEMENT_SIZE, QUOTE_SIZE, NUMBER_SIZE = 110, 76, 220
# An average character of the font is about half its size wide, so text wraps within the room.
CHARACTER_WIDTH = 0.55
TEXT_WIDTH = WIDTH - 2 * CARD_MARGIN
# The beats that carry a visual.
MAP_BEATS = ("concept", "expansion")
# Long labels and cells break into lines, and the counts stay small, so that the largest
# steps and tables still fit the frame with text of at least 28 pixels.
MIN_STEPS, MAX_STEPS = 2, 6
STEP_CHARACTERS_PER_LINE = 16
MIN_TABLE_COLUMNS, MAX_TABLE_COLUMNS, MAX_TABLE_ROWS = 2, 4, 6
TABLE_CHARACTERS_PER_LINE = 22
# Newlines and tabs draw fine. Graphviz cannot parse NUL, and the rest draw as garbage.
UNDRAWABLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")


class MapError(Exception):
    pass


def _checked(label: str) -> str:
    if not label.strip() or UNDRAWABLE.search(label):
        raise MapError(f"The label {label!r} cannot be drawn")
    return label


def _escaped(label: str) -> str:
    """Graphviz also expands \\N and \\G and HTML entities inside a quoted label."""
    return _checked(label).replace("\\", "\\\\").replace('"', '\\"').replace("&", "&amp;")


def _html_escaped(cell: str, width: int = TABLE_CHARACTERS_PER_LINE) -> str:
    """HTML-like labels still expand \\N and \\G, after entities, so backslashes are doubled."""
    lines = [
        wrapped
        for line in _checked(cell).split("\n")
        for wrapped in textwrap.wrap(line, width, break_long_words=False)
    ]
    return "<br/>".join(html.escape(line).replace("\\", "\\\\") for line in lines)


def parts_of(visual: dict) -> list[dict]:
    """What a stage reveals and a highlight marks: rows in a table, nodes otherwise."""
    return visual["rows"] if visual["kind"] == "table" else visual["nodes"]


def stages_of(visual: dict) -> list[int]:
    """The distinct reveal stages, in order."""
    return sorted({part["stage"] for part in parts_of(visual)})


def trim_visual(visual: dict) -> None:
    """Cut a visual to what its kind shows: the real model writes past the limits it is asked."""
    if visual["kind"] == "table":
        visual["nodes"], visual["edges"] = [], []
        visual["columns"] = visual["columns"][:MAX_TABLE_COLUMNS]
        width = len(visual["columns"])
        visual["rows"] = visual["rows"][:MAX_TABLE_ROWS]
        for row in visual["rows"]:
            row["cells"] = (row["cells"] + [""] * width)[:width]
        return
    visual["columns"], visual["rows"] = [], []
    if visual["kind"] == "steps":
        keep_parts(visual, visual["nodes"][:MAX_STEPS])


def keep_parts(visual: dict, parts: list[dict]) -> None:
    """Show only these rows or nodes, with the edges between the nodes kept."""
    if visual["kind"] == "table":
        visual["rows"] = parts
        return
    visual["nodes"] = parts
    kept = {node["id"] for node in parts}
    visual["edges"] = [
        edge for edge in visual["edges"] if edge["source"] in kept and edge["target"] in kept
    ]


def visual_problem(visual: dict) -> str | None:
    """Say how a visual's fields fail to match its kind, or None when they match."""
    if visual["kind"] == "table":
        if visual["nodes"] or visual["edges"]:
            return "a table has no nodes or edges"
        if len(visual["columns"]) < MIN_TABLE_COLUMNS or not visual["rows"]:
            return f"a table needs at least {MIN_TABLE_COLUMNS} columns and one row"
        if len(visual["columns"]) > MAX_TABLE_COLUMNS:
            return f"a table has at most {MAX_TABLE_COLUMNS} columns"
        if len(visual["rows"]) > MAX_TABLE_ROWS:
            return f"a table has at most {MAX_TABLE_ROWS} rows"
        if any(len(row["cells"]) != len(visual["columns"]) for row in visual["rows"]):
            return "every table row needs one cell per column"
        return None
    if visual["columns"] or visual["rows"]:
        return f"a {visual['kind']} has no columns or rows"
    if visual["kind"] == "steps":
        if not MIN_STEPS <= len(visual["nodes"]) <= MAX_STEPS:
            return f"steps need {MIN_STEPS} to {MAX_STEPS} nodes"
        stages = [node["stage"] for node in visual["nodes"]]
        if stages != sorted(stages):
            return "steps must appear in order"
        return None
    if not visual["nodes"]:
        return "a graph needs at least one node"
    return None


def _caption_attributes(caption: str) -> str:
    wrapped = textwrap.fill(f"“{caption.strip()}”", CAPTION_CHARACTERS_PER_LINE)
    return (
        f'label="{_escaped(wrapped)}", labelloc=b, fontname="{FONT}", fontsize=30, '
        'fontcolor="#4a3a28", '
    )


def _node_style(node: dict, index: int, stage: int, highlight: int | None) -> str:
    if node["stage"] > stage:
        return ", style=invis"
    return f', fillcolor="{HIGHLIGHT}", fontcolor="white"' if index == highlight else ""


def _is_deep(visual: dict) -> bool:
    """A map of 3 or more levels, more than its widest level holds: top to bottom, it is thin."""
    targets = {edge["target"] for edge in visual["edges"]}
    level = [node["id"] for node in visual["nodes"] if node["id"] not in targets]
    seen = set(level)
    depth, breadth = 0, 0
    while level:
        depth += 1
        breadth = max(breadth, len(level))
        level = [
            edge["target"]
            for edge in visual["edges"]
            if edge["source"] in level and edge["target"] not in seen
        ]
        level = list(dict.fromkeys(level))
        seen.update(level)
    return depth >= 3 and depth > breadth


# Running left to right, a deep map is as wide as its labels. Two short lines make each node
# narrower, so the whole map scales up further.
DEEP_LABEL_CHARACTERS_PER_LINE = 16


def _graph_lines(visual: dict, stage: int, highlight: int | None) -> list[str]:
    names: dict[str, str] = {}
    stages: dict[str, int] = {}
    deep = _is_deep(visual)
    lines = ["rankdir=LR;"] if deep else []
    for index, node in enumerate(visual["nodes"]):
        if node["id"] in names:
            raise MapError(f"The map has a duplicate node id {node['id']!r}")
        names[node["id"]] = f"n{index}"
        stages[node["id"]] = node["stage"]
        style = _node_style(node, index, stage, highlight)
        # Wrapped before escaping, so a line break never splits an escape sequence.
        pieces = textwrap.wrap(_checked(node["label"]), DEEP_LABEL_CHARACTERS_PER_LINE)
        label = "\\n".join(map(_escaped, pieces)) if deep else _escaped(node["label"])
        lines.append(f'n{index} [label="{label}"{style}];')
    for edge in visual["edges"]:
        for end in (edge["source"], edge["target"]):
            if end not in names:
                raise MapError(f"An edge names the unknown node {end!r}")
        revealed = max(stages[edge["source"]], stages[edge["target"]]) <= stage
        style = "" if revealed else " [style=invis]"
        lines.append(f"{names[edge['source']]} -> {names[edge['target']]}{style};")
    return lines


def _steps_lines(visual: dict, stage: int, highlight: int | None) -> list[str]:
    """Number the nodes in list order and join each to the next. Steps have no other edges."""
    lines = ["rankdir=LR;", 'edge [color="#4a3a28", penwidth=3];']
    for index, node in enumerate(visual["nodes"]):
        style = _node_style(node, index, stage, highlight)
        wrapped = textwrap.fill(_checked(node["label"]), STEP_CHARACTERS_PER_LINE)
        label = _escaped(f"{index + 1}\n{wrapped}")
        lines.append(f'n{index} [label="{label}"{style}];')
    for index, node in enumerate(visual["nodes"][1:], start=1):
        style = "" if node["stage"] <= stage else " [style=invis]"
        lines.append(f"n{index - 1} -> n{index}{style};")
    return lines


def _table_lines(visual: dict, stage: int, highlight: int | None) -> list[str]:
    def cell(text: str, color: str, bold: bool = False) -> str:
        content = f"<b>{_html_escaped(text)}</b>" if bold else _html_escaped(text)
        return f'<td><font color="{color}">{content}</font></td>'

    header = "".join(
        cell(column, "#000000", bold=True).replace("<td>", f'<td bgcolor="{ACCENT}">')
        for column in visual["columns"]
    )
    rows = [f"<tr>{header}</tr>"]
    for index, row in enumerate(visual["rows"]):
        color = "#000000" if row["stage"] <= stage else CELL_BACKGROUND
        cells = "".join(cell(text, color) for text in row["cells"])
        if index == highlight:
            cells = cells.replace("<td>", f'<td bgcolor="{HIGHLIGHT_CELL}">')
        rows.append(f"<tr>{cells}</tr>")
    table = (
        f'<table border="0" cellborder="1" cellspacing="0" cellpadding="16" '
        f'bgcolor="{CELL_BACKGROUND}">{"".join(rows)}</table>'
    )
    return [f"table [shape=plain, label=<{table}>];"]


# Space around a map that does not spread over the frame, and Graphviz's own pad otherwise.
PAD_INCHES, SPREAD_PAD_POINTS = 0.5, 4


def _spreads(visual: dict) -> bool:
    return visual["kind"] == "graph" and not _is_deep(visual)


def dot_source(visual: dict, stage: int, caption: str = "", highlight: int | None = None) -> str:
    """Build the DOT for one stage. Every stage has the same layout, only its styles change.

    highlight is the index of the node or row to mark, in list order.
    """
    # size fits the drawing to the frame, and viewport makes the image exactly the frame.
    # ratio=fill spreads a wide map's nodes over the frame. A deep map runs left to right and,
    # like steps and tables, scales up whole, so its text grows with the room it leaves: spread,
    # a 5-node chain stood in a thin column with labels too small to read (demo-run-11).
    layout = "ratio=fill, " if _spreads(visual) else f'pad="{PAD_INCHES}", '
    lines = [
        "digraph {",
        f"graph [{_caption_attributes(caption) if caption.strip() else ''}"
        f'size="{WIDTH / POINTS_PER_INCH:.4f},{HEIGHT / POINTS_PER_INCH:.4f}!", '
        f'{layout}dpi={POINTS_PER_INCH}, viewport="{WIDTH},{HEIGHT}", bgcolor="{BACKGROUND}"];',
        f'node [shape=box, style="rounded,filled", fillcolor="{ACCENT}", fontname="{FONT}", '
        "fontsize=32, margin=0.2];",
    ]
    kind_lines = {"graph": _graph_lines, "steps": _steps_lines, "table": _table_lines}
    lines += kind_lines[visual["kind"]](visual, stage, highlight)
    lines.append("}")
    return "\n".join(lines)


def _dot(source: str, what: str, *options: str) -> bytes:
    try:
        return subprocess.run(
            ["dot", *options], input=source.encode("utf-8"), check=True, capture_output=True
        ).stdout
    except subprocess.CalledProcessError as error:
        reason = error.stderr.decode("utf-8", "replace")[:500]
        raise MapError(f"Graphviz could not render {what}: {reason}") from error


def _render(source: str, image: Path, what: str) -> Path:
    _dot(source, what, "-Tpng", "-o", str(image))
    return image


def _text(
    text: str,
    size: int,
    shown: bool,
    color: str = TEXT_COLOR,
    bold: bool = False,
    room: int = TEXT_WIDTH,
) -> str:
    """Text wrapped to its room, in a hidden color until it is shown."""
    content = _html_escaped(text, round(room / (CHARACTER_WIDTH * size)))
    content = f"<b>{content}</b>" if bold else content
    return f'<font point-size="{size}" color="{color if shown else HIDDEN}">{content}</font>'


def _table(rows: list[list[str]], align: str = "left", width: int = 0) -> str:
    """Rows of cells, each aligned the same way, sharing the width when one is given."""
    size = f' width="{width // len(rows[0])}"' if width else ""
    cells = "".join(
        "<tr>"
        + "".join(f'<td align="{align}" balign="{align}"{size}>{cell}</td>' for cell in row)
        + "</tr>"
        for row in rows
    )
    return f'<table border="0" cellborder="0" cellspacing="0" cellpadding="12">{cells}</table>'


def _hierarchy(card: dict, step: int) -> tuple[str, str]:
    cells = [_text(card["title"], TITLE_SIZE, True, bold=True)]
    if card["subtitle"].strip():
        cells.append(_text(card["subtitle"], SUBTITLE_SIZE, True, CARD_ACCENT))
    if card["text"].strip():
        cells.append(_text(card["text"], BODY_SIZE, True))
    cells += [
        _text(f"• {bullet}", BODY_SIZE, index < step)
        for index, bullet in enumerate(card["bullets"])
    ]
    return _table([[cell] for cell in cells]), "c"


def _sections(card: dict, step: int) -> tuple[str, str]:
    cells = [_text(card["title"], TITLE_SIZE, True, bold=True)]
    for index, section in enumerate(card["sections"]):
        cells.append(_text(section["heading"], SUBTITLE_SIZE, index <= step, CARD_ACCENT))
        if section["text"].strip():
            cells.append(_text(section["text"], BODY_SIZE, index <= step))
    return _table([[cell] for cell in cells]), "c"


def _numbers(card: dict, step: int) -> tuple[str, str]:
    """One or two numbers side by side, each over its label, so they line up across."""
    numbers = list(enumerate(card["numbers"]))
    room = TEXT_WIDTH // len(numbers)
    values = [
        _text(number["value"], NUMBER_SIZE, index <= step, CARD_ACCENT, bold=True, room=room)
        for index, number in numbers
    ]
    labels = [
        _text(number["label"], BODY_SIZE, index <= step, room=room) for index, number in numbers
    ]
    return _table([values, labels], align="center", width=TEXT_WIDTH), "c"


def _quote(card: dict, _step: int) -> tuple[str, str]:
    quote = _text(f"“{card['text'].strip()}”", QUOTE_SIZE, True)
    source = _text(f"— {card['source'].strip()}", SOURCE_SIZE, True)
    rows = f'<tr><td align="center">{quote}</td></tr><tr><td align="right">{source}</td></tr>'
    return f'<table border="0" cellborder="0" cellspacing="0" cellpadding="12">{rows}</table>', "c"


def _statement(card: dict, _step: int) -> tuple[str, str]:
    return _table([[_text(card["text"], STATEMENT_SIZE, True)]], align="center"), "c"


CARD_LAYOUTS = {
    "statement": _statement,
    "hierarchy": _hierarchy,
    "sections": _sections,
    "number": _numbers,
    "comparison": _numbers,
    "quote": _quote,
}


def card_source(card: dict, step: int) -> str:
    """A full-frame card drawn at step, its parts past that step in a hidden color.

    A hierarchy shows its title, subtitle and text first, then one more bullet at each step.
    Sections show one more section at each step, and a comparison its second number. Hidden parts
    keep their place, so nothing shown moves as more appear. Every card is centered on the frame;
    hierarchies and sections read from the left edge of their centered block.
    """
    inner, place = CARD_LAYOUTS[card["template"]](card, step)
    # The node is the frame. A table would stretch what it holds to fill a fixed size.
    label = (
        f'<table border="0" cellborder="0" cellpadding="{CARD_MARGIN}">'
        f"<tr><td>{inner}</td></tr></table>"
    )
    width, height = f"{WIDTH / POINTS_PER_INCH:.4f}", f"{HEIGHT / POINTS_PER_INCH:.4f}"
    return "\n".join(
        [
            "digraph {",
            f'graph [size="{width},{height}!", pad="0", dpi={POINTS_PER_INCH}, '
            f'viewport="{WIDTH},{HEIGHT}", bgcolor="{BACKGROUND}"];',
            f"card [shape=plaintext, margin=0, fixedsize=true, width={width}, height={height}, "
            f'labelloc={place}, fontname="{FONT}", fontcolor="{TEXT_COLOR}", label=<{label}>];',
            "}",
        ]
    )


def render_card(card: dict, step: int, image: Path) -> Path:
    """One card at one step, as card_source describes it."""
    return _render(card_source(card, step), image, "a card")


def card_steps(card: dict) -> int:
    """How many states a card reveals: a section, a bullet or a second number at a time."""
    if card["template"] == "sections":
        return len(card["sections"])
    if card["template"] == "hierarchy":
        return 1 + len(card["bullets"])
    return 2 if card["template"] == "comparison" else 1


def _checked_visual(visual: dict) -> None:
    jsonschema.validate(visual, VISUAL_SCHEMA)
    problem = visual_problem(visual)
    if problem:
        raise MapError(f"The visual does not match its kind: {problem}")


def render_stages(visual: dict, directory: Path, caption: str = "") -> list[Path]:
    """Write one PNG per distinct stage value, and return them in stage order.

    Stage 0 comes first: the frame before the narration names any part, with every part hidden.
    """
    _checked_visual(visual)
    return [
        _render(
            dot_source(visual, stage, caption), directory / f"stage-{stage}.png", f"stage {stage}"
        )
        for stage in [0, *stages_of(visual)]
    ]


def render_highlights(visual: dict, directory: Path, caption: str = "") -> list[Path]:
    """Write the full visual once per node or row, with that one marked, in list order."""
    _checked_visual(visual)
    full = stages_of(visual)[-1]
    return [
        _render(
            dot_source(visual, full, caption, highlight=index),
            directory / f"highlight-{index}.png",
            f"highlight {index}",
        )
        for index in range(len(parts_of(visual)))
    ]


def map_layout(visual: dict, caption: str = "") -> dict:
    """Where a concept map's nodes, edges and caption sit on the frame, in pixels from its top left.

    Graphviz lays out the same DOT the PNG stages were drawn from, so the positions and the text
    sizes are the ones those PNGs had: the drawing scaled to fit the frame, and centered on it.
    Nodes and edges keep the visual's list order; an edge names its nodes by their index. Each text
    line is placed by its baseline center.
    """
    _checked_visual(visual)
    if visual["kind"] != "graph":
        raise MapError(f"Only a graph is laid out by Graphviz, not a {visual['kind']}")
    laid = json.loads(_dot(dot_source(visual, stages_of(visual)[-1], caption), "a map", "-Tjson"))
    _, _, width, height = (float(value) for value in laid["bb"].split(","))
    pad = SPREAD_PAD_POINTS if _spreads(visual) else PAD_INCHES * POINTS_PER_INCH
    scale = min(WIDTH / (width + 2 * pad), HEIGHT / (height + 2 * pad))
    left = (WIDTH - (width + 2 * pad) * scale) / 2 + pad * scale
    top = (HEIGHT - (height + 2 * pad) * scale) / 2 + pad * scale

    def place(x: float, y: float) -> list[float]:
        """Graphviz counts y up from the bottom of the drawing; the frame counts it down."""
        return [round(left + x * scale, 2), round(top + (height - y) * scale, 2)]

    def lines(drawn: list[dict]) -> list[dict]:
        size, result = 0.0, []
        for operation in drawn:
            if operation["op"] == "F":
                size = operation["size"] * scale
            elif operation["op"] == "T":
                x, y = place(*operation["pt"])
                result.append({"x": x, "y": y, "text": operation["text"], "size": round(size, 2)})
        return result

    def points(drawn: list[dict], op: str) -> list[list[float]]:
        return [place(*point) for operation in drawn if operation["op"] == op
                for point in operation["points"]]  # fmt: skip

    nodes = []
    for node in laid["objects"]:
        x, y = place(*(float(value) for value in node["pos"].split(",")))
        size = {side: round(float(node[side]) * POINTS_PER_INCH * scale, 2)
                for side in ("width", "height")}  # fmt: skip
        nodes.append({"x": x, "y": y, **size, "lines": lines(node["_ldraw_"])})
    edges = [
        {
            "source": edge["tail"],
            "target": edge["head"],
            "path": points(edge["_draw_"], "b"),
            "arrow": points(edge["_hdraw_"], "P"),
        }
        for edge in laid.get("edges", [])
    ]
    return {"nodes": nodes, "edges": edges, "caption": lines(laid.get("_ldraw_", []))}
