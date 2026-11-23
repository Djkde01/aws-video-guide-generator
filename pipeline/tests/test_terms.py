"""Each acronym and English term is explained in Spanish where the narration first says it."""

import json
from decimal import Decimal

from conftest import FakeBedrockClient

from video_guide.cost import CostLedger
from video_guide.terms import explain_terms, unexplained

DOCUMENT = (
    "Every project runs a Deep Work Plan (DWP). The DWP keeps a journal of each task.\n"
    "A gate runner executes the checks of a task and records their evidence."
)


# Real moments run about 20 to 25 words, so an explanation fits within their length.
FILLER = (
    " Después sigue con el resto del trabajo de la semana."
    " Nadie la apura y el equipo la acompaña siempre."
)


def moment(narration, anchors=()):
    card = {"template": "statement", "anchors": list(anchors)} if anchors else None
    return {"narration": narration, "card": card}


def script_of(anecdote, concept=(), terms=(), parts=()):
    return {
        "opener": "¿Y si tu IA no entrega?",
        "terms": list(terms),
        "cycles": [
            {
                "anecdote": {"moments": list(anecdote)},
                "concept": {
                    "moments": list(concept),
                    "map": {"kind": "steps", "nodes": [{"anchor": a} for a in parts]},
                },
                "connection": {"moments": []},
                "expansion": {"narration": "", "map": {"kind": "steps", "nodes": []}},
            }
        ],
        "closing": "Usa DWP mañana.",
    }


def answer(*sentences):
    return json.dumps({"sentences": list(sentences)})


def explained(client, script):
    return explain_terms(client, CostLedger(limit_usd=Decimal("50")), "doc1-1", script, DOCUMENT)


def narrations(script, beat="anecdote"):
    return [m["narration"] for m in script["cycles"][0][beat]["moments"]]


def test_finds_the_first_unexplained_mention_of_each_acronym_and_listed_term():
    # The owner's run of 2026-11-19 said "el registro del DWP" and "gate runner" unexplained.
    script = script_of(
        [
            moment("Lucía abre el registro del DWP. Luego revisa el plan."),
            moment("El DWP guarda todo. Ella activa el gate runner."),
            moment("Usa una API, Application Programming Interface, para leer datos."),
            moment("El TDD, es decir, desarrollo guiado por pruebas, la guía."),
            # A Spanish full name may spell its acronym in another order.
            moment("Es un MVP, un Producto Mínimo Viable, que corre en AWS y lee un PDF."),
        ],
        terms=["gate runner"],
    )

    found = [(sentence, terms) for _, sentence, terms in unexplained(script)]

    # Later mentions stand alone; the opener and the closing explain nothing.
    assert found == [
        ("Lucía abre el registro del DWP.", ["DWP"]),
        ("Ella activa el gate runner.", ["gate runner"]),
    ]


def test_an_unexplained_sentence_is_rewritten_alone_in_one_call():
    script = script_of(
        [moment("Lucía abre el registro del DWP." + FILLER)],
        [moment("Ella activa el gate runner, y espera." + FILLER, anchors=["y espera"])],
        terms=["gate runner"],
    )
    dwp = "Lucía abre el DWP, Deep Work Plan, es decir, su plan."
    gate = "Activa el gate runner, es decir, el que corre chequeos, y espera."
    client = FakeBedrockClient(answer(dwp, gate))

    explained(client, script)

    assert narrations(script) == [dwp + FILLER]
    assert narrations(script, "concept") == [gate + FILLER]
    assert len(client.requests) == 1
    # The document's own lines about each term go along, so meanings are not made up.
    user = client.requests[0]["messages"][0]["content"][0]["text"]
    assert "Every project runs a Deep Work Plan (DWP)." in user
    assert "A gate runner executes the checks" in user


def test_a_rewrite_that_breaks_its_moment_keeps_the_original():
    kept = [
        "Ella ve el DWP del equipo." + FILLER,
        "Ella usa la API nueva hoy." + FILLER,
        "Ella abre el PR del día." + FILLER,
        "Ella revisa el SLA del cliente." + FILLER,
    ]
    script = script_of(
        [moment(kept[0]), moment(kept[1], anchors=["la API nueva"])],
        [moment(kept[2]), moment(kept[3])],
        parts=["el PR"],
    )
    client = FakeBedrockClient(
        answer(
            # Still unexplained.
            "Ella mira el DWP de su equipo.",
            # Drops the card's anchor.
            "Usa la API, Application Programming Interface, es decir, una interfaz.",
            # Drops the map node's anchor.
            "Abre la PR, Pull Request, es decir, una solicitud.",
            # Far longer than the moment it replaces.
            "Revisa el SLA, Service Level Agreement, es decir, el acuerdo de nivel de servicio "
            "que firmó con el cliente.",
        )
    )

    explained(client, script)

    assert narrations(script) + narrations(script, "concept") == kept


def test_a_script_with_every_term_explained_makes_no_call():
    client = FakeBedrockClient()
    script = script_of([moment("El DWP, Deep Work Plan, es decir, un plan, guía todo.")])

    explained(client, script)

    assert len(client.requests) == 0


def test_an_invalid_answer_keeps_the_narration():
    script = script_of([moment("Lucía abre el registro del DWP.")])
    client = FakeBedrockClient("not json")

    explained(client, script)

    assert narrations(script) == ["Lucía abre el registro del DWP."]
