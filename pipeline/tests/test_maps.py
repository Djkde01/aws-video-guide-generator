import json
import re
import subprocess
import xml.etree.ElementTree as ElementTree

import pytest
from test_handlers import FakeS3, fake_aws, recorded_script, video_state

from video_guide import replay
from video_guide.handlers import steps
from video_guide.maps import (
    HEIGHT,
    WIDTH,
    MapError,
    dot_source,
    map_layout,
    stages_of,
    visual_problem,
)
from video_guide.render import chain_map
from video_guide.stage import StageError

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


def layout(concept_map: dict) -> dict:
    return json.loads(graphviz(dot_source(concept_map), "json0"))


def drawn_scale(root: ElementTree.Element) -> float:
    """The smallest scale the SVG can mean, because it rounds its own to two decimals."""
    transform = root.find(f"{SVG}g").attrib["transform"]
    return float(re.search(r"scale\(([\d.]+)", transform)[1]) - 0.005


def drawn_text(concept_map: dict) -> list[str]:
    """Text as Graphviz draws it, after resolving its own label escapes."""
    root = ElementTree.fromstring(graphviz(dot_source(concept_map), "svg"))
    return [element.text for element in root.iter(f"{SVG}text")]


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


@pytest.mark.parametrize("concept_map", [SINGLE_NODE, PRODUCT_MAP, LARGE_MAP])
def test_every_node_fits_inside_the_frame(concept_map):
    root = ElementTree.fromstring(graphviz(dot_source(concept_map), "svg"))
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
    root = ElementTree.fromstring(graphviz(dot_source(concept_map), "svg"))
    sizes = [
        float(text.attrib["font-size"]) * drawn_scale(root) for text in root.iter(f"{SVG}text")
    ]

    assert sizes
    assert min(sizes) >= 28


def test_escaped_hostile_label_cannot_change_the_graph():
    hostile = 'x"]; injected [label="owned"]; n0 -> injected; n1 [label="y'
    graph = layout(two_nodes(hostile))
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
    assert drawn_text(two_nodes(label)) == [label, "Otro"]


def test_real_newline_in_a_label_breaks_the_line():
    assert drawn_text(two_nodes("una\ndos")) == ["una", "dos", "Otro"]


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
    source = dot_source(concept_map)
    assert "injected" not in source
    assert "anécdota" not in source
    assert [node["name"] for node in layout(concept_map)["objects"]] == [
        f"n{index}" for index in range(7)
    ]


def test_nodes_and_background_have_color():
    graph = layout(PRODUCT_MAP)
    assert graph["bgcolor"].startswith("#")
    assert all(node["fillcolor"].startswith("#") for node in graph["objects"])


# AC-map-errors-clean: no map error carries a label, a node id or Graphviz output quoting them.
# Ids and labels are model output that may restate the document, and the errors reach the logs.
MARKER = "Marcador"


@pytest.mark.parametrize("end", ["source", "target"])
def test_error_for_an_edge_naming_an_unknown_node_names_the_edge_not_the_id(end):
    concept_map = two_nodes("Uno")
    concept_map["edges"][0][end] = MARKER
    with pytest.raises(MapError, match=f"Edge 1 names a {end} node") as raised:
        map_layout(concept_map)
    assert MARKER not in str(raised.value)


def test_error_for_a_duplicate_node_id_names_its_position_not_the_id():
    concept_map = two_nodes("Uno")
    for node in concept_map["nodes"]:
        node["id"] = MARKER
    concept_map["edges"] = []
    with pytest.raises(MapError, match="Node 2 repeats") as raised:
        map_layout(concept_map)
    assert MARKER not in str(raised.value)


@pytest.mark.parametrize("label", ["", "   ", "nul\x00byte", "escape\x1b[0m", "\ud800"])
def test_label_that_cannot_be_drawn_raises(label):
    with pytest.raises(MapError, match="label of node 1"):
        map_layout(two_nodes(label))


