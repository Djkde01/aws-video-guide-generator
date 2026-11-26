"""Each acronym and English term is explained in Spanish where the narration first says it."""

from video_guide.terms import unexplained


def script_of(*cycles, terms=()):
    """A script of these cycles, each its situation, concept and consequence narrations."""
    return {
        "opener": "¿Y si tu IA no entrega?",
        "terms": list(terms),
        "cycles": [
            {beat: {"narration": said} for beat, said in zip(BEATS, cycle, strict=True)}
            for cycle in cycles
        ],
        "closing": {"summary": "Usa DWP mañana.", "concepts": [], "cta": "Usa DWP."},
    }


BEATS = ("situation", "concept", "consequence")


def test_finds_the_first_unexplained_mention_of_each_acronym_and_listed_term():
    # The owner's run of 2026-11-19 said "el registro del DWP" and "gate runner" unexplained.
    script = script_of(
        (
            "Abres el registro del DWP. Luego revisas el plan.",
            "El DWP guarda todo. Activas el gate runner.",
            "Usa una API, Application Programming Interface, para leer datos.",
        ),
        (
            "El TDD, es decir, desarrollo guiado por pruebas, te guía.",
            # A Spanish full name may spell its acronym in another order.
            "Es un MVP, un Producto Mínimo Viable, que corre en AWS y lee un PDF.",
            "Pero el DWP crece.",
        ),
        terms=["gate runner"],
    )

    found = [
        (number, beat, sentence, terms) for number, beat, sentence, terms in unexplained(script)
    ]

    # Later mentions stand alone; the opener and the closing explain nothing.
    assert found == [
        (1, "situation", "Abres el registro del DWP.", ["DWP"]),
        (1, "concept", "Activas el gate runner.", ["gate runner"]),
    ]
