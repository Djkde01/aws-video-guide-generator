import json
import re
import struct
import subprocess
import xml.etree.ElementTree as ElementTree

import jsonschema
import pytest

from video_guide.maps import (
    CARD_ACCENT,
    CELL_BACKGROUND,
    HEIGHT,
    TABLE_CHARACTERS_PER_LINE,
    TEXT_COLOR,
    WIDTH,
    MapError,
    card_source,
    dot_source,
    map_layout,
    render_card,
    render_highlights,
    render_stages,
    stages_of,
    visual_problem,
)

SVG = "{http://www.w3.org/2000/svg}"


def graph(concept_map: dict) -> dict:
    return {"kind": "graph", **concept_map, "columns": [], "rows": []}


# Real model output, copied because tmp/ is not in the repository.
PRODUCT_MAP = graph(
    {
        "nodes": [
            {"id": "doc", "label": "Documento (≤50 págs)", "stage": 1, "anchor": ""},
            {"id": "videos", "label": "1-5 videos", "stage": 1, "anchor": ""},
            {"id": "minutos", "label": "3-10 min", "stage": 2, "anchor": ""},
            {"id": "costo", "label": "<1 USD/5 min", "stage": 3, "anchor": ""},
            {"id": "formato", "label": "Narrado + imágenes", "stage": 2, "anchor": ""},
        ],
        "edges": [
            {"source": "doc", "target": "videos"},
            {"source": "videos", "target": "minutos"},
            {"source": "videos", "target": "formato"},
            {"source": "minutos", "target": "costo"},
        ],
    }
)
CYCLE_MAP = graph(
    {
        "nodes": [
            {"id": "video", "label": "Video (1-5)", "stage": 1, "anchor": ""},
            {"id": "ciclo", "label": "Ciclo (4 pasos)", "stage": 1, "anchor": ""},
            {"id": "anécdota", "label": "Anécdota", "stage": 2, "anchor": ""},
            {"id": "concepto", "label": "Concepto", "stage": 2, "anchor": ""},
            {"id": "conexión", "label": "Conexión", "stage": 3, "anchor": ""},
            {"id": "expansión", "label": "Expansión", "stage": 4, "anchor": ""},
        ],
        "edges": [
            {"source": "video", "target": "ciclo"},
            {"source": "ciclo", "target": "anécdota"},
            {"source": "ciclo", "target": "concepto"},
            {"source": "ciclo", "target": "conexión"},
            {"source": "ciclo", "target": "expansión"},
        ],
    }
)
FLOW_MAP = graph(
    {
        "nodes": [
            {"id": "flujo", "label": "Flujo de trabajo", "stage": 1, "anchor": ""},
            {"id": "pasos", "label": "Pasos clave", "stage": 1, "anchor": ""},
            {"id": "imágenes", "label": "Imágenes (Bedrock)", "stage": 2, "anchor": ""},
            {"id": "voz", "label": "Voz (Polly)", "stage": 2, "anchor": ""},
            {"id": "mapas", "label": "Mapas (Graphviz)", "stage": 3, "anchor": ""},
            {"id": "orquestación", "label": "Step Functions", "stage": 4, "anchor": ""},
        ],
        "edges": [
            {"source": "flujo", "target": "pasos"},
            {"source": "pasos", "target": "imágenes"},
            {"source": "pasos", "target": "voz"},
            {"source": "pasos", "target": "mapas"},
            {"source": "pasos", "target": "orquestación"},
            {"source": "orquestación", "target": "imágenes"},
            {"source": "orquestación", "target": "voz"},
            {"source": "orquestación", "target": "mapas"},
        ],
    }
)
SINGLE_NODE = graph(
    {"nodes": [{"id": "a", "label": "Solo", "stage": 1, "anchor": ""}], "edges": []}
)
LARGE_MAP = graph(
    {
        "nodes": [
            {"id": f"id{i}", "label": f"Etiqueta larga {i}", "stage": 1, "anchor": ""}
            for i in range(40)
        ],
        "edges": [{"source": f"id{i // 3}", "target": f"id{i}"} for i in range(1, 40)],
    }
)


