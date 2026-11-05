import json
import re
import struct
import subprocess
import xml.etree.ElementTree as ElementTree

import jsonschema
import pytest

from video_guide.maps import (
    CELL_BACKGROUND,
    HEIGHT,
    HIGHLIGHT,
    TABLE_CHARACTERS_PER_LINE,
    TEXT_COLOR,
    WIDTH,
    MapError,
    closing_source,
    dot_source,
    lines_source,
    render_closing,
    render_highlights,
    render_line_recaps,
    render_lines,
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
            {"id": "doc", "label": "Documento (≤50 págs)", "stage": 1},
            {"id": "videos", "label": "1-5 videos", "stage": 1},
            {"id": "minutos", "label": "3-10 min", "stage": 2},
            {"id": "costo", "label": "<1 USD/5 min", "stage": 3},
            {"id": "formato", "label": "Narrado + imágenes", "stage": 2},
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
            {"id": "video", "label": "Video (1-5)", "stage": 1},
            {"id": "ciclo", "label": "Ciclo (4 pasos)", "stage": 1},
            {"id": "anécdota", "label": "Anécdota", "stage": 2},
            {"id": "concepto", "label": "Concepto", "stage": 2},
            {"id": "conexión", "label": "Conexión", "stage": 3},
            {"id": "expansión", "label": "Expansión", "stage": 4},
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
            {"id": "flujo", "label": "Flujo de trabajo", "stage": 1},
            {"id": "pasos", "label": "Pasos clave", "stage": 1},
            {"id": "imágenes", "label": "Imágenes (Bedrock)", "stage": 2},
            {"id": "voz", "label": "Voz (Polly)", "stage": 2},
            {"id": "mapas", "label": "Mapas (Graphviz)", "stage": 3},
            {"id": "orquestación", "label": "Step Functions", "stage": 4},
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
SINGLE_NODE = graph({"nodes": [{"id": "a", "label": "Solo", "stage": 1}], "edges": []})
LARGE_MAP = graph(
    {
        "nodes": [{"id": f"id{i}", "label": f"Etiqueta larga {i}", "stage": 1} for i in range(40)],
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
                {"id": "a", "label": label, "stage": 1},
                {"id": "b", "label": "Otro", "stage": 1},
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
            "nodes": [{"id": hostile_id, "label": "Uno", "stage": 1}, *CYCLE_MAP["nodes"]],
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
                {"id": "early", "label": "Temprano", "stage": 1},
                {"id": "late", "label": "Tardío", "stage": 2},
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
                {"id": "c", "label": "Tres", "stage": 7},
                {"id": "a", "label": "Uno", "stage": 1},
                {"id": "b", "label": "Dos", "stage": 3},
                {"id": "d", "label": "Otro tres", "stage": 3},
            ],
            "edges": [],
        }
    )
    images = render_stages(concept_map, tmp_path)
    assert [image.name for image in images] == ["stage-1.png", "stage-3.png", "stage-7.png"]
    assert all(image.read_bytes().startswith(b"\x89PNG") for image in images)
    assert len({image.read_bytes() for image in images}) == 3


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
        {"cells": ["Plan", "Dueño", "Contrato aprobado"], "stage": 1},
        {"cells": ["Tarea", "Gate", "Prueba y video"], "stage": 2},
        {"cells": ["Commit", "RDD", "Revisión acotada"], "stage": 2},
        {"cells": ["Cierre", "Dueño", "Firma"], "stage": 3},
    ],
}
STEPS = {
    "kind": "steps",
    "nodes": [
        {"id": "a", "label": "Entrevista", "stage": 1},
        {"id": "b", "label": "Plan", "stage": 1},
        {"id": "c", "label": "Prueba que falla", "stage": 2},
        {"id": "d", "label": "Gate", "stage": 3},
        {"id": "e", "label": "Commit", "stage": 3},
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
    return {**TABLE, "rows": [{"cells": [cell, "Otro", "Más"], "stage": 1}]}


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

    assert [image.name for image in images] == ["stage-1.png", "stage-2.png", "stage-3.png"]
    assert {png_size(image) for image in images} == {(WIDTH, HEIGHT)}
    assert len({image.read_bytes() for image in images}) == 3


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
            {"id": str(index), "label": label, "stage": 1}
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
    assert len(images) == 3


def test_steps_out_of_stage_order_are_rejected(tmp_path):
    steps = {**STEPS, "nodes": [{**STEPS["nodes"][0], "stage": 2}, *STEPS["nodes"][1:]]}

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
        },
        {
            "cells": [
                "Resultado de pruebas end-to-end",
                "DWP gate runner ejecutando Playwright",
                "Observada",
                "Ruta de evidencia del gate",
            ],
            "stage": 2,
        },
        {
            "cells": [
                "Video, traza y captura de pantalla",
                "Playwright, verificado por el script del gate",
                "Artefacto detrás del gate",
                "Resultados de análisis del plan, por criterio",
            ],
            "stage": 3,
        },
        {
            "cells": [
                "Juicio del dueño sobre un video",
                "Firma del DWP",
                "Afirmada",
                "Diario, citando el archivo y su resumen",
            ],
            "stage": 4,
        },
        {
            "cells": [
                "Resultado de RDD",
                "Copiado en el plan por el agente",
                "Solo nota",
                "Resultados de análisis del plan",
            ],
            "stage": 5,
        },
        {
            "cells": [
                "Hallazgos de la Revisión Final",
                "AI Diff Reviewer",
                "Registrada en la Revisión Final",
                "Resultados de análisis del plan",
            ],
            "stage": 6,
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
        ({"rows": [{"cells": ["a", "b", "c"], "stage": 1}] * 7}, "rows"),
    ],
)
def test_table_too_large_for_the_frame_is_rejected(change, problem):
    table = {**TABLE, **change}
    if "columns" in change:
        table["rows"] = [{"cells": ["x"] * 5, "stage": 1}]

    assert problem in visual_problem(table)


