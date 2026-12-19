"""Write one video script as chained cycles, and derive its transcript.

A script is an opener, then cycles of a situation told to the viewer, the concept that names and
explains it, and the consequence of leaving it so, each later situation answering the consequence
before it, then a closing of a summary and one last line: a call to action when the document
offers one, else an achievement line. The chain is the evaluator's to judge; code checks what is
mechanical.

One loop: generate and run the code checks; a blocking finding asks a rewrite, at most
MAX_REWRITES times. The first script that passes the blocking checks goes to the evaluator, once,
which answers each rubric criterion with 1 or 0 and its evidence; code computes the score, and
the unmet criteria, or with every criterion met the unexplained terms alone, ask at most one more
rewrite, which is never evaluated. Every rewrite carries
every finding in one feedback message. At most MAX_REWRITES + 2 script calls and one evaluation,
whose answer, when cut at max_tokens, is asked again at most EVALUATOR_RETRIES times
(model_call.call_evaluator): an unreadable answer retried, not a second evaluation, so at most
two evaluator calls. Only a blocking check still failing rejects the script; term findings and
the evaluator's score and criteria stay in the result. The script stays a plain validated dict,
because it travels as JSON between pipeline steps.
"""

import copy
import dataclasses
import json
import logging
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from video_guide.catalog import (
    MAX_LABEL_CHARS,
    MAX_PROPS,
    pose_lines,
    prop_lines,
    setting_description,
)
from video_guide.cost import CostLedger
from video_guide.maps import (
    MAX_STEPS,
    MAX_TABLE_ROWS,
    keep_parts,
    parts_of,
    trim_visual,
    visual_problem,
)
from video_guide.model_call import (
    ModelResponseInvalid,
    call_evaluator,
    call_structured,
    data_block,
    document_block,
    unusable,
)
from video_guide.narration import MAX_ZONE_WORDS, anchor_at, sentences, spoken, zones
from video_guide.prompts import WRITER, fill, load_keyed, load_prompt
from video_guide.quotes import MIN_QUOTE_WORDS, quote_in_document, quote_source
from video_guide.scenes import (
    MAX_CODE_CHARS,
    MAX_CODE_LINES,
    MAX_PANEL_TEXT_WORDS,
    MAX_PANEL_WORDS,
    MAX_REVIEW_LINES,
    MAX_TASKS,
    PANEL_SETTING,
    SYMBOL_SETTING,
    drawn_scene,
    mark_repeats,
    same_labels,
)
from video_guide.schemas import (
    SCRIPT_CRITERIA,
    ScriptReview,
    script_model,
    unmet_with_evidence,
    verdict,
)
from video_guide.series import PlannedVideo
from video_guide.terms import unexplained

LOGGER = logging.getLogger(__name__)

MAX_OUTPUT_TOKENS = 8_000
# Measured on Polly's generative Andres voice, on real scripts. Pedro replaced it on 2026-11-05.
WORDS_PER_MINUTE = 170
BEATS = ("situation", "concept", "consequence")
# A cycle reads in 10 to 20 seconds, up to 40 when its concept is dense (owner, 2026-11-25).
MIN_CYCLE_WORDS = round(10 * WORDS_PER_MINUTE / 60)
SHORT_CYCLE_WORDS = round(20 * WORDS_PER_MINUTE / 60)
MAX_CYCLE_WORDS = round(40 * WORDS_PER_MINUTE / 60)
# The summary reads about 40 words (owner), and the opener and the closing line one zone each.
SUMMARY_WORDS = 40
FRAME_WORDS = SUMMARY_WORDS + 2 * MAX_ZONE_WORDS
# A script far from its target misses the video's duration by minutes.
WORD_TOLERANCE = 0.3
# The model writes about a quarter short of the words it is asked for (benches of 2026-11-13 and
# 2026-11-17), so it is asked for this much more. The rules still check the real target.
WORDS_ASKED_PERCENT = 130
# Fields the model might write into a narration, as English words followed by a colon.
FIELDS = r"situation|concept|consequence|statement|point|summary|cta"
# Direction words only count where a label or a stage note would sit, so that ordinary
# sentences such as "un apoyo visual: una tabla" still pass.
NOT_SPOKEN = re.compile(
    r"\*|\[[^\]]*\]|^\s*(#|-\s|\d+\.\s)"
    r"|(^|[.!?…]\s+)(visual|imagen|escena|m[uú]sica|sonido|narrador|image|scene|music|sound|narrator)"
    r"\s*:"
    r"|\(\s*(pausa|silencio|m[uú]sica|sonido|pause|silence|music|sound)\b[^)]*\)"
    # The real model writes these, describing the picture or naming a schema field.
    r"|(^|[.!?…]\s+)(ilustra\s*(:|a\b)|la\s+(ilustraci[oó]n|imagen)\b)"
    r"|(^|[.!?…]\s+)(el|este)\s+mapa\s+conceptual\b"
    rf"|\b({FIELDS})\s*:",
    re.IGNORECASE | re.MULTILINE,
)
# A sentence that opens with a schema field the model wrote into a narration. The real model
# wrote "anecdote_callback: documento largo." between two sentences in 2 bench runs on 2026-11-19.
# A field inside a sentence is still rejected: removing it would leave half a sentence.
FIELD_LEAK = re.compile(rf"(^|(?<=[.!?…]))\s*({FIELDS})\s*:[^.!?]*[.!?]?", re.I)