def graphviz(source: str, output_format: str) -> str:
    return subprocess.run(
        ["dot", f"-T{output_format}"],
        input=source.encode("utf-8"),
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8")


def layout(concept_map: dict, stage: int) -> dict:
    return json.loads(graphviz(dot_source(concept_map, stage), "json0"))


def drawn_scale(root: ElementTree.Element) -> float:
    """The smallest scale the SVG can mean, because it rounds its own to two decimals."""
    transform = root.find(f"{SVG}g").attrib["transform"]
    return float(re.search(r"scale\(([\d.]+)", transform)[1]) - 0.005


def drawn_text(concept_map: dict, stage: int) -> list[str]:
    """Text as Graphviz draws it, after resolving its own label escapes."""
    root = ElementTree.fromstring(graphviz(dot_source(concept_map, stage), "svg"))
    return [element.text for element in root.iter(f"{SVG}text")]


def png_size(path) -> tuple[int, int]:
    return struct.unpack(">II", path.read_bytes()[16:24])


def two_nodes(label: str) -> dict:
    return graph(
        {
            "nodes": [
                {"id": "a", "label": label, "stage": 1, "anchor": ""},
                {"id": "b", "label": "Otro", "stage": 1, "anchor": ""},
            ],
            "edges": [{"source": "a", "target": "b"}],
        }
    )


@pytest.mark.parametrize("concept_map", [PRODUCT_MAP, CYCLE_MAP, FLOW_MAP])
def test_stable_node_positions_across_stages(concept_map):
    stages = sorted({node["stage"] for node in concept_map["nodes"]})
    positions = [
        {node["label"]: node["pos"] for node in layout(concept_map, stage)["objects"]}
        for stage in stages
    ]
    assert len(positions[0]) == len(concept_map["nodes"])
    assert all(stage_positions == positions[0] for stage_positions in positions)


@pytest.mark.parametrize("concept_map", [SINGLE_NODE, PRODUCT_MAP, FLOW_MAP, LARGE_MAP])
def test_stable_output_is_1920_by_1080(concept_map, tmp_path):
    images = render_stages(concept_map, tmp_path)
    assert images
    assert {png_size(image) for image in images} == {(1920, 1080)}


@pytest.mark.parametrize("concept_map", [SINGLE_NODE, PRODUCT_MAP, LARGE_MAP])
def test_every_node_fits_inside_the_frame(concept_map):
    root = ElementTree.fromstring(graphviz(dot_source(concept_map, 1), "svg"))
    _, _, width, height = (float(value) for value in root.attrib["viewBox"].split())
    group = root.find(f"{SVG}g")
    scale = drawn_scale(root)
    x_shift, y_shift = re.search(r"translate\((\S+) (\S+)\)", group.attrib["transform"]).groups()
    drawn = [node for node in group if node.attrib.get("class") == "node"]
    assert drawn
    for node in drawn:
        for pair in node.find(f"{SVG}path").attrib["d"].replace("M", "").split("C"):
            for point in pair.split():
                x, y = (float(value) for value in point.split(","))
                assert 0 <= (x + float(x_shift)) * scale <= width
                assert 0 <= (y + float(y_shift)) * scale <= height


@pytest.mark.parametrize("concept_map", [PRODUCT_MAP, CYCLE_MAP, FLOW_MAP])
def test_labels_are_large_enough_to_read_in_a_1080p_frame(concept_map):
    root = ElementTree.fromstring(graphviz(dot_source(concept_map, 99), "svg"))
    sizes = [
        float(text.attrib["font-size"]) * drawn_scale(root) for text in root.iter(f"{SVG}text")
    ]

    assert sizes
    assert min(sizes) >= 28


@pytest.mark.parametrize("concept_map", [PRODUCT_MAP, CYCLE_MAP, FLOW_MAP])
def test_a_map_of_realistic_size_leaves_the_frame_border_clear(concept_map, tmp_path):
    assert_border_clear(concept_map, tmp_path)


def test_a_table_and_steps_leave_the_frame_border_clear(tmp_path):
    for visual in (EVIDENCE_TABLE, STEPS):
        assert_border_clear(visual, tmp_path, margin=24)


def assert_border_clear(concept_map, tmp_path, margin=1):
    last = render_stages(concept_map, tmp_path)[-1]
    pixels = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(last)]
        + ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True,
        capture_output=True,
    ).stdout
    background = pixels[:3]
    border = [
        pixels[(y * WIDTH + x) * 3 : (y * WIDTH + x) * 3 + 3]
        for y in range(HEIGHT)
        for x in range(WIDTH)
        if min(x, WIDTH - 1 - x) < margin or min(y, HEIGHT - 1 - y) < margin
    ]

    assert set(border) == {background}


def test_escaped_hostile_label_cannot_change_the_graph():
    hostile = 'x"]; injected [label="owned"]; n0 -> injected; n1 [label="y'
    graph = layout(two_nodes(hostile), 1)
    assert len(graph["objects"]) == 2
    assert len(graph["edges"]) == 1
    assert {node["name"] for node in graph["objects"]} == {"n0", "n1"}


@pytest.mark.parametrize(
    "label",
    [
        'comillas " dentro',
        "barra final \\",
        "\\N y \\G no se expanden",
        "\\n no parte la línea",
        "&amp; &lt;b&gt; &#65;",
        "<b>no es html</b>",
        "<1 USD/5 min",
        "Documento (≤50 págs)",
        "Anécdota, conexión y expansión",
    ],
)
def test_escaped_label_is_drawn_as_literal_text(label):
    assert drawn_text(two_nodes(label), 1) == [label, "Otro"]


def test_real_newline_in_a_label_breaks_the_line():
    assert drawn_text(two_nodes("una\ndos"), 1) == ["una", "dos", "Otro"]


def test_ids_never_reach_the_dot_source():
    hostile_id = 'a"; injected; "'
    concept_map = graph(
        {
            "nodes": [
                {"id": hostile_id, "label": "Uno", "stage": 1, "anchor": ""},
                *CYCLE_MAP["nodes"],
            ],
            "edges": [{"source": hostile_id, "target": "anécdota"}],
        }
    )
    source = dot_source(concept_map, 4)
    assert "injected" not in source
    assert "anécdota" not in source
    assert [node["name"] for node in layout(concept_map, 4)["objects"]] == [
        f"n{index}" for index in range(7)
    ]


def test_each_stage_draws_only_the_nodes_revealed_so_far():
    assert sorted(drawn_text(CYCLE_MAP, 1)) == ["Ciclo (4 pasos)", "Video (1-5)"]
    assert sorted(drawn_text(CYCLE_MAP, 2)) == [
        "Anécdota",
        "Ciclo (4 pasos)",
        "Concepto",
        "Video (1-5)",
    ]
    assert len(drawn_text(CYCLE_MAP, 4)) == 6


