"""Thin Lambda entry points: read inputs from S3, call one pipeline step, store its outputs.

Each takes and returns the workflow state, which holds S3 keys and never media or document text.
"""

import json
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import boto3
from botocore.config import Config

from video_guide.cost import CostLedger
from video_guide.extract import extract_text
from video_guide.images import illustrate_script
from video_guide.limits import Limits
from video_guide.maps import MAP_BEATS, render_card, render_highlights, render_stages, stages_of
from video_guide.narration import media_seconds, narrate_segment
from video_guide.quotes import verify_quotes
from video_guide.render import build_timeline, narrated_zones, plan_segments, render_video
from video_guide.render_props import render_props as plan_render_props
from video_guide.script import transcript, write_script
from video_guide.series import PlannedVideo, plan_series
from video_guide.step_config import step_config

# A slow call fails here, well before Lambda's timeout, because a killed function records no spend.
# The workflow's retries with backoff take over.
BEDROCK_CONFIG = Config(read_timeout=120, retries={"total_max_attempts": 1})


def _bucket() -> str:
    return os.environ["BUCKET"]


def _read(s3: Any, key: str) -> bytes:
    return s3.get_object(Bucket=_bucket(), Key=key)["Body"].read()


def _read_json(s3: Any, key: str) -> Any:
    return json.loads(_read(s3, key))


def _write_json(s3: Any, key: str, value: Any) -> None:
    s3.put_object(
        Bucket=_bucket(),
        Key=key,
        Body=json.dumps(value, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json",
    )


def _recorded_usd(s3: Any, prefix: str) -> Decimal:
    """Add up cost records, which hold their amount in the key so that listing is enough."""
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=_bucket(), Prefix=prefix)
    return sum(
        (
            Decimal(item["Key"].rsplit("/", 1)[1])
            for page in pages
            for item in page.get("Contents", [])
        ),
        Decimal(0),
    )


@contextmanager
def step_ledger(s3: Any, owner_id: str, step: str) -> Iterator[CostLedger]:
    """Give a step all recorded spend, and record what it spends even if it then fails.

    Every attempt writes its own record, so a retry adds to the total instead of replacing it.
    """
    # ponytail: steps running at once can each see the same total, so the limit can be passed by
    # a few calls. The workflow's concurrency caps that overshoot at a few cents.
    ledger = CostLedger(
        limit_usd=Decimal(os.environ["SPEND_LIMIT_USD"]),
        spent_usd=_recorded_usd(s3, "costs/"),
    )
    try:
        yield ledger
    finally:
        spent = ledger.video_total(owner_id)
        if spent:
            key = f"costs/{owner_id}/{step}/{uuid4().hex}/{spent}"
            s3.put_object(Bucket=_bucket(), Key=key, Body=b"")


def extract(event: dict, _context: object) -> dict:
    s3 = boto3.client("s3")
    document_key = event["document_key"]
    # An upload is stored at uploads/<document id>/<file name>.
    _, document_id, filename = document_key.split("/", 2)
    text_key = f"documents/{document_id}/text.txt"
    s3.put_object(
        Bucket=_bucket(),
        Key=text_key,
        Body=extract_text(filename, _read(s3, document_key)).encode("utf-8"),
        ContentType="text/plain; charset=utf-8",
    )
    return {"document_key": document_key, "document_id": document_id, "text_key": text_key}


def plan(event: dict, _context: object) -> dict:
    s3 = boto3.client("s3")
    limits = Limits(
        max_videos=int(os.environ["MAX_VIDEOS"]),
        min_minutes=int(os.environ["MIN_MINUTES"]),
        max_minutes=int(os.environ["MAX_MINUTES"]),
    )
    document_id = event["document_id"]
    text = _read(s3, event["text_key"]).decode("utf-8")
    with step_ledger(s3, document_id, "plan") as ledger:
        series = plan_series(
            boto3.client("bedrock-runtime", config=BEDROCK_CONFIG),
            ledger,
            document_id,
            text,
            limits,
        )
    total = len(series.videos)
    return {
        **event,
        "videos": [
            {
                "video_id": f"{document_id}-{position}",
                "title": video.title,
                "summary": video.summary,
                "minutes": video.minutes,
                "position": position,
                "total": total,
            }
            for position, video in enumerate(series.videos, start=1)
        ],
    }


def script(event: dict, _context: object) -> dict:
    s3 = boto3.client("s3")
    video = event["video"]
    video_id = video["video_id"]
    text = _read(s3, event["text_key"]).decode("utf-8")
    client = boto3.client("bedrock-runtime", config=BEDROCK_CONFIG)
    with step_ledger(s3, video_id, "script") as ledger:
        written = write_script(
            client,
            ledger,
            video_id,
            text,
            PlannedVideo(video["title"], video["summary"], video["minutes"]),
            position=video["position"],
            total=video["total"],
        )
        verified = verify_quotes(client, ledger, video_id, text, written)
    script_key = f"videos/{video_id}/script.json"
    _write_json(s3, script_key, verified)
    return {**event, "script_key": script_key}


def illustrate(event: dict, _context: object) -> dict:
    s3 = boto3.client("s3")
    video_id = event["video"]["video_id"]
    written = _read_json(s3, event["script_key"])
    client = boto3.client("bedrock-runtime", config=BEDROCK_CONFIG)
    with step_ledger(s3, video_id, "illustrate") as ledger:
        visuals = illustrate_script(client, s3, ledger, video_id, _bucket(), written)
    return {**event, "visuals": visuals}