def test_label_that_cannot_be_drawn_is_not_quoted_in_the_error():
    with pytest.raises(MapError) as raised:
        map_layout(two_nodes("Despliegue\x00continuo"))
    assert "Despliegue" not in str(raised.value)
    assert "continuo" not in str(raised.value)


def test_caption_that_cannot_be_drawn_is_not_quoted_in_the_error():
    with pytest.raises(MapError, match="The caption") as raised:
        map_layout(two_nodes("Uno"), f"{MARKER}\x00")
    assert MARKER not in str(raised.value)


def test_error_from_graphviz_keeps_its_exit_status_and_not_its_output():
    # Graphviz cannot parse a quoted string this long, and its message quotes the string.
    with pytest.raises(MapError, match="exit status 1") as raised:
        map_layout(two_nodes(MARKER + "x" * 40_000))
    assert MARKER not in str(raised.value)
    assert "syntax error" not in str(raised.value)


def test_error_for_a_map_outside_the_schema_names_where_not_its_text():
    concept_map = graph({"nodes": [{"id": MARKER, "label": MARKER, "anchor": ""}], "edges": []})
    with pytest.raises(MapError, match="schema at nodes/0") as raised:
        map_layout(concept_map)
    assert MARKER not in str(raised.value)
    assert raised.value.__cause__ is None


def test_a_caption_sits_below_the_map():
    caption = "Tests come first in this guide"

    source = dot_source(PRODUCT_MAP, caption)

    assert f'label="“{caption}”"' in source
    assert "labelloc=b" in source


def test_a_map_without_a_caption_has_no_graph_label():
    assert "labelloc" not in dot_source(PRODUCT_MAP)


def test_a_long_caption_wraps_so_it_fits_the_frame():
    source = dot_source(PRODUCT_MAP, "word " * 40)

    label = re.search(r'label="(“[^"]*”)"', source)[1]
    assert max(len(line) for line in label.split("\n")) <= 80
    assert label.count("\n") >= 2


@pytest.mark.parametrize("hostile", ['end" shape=box; x [label="y', "a\\Nb", "a&amp;b"])
def test_a_caption_cannot_break_out_of_its_label(hostile):
    source = dot_source(PRODUCT_MAP, hostile)

    assert source.count("labelloc=b") == 1
    subprocess.run(["dot", "-Tsvg"], input=source.encode(), check=True, capture_output=True)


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


def test_steps_out_of_stage_order_are_rejected():
    steps = {
        **STEPS,
        "nodes": [{**STEPS["nodes"][0], "stage": 2, "anchor": ""}, *STEPS["nodes"][1:]],
    }

    assert "order" in visual_problem(steps)
    with pytest.raises(MapError, match="order"):
        map_layout(steps)


@pytest.mark.parametrize(
    "visual, stages",
    [(TABLE, [1, 2, 3]), (STEPS, [1, 2, 3]), (CYCLE_MAP, [1, 2, 3, 4])],
)
def test_stages_come_from_rows_in_a_table_and_from_nodes_otherwise(visual, stages):
    assert stages_of(visual) == stages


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


def test_concept_maps_use_the_projection_font():
    root = ElementTree.fromstring(graphviz(dot_source(PRODUCT_MAP, "Una cita"), "svg"))

    assert {t.attrib["font-family"] for t in root.iter(f"{SVG}text")} == {"Atkinson Hyperlegible"}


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
    source = dot_source(WIDE_MAP)

    assert "rankdir=LR" not in source
    assert "ratio=fill" in source


def test_a_long_chain_map_wraps_its_labels_so_its_nodes_grow():
    source = dot_source(CHAIN_MAP)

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
def test_map_layout_places_text_where_graphviz_draws_it_and_never_under_28_px(concept_map):
    caption = "Una cita corta del documento"
    root = ElementTree.fromstring(graphviz(dot_source(concept_map, caption), "svg"))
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