def test_steps_beyond_six_are_rejected():
    steps = {
        **STEPS,
        "nodes": [{"id": str(index), "label": "Paso", "stage": 1} for index in range(7)],
    }

    assert "6" in visual_problem(steps)


def drawn_closing(text: str) -> list[str]:
    root = ElementTree.fromstring(graphviz(closing_source(text), "svg"))
    return [element.text for element in root.iter(f"{SVG}text")]


def test_closing_card_shows_the_whole_text_on_a_full_frame(tmp_path):
    text = "Antes de la próxima sesión, escribí los criterios de tu próxima tarea y traelos."

    image = render_closing(text, tmp_path / "closing.png")

    assert png_size(image) == (WIDTH, HEIGHT)
    assert " ".join(drawn_closing(text)) == text
    assert len(drawn_closing(text)) > 1


@pytest.mark.parametrize("text", ['¿Y "esto"? \\N <b>no</b> &amp;', 'x"]; n9 [label="owned'])
def test_closing_card_draws_markup_as_text(text):
    assert " ".join(drawn_closing(text)) == text


def test_closing_card_text_is_large_enough_to_read():
    root = ElementTree.fromstring(graphviz(closing_source("¿Qué vas a probar primero?"), "svg"))
    sizes = [
        float(text.attrib["font-size"]) * drawn_scale(root) for text in root.iter(f"{SVG}text")
    ]

    assert min(sizes) >= 48


LINES = ["Ana abre el documento", "Lo lee dos veces", "Anota sus dudas", "Pregunta al equipo"]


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


def ink(path) -> int:
    """How many pixels hold dark, opaque text."""
    pixels = rgba(path)
    return sum(
        1
        for index in range(0, len(pixels), 4)
        if pixels[index + 3] > 200 and sum(pixels[index : index + 3]) < 300
    )


def test_lines_appear_one_at_a_time_on_a_panel_of_fixed_size(tmp_path):
    images = render_lines(LINES[:3], tmp_path)

    assert len(images) == 3
    assert len({png_size(image) for image in images}) == 1
    assert ink(images[0]) < ink(images[1]) < ink(images[2])


def test_lines_start_a_new_page_after_three(tmp_path):
    images = render_lines(LINES, tmp_path)

    assert ink(images[3]) < ink(images[2])
    assert drawn_line_texts(LINES, 3) == ["Pregunta al equipo"]


def test_lines_panel_leaves_the_frame_around_it_transparent(tmp_path):
    image = render_lines(LINES[:1], tmp_path)[0]

    assert rgba(image)[3] == 0


def drawn_line_texts(lines, shown) -> list[str]:
    """The text of the lines drawn in a visible color. SVG drops the alpha of hidden ones."""
    root = ElementTree.fromstring(graphviz(lines_source(lines, shown), "svg"))
    return [
        text.text
        for text in root.iter(f"{SVG}text")
        if text.attrib.get("fill", "").lower() in (TEXT_COLOR, HIGHLIGHT)
    ]


def test_lines_are_large_enough_to_read_over_a_1080p_frame():
    root = ElementTree.fromstring(graphviz(lines_source(LINES, 0), "svg"))
    sizes = [float(text.attrib["font-size"]) for text in root.iter(f"{SVG}text")]

    assert sizes
    assert min(sizes) >= 28


def test_lines_panel_fits_beside_the_illustration(tmp_path):
    long_lines = ["una palabra bastante larga " * 2] * 3

    width, height = png_size(render_lines(long_lines, tmp_path)[-1])

    assert width <= WIDTH * 0.6
    assert height <= HEIGHT * 0.6


@pytest.mark.parametrize(
    "line", ['<b>x</b> & "y"', "</td></tr></table>", "a \\N b", "termina en \\"]
)
def test_lines_with_markup_are_drawn_as_text(line, tmp_path):
    assert render_lines([line], tmp_path)
    assert " ".join(drawn_line_texts([line], 0)).split() == line.split()


@pytest.mark.parametrize("line", ["", "   ", "nul\x00"])
def test_lines_that_cannot_be_drawn_raise(line, tmp_path):
    with pytest.raises(MapError, match="label"):
        render_lines([line], tmp_path)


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


def test_lines_recap_marks_one_line_on_its_full_page(tmp_path):
    (tmp_path / "plain").mkdir()
    (tmp_path / "recap").mkdir()
    plain = render_lines(LINES, tmp_path / "plain")
    recaps = render_line_recaps(LINES, tmp_path / "recap")

    assert len(recaps) == len(LINES)
    assert png_size(recaps[0]) == png_size(plain[2])
    assert rgba(recaps[0]) != rgba(plain[2])
    assert drawn_line_texts(LINES, 0) == ["Ana abre el documento"]
    root = ElementTree.fromstring(graphviz(lines_source(LINES, 0, highlight=1), "svg"))
    assert [text.text for text in root.iter(f"{SVG}text")] == LINES[:3]


def test_lines_panel_can_show_a_group_of_lines_across_pages():
    root = ElementTree.fromstring(graphviz(lines_source(LINES, 3, first=1, last=4), "svg"))

    assert [text.text for text in root.iter(f"{SVG}text")] == LINES[1:4]
    assert {text.attrib["fill"] for text in root.iter(f"{SVG}text")} == {TEXT_COLOR}