def test_edge_is_shown_only_once_both_nodes_are_revealed():
    concept_map = graph(
        {
            "nodes": [
                {"id": "early", "label": "Temprano", "stage": 1, "anchor": ""},
                {"id": "late", "label": "Tardío", "stage": 2, "anchor": ""},
            ],
            # The source appears after the target, so checking one end is not enough.
            "edges": [{"source": "late", "target": "early"}],
        }
    )
    assert layout(concept_map, 1)["edges"][0]["style"] == "invis"
    assert "style" not in layout(concept_map, 2)["edges"][0]


def test_one_image_per_distinct_stage_in_ascending_order(tmp_path):
    concept_map = graph(
        {
            "nodes": [
                {"id": "c", "label": "Tres", "stage": 7, "anchor": ""},
                {"id": "a", "label": "Uno", "stage": 1, "anchor": ""},
                {"id": "b", "label": "Dos", "stage": 3, "anchor": ""},
                {"id": "d", "label": "Otro tres", "stage": 3, "anchor": ""},
            ],
            "edges": [],
        }
    )
    images = render_stages(concept_map, tmp_path)
    names = ["stage-0.png", "stage-1.png", "stage-3.png", "stage-7.png"]
    assert [image.name for image in images] == names
    assert all(image.read_bytes().startswith(b"\x89PNG") for image in images)
    assert len({image.read_bytes() for image in images}) == 4


def test_nodes_and_background_have_color():
    graph = layout(PRODUCT_MAP, 3)
    assert graph["bgcolor"].startswith("#")
    assert all(node["fillcolor"].startswith("#") for node in graph["objects"])


