"""Render one image per reveal stage of a beat's visual with Graphviz.

A visual is a concept map (graph), numbered steps, or a table. Hidden parts stay in the layout,
so what is already shown never moves: nodes through style=invis, table rows through text in the
cell's own color. Ids, labels and cells are model output: ids never reach the DOT source, and
labels and cells are escaped.
"""

import html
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


def _html_escaped(cell: str) -> str:
    """HTML-like labels still expand \\N and \\G, after entities, so backslashes are doubled."""
    lines = [
        wrapped
        for line in _checked(cell).split("\n")
        for wrapped in textwrap.wrap(line, TABLE_CHARACTERS_PER_LINE, break_long_words=False)
    ]
    return "<br/>".join(html.escape(line).replace("\\", "\\\\") for line in lines)


def stages_of(visual: dict) -> list[int]:
    """The distinct reveal stages, in order: rows in a table, nodes otherwise."""
    parts = visual["rows"] if visual["kind"] == "table" else visual["nodes"]
    return sorted({part["stage"] for part in parts})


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
        f'label="{_escaped(wrapped)}", labelloc=b, fontname="DejaVu Sans", fontsize=30, '
        'fontcolor="#4a3a28", '
    )


def _graph_lines(visual: dict, stage: int) -> list[str]:
    names: dict[str, str] = {}
    stages: dict[str, int] = {}
    lines = []
    for index, node in enumerate(visual["nodes"]):
        if node["id"] in names:
            raise MapError(f"The map has a duplicate node id {node['id']!r}")
        names[node["id"]] = f"n{index}"
        stages[node["id"]] = node["stage"]
        style = "" if node["stage"] <= stage else ", style=invis"
        lines.append(f'n{index} [label="{_escaped(node["label"])}"{style}];')
    for edge in visual["edges"]:
        for end in (edge["source"], edge["target"]):
            if end not in names:
                raise MapError(f"An edge names the unknown node {end!r}")
        revealed = max(stages[edge["source"]], stages[edge["target"]]) <= stage
        style = "" if revealed else " [style=invis]"
        lines.append(f"{names[edge['source']]} -> {names[edge['target']]}{style};")
    return lines


def _steps_lines(visual: dict, stage: int) -> list[str]:
    """Number the nodes in list order and join each to the next. Steps have no other edges."""
    lines = ["rankdir=LR;", 'edge [color="#4a3a28", penwidth=3];']
    for index, node in enumerate(visual["nodes"]):
        style = "" if node["stage"] <= stage else ", style=invis"
        wrapped = textwrap.fill(_checked(node["label"]), STEP_CHARACTERS_PER_LINE)
        label = _escaped(f"{index + 1}\n{wrapped}")
        lines.append(f'n{index} [label="{label}"{style}];')
    for index, node in enumerate(visual["nodes"][1:], start=1):
        style = "" if node["stage"] <= stage else " [style=invis]"
        lines.append(f"n{index - 1} -> n{index}{style};")
    return lines


def _table_lines(visual: dict, stage: int) -> list[str]:
    def cell(text: str, color: str, bold: bool = False) -> str:
        content = f"<b>{_html_escaped(text)}</b>" if bold else _html_escaped(text)
        return f'<td><font color="{color}">{content}</font></td>'

    header = "".join(
        cell(column, "#000000", bold=True).replace("<td>", f'<td bgcolor="{ACCENT}">')
        for column in visual["columns"]
    )
    rows = [f"<tr>{header}</tr>"]
    for row in visual["rows"]:
        color = "#000000" if row["stage"] <= stage else CELL_BACKGROUND
        rows.append("<tr>" + "".join(cell(text, color) for text in row["cells"]) + "</tr>")
    table = (
        f'<table border="0" cellborder="1" cellspacing="0" cellpadding="16" '
        f'bgcolor="{CELL_BACKGROUND}">{"".join(rows)}</table>'
    )
    return [f"table [shape=plain, label=<{table}>];"]


def dot_source(visual: dict, stage: int, caption: str = "") -> str:
    """Build the DOT for one stage. Every stage has the same layout, only its styles change."""
    # size fits the drawing to the frame, and viewport makes the image exactly the frame.
    # ratio=fill spreads a map's nodes over the frame. Steps and tables scale up whole instead,
    # so their text grows with the room they leave, inside a margin.
    layout = "ratio=fill, " if visual["kind"] == "graph" else 'pad="0.5", '
    lines = [
        "digraph {",
        f"graph [{_caption_attributes(caption) if caption.strip() else ''}"
        f'size="{WIDTH / POINTS_PER_INCH:.4f},{HEIGHT / POINTS_PER_INCH:.4f}!", '
        f'{layout}dpi={POINTS_PER_INCH}, viewport="{WIDTH},{HEIGHT}", bgcolor="{BACKGROUND}"];',
        f'node [shape=box, style="rounded,filled", fillcolor="{ACCENT}", fontname="DejaVu Sans", '
        "fontsize=32, margin=0.2];",
    ]
    kind_lines = {"graph": _graph_lines, "steps": _steps_lines, "table": _table_lines}
    lines += kind_lines[visual["kind"]](visual, stage)
    lines.append("}")
    return "\n".join(lines)


CLOSING_CHARACTERS_PER_LINE = 36


def closing_source(text: str) -> str:
    """A card with the closing question or action, centered on the frame."""
    wrapped = textwrap.fill(text.strip(), CLOSING_CHARACTERS_PER_LINE)
    return "\n".join(
        [
            "digraph {",
            f'graph [size="{WIDTH / POINTS_PER_INCH:.4f},{HEIGHT / POINTS_PER_INCH:.4f}!", '
            f'pad="0.5", dpi={POINTS_PER_INCH}, viewport="{WIDTH},{HEIGHT}", '
            f'bgcolor="{BACKGROUND}"];',
            f'card [shape=plain, fontname="DejaVu Sans", fontsize=40, fontcolor="#4a3a28", '
            f'label="{_escaped(wrapped)}"];',
            "}",
        ]
    )


def render_closing(text: str, image: Path) -> Path:
    try:
        subprocess.run(
            ["dot", "-Tpng", "-o", str(image)],
            input=closing_source(text).encode("utf-8"),
            check=True,
            capture_output=True,
        )
    except subprocess.CalledProcessError as error:
        reason = error.stderr.decode("utf-8", "replace")[:500]
        raise MapError(f"Graphviz could not render the closing: {reason}") from error
    return image


def render_stages(visual: dict, directory: Path, caption: str = "") -> list[Path]:
    """Write one PNG per distinct stage value, and return them in stage order."""
    jsonschema.validate(visual, VISUAL_SCHEMA)
    problem = visual_problem(visual)
    if problem:
        raise MapError(f"The visual does not match its kind: {problem}")
    images = []
    for stage in stages_of(visual):
        source = dot_source(visual, stage, caption)
        image = directory / f"stage-{stage}.png"
        try:
            subprocess.run(
                ["dot", "-Tpng", "-o", str(image)],
                input=source.encode("utf-8"),
                check=True,
                capture_output=True,
            )
        except subprocess.CalledProcessError as error:
            reason = error.stderr.decode("utf-8", "replace")[:500]
            raise MapError(f"Graphviz could not render stage {stage}: {reason}") from error
        images.append(image)
    return images