def maps(event: dict, _context: object) -> dict:
    s3 = boto3.client("s3")
    video_id = event["video"]["video_id"]
    visuals = dict(event["visuals"])
    written = _read_json(s3, event["script_key"])

    def upload(visual: str, image: Path) -> None:
        key = f"videos/{video_id}/maps/{visual}.png"
        s3.upload_file(str(image), _bucket(), key)
        visuals[visual] = key

    for number, cycle in enumerate(written["cycles"], start=1):
        for beat in MAP_BEATS:
            concept_map = cycle[beat]["map"]
            with tempfile.TemporaryDirectory() as directory:
                # The quote is read on screen in its own language, never aloud.
                caption = cycle[beat].get("quote", "")
                stages = render_stages(concept_map, Path(directory), caption)
                for stage, image in zip([0, *stages_of(concept_map)], stages, strict=True):
                    upload(f"map-{number}-{beat}-{stage}", image)
                for index, image in enumerate(
                    render_highlights(concept_map, Path(directory), caption)
                ):
                    upload(f"map-{number}-{beat}-h{index}", image)
    # Each card moment's reveals, the opener and the closing included.
    with tempfile.TemporaryDirectory() as directory:
        for segment in plan_segments(written):
            if segment.card and segment.visual not in visuals:
                upload(segment.visual, render_card(*segment.card, Path(directory) / "card.png"))
    return {**event, "visuals": visuals}


def audio_prefix(video_id: str) -> str:
    return f"videos/{video_id}/audio"


def narrate(event: dict, _context: object) -> dict:
    s3 = boto3.client("s3")
    polly = boto3.client("polly")
    video_id = event["video"]["video_id"]
    prefix = audio_prefix(video_id)
    timing = {}
    with step_ledger(s3, video_id, "narrate") as ledger:
        for key, text in narrated_zones(_read_json(s3, event["script_key"])):
            narrated = narrate_segment(
                polly, s3, ledger, video_id, _bucket(), f"{prefix}/{key}.mp3", text
            )
            timing[key] = narrated.duration_seconds
    timing_key = f"videos/{video_id}/timing.json"
    _write_json(s3, timing_key, timing)
    return {**event, "timing_key": timing_key, "audio_prefix": prefix}


def render(event: dict, _context: object) -> dict:
    s3 = boto3.client("s3")
    video_id = event["video"]["video_id"]
    timing = _read_json(s3, event["timing_key"])
    segments = plan_segments(_read_json(s3, event["script_key"]))
    timeline = build_timeline(segments, timing)
    # Runs started before narrate passed its prefix still find their audio at the default one.
    prefix = event.get("audio_prefix", audio_prefix(video_id))
    video_key = f"videos/{video_id}/video.mp4"
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        images = {}
        # Vector scenes have no stored image; render_video refuses them, and Remotion draws them.
        for visual in {shot.visual for shot in timeline.shots} & set(event["visuals"]):
            images[visual] = work / f"{visual}.png"
            s3.download_file(_bucket(), event["visuals"][visual], str(images[visual]))
        audio = {}
        for segment in segments:
            audio[segment.key] = work / f"{segment.key}.mp3"
            s3.download_file(_bucket(), f"{prefix}/{segment.key}.mp3", str(audio[segment.key]))
        output = work / "video.mp4"
        render_video(timeline, images, audio, output)
        duration = media_seconds(output)
        s3.upload_file(str(output), _bucket(), video_key)
    return {**event, "video_key": video_key, "duration_seconds": duration}


def render_props(event: dict, _context: object) -> dict:
    """Plan what the Remotion render draws. The Node render Lambda in video/ reads the props."""
    s3 = boto3.client("s3")
    video_id = event["video"]["video_id"]
    props = plan_render_props(
        plan_segments(_read_json(s3, event["script_key"])),
        _read_json(s3, event["timing_key"]),
        event["visuals"],
        event.get("audio_prefix", audio_prefix(video_id)),
    )
    props_key = f"videos/{video_id}/render-props.json"
    _write_json(s3, props_key, props)
    return {**event, "render_props_key": props_key}


def store_metadata(event: dict, _context: object) -> dict:
    """Store what the web app shows. S3 is enough for one tenant and a handful of videos."""
    s3 = boto3.client("s3")
    video = event["video"]
    video_id = video["video_id"]
    document_id = event["document_id"]
    # Planning the series served every video in it, so each carries an equal share.
    share = _recorded_usd(s3, f"costs/{document_id}/") / video["total"]
    metadata_key = f"videos/{video_id}/metadata.json"
    _write_json(
        s3,
        metadata_key,
        {
            "video_id": video_id,
            "title": video["title"],
            "position": video["position"],
            "total": video["total"],
            "document_id": document_id,
            "source_document": event["document_key"],
            "video_key": event["video_key"],
            "duration_seconds": event["duration_seconds"],
            "cost_usd": str(_recorded_usd(s3, f"costs/{video_id}/") + share),
            "transcript": transcript(_read_json(s3, event["script_key"])),
            "created_at": datetime.now(UTC).isoformat(),
            "steps": step_config(),
        },
    )
    return {"video_id": video_id, "metadata_key": metadata_key}