@pytest.mark.parametrize("end", ["source", "target"])
def test_edge_naming_an_unknown_node_raises(end, tmp_path):
    concept_map = two_nodes("Uno")
    concept_map["edges"][0][end] = "fantasma"
    with pytest.raises(MapError, match="fantasma"):
        render_stages(concept_map, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_duplicate_node_id_raises(tmp_path):
    concept_map = two_nodes("Uno")
    concept_map["nodes"][1]["id"] = "a"
    with pytest.raises(MapError, match="duplicate.*'a'"):
        render_stages(concept_map, tmp_path)


@pytest.mark.parametrize("label", ["", "   ", "nul\x00byte", "escape\x1b[0m", "\ud800"])
def test_label_that_cannot_be_drawn_raises(label, tmp_path):
    with pytest.raises(MapError, match="label"):
        render_stages(two_nodes(label), tmp_path)


def test_graphviz_failure_raises_with_its_reason(tmp_path):
    # Graphviz cannot parse a quoted string this long.
    with pytest.raises(MapError, match="syntax error"):
        render_stages(two_nodes("x" * 40_000), tmp_path)


def test_map_outside_the_schema_raises(tmp_path):
    with pytest.raises(jsonschema.ValidationError):
        render_stages({"nodes": [], "edges": []}, tmp_path)


def test_a_caption_sits_below_the_map_on_every_stage():
    caption = "Tests come first in this guide"

    for stage in (1, 2, 3):
        source = dot_source(PRODUCT_MAP, stage, caption)

        assert f'label="“{caption}”"' in source
        assert "labelloc=b" in source


def test_a_map_without_a_caption_has_no_graph_label():
    assert "labelloc" not in dot_source(PRODUCT_MAP, 1)


def test_a_long_caption_wraps_so_it_fits_the_frame():
    source = dot_source(PRODUCT_MAP, 1, "word " * 40)

    label = re.search(r'label="(“[^"]*”)"', source)[1]
    assert max(len(line) for line in label.split("\n")) <= 80
    assert label.count("\n") >= 2


@pytest.mark.parametrize("hostile", ['end" shape=box; x [label="y', "a\\Nb", "a&amp;b"])
def test_a_caption_cannot_break_out_of_its_label(hostile):
    source = dot_source(PRODUCT_MAP, 1, hostile)

    assert source.count("labelloc=b") == 1
    subprocess.run(["dot", "-Tsvg"], input=source.encode(), check=True, capture_output=True)


def test_a_stage_with_a_caption_is_still_exactly_the_frame(tmp_path):
    [image, *_] = render_stages(PRODUCT_MAP, tmp_path, "word " * 40)

    width, height = struct.unpack(">II", image.read_bytes()[16:24])
    assert (width, height) == (WIDTH, HEIGHT)


TABLE = {
    "kind": "table",
    "nodes": [],
    "edges": [],
    "columns": ["Etapa", "Quién decide", "Evidencia"],
    "rows": [
        {"cells": ["Plan", "Dueño", "Contrato aprobado"], "stage": 1, "anchor": ""},
        {"cells": ["Tarea", "Gate", "Prueba y video"], "stage": 2, "anchor": ""},
        {"cells": ["Commit", "RDD", "Revisión acotada"], "stage": 2, "anchor": ""},
        {"cells": ["Cierre", "Dueño", "Firma"], "stage": 3, "anchor": ""},
    ],
}
STEPS = {
    "kind": "steps",
    "nodes": [
        {"id": "a", "label": "Entrevista", "stage": 1, "anchor": ""},
        {"id": "b", "label": "Plan", "stage": 1, "anchor": ""},
        {"id": "c", "label": "Prueba que falla", "stage": 2, "anchor": ""},
        {"id": "d", "label": "Gate", "stage": 3, "anchor": ""},
        {"id": "e", "label": "Commit", "stage": 3, "anchor": ""},
    ],
    "edges": [],
    "columns": [],
    "rows": [],
}


def drawn_cells(visual: dict, stage: int) -> list[tuple[str, str, str, str | None]]:
    """Each text Graphviz draws, with its place and its color."""
    root = ElementTree.fromstring(graphviz(dot_source(visual, stage), "svg"))
    return [
        (text.text, text.attrib["x"], text.attrib["y"], text.attrib.get("fill"))
        for text in root.iter(f"{SVG}text")
    ]


def one_row_table(cell: str) -> dict:
    return {**TABLE, "rows": [{"cells": [cell, "Otro", "Más"], "stage": 1, "anchor": ""}]}


def test_table_keeps_every_cell_in_place_across_stages():
    places = [[cell[:3] for cell in drawn_cells(TABLE, stage)] for stage in (1, 2, 3)]

    assert len(places[0]) == 3 + 4 * 3
    assert places[0] == places[1] == places[2]


def test_table_shows_its_header_and_only_the_rows_revealed_so_far():
    def shown(stage):
        return [text for text, _, _, fill in drawn_cells(TABLE, stage) if fill != CELL_BACKGROUND]

    assert shown(1) == ["Etapa", "Quién decide", "Evidencia", "Plan", "Dueño", "Contrato aprobado"]
    assert shown(2)[6:] == ["Tarea", "Gate", "Prueba y video", "Commit", "RDD", "Revisión acotada"]
    assert len(shown(3)) == 15


def test_table_renders_one_full_frame_per_row_stage(tmp_path):
    images = render_stages(TABLE, tmp_path, "Tests come first in this guide")

    names = ["stage-0.png", "stage-1.png", "stage-2.png", "stage-3.png"]
    assert [image.name for image in images] == names
    assert {png_size(image) for image in images} == {(WIDTH, HEIGHT)}
    assert len({image.read_bytes() for image in images}) == 4


@pytest.mark.parametrize(
    "cell",
    [
        "<b>no es html</b>",
        "</td></tr><tr><td>owned",
        "&amp; &lt;b&gt; &#65;",
        'comillas " dentro',
        "\\N y \\G no se expanden",
        "barra final \\",
        "<1 USD/5 min",
    ],
)
def test_table_cell_with_markup_is_drawn_as_text(cell):
    assert [text for text, *_ in drawn_cells(one_row_table(cell), 1)] == [
        *TABLE["columns"],
        cell,
        "Otro",
        "Más",
    ]


def test_table_header_with_markup_is_drawn_as_text():
    table = {**TABLE, "columns": ["<i>a</i>", "b & c", "</table>"]}

    assert [text for text, *_ in drawn_cells(table, 1)][:3] == ["<i>a</i>", "b & c", "</table>"]


def test_table_cell_with_a_newline_breaks_the_line():
    assert [text for text, *_ in drawn_cells(one_row_table("una\ndos"), 1)][3:5] == ["una", "dos"]


@pytest.mark.parametrize("cell", ["", "nul\x00byte", "escape\x1b[0m"])
def test_table_cell_that_cannot_be_drawn_raises(cell, tmp_path):
    with pytest.raises(MapError, match="label"):
        render_stages(one_row_table(cell), tmp_path)


def test_steps_are_numbered_in_list_order_and_joined_one_after_another():
    graph = layout(STEPS, 3)

    assert drawn_text(STEPS, 3) == [
        "1", "Entrevista", "2", "Plan", "3", "Prueba que falla", "4", "Gate", "5", "Commit",
    ]  # fmt: skip
    assert [(edge["tail"], edge["head"]) for edge in graph["edges"]] == [
        (0, 1),
        (1, 2),
        (2, 3),
        (3, 4),
    ]


def test_steps_keep_their_positions_across_stages():
    positions = [
        {node["name"]: node["pos"] for node in layout(STEPS, stage)["objects"]}
        for stage in (1, 2, 3)
    ]

    assert len(positions[0]) == 5
    assert positions[0] == positions[1] == positions[2]


def test_steps_show_only_the_steps_revealed_so_far():
    assert drawn_text(STEPS, 1) == ["1", "Entrevista", "2", "Plan"]
    assert drawn_text(STEPS, 2)[-2:] == ["3", "Prueba que falla"]


def test_six_steps_with_long_labels_stay_large_enough_to_read():
    long_labels = [f"Paso con una etiqueta bastante larga {index}" for index in range(6)]
    steps = {
        **STEPS,
        "nodes": [
            {"id": str(index), "label": label, "stage": 1, "anchor": ""}
            for index, label in enumerate(long_labels)
        ],
    }
    root = ElementTree.fromstring(graphviz(dot_source(steps, 1), "svg"))
    sizes = [
        float(text.attrib["font-size"]) * drawn_scale(root) for text in root.iter(f"{SVG}text")
    ]

    assert min(sizes) >= 28


def test_steps_render_one_full_frame_per_stage(tmp_path):
    images = render_stages(STEPS, tmp_path)

    assert {png_size(image) for image in images} == {(WIDTH, HEIGHT)}
    assert len(images) == 4


def test_steps_out_of_stage_order_are_rejected(tmp_path):
    steps = {
        **STEPS,
        "nodes": [{**STEPS["nodes"][0], "stage": 2, "anchor": ""}, *STEPS["nodes"][1:]],
    }

    assert "order" in visual_problem(steps)
    with pytest.raises(MapError, match="order"):
        render_stages(steps, tmp_path)


@pytest.mark.parametrize(
    "visual, stages",
    [(TABLE, [1, 2, 3]), (STEPS, [1, 2, 3]), (CYCLE_MAP, [1, 2, 3, 4])],
)
def test_stages_come_from_rows_in_a_table_and_from_nodes_otherwise(visual, stages):
    assert stages_of(visual) == stages


# Real model output from 2026-11-05: four columns and six rows of long cells.
EVIDENCE_TABLE = {
    "kind": "table",
    "nodes": [],
    "edges": [],
    "columns": ["Tipo de evidencia", "Generada por", "Clase de confianza", "Dónde se guarda"],
    "rows": [
        {
            "cells": [
                "Resultados de pruebas unitarias, lint y tipos",
                "DWP gate runner",
                "Observada",
                "Ruta de evidencia del gate",
            ],
            "stage": 1,
            "anchor": "",
        },
        {
            "cells": [
                "Resultado de pruebas end-to-end",
                "DWP gate runner ejecutando Playwright",
                "Observada",
                "Ruta de evidencia del gate",
            ],
            "stage": 2,
            "anchor": "",
        },
        {
            "cells": [
                "Video, traza y captura de pantalla",
                "Playwright, verificado por el script del gate",
                "Artefacto detrás del gate",
                "Resultados de análisis del plan, por criterio",
            ],
            "stage": 3,
            "anchor": "",
        },
        {
            "cells": [
                "Juicio del dueño sobre un video",
                "Firma del DWP",
                "Afirmada",
                "Diario, citando el archivo y su resumen",
            ],
            "stage": 4,
            "anchor": "",
        },
        {
            "cells": [
                "Resultado de RDD",
                "Copiado en el plan por el agente",
                "Solo nota",
                "Resultados de análisis del plan",
            ],
            "stage": 5,
            "anchor": "",
        },
        {
            "cells": [
                "Hallazgos de la Revisión Final",
                "AI Diff Reviewer",
                "Registrada en la Revisión Final",
                "Resultados de análisis del plan",
            ],
            "stage": 6,
            "anchor": "",
        },
    ],
}


def drawn_sizes(visual: dict) -> list[float]:
    root = ElementTree.fromstring(graphviz(dot_source(visual, 99), "svg"))
    return [float(text.attrib["font-size"]) * drawn_scale(root) for text in root.iter(f"{SVG}text")]


def test_table_of_long_cells_stays_large_enough_to_read():
    assert min(drawn_sizes(EVIDENCE_TABLE)) >= 28


def test_table_breaks_a_long_cell_into_lines():
    texts = [text for text, *_ in drawn_cells(EVIDENCE_TABLE, 1)]

    assert "Resultados de pruebas unitarias, lint y tipos" not in texts
    assert max(len(text) for text in texts) <= TABLE_CHARACTERS_PER_LINE


@pytest.mark.parametrize(
    "change, problem",
    [
        ({"columns": ["a", "b", "c", "d", "e"]}, "columns"),
        ({"rows": [{"cells": ["a", "b", "c"], "stage": 1, "anchor": ""}] * 7}, "rows"),
    ],
)
def test_table_too_large_for_the_frame_is_rejected(change, problem):
    table = {**TABLE, **change}
    if "columns" in change:
        table["rows"] = [{"cells": ["x"] * 5, "stage": 1, "anchor": ""}]

    assert problem in visual_problem(table)


def test_steps_beyond_six_are_rejected():
    steps = {
        **STEPS,
        "nodes": [
            {"id": str(index), "label": "Paso", "stage": 1, "anchor": ""} for index in range(7)
        ],
    }

    assert "6" in visual_problem(steps)


def rgba(path) -> bytes:
    return subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-",
        ],
        check=True,
        capture_output=True,
    ).stdout


