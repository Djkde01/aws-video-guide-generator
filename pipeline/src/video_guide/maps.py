"""Render a beat's visual stage by stage with Graphviz, and the on-screen lines of a beat.

A visual is a concept map (graph), numbered steps, or a table. Hidden parts stay in the layout,
so what is already shown never moves: nodes through style=invis, table rows through text in the
cell's own color. Once every stage is shown, a highlight marks one node or row at a time.
Ids, labels, cells and lines are model output: ids never reach the DOT source, and the rest is
escaped.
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
TEXT_COLOR = "#4a3a28"
HIGHLIGHT = "#b5562f"
HIGHLIGHT_CELL = "#f2c48d"
# Fully transparent, so a hidden line keeps its place on the panel.
HIDDEN = "#00000000"
PANEL_BACKGROUND = "#fff9eee6"
LINES_PER_PAGE = 3
LINE_CHARACTERS_PER_LINE = 30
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


def _node_style(node: dict, index: int, stage: int, highlight: int | None) -> str:
    if node["stage"] > stage:
        return ", style=invis"
    return f', fillcolor="{HIGHLIGHT}", fontcolor="white"' if index == highlight else ""


def _graph_lines(visual: dict, stage: int, highlight: int | None) -> list[str]:
    names: dict[str, str] = {}
    stages: dict[str, int] = {}
    lines = []
    for index, node in enumerate(visual["nodes"]):
        if node["id"] in names:
            raise MapError(f"The map has a duplicate node id {node['id']!r}")
        names[node["id"]] = f"n{index}"
        stages[node["id"]] = node["stage"]
        style = _node_style(node, index, stage, highlight)
        lines.append(f'n{index} [label="{_escaped(node["label"])}"{style}];')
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


def dot_source(visual: dict, stage: int, caption: str = "", highlight: int | None = None) -> str:
    """Build the DOT for one stage. Every stage has the same layout, only its styles change.

    highlight is the index of the node or row to mark, in list order.
    """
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
    lines += kind_lines[visual["kind"]](visual, stage, highlight)
    lines.append("}")
    return "\n".join(lines)


CLOSING_CHARACTERS_PER_LINE = 36


def _render(source: str, image: Path, what: str) -> Path:
    try:
        subprocess.run(
            ["dot", "-Tpng", "-o", str(image)],
            input=source.encode("utf-8"),
            check=True,
            capture_output=True,
        )
    except subprocess.CalledProcessError as error:
        reason = error.stderr.decode("utf-8", "replace")[:500]
        raise MapError(f"Graphviz could not render {what}: {reason}") from error
    return image


def closing_source(text: str) -> str:
    """A card with the closing question or action, centered on the frame."""
    wrapped = textwrap.fill(text.strip(), CLOSING_CHARACTERS_PER_LINE)
    return "\n".join(
        [
            "digraph {",
            f'graph [size="{WIDTH / POINTS_PER_INCH:.4f},{HEIGHT / POINTS_PER_INCH:.4f}!", '
            f'pad="0.5", dpi={POINTS_PER_INCH}, viewport="{WIDTH},{HEIGHT}", '
            f'bgcolor="{BACKGROUND}"];',
            f'card [shape=plain, fontname="DejaVu Sans", fontsize=40, fontcolor="{TEXT_COLOR}", '
            f'label="{_escaped(wrapped)}"];',
            "}",
        ]
    )


def render_closing(text: str, image: Path) -> Path:
    return _render(closing_source(text), image, "the closing")


def lines_source(
    lines: list[str],
    shown: int,
    highlight: int | None = None,
    first: int | None = None,
    last: int | None = None,
) -> str:
    """A panel with lines[first:last], drawn up to line shown, with line highlight marked.

    By default the panel is the page of LINES_PER_PAGE lines that holds line shown, or the whole
    page of the highlighted line, so a long beat never fills the illustration with text.
    """
    if first is None:
        if highlight is not None:
            shown = min(len(lines), (highlight // LINES_PER_PAGE + 1) * LINES_PER_PAGE) - 1
        first = shown // LINES_PER_PAGE * LINES_PER_PAGE
    if last is None:
        last = first + LINES_PER_PAGE

    def row(index: int, line: str) -> str:
        text = _html_escaped(line, LINE_CHARACTERS_PER_LINE)
        if index == highlight:
            return f'<tr><td align="left"><font color="{HIGHLIGHT}">{text}</font></td></tr>'
        color = TEXT_COLOR if index <= shown else HIDDEN
        return f'<tr><td align="left"><font color="{color}">{text}</font></td></tr>'

    rows = "".join(row(index, line) for index, line in enumerate(lines[first:last], start=first))
    table = (
        f'<table border="0" cellborder="0" cellspacing="0" cellpadding="14" style="rounded" '
        f'bgcolor="{PANEL_BACKGROUND}">{rows}</table>'
    )
    return "\n".join(
        [
            "digraph {",
            f'graph [bgcolor="transparent", pad="0", dpi={POINTS_PER_INCH}];',
            f'panel [shape=plain, fontname="DejaVu Sans", fontsize=44, label=<{table}>];',
            "}",
        ]
    )


def render_line_panel(lines: list[str], image: Path, **panel: int) -> Path:
    """One transparent panel of on-screen lines, as lines_source describes it."""
    return _render(lines_source(lines, **panel), image, "the lines")


def render_lines(lines: list[str], directory: Path) -> list[Path]:
    """One transparent panel per line, showing the lines of its page up to that one."""
    return [
        _render(lines_source(lines, shown), directory / f"lines-{shown}.png", "the lines")
        for shown in range(len(lines))
    ]


def render_line_recaps(lines: list[str], directory: Path) -> list[Path]:
    """One panel per line, with its whole page shown and that line marked."""
    return [
        _render(
            lines_source(lines, 0, highlight=index), directory / f"recap-{index}.png", "the lines"
        )
        for index in range(len(lines))
    ]


def _checked_visual(visual: dict) -> None:
    jsonschema.validate(visual, VISUAL_SCHEMA)
    problem = visual_problem(visual)
    if problem:
        raise MapError(f"The visual does not match its kind: {problem}")


def render_stages(visual: dict, directory: Path, caption: str = "") -> list[Path]:
    """Write one PNG per distinct stage value, and return them in stage order."""
    _checked_visual(visual)
    return [
        _render(
            dot_source(visual, stage, caption), directory / f"stage-{stage}.png", f"stage {stage}"
        )
        for stage in stages_of(visual)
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