QUOTE_WORDS_ASKED = 30
MAX_QUOTE_WORDS = 45
# What a card holds, so it reads at a glance on a full frame: a statement, and a concept's name
# and the few words that restate it.
MAX_STATEMENT_WORDS = 14
MAX_HEADING_WORDS = 8
MAX_DETAIL_WORDS = 15
# The concepts a summary card lists, as many rows as steps and tables show.
MAX_SUMMARY_CONCEPTS = 6
MAX_REWRITES = 2
EVALUATOR_MAX_TOKENS = 800
# What each feedback line asks, in prompts/script-findings.md; the facts before it stay in code.
FINDING_KEYS = ("quote_missing", "term_unexplained")
# What the script prompt asks of one kind of setting sits between tags, kept only in the prompt
# of a video set there: the office's panel, left out elsewhere as it is left out of the schema,
# and the label rule, since the generic setting's props are symbols (scenes.same_labels).
SCENE_RULES = {
    "office_panel": lambda setting: setting == PANEL_SETTING,
    "thing_props": lambda setting: setting != SYMBOL_SETTING,
    "symbol_props": lambda setting: setting == SYMBOL_SETTING,
}


class ScriptRejected(Exception):
    """The script matches the schema but still breaks a rule after its last rewrite.

    Not a StageError, on purpose: the workflow retries it, and each attempt writes a new script.
    On the real bench 3 of 10 scripts failed on a quote, and a fresh attempt usually passed.

    rule names the first broken rule in a stable way, so rejections can be counted per rule, and
    rules names them all. The error's text holds only those ids: it reaches CloudWatch and the
    execution's cause, and the findings' messages quote the narration and the document. messages
    keeps them for a caller in the same process, such as the bench.
    """

    def __init__(self, rules: list[str], messages: list[str]):
        self.rules = list(dict.fromkeys(rules))
        self.rule = self.rules[0]
        self.messages = messages
        super().__init__(f"script: The script still breaks {', '.join(self.rules)}.")


@dataclass(frozen=True)
class Finding:
    """What a code check or the evaluator found in one script.

    parts names what a rewrite replaces: (cycle, beat), (cycle, "quote") for a concept's quote
    alone, or (0, "opener") and (0, "closing"); none means the whole script. A blocking finding
    rejects the script; the others only ask for a rewrite.
    """

    rule: str
    message: str
    parts: tuple[tuple[int, str], ...] = ()
    blocking: bool = True


@dataclass(frozen=True)
class WrittenScript:
    script: dict
    # How many scripts were written, whether the evaluator passed the one script it read, each
    # criterion's result on it, and what the code checks still find in the one kept. kept_round
    # is the round the kept one was written in; revised is true when it is the rewrite asked by
    # the unmet criteria, which the evaluator never reads.
    rounds: int
    passed: bool
    criteria: list[dict] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    # The cycles whose quote, still not in the document after the last rewrite, was emptied.
    quotes_dropped: list[int] = field(default_factory=list)
    kept_round: int = 1
    revised: bool = False
    # How many criteria the script met of how many, or None when the evaluator could not be read.
    score: dict | None = None