def card(template, **fields):
    """A card with every field the schema requires, and only these filled."""
    empty = {"title": "", "subtitle": "", "text": "", "source": ""}
    return {"template": template, **empty, "bullets": [], "sections": [], "numbers": [], **fields}


HIERARCHY = card(
    "hierarchy",
    title="Tres dudas antes de empezar",
    subtitle="Lo que Ana pregunta",
    text="Cada duda se resuelve antes de escribir una sola línea de código.",
    bullets=["Quién decide", "Cuándo termina", "Cómo se prueba"],
)
SECTIONS = card(
    "sections",
    title="Las partes del plan",
    sections=[
        {"heading": "Contrato", "text": "Dice qué se entrega y cómo se prueba."},
        {"heading": "Tareas", "text": "Cada una cierra con su evidencia."},
        {"heading": "Cierre", "text": "El dueño firma."},
    ],
)
NUMBER = card("number", numbers=[{"value": "50", "label": "páginas por documento"}])
COMPARISON = card(
    "comparison",
    numbers=[{"value": "50", "label": "páginas"}, {"value": "5", "label": "videos"}],
)
QUOTE = card("quote", text="Tests come first in this guide", source="La guía del equipo")
STATEMENT = card("statement", text="Una sola idea fuerte que cabe en la pantalla")
CARDS = [STATEMENT, HIERARCHY, SECTIONS, NUMBER, COMPARISON, QUOTE]
LAST_STEP = {"hierarchy": 3, "sections": 2, "comparison": 1}


def last_step(shown: dict) -> int:
    return LAST_STEP.get(shown["template"], 0)


