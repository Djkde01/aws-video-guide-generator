"""Find each acronym and English term the narration first says without a Spanish explanation.

Asked in the script prompt, the real model still said "el registro del DWP" and "gate runner"
unexplained on 2026-11-19. A rule rejecting that would fail most scripts, so the script step asks
a rewrite to explain them, beside the evaluator's remarks or, when it met every criterion, alone,
and never rejects a script for it.
"""

import re

BEATS = ("situation", "concept", "consequence")
ACRONYM = re.compile(r"(?<!\w)[A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ0-9]+(?!\w)")
# The demo's audience knows these; explaining them would only slow the video.
WELL_KNOWN = frozenset({"AWS", "IA", "PDF", "USD"})
# How the narration says what a term means: "feedback, es decir, retroalimentación".
MEANS = ("es decir", "o sea", "significa", "en español")
# Words a full name skips when it spells its acronym: "Plan de Trabajo" spells PT.
LINKS = {"de", "del", "la", "el", "los", "las", "y", "of", "the", "and", "for", "to"}


def _says(term: str) -> re.Pattern:
    flags = 0 if term.isupper() else re.IGNORECASE
    return re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", flags)


def _spells(sentence: str, acronym: str) -> bool:
    """Whether a run of words in sentence has acronym's letters as initials, in any order.

    A Spanish full name may reorder them: "MVP, un Producto Mínimo Viable".
    """
    words = [w for w in re.findall(r"[^\W\d_]+", sentence) if w.lower() not in LINKS]
    initials = [w[0].upper() for w in words if w != acronym]
    size, wanted = len(acronym), sorted(acronym)
    return any(sorted(initials[i : i + size]) == wanted for i in range(len(initials) - size + 1))


def _explained(sentence: str, term: str) -> bool:
    lowered = sentence.lower()
    return any(means in lowered for means in MEANS) or (term.isupper() and _spells(sentence, term))


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if s]


def _terms_in(sentence: str, listed: list[str]) -> list[str]:
    found = [
        (m.start(), m.group()) for m in ACRONYM.finditer(sentence) if m.group() not in WELL_KNOWN
    ]
    found += [(m.start(), term) for term in listed if (m := _says(term).search(sentence))]
    return [term for _, term in sorted(found)]


def unexplained(script: dict) -> list[tuple[int, str, str, list[str]]]:
    """Each sentence that first says a term without explaining it: its cycle, beat and terms.

    The opener and the closing stay short, so their terms are explained where the beats say them.
    """
    listed = [term.strip() for term in script.get("terms", []) if term.strip()]
    seen: set[str] = set()
    found = []
    for number, cycle in enumerate(script["cycles"], start=1):
        for beat in BEATS:
            for sentence in _sentences(cycle[beat]["narration"]):
                first = [t for t in _terms_in(sentence, listed) if t.lower() not in seen]
                seen.update(t.lower() for t in first)
                missing = [t for t in first if not _explained(sentence, t)]
                if missing:
                    found.append((number, beat, sentence, missing))
    return found
