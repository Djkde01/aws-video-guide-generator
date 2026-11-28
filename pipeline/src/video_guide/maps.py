"""Check a beat's visual, and lay out a concept map on the frame with Graphviz.

A visual is a concept map (graph), numbered steps, or a table; video/ draws all three, and only
a graph needs Graphviz to place its nodes and edges. A card reveals its parts one step at a time.
Ids and labels are model output: ids never reach the DOT source, and labels are escaped.
"""

import json
import re
import subprocess
import textwrap

from pydantic import ValidationError

from video_guide.schemas import Visual

WIDTH, HEIGHT = 1920, 1080
POINTS_PER_INCH = 72
CAPTION_CHARACTERS_PER_LINE = 72
BACKGROUND = "#fbf3e4"
ACCENT = "#e9a15b"
# The one font of every text on screen, made for low vision and read well from far away.
FONT = "Atkinson Hyperlegible"
# The counts stay small, so that the largest steps and tables still fit the frame.
MIN_STEPS, MAX_STEPS = 2, 6
MIN_TABLE_COLUMNS, MAX_TABLE_COLUMNS, MAX_TABLE_ROWS = 2, 4, 6
# The smallest text the map components draw, in pixels: video/tests/maps.test.tsx holds every
# label and caption to it, and so does tests/test_maps.py.
MIN_TEXT_PX = 28
# Newlines and tabs draw fine. Graphviz cannot parse NUL, and the rest draw as garbage.
UNDRAWABLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")


class MapError(Exception):
    pass


def _checked(text: str, what: str) -> str:
    if not text.strip() or UNDRAWABLE.search(text):
        # The text is model output that may restate the document, so the error names only where.
        raise MapError(f"{what} is blank or holds a character that cannot be drawn")
    return text


def _escaped(label: str) -> str:
    """Graphviz also expands \\N and \\G and HTML entities inside a quoted label."""
    return label.replace("\\", "\\\\").replace('"', '\\"').replace("&", "&amp;")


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
    label = _escaped(_checked(wrapped, "The caption"))
    return f'label="{label}", labelloc=b, fontname="{FONT}", fontsize=30, fontcolor="#4a3a28", '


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


def _graph_lines(visual: dict) -> list[str]:
    names: dict[str, str] = {}
    deep = _is_deep(visual)
    lines = ["rankdir=LR;"] if deep else []
    for index, node in enumerate(visual["nodes"]):
        # Errors name a node or an edge by its position: its id and label are model output.
        if node["id"] in names:
            raise MapError(f"Node {index + 1} repeats the id of an earlier node")
        names[node["id"]] = f"n{index}"
        checked = _checked(node["label"], f"The label of node {index + 1}")
        # Wrapped before escaping, so a line break never splits an escape sequence.
        pieces = textwrap.wrap(checked, DEEP_LABEL_CHARACTERS_PER_LINE)
        label = "\\n".join(map(_escaped, pieces)) if deep else _escaped(checked)
        lines.append(f'n{index} [label="{label}"];')
    for index, edge in enumerate(visual["edges"], start=1):
        for end in ("source", "target"):
            if edge[end] not in names:
                raise MapError(f"Edge {index} names a {end} node the map does not hold")
        lines.append(f"{names[edge['source']]} -> {names[edge['target']]};")
    return lines


# Space around a map that does not spread over the frame, and Graphviz's own pad otherwise.
PAD_INCHES, SPREAD_PAD_POINTS = 0.5, 4


def dot_source(visual: dict, caption: str = "") -> str:
    """Build the DOT of a concept map with every node shown, and its caption below it."""
    # size fits the drawing to the frame, and viewport makes the image exactly the frame.
    # ratio=fill spreads a wide map's nodes over the frame. A deep map runs left to right and,
    # like steps and tables, scales up whole, so its text grows with the room it leaves: spread,
    # a 5-node chain stood in a thin column with labels too small to read (demo-run-11).
    layout = f'pad="{PAD_INCHES}", ' if _is_deep(visual) else "ratio=fill, "
    lines = [
        "digraph {",
        f"graph [{_caption_attributes(caption) if caption.strip() else ''}"
        f'size="{WIDTH / POINTS_PER_INCH:.4f},{HEIGHT / POINTS_PER_INCH:.4f}!", '
        f'{layout}dpi={POINTS_PER_INCH}, viewport="{WIDTH},{HEIGHT}", bgcolor="{BACKGROUND}"];',
        f'node [shape=box, style="rounded,filled", fillcolor="{ACCENT}", fontname="{FONT}", '
        "fontsize=32, margin=0.2];",
    ]
    lines += _graph_lines(visual)
    lines.append("}")
    return "\n".join(lines)


def _dot(source: str, what: str, *options: str) -> bytes:
    try:
        return subprocess.run(
            ["dot", *options], input=source.encode("utf-8"), check=True, capture_output=True
        ).stdout
    except subprocess.CalledProcessError as error:
        # Its output is dropped: near an error it quotes the source, labels included.
        status = error.returncode
        raise MapError(f"Graphviz could not render {what}: exit status {status}") from None


def card_steps(card: dict) -> int:
    """How many states a card reveals: a section, a bullet or a second number at a time."""
    if card["template"] == "sections":
        return len(card["sections"])
    if card["template"] == "hierarchy":
        return 1 + len(card["bullets"])
    return 2 if card["template"] == "comparison" else 1


def _checked_visual(visual: dict) -> None:
    try:
        Visual.model_validate(visual)
    except ValidationError as error:
        # Its text quotes the visual, so only the path and the failed check are kept.
        first = error.errors(include_input=False, include_url=False)[0]
        where = "/".join(str(step) for step in first["loc"]) or "its top"
        failed = f"at {where} ({first['type']})"
        raise MapError(f"The visual does not match its schema {failed}") from None
    problem = visual_problem(visual)
    if problem:
        raise MapError(f"The visual does not match its kind: {problem}")


def map_layout(visual: dict, caption: str = "") -> dict:
    """Where a concept map's nodes, edges and caption sit on the frame, in pixels from its top left.

    Graphviz lays out the map scaled to fit the frame, and centered on it. Nodes and edges keep
    the visual's list order; an edge names its nodes by their index. Each text line is placed by
    its baseline center.
    """
    _checked_visual(visual)
    if visual["kind"] != "graph":
        raise MapError(f"Only a graph is laid out by Graphviz, not a {visual['kind']}")
    laid = json.loads(_dot(dot_source(visual, caption), "a map", "-Tjson"))
    _, _, width, height = (float(value) for value in laid["bb"].split(","))
    pad = PAD_INCHES * POINTS_PER_INCH if _is_deep(visual) else SPREAD_PAD_POINTS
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