def card_texts(shown: dict, step: int) -> list[ElementTree.Element]:
    root = ElementTree.fromstring(graphviz(card_source(shown, step), "svg"))
    return list(root.iter(f"{SVG}text"))


def visible(shown: dict, step: int) -> str:
    """The text drawn in a visible color, joined. SVG drops the alpha of hidden parts."""
    colors = {TEXT_COLOR, CARD_ACCENT}
    texts = card_texts(shown, step)
    return " ".join(t.text for t in texts if t.attrib.get("fill", "").lower() in colors)


def sizes_by_text(shown: dict) -> dict[str, float]:
    return {t.text: float(t.attrib["font-size"]) for t in card_texts(shown, last_step(shown))}


@pytest.mark.parametrize("shown", CARDS, ids=lambda c: c["template"])
def test_templates_each_card_fills_a_full_frame_on_an_opaque_background(shown, tmp_path):
    image = render_card(shown, last_step(shown), tmp_path / "card.png")

    assert png_size(image) == (WIDTH, HEIGHT)
    # The card is its own screen, never drawn over an illustration, and has no border.
    pixels = rgba(image)
    assert pixels[:4] == bytes([0xFB, 0xF3, 0xE4, 0xFF])
    assert pixels[-4:] == bytes([0xFB, 0xF3, 0xE4, 0xFF])


@pytest.mark.parametrize("shown", CARDS, ids=lambda c: c["template"])
def test_templates_every_card_is_drawn_in_the_projection_font_at_44_points_or_more(shown):
    texts = card_texts(shown, last_step(shown))

    assert texts
    assert {t.attrib["font-family"] for t in texts} == {"Atkinson Hyperlegible"}
    assert min(float(t.attrib["font-size"]) for t in texts) >= 44


def test_templates_concept_maps_use_the_same_font():
    root = ElementTree.fromstring(graphviz(dot_source(PRODUCT_MAP, 3, "Una cita"), "svg"))

    assert {t.attrib["font-family"] for t in root.iter(f"{SVG}text")} == {"Atkinson Hyperlegible"}


def test_templates_a_hierarchy_runs_from_a_large_title_to_smaller_text():
    sizes = sizes_by_text(HIERARCHY)

    title = sizes["Tres dudas antes de empezar"]
    subtitle = sizes["Lo que Ana pregunta"]
    assert title > subtitle > sizes["• Quién decide"] >= 44
    assert subtitle > max(size for text, size in sizes.items() if text.startswith("Cada duda"))


def test_templates_a_hierarchy_shows_its_title_first_then_one_bullet_at_a_time():
    assert [visible(HIERARCHY, step) for step in range(4)] == [
        "Tres dudas antes de empezar Lo que Ana pregunta Cada duda se resuelve antes de "
        "escribir una sola línea de código.",
        *[
            "Tres dudas antes de empezar Lo que Ana pregunta Cada duda se resuelve antes de "
            "escribir una sola línea de código. "
            + " ".join(f"• {bullet}" for bullet in HIERARCHY["bullets"][:count])
            for count in range(1, 4)
        ],
    ]


def test_templates_sections_show_one_more_section_at_each_step():
    shown = [visible(SECTIONS, step) for step in range(3)]

    assert shown[0] == "Las partes del plan Contrato Dice qué se entrega y cómo se prueba."
    assert shown[1] == shown[0] + " Tareas Cada una cierra con su evidencia."
    assert shown[2] == shown[1] + " Cierre El dueño firma."


def test_templates_a_comparison_shows_its_first_number_then_the_second():
    assert visible(COMPARISON, 0) == "50 páginas"
    # Values share a row, and labels the row below, so both numbers line up.
    assert visible(COMPARISON, 1) == "50 5 páginas videos"


def positions(shown: dict, step: int) -> dict:
    return {t.text: (t.attrib["x"], t.attrib["y"]) for t in card_texts(shown, step)}


@pytest.mark.parametrize("shown", [HIERARCHY, SECTIONS, COMPARISON], ids=lambda c: c["template"])
def test_templates_parts_keep_their_place_as_more_appear(shown):
    assert positions(shown, 0) == positions(shown, last_step(shown))


def test_templates_a_number_is_the_largest_text_on_its_card():
    sizes = sizes_by_text(NUMBER)

    assert sizes["50"] == max(sizes.values())
    assert sizes["50"] >= 2 * sizes["páginas por documento"]