def cycles_for(minutes: int) -> tuple[int, int]:
    """The fewest and most cycles a video holds: every cycle dense, or every one at its shortest."""
    words = minutes * WORDS_PER_MINUTE - FRAME_WORDS
    return max(1, math.ceil(words / MAX_CYCLE_WORDS)), max(1, words // MIN_CYCLE_WORDS)


def shows_map(concept: dict) -> bool:
    """Whether a concept shows its map: only one that names two or more parts has one."""
    return len(parts_of(concept["map"])) >= 2


def write_script(
    client: Any,
    ledger: CostLedger,
    video_id: str,
    document_text: str,
    video: PlannedVideo,
    *,
    position: int,
    total: int,
) -> WrittenScript:
    fewest, most = cycles_for(video.minutes)
    # Without bounds, the model often writes an extra cycle for a longer target.
    model = script_model(video.setting, min_cycles=fewest, max_cycles=most)
    request = dict(
        system=fill(
            _scene_rule(load_prompt("script"), video.setting),
            position=position,
            total=total,
            min_cycles=fewest,
            max_cycles=most,
            words=video.minutes * WORDS_PER_MINUTE * WORDS_ASKED_PERCENT // 100,
            min_cycle_words=MIN_CYCLE_WORDS,
            short_cycle_words=SHORT_CYCLE_WORDS,
            max_cycle_words=MAX_CYCLE_WORDS,
            summary_words=SUMMARY_WORDS,
            summary_concepts=MAX_SUMMARY_CONCEPTS,
            name_words=MAX_HEADING_WORDS,
            point_words=MAX_DETAIL_WORDS,
            statement_words=MAX_STATEMENT_WORDS,
            # Asked only for a minimum, the model wrote 7 or more steps in 3 of 3 real attempts.
            max_parts=min(MAX_STEPS, MAX_TABLE_ROWS),
            quote_words=QUOTE_WORDS_ASKED,
            zone_words=MAX_ZONE_WORDS,
            opener_rule=_opener_rule(total),
            setting=video.setting,
            setting_description=setting_description(video.setting),
            props=prop_lines(video.setting),
            max_props=MAX_PROPS,
            label_chars=MAX_LABEL_CHARS,
            poses=pose_lines(),
            **_panel_limits(video.setting),
        ),
        user=(
            data_block("video", f"Title: {video.title}\nSummary: {video.summary}")
            + "\n"
            + document_block(document_text)
        ),
        model=model,
        schema_name="video_script",
        max_tokens=MAX_OUTPUT_TOKENS,
        role=WRITER,
    )
    target = video.minutes * WORDS_PER_MINUTE

    def assessed(answer: dict) -> tuple[dict, dict, list[Finding]]:
        """The answer, the script cleaned from it for reading, and what the checks find."""
        script = copy.deepcopy(answer)
        return answer, script, _findings(script, target, document_text, video.setting)

    def rewritten(answer: dict, findings: list[Finding]) -> tuple[dict, dict, list[Finding]]:
        """The rewrite asked with every finding in one message, assessed; raises when invalid."""
        reply, parts = _rewrite_request(findings)
        rewrite = call_structured(
            client, ledger, video_id, **request, history=((json.dumps(answer), reply),)
        )
        # Asked for the whole script again, the real model wrote it short, so a rewrite asked
        # for some parts keeps every other part of the answer while that passes the checks. A
        # rewrite of another cycle count has no parts to match, so only it whole can be taken.
        same = len(rewrite["cycles"]) == len(answer["cycles"])
        options = [assessed(_spliced(answer, rewrite, parts))] if parts and same else []
        options.append(assessed(rewrite))
        passing = [option for option in options if not _blocked(option[2])]
        # Neither passes: the longer one, since the real model's rewrites mostly ran short.
        return passing[0] if passing else max(options, key=lambda option: _words(option[1]))

    answer, script, findings = assessed(call_structured(client, ledger, video_id, **request))
    for finding in findings:
        if finding.blocking:
            # The rule only: some messages quote the narration, and through it the document.
            LOGGER.warning(
                "Script rejected by rule %s",
                finding.rule,
                extra={"rule": finding.rule, "video_id": video_id},
            )
    # A blocking check rewrites the script up to MAX_REWRITES times, the last one also emptying
    # the quotes still not in the document; the evaluator never reads a script that fails one.
    rounds, dropped = 1, []
    while _blocked(findings) and rounds <= MAX_REWRITES:
        answer, script, findings = rewritten(answer, findings)
        rounds += 1
        if rounds > MAX_REWRITES:
            (answer, script, findings), dropped = _quotes_dropped(
                (answer, script, findings), assessed
            )
    if _blocked(findings):
        blocking = [finding for finding in findings if finding.blocking]
        raise ScriptRejected([f.rule for f in blocking], [f.message for f in blocking])
    kept = _evaluated_once(
        lambda: review_script(client, ledger, video_id, document_text, script),
        rewritten,
        (answer, script, findings),
        rounds,
        dropped,
    )
    # Assemble reads the script alone, so it keeps the plan's setting and protagonist, which the
    # model never writes: its schema names neither.
    script = {**kept.script, "setting": video.setting, "protagonist": video.protagonist}
    for cycle in script["cycles"]:
        concept = cycle["concept"]
        concept["source"] = quote_source(
            concept["quote"], concept["source"], document_text, video.title
        )
    return dataclasses.replace(kept, script=script)


def _blocked(findings: list[Finding]) -> bool:
    return any(finding.blocking for finding in findings)


def _evaluated_once(
    review: Any, rewritten: Any, option: tuple, rounds: int, dropped: list[int]
) -> WrittenScript:
    """The script to keep after one evaluation of an answer that passes the blocking checks.

    Every criterion met, or an evaluator answer outside its schema, keeps it; an answer cut at
    max_tokens is asked again once first (model_call.call_evaluator). Unmet criteria ask
    one rewrite with their evidence, with the code findings still open, which is never
    evaluated: it is kept when it passes the blocking checks, else the evaluated script is.
    Every criterion met with unexplained terms open asks that one rewrite with the term findings
    alone, kept only when it passes the blocking checks and leaves fewer terms unexplained. In
    the bench of 2026-11-26 the evaluator passed 0 of 10 scripts in 3 rounds, each round finding
    new small remarks; the owner cut it to one round on 2026-11-27.
    """
    answer, script, findings = option
    try:
        found = verdict(review(), SCRIPT_CRITERIA)
    except ModelResponseInvalid as error:
        unread = {"passed": False, "score": None, "criteria": []}
        kept = _kept(script, rounds, unread, findings, dropped)
        kept.findings.append(unusable("evaluator_invalid", error))
        return kept
    kept = _kept(script, rounds, found, findings, dropped)
    unmet = unmet_with_evidence(found["criteria"])
    if unmet:
        cycles = len(script["cycles"])
        asked = findings + [_remark_finding(result, cycles) for result in unmet]
    else:
        # Every criterion met: only unexplained terms ask the rewrite, as "criostato" stayed in
        # the run of 2026-11-29; the owner made them ask one on 2026-12-09.
        asked = [finding for finding in findings if finding.rule == "term_unexplained"]
        if not asked:
            return kept
    try:
        _, revised, still = rewritten(answer, asked)
    except ModelResponseInvalid as error:
        kept.findings.append(unusable("rewrite_invalid", error))
        return kept
    # A rewrite asked for terms alone replaces a passed script only when it explains one of them.
    unexplained = [finding for finding in still if finding.rule == "term_unexplained"]
    if _blocked(still) or (not unmet and len(unexplained) >= len(asked)):
        return dataclasses.replace(kept, rounds=rounds + 1)
    # A quote emptied before stays emptied only where the rewrite kept that cycle's quote empty.
    empty = [n for n in dropped if n <= len(revised["cycles"])]
    empty = [n for n in empty if not revised["cycles"][n - 1]["concept"]["quote"].strip()]
    return dataclasses.replace(_kept(revised, rounds + 1, found, still, empty), revised=True)


def _asks(key: str, **values: object) -> str:
    return fill(load_keyed("script-findings", FINDING_KEYS)[key], **values)


def _scene_rule(prompt: str, setting: str) -> str:
    """The script prompt for a video in this setting: each tagged rule only where it applies."""
    for tag, applies in SCENE_RULES.items():
        keep = r"\1" if applies(setting) else ""
        prompt = re.sub(rf"<{tag}>\n?(.*?)</{tag}>\n?", keep, prompt, flags=re.DOTALL)
    return prompt


def _panel_limits(setting: str) -> dict:
    if setting != PANEL_SETTING:
        return {}
    return dict(
        panel_words=MAX_PANEL_WORDS,
        text_words=MAX_PANEL_TEXT_WORDS,
        max_tasks=MAX_TASKS,
        code_lines=MAX_CODE_LINES,
        code_chars=MAX_CODE_CHARS,
        review_lines=MAX_REVIEW_LINES,
    )


def _opener_rule(total: int) -> str:
    """The hook rule, read first in one zone; a video of a series may also place itself in it."""
    rule = load_prompt("script-opener")
    return f"{rule} {load_prompt('script-opener-series')}" if total > 1 else rule


def _kept(
    script: dict, rounds: int, found: dict, findings: list[Finding], dropped: list[int]
) -> WrittenScript:
    """The script to keep, its verdict, its open code findings, and its cycles' dropped quotes."""
    open_findings = [{"rule": finding.rule, "message": finding.message} for finding in findings]
    return WrittenScript(
        script,
        rounds,
        found["passed"],
        found["criteria"],
        open_findings,
        list(dropped),
        kept_round=rounds,
        score=found["score"],
    )


def _quotes_dropped(option: tuple, assessed: Any) -> tuple[tuple, list[int]]:
    """The option with every quote not found in the document emptied, and their cycles.

    Only after the last rewrite, and only when that leaves nothing blocking: so the script still
    keeps a verified quote, since none at all is blocking. On the bench of 2026-11-26 all 3 failed
    scripts of 10 failed on one quote alone (owner, 2026-11-26). Otherwise the option is unchanged.
    """
    answer, _, findings = option
    unfound = [f.parts[0][0] for f in findings if f.rule == "quote_not_found"]
    if not unfound:
        return option, []
    without = copy.deepcopy(answer)
    for number in unfound:
        without["cycles"][number - 1]["concept"]["quote"] = ""
    dropped = assessed(without)
    if any(finding.blocking for finding in dropped[2]):
        return option, []
    return dropped, unfound


def review_script(
    client: Any, ledger: CostLedger, video_id: str, document_text: str, script: dict
) -> dict:
    """The evaluator's verdict on what a script reads aloud, given the document, both as data."""
    read = {
        "opener": script["opener"],
        "cycles": [
            {
                "cycle": number,
                "situation": cycle["situation"]["narration"],
                "concept": {key: cycle["concept"][key] for key in ("name", "narration", "quote")},
                "consequence": cycle["consequence"]["narration"],
            }
            for number, cycle in enumerate(script["cycles"], start=1)
        ],
        "closing": {key: script["closing"][key] for key in ("summary", "kind", "cta")},
    }
    return call_evaluator(
        client,
        ledger,
        video_id,
        system=load_prompt("script-evaluator"),
        user=document_block(document_text)
        + "\n\n"
        + data_block("script", json.dumps(read, ensure_ascii=False)),
        model=ScriptReview,
        schema_name="script_review",
        max_tokens=EVALUATOR_MAX_TOKENS,
    )


def _remark_finding(remark: dict, cycles: int) -> Finding:
    """An unmet criterion as a finding that rewrites only the part its evidence names."""
    number, beat = remark["cycle"], remark["beat"]
    if beat in BEATS and 1 <= number <= cycles:
        parts, where = ((number, beat),), f"cycle {number} {beat}"
    elif beat in ("opener", "closing"):
        parts, where = ((0, beat),), f"the {beat}"
    else:
        parts, where = (), "the whole script"
    message = f"A reviewer, on {where} ({remark['id']}): {remark['evidence']}"
    return Finding("evaluator", message, parts, False)


def _findings(script: dict, target_words: int, document_text: str, setting: str) -> list[Finding]:
    """Clean the script for reading, and list what its code checks find in it."""
    _clean(script, setting)
    for cycle in script["cycles"]:
        _align_anchors(cycle["concept"])
    findings = list(_broken_rules(script, target_words))
    quoted = 0
    for number, cycle in enumerate(script["cycles"], start=1):
        quote = cycle["concept"]["quote"]
        if not quote.strip():
            continue
        quoted += 1
        if not quote_in_document(quote, document_text):
            findings.append(
                Finding(
                    "quote_not_found",
                    f'Cycle {number} concept quote "{quote}" is not in the document; '
                    + _asks("quote_missing", min_words=MIN_QUOTE_WORDS),
                    ((number, "quote"),),
                )
            )
    if not quoted:
        findings.append(
            Finding(
                "quote_none",
                "No concept has a quote; " + _asks("quote_missing", min_words=MIN_QUOTE_WORDS),
                tuple((number, "quote") for number in range(1, len(script["cycles"]) + 1)),
            )
        )
    for number, beat, sentence, terms in unexplained(script):
        said = ", ".join(f'"{term}"' for term in terms)
        findings.append(
            Finding(
                "term_unexplained",
                f'Cycle {number} {beat} first says {said} unexplained, in: "{sentence}"; '
                + _asks("term_unexplained"),
                ((number, beat),),
                blocking=False,
            )
        )
    return findings


def _part_name(part: tuple[int, str]) -> str:
    number, name = part
    if number == 0:
        return f"the {name}"
    if name == "quote":
        return f"the quote of cycle {number} concept"
    return f"cycle {number} {name}"


def _rewrite_request(findings: list[Finding]) -> tuple[str, list[tuple[int, str]]]:
    """One feedback message with every finding, and the parts its rewrite replaces."""
    parts = list(dict.fromkeys(part for finding in findings for part in finding.parts))
    if any(not finding.parts for finding in findings):
        parts = []
    reply = fill(
        load_prompt("script-feedback"),
        parts=", ".join(_part_name(part) for part in parts) if parts else "the whole script",
        feedback=data_block("feedback", "\n".join(f"- {f.message}." for f in findings)),
    )
    return reply, parts


def _words(script: dict) -> int:
    return sum(len(segment.split()) for segment in narrated_segments(script))


def _spliced(first: dict, rewrite: dict, parts: list[tuple[int, str]]) -> dict:
    """The first script with the named parts taken from the rewrite."""
    spliced = copy.deepcopy(first)
    for number, part in parts:
        if number == 0:
            spliced[part] = copy.deepcopy(rewrite[part])
        elif part == "quote":
            quote = rewrite["cycles"][number - 1]["concept"]["quote"]
            spliced["cycles"][number - 1]["concept"]["quote"] = quote
        else:
            spliced["cycles"][number - 1][part] = copy.deepcopy(rewrite["cycles"][number - 1][part])
    return spliced


def _clean(script: dict, setting: str) -> None:
    """Drop what is not read aloud, and keep each situation's scene as it may be drawn there.

    A scene that shows what the one before showed is marked, never rejected (scenes.mark_repeats),
    and so is one whose prop was relabeled to the label the video first gave it
    (scenes.same_labels).
    """
    script["opener"] = spoken(script["opener"])
    for cycle in script["cycles"]:
        for beat in BEATS:
            cycle[beat]["narration"] = spoken(FIELD_LEAK.sub("", cycle[beat]["narration"]))
        situation = cycle["situation"]
        situation["scene"] = drawn_scene(situation["scene"], setting)
    scenes = [cycle["situation"]["scene"] for cycle in script["cycles"]]
    mark_repeats(scenes)
    same_labels(scenes, setting)
    for part in ("summary", "cta"):
        script["closing"][part] = spoken(script["closing"][part])


def _unspoken(text: str) -> str:
    """The passage that is not meant to be read, quoted for the finding, or "" when there is none.

    It reaches the rewrite request and ScriptRejected.messages, never the error's text.
    """
    found = NOT_SPOKEN.search(text)
    if not found:
        return ""
    return f': "{text[max(0, found.start() - 40) : found.end() + 40].strip()}"'


def _phrase_at(read: str, low: int, start: int, end: int) -> tuple[str, int] | None:
    """The shortest phrase first read at a word from start to before end, else from low to start.

    Returns the phrase with its word, or None when every phrase there is read earlier.
    """
    words = read.split()
    for at in [*range(start, min(end, len(words))), *range(low, start)]:
        for size in range(1, 5):
            phrase = " ".join(words[at : at + size])
            if anchor_at(read, phrase) == at:
                return phrase, at
    return None


def aligned(read: str, anchors: list[str], *, in_order: bool) -> tuple[list[str], list[int]]:
    """Each anchor with the word where it is read, replacing the ones the narration does not read.

    An anchor not read, or in order read before the one before it, becomes a phrase of the
    narration read between its neighbors, spread evenly when several follow one another. The real
    run of 2026-11-19 read 5 of a map's 7 anchors nowhere, and borrowing a neighbor's anchor
    showed them all at once.
    """
    words = len(read.split())
    at: list[int | None] = [
        anchor_at(read, anchor) if anchor.strip() else None for anchor in anchors
    ]
    if in_order:
        last = -1
        for index, found in enumerate(at):
            if found is not None and found < last:
                at[index] = None
            elif found is not None:
                last = found
    fixed = list(anchors)
    index = 0
    while index < len(at):
        if at[index] is not None:
            index += 1
            continue
        end = index
        while end < len(at) and at[end] is None:
            end += 1
        before = at[index - 1] if index else None
        after = at[end] if end < len(at) else words
        if before is not None and after <= before:
            after = words
        start, offset, count = (
            (before, 1, end - index) if before is not None else (0, 0, end - index)
        )
        last = start if before is not None else -1
        for step in range(count):
            target = start + (after - start) * (step + offset) // (count + offset)
            limit = after + 1 if in_order else words
            found = _phrase_at(read, last + 1, max(target, last + 1), limit)
            if found is None:
                previous = index + step - 1
                found = (fixed[previous], at[previous]) if previous >= 0 else ("", 0)
            fixed[index + step], at[index + step] = found
            last = found[1]
        index = end
    return fixed, [found or 0 for found in at]


def _stage_by_reading(visual: dict, read: str) -> None:
    """Stage each part of a map where read names it: steps in order, the rest as read."""
    parts = parts_of(visual)
    steps = visual["kind"] == "steps"
    order = list(range(len(parts)))
    if not steps:
        order.sort(key=lambda index: parts[index]["stage"])
    anchors, at = aligned(read, [parts[index]["anchor"] for index in order], in_order=steps)
    words = sorted(set(at))
    for index, anchor, word in zip(order, anchors, at, strict=True):
        parts[index]["anchor"], parts[index]["stage"] = anchor, words.index(word) + 1


def _align_anchors(concept: dict) -> None:
    """Time every part of a concept's map by where its narration reads it.

    The real model named parts out of their stage order, or by a phrase it never read, in 3 of 10
    bench scripts. So a map's stages follow the reading: steps keep their order, and the rest
    show as read. What the narration never names is not shown, so the screen follows the voice;
    a map with fewer than 2 parts named keeps them all, spread across its narration.
    """
    visual = concept["map"]
    trim_visual(visual)
    if not shows_map(concept):
        return
    read = concept["narration"]
    named = [
        part
        for part in parts_of(visual)
        if part["anchor"].strip() and anchor_at(read, part["anchor"]) is not None
    ]
    if 2 <= len(named) < len(parts_of(visual)):
        keep_parts(visual, named)
    _stage_by_reading(visual, read)


def _label_key(text: str) -> str:
    """A name as compared: without case, spacing or punctuation."""
    return " ".join(re.findall(r"\w+", text.casefold()))


def summary_concepts(script: dict) -> tuple[list[str], list[str]]:
    """The concepts a summary card lists, and the phrase of the summary each shows from."""
    concepts = [name for name in script["closing"]["concepts"] if name.strip()]
    concepts = concepts[:MAX_SUMMARY_CONCEPTS]
    anchors, _ = aligned(script["closing"]["summary"], concepts, in_order=True)
    return concepts, anchors


def _broken_rules(script: dict, target_words: int) -> Iterator[Finding]:
    """Every rule the script breaks, in the order they are checked."""
    # The length first: a script far from it also breaks the length of every cycle it fills.
    words = _words(script)
    if abs(words - target_words) > target_words * WORD_TOLERANCE:
        yield Finding(
            "word_total", f"The narration has {words} words, far from the target of {target_words}"
        )
        return
    opener = ((0, "opener"),)
    if not script["opener"].strip():
        yield Finding("opener_missing", "A video needs its opener, the hook read first", opener)
    if unspoken := _unspoken(script["opener"]):
        yield Finding(
            "opener_unspoken", f"The opener holds text not meant to be read{unspoken}", opener
        )
    if len(zones(script["opener"])) > 1:
        yield Finding("opener_too_long", "The opener is too long to read over one card", opener)
    names = set()
    for number, cycle in enumerate(script["cycles"], start=1):
        whole = tuple((number, beat) for beat in BEATS)
        concept = cycle["concept"]
        names.add(_label_key(concept["name"]))
        if not concept["name"].strip() or any(not cycle[b]["narration"].strip() for b in BEATS):
            yield Finding(
                "beat_blank", f"Cycle {number} has a blank narration or concept name", whole
            )
            continue
        for beat in BEATS:
            if unspoken := _unspoken(cycle[beat]["narration"]):
                yield Finding(
                    "narration_unspoken",
                    f"Cycle {number} {beat} narration holds text not meant to be read{unspoken}",
                    ((number, beat),),
                )
        said = sum(len(cycle[beat]["narration"].split()) for beat in BEATS)
        if not MIN_CYCLE_WORDS <= said <= MAX_CYCLE_WORDS:
            yield Finding(
                "cycle_length",
                f"Cycle {number} reads {said} words, outside the {MIN_CYCLE_WORDS} to "
                f"{MAX_CYCLE_WORDS} words a cycle holds",
                whole,
            )
        if shows_map(concept) and (problem := visual_problem(concept["map"])):
            yield Finding(
                "map_invalid", f"Cycle {number} concept visual: {problem}", ((number, "concept"),)
            )
        if len(concept["quote"].split()) > MAX_QUOTE_WORDS:
            yield Finding(
                "quote_too_long",
                f"Cycle {number} quote is too long to read on screen",
                ((number, "quote"),),
            )
    closing = script["closing"]
    at_close = ((0, "closing"),)
    for part in ("summary", "cta"):
        unspoken = _unspoken(closing[part])
        if not closing[part].strip() or unspoken:
            yield Finding(
                "closing_unspoken",
                f"The closing {part} is blank or holds text not meant to be read{unspoken}",
                at_close,
            )
    unknown = [name for name in closing["concepts"] if _label_key(name) not in names]
    if unknown or not any(name.strip() for name in closing["concepts"]):
        named = ", ".join(f'"{name}"' for name in unknown)
        yield Finding(
            "summary_concepts",
            f"The summary names {named}, which no cycle names as its concept"
            if unknown
            else "The summary names no concept of the cycles",
            at_close,
        )
    cta = closing["cta"]
    if cta.strip() and (len(sentences(cta)) != 1 or len(zones(cta)) > 1):
        yield Finding(
            "cta_not_one_sentence",
            f"The closing line reads {len(sentences(cta))} sentences of {len(cta.split())} "
            f"words, not one sentence of at most {MAX_ZONE_WORDS}",
            at_close,
        )


def narrated_segments(script: dict) -> list[str]:
    """Every text read aloud, in order."""
    segments = [script["opener"]]
    for cycle in script["cycles"]:
        segments += [cycle[beat]["narration"] for beat in BEATS]
    segments += [script["closing"]["summary"], script["closing"]["cta"]]
    return [segment for segment in segments if segment.strip()]


def transcript(script: dict) -> str:
    """What is read aloud, with each quote where it appears on screen, in its own language."""
    parts = [script["opener"]]
    for cycle in script["cycles"]:
        parts += [
            cycle["situation"]["narration"],
            cycle["concept"]["narration"],
            cycle["concept"]["quote"],
            cycle["consequence"]["narration"],
        ]
    parts += [script["closing"]["summary"], script["closing"]["cta"]]
    return "\n\n".join(part for part in parts if part.strip())