SCRIPT_KEY = "videos/doc1-1/script.json"
TIMING_KEY = "videos/doc1-1/timing.json"
LAYOUT_KEY = "videos/doc1-1/layout.json"


class ScriptOnlyS3(FakeS3):
    """Fails any read of the timing, which Narrate may still be writing beside this stage."""

    def __init__(self):
        super().__init__()
        self.read = []

    def get_object(self, Bucket, Key):
        assert Key != TIMING_KEY, "the layout stage read the timing"
        self.read.append(Key)
        return super().get_object(Bucket, Key)


@pytest.fixture
def aws(monkeypatch):
    clients = fake_aws(monkeypatch)
    clients["s3"] = ScriptOnlyS3()
    return clients


def lay_out(aws, script, **extra):
    aws["s3"].objects[SCRIPT_KEY] = json.dumps(script).encode()
    return steps.maps(video_state(script_key=SCRIPT_KEY, timing_key=TIMING_KEY, **extra), None)


def test_layout_stage_stores_each_graph_layout_reading_only_the_script(aws):
    script = recorded_script()

    lay_out(aws, script)

    stored = json.loads(aws["s3"].objects[LAYOUT_KEY])
    concept = script["cycles"][0]["concept"]
    chain = map_layout(chain_map(script))
    assert stored == {"c1-concept": map_layout(concept["map"], concept["quote"]), "chain": chain}
    assert aws["s3"].read == [SCRIPT_KEY]


def test_layout_stage_stores_an_empty_layout_for_a_video_without_a_graph(aws):
    script = recorded_script()
    # One cycle, whose concept shows a table: no graph of its own, and no chain of concepts.
    script["cycles"] = script["cycles"][1:2]

    lay_out(aws, script)

    assert json.loads(aws["s3"].objects[LAYOUT_KEY]) == {"chain": None}
    fragment = json.loads(aws["s3"].objects["videos/doc1-1/meta/layout.json"])
    assert fragment["data"] == {"graphs": 0}


def test_layout_stage_writes_its_fragment_and_returns_only_keys_and_ids(aws):
    result = lay_out(aws, recorded_script(), audio_prefix="videos/doc1-1/audio", title="El ciclo")

    assert result == video_state(layout_key=LAYOUT_KEY)
    fragment = json.loads(aws["s3"].objects["videos/doc1-1/meta/layout.json"])
    assert fragment["stage"] == "layout"
    # The first cycle's own graph, and the chain of the video's concepts.
    assert fragment["data"] == {"graphs": 2}


def test_layout_stage_refuses_a_graph_graphviz_cannot_lay_out(aws):
    script = recorded_script()
    script["cycles"][0]["concept"]["map"]["edges"].append({"source": "x", "target": "nobody"})

    with pytest.raises(StageError) as raised:
        lay_out(aws, script)

    assert raised.value.stage == "layout"
    assert raised.value.reason == "The map of cycle 1 cannot be laid out."
    assert isinstance(raised.value.__cause__, MapError)
    assert LAYOUT_KEY not in aws["s3"].objects
    assert "videos/doc1-1/meta/layout.json" not in aws["s3"].objects


def test_layout_stage_without_graphviz_fails_as_a_missing_tool_not_a_bad_script(
    aws, monkeypatch, tmp_path
):
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(FileNotFoundError):
        lay_out(aws, recorded_script())


def test_layout_stage_refuses_a_replay_id_that_cannot_name_its_fragment_before_laying_out(aws):
    aws["s3"].objects[SCRIPT_KEY] = json.dumps(recorded_script()).encode()

    with pytest.raises(ValueError, match="Not an owner id"):
        replay.replay_step("maps", video_state(script_key=SCRIPT_KEY), "r/1")

    assert not [key for key in aws["s3"].objects if key.endswith("layout.json")]
