"""Render one image per reveal stage of a concept map with Graphviz.

Hidden nodes stay in the layout through style=invis, so revealed nodes never move.
Ids and labels are model output: ids never reach the DOT source, and labels are escaped.
"""

import re
import subprocess
import textwrap
from pathlib import Path

import jsonschema

from video_guide.schemas import CONCEPT_MAP_SCHEMA

WIDTH, HEIGHT = 1920, 1080
POINTS_PER_INCH = 72
CAPTION_CHARACTERS_PER_LINE = 72
# Newlines and tabs draw fine. Graphviz cannot parse NUL, and the rest draw as garbage.
UNDRAWABLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")


class MapError(Exception):
    pass


def _escaped(label: str) -> str:
    """Graphviz also expands \\N and \\G and HTML entities inside a quoted label."""
    if not label.strip() or UNDRAWABLE.search(label):
        raise MapError(f"The label {label!r} cannot be drawn")
    return label.replace("\\", "\\\\").replace('"', '\\"').replace("&", "&amp;")


def _caption_attributes(caption: str) -> str:
    wrapped = textwrap.fill(f"“{caption.strip()}”", CAPTION_CHARACTERS_PER_LINE)
    return (
        f'label="{_escaped(wrapped)}", labelloc=b, fontname="DejaVu Sans", fontsize=30, '
        'fontcolor="#4a3a28", '
    )


def dot_source(concept_map: dict, stage: int, caption: str = "") -> str:
    """Build the DOT for one stage. Every stage has the same graph, only its styles change."""
    # size fits the graph to the frame, and viewport makes the image exactly the frame.
    lines = [
        "digraph {",
        f"graph [{_caption_attributes(caption) if caption.strip() else ''}"
        f'size="{WIDTH / POINTS_PER_INCH:.4f},{HEIGHT / POINTS_PER_INCH:.4f}!", '
        f'ratio=fill, dpi={POINTS_PER_INCH}, viewport="{WIDTH},{HEIGHT}", bgcolor="#fbf3e4"];',
        'node [shape=box, style="rounded,filled", fillcolor="#e9a15b", fontname="DejaVu Sans", '
        "fontsize=32, margin=0.2];",
    ]
    names: dict[str, str] = {}
    stages: dict[str, int] = {}
    for index, node in enumerate(concept_map["nodes"]):
        if node["id"] in names:
            raise MapError(f"The map has a duplicate node id {node['id']!r}")
        names[node["id"]] = f"n{index}"
        stages[node["id"]] = node["stage"]
        style = "" if node["stage"] <= stage else ", style=invis"
        lines.append(f'n{index} [label="{_escaped(node["label"])}"{style}];')
    for edge in concept_map["edges"]:
        for end in (edge["source"], edge["target"]):
            if end not in names:
                raise MapError(f"An edge names the unknown node {end!r}")
        revealed = max(stages[edge["source"]], stages[edge["target"]]) <= stage
        style = "" if revealed else " [style=invis]"
        lines.append(f"{names[edge['source']]} -> {names[edge['target']]}{style};")
    lines.append("}")
    return "\n".join(lines)


def render_stages(concept_map: dict, directory: Path, caption: str = "") -> list[Path]:
    """Write one PNG per distinct stage value, and return them in stage order."""
    jsonschema.validate(concept_map, CONCEPT_MAP_SCHEMA)
    images = []
    for stage in sorted({node["stage"] for node in concept_map["nodes"]}):
        source = dot_source(concept_map, stage, caption)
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