def ink_center(path) -> tuple[float, float]:
    """The middle of the box around every dark pixel."""
    pixels = rgba(path)
    dark = [
        index // 4
        for index in range(0, len(pixels), 4)
        if sum(pixels[index : index + 3]) < 450 and pixels[index + 3] > 200
    ]
    xs = [pixel % WIDTH for pixel in dark]
    ys = [pixel // WIDTH for pixel in dark]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


@pytest.mark.parametrize("shown", [STATEMENT, NUMBER, QUOTE], ids=lambda c: c["template"])
def test_templates_statements_numbers_and_quotes_are_centered_on_the_frame(shown, tmp_path):
    x, y = ink_center(render_card(shown, 0, tmp_path / "card.png"))

    assert x == pytest.approx(WIDTH / 2, abs=WIDTH * 0.03)
    assert y == pytest.approx(HEIGHT / 2, abs=HEIGHT * 0.05)


def test_templates_a_quote_has_its_source_smaller_below_it():
    texts = card_texts(QUOTE, 0)
    quote = next(t for t in texts if "Tests come first" in t.text)
    source = next(t for t in texts if "La guía del equipo" in t.text)

    assert float(source.attrib["y"]) > float(quote.attrib["y"])
    assert float(source.attrib["font-size"]) < float(quote.attrib["font-size"])
    assert visible(QUOTE, 0) == "“Tests come first in this guide” — La guía del equipo"


@pytest.mark.parametrize("shown", [HIERARCHY, SECTIONS], ids=lambda c: c["template"])
def test_templates_hierarchies_and_sections_are_centered_on_the_frame(shown, tmp_path):
    x, y = ink_center(render_card(shown, last_step(shown), tmp_path / "card.png"))

    assert x == pytest.approx(WIDTH / 2, abs=WIDTH * 0.03)
    assert y == pytest.approx(HEIGHT / 2, abs=HEIGHT * 0.05)


@pytest.mark.parametrize("shown", [HIERARCHY, SECTIONS], ids=lambda c: c["template"])
def test_templates_hierarchies_and_sections_read_from_one_left_edge(shown):
    # SVG text starts at its x, so lines aligned to the left of their block share it.
    lefts = {round(float(t.attrib["x"])) for t in card_texts(shown, last_step(shown))}

    assert len(lefts) == 1


@pytest.mark.parametrize("shown", [HIERARCHY, SECTIONS], ids=lambda c: c["template"])
def test_templates_hierarchies_and_sections_are_large_enough_to_read_at_a_glance(shown):
    sizes = sorted(set(sizes_by_text(shown).values()), reverse=True)

    assert sizes[0] >= 110
    assert sizes[1] >= 72
    assert sizes[-1] >= 60


def test_templates_a_long_statement_wraps_into_several_lines():
    long = card("statement", text="Antes de la próxima sesión, escribí los criterios de tu tarea.")

    assert len(card_texts(long, 0)) > 1
    assert visible(long, 0) == long["text"]


@pytest.mark.parametrize(
    "text", ['<b>x</b> & "y"', "</td></tr></table>", "a \\N b", "termina en \\"]
)
def test_templates_card_text_is_drawn_as_text_never_as_markup(text, tmp_path):
    shown = card("hierarchy", title=text, bullets=[text])

    assert render_card(shown, 1, tmp_path / "card.png")
    assert visible(shown, 1).split() == f"{text} • {text}".split()


@pytest.mark.parametrize("text", ["", "   ", "nul\x00"])
def test_templates_a_card_with_text_that_cannot_be_drawn_raises(text, tmp_path):
    with pytest.raises(MapError, match="label"):
        render_card(card("statement", text=text), 0, tmp_path / "card.png")


@pytest.mark.parametrize("visual", [TABLE, STEPS, PRODUCT_MAP])
def test_highlight_marks_one_part_at_a_time_on_the_full_visual(visual, tmp_path):
    (tmp_path / "stages").mkdir()
    (tmp_path / "highlights").mkdir()
    full = render_stages(visual, tmp_path / "stages")[-1]
    images = render_highlights(visual, tmp_path / "highlights")

    parts = visual["rows"] if visual["kind"] == "table" else visual["nodes"]
    assert len(images) == len(parts)
    assert {png_size(image) for image in images} == {png_size(full)}
    assert len({rgba(image) for image in [full, *images]}) == len(images) + 1


def test_highlight_keeps_every_node_in_place():
    stage = max(stages_of(STEPS))
    plain = {
        node["name"]: node["pos"]
        for node in json.loads(graphviz(dot_source(STEPS, stage), "json0"))["objects"]
    }
    marked = json.loads(graphviz(dot_source(STEPS, stage, highlight=1), "json0"))["objects"]

    assert {node["name"]: node["pos"] for node in marked} == plain


CHAIN_MAP = graph(
    {
        "nodes": [
            {"id": f"n{index}", "label": label, "stage": index + 1, "anchor": ""}
            for index, label in enumerate(
                [
                    "Competencia de planes",
                    "Costo de revisiones",
                    "Herramientas cambiantes",
                    "Validación de videos",
                    "Evidencia humana",
                ]
            )
        ],
        "edges": [{"source": f"n{index}", "target": f"n{index + 1}"} for index in range(4)],
    }
)


def ink_box(path) -> tuple[int, int]:
    """The width and height of the box around every dark pixel."""
    pixels = rgba(path)
    dark = [
        index // 4
        for index in range(0, len(pixels), 4)
        if sum(pixels[index : index + 3]) < 450 and pixels[index + 3] > 200
    ]
    xs = [pixel % WIDTH for pixel in dark]
    ys = [pixel // WIDTH for pixel in dark]
    return max(xs) - min(xs), max(ys) - min(ys)


def test_a_long_chain_map_runs_across_the_frame_and_grows_to_fill_it(tmp_path):
    # In demo-run-11 a 5-node chain stood in a thin column, its labels too small to read.
    last = render_stages(CHAIN_MAP, tmp_path)[-1]

    width, height = ink_box(last)

    assert width > WIDTH * 0.75
    assert height < HEIGHT * 0.5


WIDE_MAP = graph(
    {
        "nodes": [{"id": "root", "label": "Plan", "stage": 1, "anchor": ""}]
        + [
            {"id": f"leaf{index}", "label": f"Parte {index}", "stage": 2, "anchor": ""}
            for index in range(4)
        ],
        "edges": [{"source": "root", "target": f"leaf{index}"} for index in range(4)],
    }
)


def test_a_wide_map_keeps_its_ranks_top_to_bottom_spread_over_the_frame():
    source = dot_source(WIDE_MAP, 2)

    assert "rankdir=LR" not in source
    assert "ratio=fill" in source


def test_a_long_chain_map_wraps_its_labels_so_its_nodes_grow():
    source = dot_source(CHAIN_MAP, 5)

    assert 'label="Herramientas\\ncambiantes"' in source
    assert 'label="Evidencia humana"' in source


GRAPHS = [SINGLE_NODE, PRODUCT_MAP, CYCLE_MAP, FLOW_MAP, LARGE_MAP, CHAIN_MAP, WIDE_MAP]


@pytest.mark.parametrize("concept_map", GRAPHS)
def test_map_layout_places_every_node_and_edge_inside_the_frame(concept_map):
    laid = map_layout(concept_map, "Una cita corta del documento")

    assert len(laid["nodes"]) == len(concept_map["nodes"])
    for node in laid["nodes"]:
        assert 0 <= node["x"] - node["width"] / 2 < node["x"] + node["width"] / 2 <= WIDTH
        assert 0 <= node["y"] - node["height"] / 2 < node["y"] + node["height"] / 2 <= HEIGHT
    points = [point for edge in laid["edges"] for point in edge["path"] + edge["arrow"]]
    assert all(0 <= x <= WIDTH and 0 <= y <= HEIGHT for x, y in points)


@pytest.mark.parametrize("concept_map", [PRODUCT_MAP, CYCLE_MAP, FLOW_MAP, CHAIN_MAP, WIDE_MAP])
def test_map_layout_places_text_where_the_png_drew_it_and_never_under_28_px(concept_map):
    caption = "Una cita corta del documento"
    root = ElementTree.fromstring(graphviz(dot_source(concept_map, 99, caption), "svg"))
    transform = root.find(f"{SVG}g").attrib["transform"]
    scale, x_shift, y_shift = map(
        float, re.search(r"scale\((\S+) \S+\).*translate\((\S+) (\S+)\)", transform).groups()
    )
    drawn = [
        (text.text, (float(text.attrib["x"]) + x_shift) * scale,
         (float(text.attrib["y"]) + y_shift) * scale, float(text.attrib["font-size"]) * scale)
        for text in root.iter(f"{SVG}text")
    ]  # fmt: skip

    laid = map_layout(concept_map, caption)

    lines = laid["caption"] + [line for node in laid["nodes"] for line in node["lines"]]
    # The SVG draws its texts in an order of its own.
    lines.sort(key=lambda line: (line["text"], line["y"], line["x"]))
    drawn.sort()
    for line, (text, x, y, size) in zip(lines, drawn, strict=True):
        assert line["text"] == text
        assert line["x"] == pytest.approx(x, abs=1)
        assert line["y"] == pytest.approx(y, abs=1)
        assert line["size"] == pytest.approx(size, abs=0.05)
    assert min(line["size"] for line in lines) >= 28


def test_map_layout_keeps_each_label_line_inside_its_node():
    laid = map_layout(CHAIN_MAP)

    texts = [[line["text"] for line in node["lines"]] for node in laid["nodes"]]
    assert texts[2] == ["Herramientas", "cambiantes"]
    for node in laid["nodes"]:
        for line in node["lines"]:
            assert abs(line["x"] - node["x"]) < 1
            assert node["y"] - node["height"] / 2 < line["y"] < node["y"] + node["height"] / 2


def test_map_layout_joins_each_edge_from_its_source_to_its_target():
    laid = map_layout(PRODUCT_MAP)

    names = [node["id"] for node in PRODUCT_MAP["nodes"]]
    assert [(edge["source"], edge["target"]) for edge in laid["edges"]] == [
        (names.index(edge["source"]), names.index(edge["target"])) for edge in PRODUCT_MAP["edges"]
    ]

    def distance(point, node):
        return max(abs(point[0] - node["x"]) - node["width"] / 2,
                   abs(point[1] - node["y"]) - node["height"] / 2)  # fmt: skip

    for edge in laid["edges"]:
        source, target = laid["nodes"][edge["source"]], laid["nodes"][edge["target"]]
        assert len(edge["path"]) % 3 == 1
        assert distance(edge["path"][0], source) < 5
        tip = max(edge["arrow"], key=lambda point: -distance(point, target))
        assert distance(tip, target) < 5


def test_map_layout_puts_the_caption_below_every_node():
    caption = "word " * 40

    laid = map_layout(PRODUCT_MAP, caption)

    lines = laid["caption"]
    assert len(lines) > 1
    assert " ".join(line["text"] for line in lines).startswith("“word word")
    lowest = max(node["y"] + node["height"] / 2 for node in laid["nodes"])
    assert all(line["y"] > lowest and line["size"] >= 28 for line in lines)
    assert map_layout(PRODUCT_MAP)["caption"] == []


def test_map_layout_draws_a_hostile_label_as_literal_text():
    label = 'x"]; evil [label="pwned'

    laid = map_layout(two_nodes(label))

    assert laid["nodes"][0]["lines"][0]["text"] == label


def test_map_layout_rejects_a_visual_that_is_not_a_graph():
    with pytest.raises(MapError):
        map_layout(STEPS)
    with pytest.raises(MapError):
        map_layout({**PRODUCT_MAP, "edges": [{"source": "doc", "target": "nobody"}]})
