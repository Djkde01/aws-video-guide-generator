"""Decide topics, video count and durations from the document, within the limits.

It plans and runs the code checks; a failed check reruns the plan with its reason, at most
MAX_RERUNS times. The plan that passes them goes to the evaluator once, which answers each rubric
criterion with 1 or 0; an unmet one reruns the plan once more, unevaluated. At most MAX_RERUNS + 2
plan calls and one evaluation, whose answer, when cut at max_tokens, is asked again at most
EVALUATOR_RETRIES times (model_call.call_evaluator): at most two evaluator calls.
"""

import json
from dataclasses import dataclass, field, replace
from typing import Any

from video_guide.catalog import (
    FALLBACK_SETTING,
    PROTAGONISTS,
    protagonist_of,
    setting_lines,
    setting_of,
)
from video_guide.cost import CostLedger
from video_guide.limits import Limits
from video_guide.model_call import (
    ModelResponseInvalid,
    call_evaluator,
    call_structured,
    data_block,
    document_block,
    unusable,
)
from video_guide.prompts import WRITER, fill, load_prompt
from video_guide.schemas import (
    PLAN_CRITERIA,
    PlanReview,
    series_model,
    unmet_with_evidence,
    verdict,
)
from video_guide.stage import StageError

MAX_OUTPUT_TOKENS = 2_000
EVALUATOR_MAX_TOKENS = 2_000
MAX_RERUNS = 2


@dataclass(frozen=True)
class PlannedVideo:
    title: str
    summary: str
    minutes: int
    # The place every situation of the video happens in, and the person in it, from the catalog.
    setting: str = FALLBACK_SETTING
    protagonist: str = PROTAGONISTS[0]


@dataclass(frozen=True)
class SeriesPlan:
    videos: list[PlannedVideo]
    # Each criterion's result on the one plan the evaluator read, and how many plans were written.
    criteria: list[dict] = field(default_factory=list)
    rounds: int = 1
    # False when any criterion was not met, or the evaluator could not be read.
    passed: bool = True
    # How many criteria the plan met of how many, or None when the evaluator could not be read.
    score: dict | None = None
    # True when the plan kept is the rerun its unmet criteria asked, which the evaluator never
    # reads.
    revised: bool = False
    # Each model answer that could not be read, by rule and why, as the script's findings.
    findings: list[dict] = field(default_factory=list)


def _checked(response: dict, limits: Limits) -> list[PlannedVideo] | str:
    """The plan within the limits, or why it cannot be used."""
    videos = response["videos"][: limits.max_videos]
    if not videos:
        return "The plan holds no videos"
    if any(not video["title"].strip() or not video["summary"].strip() for video in videos):
        return "A planned video has no title or summary"
    return [
        PlannedVideo(
            title=video["title"],
            summary=video["summary"],
            minutes=int(min(max(video["minutes"], limits.min_minutes), limits.max_minutes)),
            setting=setting_of(video.get("setting")),
            protagonist=protagonist_of(video.get("protagonist")),
        )
        for video in videos
    ]


def _with_limits(prompt: str, limits: Limits, **values: object) -> str:
    return fill(
        load_prompt(prompt),
        max_videos=limits.max_videos,
        min_minutes=limits.min_minutes,
        max_minutes=limits.max_minutes,
        **values,
    )


def review_plan(
    client: Any,
    ledger: CostLedger,
    document_id: str,
    document_text: str,
    videos: list,
    limits: Limits,
) -> dict:
    """The evaluator's verdict on a plan, given the document. Both reach it as data.

    It is told the planner's limits: on the real run of 2026-11-26 it asked a 1-video plan for
    more videos in every round, which the limits forbid and the code would have dropped.
    """
    shown = [
        {"position": position, "title": v.title, "summary": v.summary, "minutes": v.minutes}
        for position, v in enumerate(videos, start=1)
    ]
    plan_text = json.dumps({"videos": shown}, ensure_ascii=False)
    return call_evaluator(
        client,
        ledger,
        document_id,
        system=_with_limits("plan-evaluator", limits),
        user=f"{document_block(document_text)}\n\n{data_block('plan', plan_text)}",
        model=PlanReview,
        schema_name="plan_review",
        max_tokens=EVALUATOR_MAX_TOKENS,
    )


def _unmet_lines(unmet: list[dict]) -> str:
    def concerns(result: dict) -> str:
        return f"Video {result['video']}" if result["video"] else "The series"

    return "\n".join(f"{concerns(r)} ({r['id']}): {r['evidence']}" for r in unmet)


def plan_series(
    client: Any, ledger: CostLedger, document_id: str, document_text: str, limits: Limits
) -> SeriesPlan:
    request = {
        "system": _with_limits(
            "plan", limits, settings=setting_lines(), protagonists=", ".join(PROTAGONISTS)
        ),
        "user": document_block(document_text),
        "model": series_model(),
        "schema_name": "series_plan",
        "max_tokens": MAX_OUTPUT_TOKENS,
        "role": WRITER,
    }

    # Every rerun holds every plan before it, each followed by its feedback.
    history: tuple[tuple[str, str], ...] = ()

    def rerun(response: dict, feedback: str) -> dict:
        nonlocal history
        reply = fill(load_prompt("plan-feedback"), feedback=data_block("feedback", feedback))
        history = (*history, (json.dumps(response), reply))
        return call_structured(client, ledger, document_id, **request, history=history)

    response = call_structured(client, ledger, document_id, **request)
    checked = _checked(response, limits)
    rounds = 1
    # A failed check reruns the plan with its reason, at most MAX_RERUNS times.
    while isinstance(checked, str) and rounds <= MAX_RERUNS:
        response = rerun(response, checked)
        checked = _checked(response, limits)
        rounds += 1
    if isinstance(checked, str):
        raise StageError("plan", checked)
    # The evaluator reads the plan that passes the checks once; an answer cut at max_tokens is
    # asked again once first. Every criterion met, or an answer still unreadable, keeps it; unmet
    # criteria rerun it once with their evidence, and that rerun is never evaluated: it is kept
    # when it passes the checks, else the evaluated plan is.
    try:
        review = review_plan(client, ledger, document_id, document_text, checked, limits)
    except ModelResponseInvalid as error:
        return SeriesPlan(
            checked, [], rounds, passed=False, findings=[unusable("evaluator_invalid", error)]
        )
    found = verdict(review, PLAN_CRITERIA)
    kept = SeriesPlan(checked, found["criteria"], rounds, found["passed"], found["score"])
    unmet = unmet_with_evidence(found["criteria"])
    if not unmet:
        return kept
    try:
        revised = _checked(rerun(response, _unmet_lines(unmet)), limits)
    except ModelResponseInvalid as error:
        return replace(kept, findings=[unusable("rerun_invalid", error)])
    if isinstance(revised, str):
        return replace(kept, rounds=rounds + 1)
    return replace(kept, videos=revised, rounds=rounds + 1, revised=True)
