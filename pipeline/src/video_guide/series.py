"""Decide topics, video count and durations from the document, within the limits.

Each round plans, runs the code checks, and sends a plan that passes them to the evaluator. A
failed check or the evaluator's remarks rerun the plan with that feedback, at most MAX_RERUNS times.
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
from video_guide.model_call import call_structured, data_block, document_block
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
    # The evaluator's remarks still open after the last rerun, and how many plans were written.
    remarks: list[dict] = field(default_factory=list)
    rounds: int = 1
    # False when the evaluator failed the last plan, with or without saying why.
    passed: bool = True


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
    history: tuple[tuple[str, str], ...] = ()
    for rounds in range(1, MAX_RERUNS + 2):
        response = call_structured(client, ledger, document_id, **request, history=history)
        checked = _checked(response, limits)
        if isinstance(checked, str):
            problem, feedback = checked, checked
        else:
            verdict = review_plan(client, ledger, document_id, document_text, checked, limits)
            if verdict["pass"]:
                return SeriesPlan(checked, [], rounds)
            if not verdict["remarks"]:
                # A fail with no remarks gives the rerun nothing to act on, so the plan stands.
                return SeriesPlan(checked, [], rounds, passed=False)
            problem, feedback = None, _remark_lines(verdict["remarks"])
        reply = fill(load_prompt("plan-feedback"), feedback=data_block("feedback", feedback))
        history = (*history, (json.dumps(response), reply))
    if problem:
        raise StageError("plan", problem)
    # Remarks alone never fail the stage: the last plan stands, and its remarks stay open.
    return SeriesPlan(checked, verdict["remarks"], rounds, passed=False)
