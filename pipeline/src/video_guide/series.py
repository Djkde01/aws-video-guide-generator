"""Decide topics, video count and durations from the document, within the limits.

It plans and runs the code checks; a failed check reruns the plan with its reason, at most
MAX_RERUNS times. The plan that passes them goes to the evaluator once, and its remarks rerun the
plan once more, unevaluated. At most MAX_RERUNS + 2 plan calls and one evaluator call.
"""

import json
from dataclasses import dataclass, field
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
    call_structured,
    data_block,
    document_block,
)
from video_guide.prompts import fill, load_prompt
from video_guide.schemas import PLAN_REVIEW_SCHEMA, SERIES_SCHEMA
from video_guide.stage import StageError

MAX_OUTPUT_TOKENS = 2_000
EVALUATOR_MAX_TOKENS = 1_000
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
    # What the evaluator said of the one plan it read, and how many plans were written.
    remarks: list[dict] = field(default_factory=list)
    rounds: int = 1
    # False when the evaluator failed the plan it read, with or without saying why, or could not
    # be read.
    passed: bool = True
    # True when the plan kept is the rerun its remarks asked, which the evaluator never reads.
    revised: bool = False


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
    return call_structured(
        client,
        ledger,
        document_id,
        system=_with_limits("plan-evaluator", limits),
        user=f"{document_block(document_text)}\n\n{data_block('plan', plan_text)}",
        schema=PLAN_REVIEW_SCHEMA,
        schema_name="plan_review",
        max_tokens=EVALUATOR_MAX_TOKENS,
    )


def _remark_lines(remarks: list[dict]) -> str:
    def concerns(remark: dict) -> str:
        return f"Video {remark['video']}" if remark["video"] else "The series"

    return "\n".join(f"{concerns(remark)}: {remark['change']}" for remark in remarks)


def plan_series(
    client: Any, ledger: CostLedger, document_id: str, document_text: str, limits: Limits
) -> SeriesPlan:
    request = {
        "system": _with_limits(
            "plan", limits, settings=setting_lines(), protagonists=", ".join(PROTAGONISTS)
        ),
        "user": document_block(document_text),
        "schema": SERIES_SCHEMA,
        "schema_name": "series_plan",
        "max_tokens": MAX_OUTPUT_TOKENS,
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
    # The evaluator reads the plan that passes the checks once. A pass, a fail with no remarks or
    # an answer outside its schema keeps it; remarks rerun it once, and that rerun is never
    # evaluated: it is kept when it passes the checks, else the evaluated plan is.
    try:
        verdict = review_plan(client, ledger, document_id, document_text, checked, limits)
    except ModelResponseInvalid:
        return SeriesPlan(checked, [], rounds, passed=False)
    if verdict["pass"]:
        return SeriesPlan(checked, [], rounds)
    remarks = verdict["remarks"]
    if not remarks:
        return SeriesPlan(checked, [], rounds, passed=False)
    try:
        revised = _checked(rerun(response, _remark_lines(remarks)), limits)
    except ModelResponseInvalid:
        return SeriesPlan(checked, remarks, rounds, passed=False)
    if isinstance(revised, str):
        return SeriesPlan(checked, remarks, rounds + 1, passed=False)
    return SeriesPlan(revised, remarks, rounds + 1, passed=False, revised=True)
