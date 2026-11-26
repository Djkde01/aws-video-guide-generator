"""Thin Lambda entry points: read inputs from S3, call one pipeline step, store its outputs.

Each takes and returns the workflow state, which holds S3 keys and never media or document text.
"""

import os
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from functools import partial
from typing import Any
from uuid import uuid4

import boto3
from botocore.config import Config

from video_guide import config
from video_guide.cost import CostLedger
from video_guide.extract import (
    DOCX_REJECTED,
    DocumentRejected,
    branch_of,
    clean_text,
    extension_of,
    extract_pdf,
    extract_plain_text,
)
from video_guide.limits import Limits
from video_guide.narration import narrate_segment
from video_guide.render import lay_out, narrated_zones, plan_segments
from video_guide.render_props import FPS, chunk_ranges
from video_guide.render_props import render_props as plan_render_props
from video_guide.script import transcript, write_script
from video_guide.series import PlannedVideo, plan_series
from video_guide.stage import (
    StageError,
    bucket,
    meta_key,
    planned_video,
    read,
    read_json,
    recorded_usd,
    write_json,
    write_meta,
)
from video_guide.step_config import step_config

# A slow call fails here, well before Lambda's timeout, because a killed function records no spend.
# The workflow's retries with backoff take over.
BEDROCK_CONFIG = Config(read_timeout=120, retries={"total_max_attempts": 1})


@contextmanager
def step_ledger(s3: Any, owner_id: str, step: str) -> Iterator[CostLedger]:
    """Give a step all recorded spend, and record what it spends even if it then fails.

    Every attempt writes its own record, so a retry adds to the total instead of replacing it.
    """
    # ponytail: steps running at once can each see the same total, so the limit can be passed by
    # a few calls. The workflow's concurrency caps that overshoot at a few cents.
    ledger = CostLedger(
        limit_usd=Decimal(os.environ["SPEND_LIMIT_USD"]),
        spent_usd=recorded_usd(s3, "costs/"),
    )
    try:
        yield ledger
    finally:
        spent = ledger.video_total(owner_id)
        if spent:
            key = f"costs/{owner_id}/{step}/{uuid4().hex}/{spent}"
            s3.put_object(Bucket=bucket(), Key=key, Body=b"")


def _ingest(event: dict, extract: Callable[[bytes], str]) -> dict:
    """Read the upload, extract its raw text, and store it for sanitize."""
    s3 = boto3.client("s3")
    document_key = event["document_key"]
    # An upload is stored at uploads/<document id>/<file name>.
    document_id = document_key.split("/", 2)[1]
    raw_key = f"documents/{document_id}/raw.txt"
    raw = extract(read(s3, document_key))
    s3.put_object(
        Bucket=bucket(),
        Key=raw_key,
        Body=raw.encode("utf-8"),
        ContentType="text/plain; charset=utf-8",
    )
    return {"document_key": document_key, "document_id": document_id, "raw_key": raw_key}


def ingest_text(event: dict, _context: object) -> dict:
    """The branch for .txt and .md uploads."""
    return _ingest(event, extract_plain_text)


def ingest_pdf(event: dict, _context: object) -> dict:
    return _ingest(event, extract_pdf)


def ingest_docx(_event: dict, _context: object) -> dict:
    """Word files are not supported yet: rejected before any read or model call."""
    raise DocumentRejected(DOCX_REJECTED)


def sanitize(event: dict, _context: object) -> dict:
    """Write the text every later stage reads, and the ingest fragment."""
    s3 = boto3.client("s3")
    document_key, document_id = event["document_key"], event["document_id"]
    text = clean_text(read(s3, event["raw_key"]).decode("utf-8"))
    text_key = f"documents/{document_id}/text.txt"
    s3.put_object(
        Bucket=bucket(),
        Key=text_key,
        Body=text.encode("utf-8"),
        ContentType="text/plain; charset=utf-8",
    )
    fragment = {
        "source_document": document_key,
        "extension": extension_of(document_key).lstrip("."),
        "characters": len(text),
    }
    write_meta(s3, document_id, "ingest", fragment)
    return {"document_key": document_key, "document_id": document_id, "text_key": text_key}


def extract(event: dict, _context: object) -> dict:
    """Compatibility entry point for the deployed workflow: its branch, then sanitize.

    T-workflow replaces it with a Choice over the ingest handlers, and deletes it.
    """
    return sanitize(_ingest(event, branch_of(event["document_key"])), None)


def plan(event: dict, _context: object) -> dict:
    """Plan the series, store it at documents/<id>/plan.json, and return its key and video ids."""
    s3 = boto3.client("s3")
    limits = Limits(
        max_videos=int(os.environ["MAX_VIDEOS"]),
        min_minutes=int(os.environ["MIN_MINUTES"]),
        max_minutes=int(os.environ["MAX_MINUTES"]),
    )
    document_id = event["document_id"]
    text = read(s3, event["text_key"]).decode("utf-8")
    # Checked before any paid call: sanitize already refuses both, so these only catch a bad state.
    if not text.strip():
        raise StageError("plan", "The document has no text to plan from.")
    if not (1 <= limits.max_videos and limits.min_minutes <= limits.max_minutes):
        raise StageError("plan", "The deployment's video limits contradict each other.")
    with step_ledger(s3, document_id, "plan") as ledger:
        series = plan_series(
            boto3.client("bedrock-runtime", config=BEDROCK_CONFIG),
            ledger,
            document_id,
            text,
            limits,
        )
    total = len(series.videos)
    videos = [
        {
            "video_id": f"{document_id}-{position}",
            "title": video.title,
            "summary": video.summary,
            "minutes": video.minutes,
            "position": position,
            "total": total,
        }
        for position, video in enumerate(series.videos, start=1)
    ]
    plan_key = f"documents/{document_id}/plan.json"
    write_json(s3, plan_key, {"videos": videos})
    # What the API reads per video; the summaries and minutes stay in plan.json.
    listed = [{key: v[key] for key in ("video_id", "title", "position", "total")} for v in videos]
    evaluator = {"passed": series.passed, "rounds": series.rounds, "remarks": series.remarks}
    write_meta(s3, document_id, "plan", {"videos": listed, "evaluator": evaluator})
    return {
        "document_key": event["document_key"],
        "document_id": document_id,
        "text_key": event["text_key"],
        "plan_key": plan_key,
        "video_ids": [video["video_id"] for video in videos],
    }


# What a per-video stage passes on: ids and keys, never the plan, the script or the text.
VIDEO_STATE = ("document_key", "document_id", "text_key", "plan_key", "video_id", "replay_of")


def script(event: dict, _context: object) -> dict:
    """Write the video's script, store it with its fragment, and return its key."""
    s3 = boto3.client("s3")
    video_id = event["video_id"]
    # Checked before any paid call: a replay id that cannot name the fragment's key.
    meta_key(video_id, "script")
    # A replay writes under its own id but plans from the run's video.
    video = planned_video(s3, event["plan_key"], event.get("replay_of", video_id), "script")
    text = read(s3, event["text_key"]).decode("utf-8")
    with step_ledger(s3, video_id, "script") as ledger:
        written = write_script(
            boto3.client("bedrock-runtime", config=BEDROCK_CONFIG),
            ledger,
            video_id,
            text,
            PlannedVideo(video["title"], video["summary"], video["minutes"]),
            position=video["position"],
            total=video["total"],
        )
    script_key = f"videos/{video_id}/script.json"
    write_json(s3, script_key, written.script)
    evaluator = {"passed": written.passed, "rounds": written.rounds, "remarks": written.remarks}
    write_meta(
        s3,
        video_id,
        "script",
        {
            "transcript": transcript(written.script),
            "steps": step_config(),
            "evaluator": evaluator,
            "findings": written.findings,
        },
    )
    return {**{key: event[key] for key in VIDEO_STATE if key in event}, "script_key": script_key}


def maps(event: dict, _context: object) -> dict:
    """The Map layout stage: lay out every concept graph once, from the script alone.

    It runs beside Narrate, so it never reads the timing. layout.json maps c<cycle>-concept to
    what maps.map_layout gives for that concept's graph and quote, and is {} with no graph.
    """
    s3 = boto3.client("s3")
    video_id = event["video_id"]
    # Checked before laying out: a replay id that cannot name the fragment's key.
    meta_key(video_id, "layout")
    layouts = lay_out(read_json(s3, event["script_key"]))
    layout_key = f"videos/{video_id}/layout.json"
    write_json(s3, layout_key, layouts)
    write_meta(
        s3, video_id, "layout", {"graphs": sum(laid is not None for laid in layouts.values())}
    )
    # A Parallel branch beside Narrate: the workflow joins both branches' keys for Assemble.
    return {**{key: event[key] for key in VIDEO_STATE if key in event}, "layout_key": layout_key}


def audio_prefix(video_id: str) -> str:
    return f"videos/{video_id}/audio"


# Errors the workflow's retry rules match by name: one is never retried, the other waits longer.
# Polly's ThrottlingException is a botocore class of that name.
NAMED_FOR_THE_WORKFLOW = ("SpendLimitExceeded", "ThrottlingException")


def narrate(event: dict, _context: object) -> dict:
    """Synthesize every zone of the script, a few at once, then store its timing and fragment."""
    s3 = boto3.client("s3")
    video_id = event["video_id"]
    # Checked before any paid call: a replay id that cannot name the fragment's key.
    meta_key(video_id, "narrate")
    zones = narrated_zones(read_json(s3, event["script_key"]))
    if not zones or any(not text.strip() for _, text in zones):
        raise StageError("narrate", "The script has a zone with nothing to read aloud.")
    # boto3 clients are safe to share between threads; their sessions are not.
    polly = boto3.client("polly")
    prefix = audio_prefix(video_id)
    with step_ledger(s3, video_id, "narrate") as ledger:
        say = partial(narrate_segment, polly, s3, ledger, video_id, bucket())
        with ThreadPoolExecutor(config.NARRATE_WORKERS) as pool:
            futures = [pool.submit(say, f"{prefix}/{key}.mp3", text) for key, text in zones]
            wait(futures, return_when=FIRST_EXCEPTION)
            # Zones not started yet are dropped; those in flight finish and record their spend.
            pool.shutdown(cancel_futures=True)
        failed = [
            (key, error)
            for (key, _), future in zip(zones, futures, strict=True)
            if not future.cancelled() and (error := future.exception())
        ]
        # An error the workflow names wins over any other, whichever zone it came from.
        for _, error in failed:
            if type(error).__name__ in NAMED_FOR_THE_WORKFLOW:
                raise error
        if failed:
            key, error = failed[0]
            raise StageError("narrate", f"Polly could not narrate the zone {key}.") from error
    # In the script's order, whatever order the workers finished in.
    timing = {
        key: future.result().duration_seconds
        for (key, _), future in zip(zones, futures, strict=True)
    }
    timing_key = f"videos/{video_id}/timing.json"
    write_json(s3, timing_key, timing)
    data = {
        "voice": config.NARRATION_VOICE,
        "zones": len(zones),
        "seconds": round(sum(timing.values()), 3),
    }
    write_meta(s3, video_id, "narrate", data)
    return {
        **{key: event[key] for key in VIDEO_STATE if key in event},
        "script_key": event["script_key"],
        "timing_key": timing_key,
        "audio_prefix": prefix,
    }


def render_props(event: dict, _context: object) -> dict:
    """The Assemble stage: join the script, timing and layout into the props video/ draws.

    It refuses a video over the duration limit before writing anything for the render, then
    returns the chunk ranges the render fans out over.
    """
    s3 = boto3.client("s3")
    video_id = event["video_id"]
    # Checked before reading: a replay id that cannot name the fragment's key.
    meta_key(video_id, "assemble")
    layouts = read_json(s3, event["layout_key"])
    if "chain" not in layouts:
        raise StageError(
            "assemble", "The layout holds no entry for the map of the video's concepts."
        )
    props = plan_render_props(
        plan_segments(read_json(s3, event["script_key"]), chained=layouts["chain"] is not None),
        read_json(s3, event["timing_key"]),
        layouts,
        event.get("audio_prefix", audio_prefix(video_id)),
    )
    # The last cheap place to stop a video: nothing for the render is written past this point.
    if props["durationInFrames"] > config.MAX_VIDEO_FRAMES:
        seconds, most = props["durationInFrames"] / FPS, config.MAX_VIDEO_FRAMES / FPS
        raise StageError(
            "assemble",
            f"The video lasts {seconds:.1f} seconds, over the {most:.1f} seconds a video may last.",
        )
    props_key = f"videos/{video_id}/render-props.json"
    write_json(s3, props_key, props)
    frames = props["durationInFrames"]
    chunks = chunk_ranges(frames)
    data = {"frames": frames, "chunks": len(chunks), "seconds": round(frames / FPS, 3)}
    write_meta(s3, video_id, "assemble", data)
    # store_metadata still reads the script; the render Map fans out over chunks.
    return {
        **{key: event[key] for key in VIDEO_STATE if key in event},
        "script_key": event["script_key"],
        "render_props_key": props_key,
        "chunks": chunks,
    }


def store_metadata(event: dict, _context: object) -> dict:
    """Store what the web app shows. S3 is enough for one tenant and a handful of videos."""
    s3 = boto3.client("s3")
    video_id = event["video_id"]
    video = planned_video(s3, event["plan_key"], video_id, "store_metadata")
    document_id = event["document_id"]
    # Planning the series served every video in it, so each carries an equal share.
    share = recorded_usd(s3, f"costs/{document_id}/") / video["total"]
    metadata_key = f"videos/{video_id}/metadata.json"
    write_json(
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
            "cost_usd": str(recorded_usd(s3, f"costs/{video_id}/") + share),
            "transcript": transcript(read_json(s3, event["script_key"])),
            "created_at": datetime.now(UTC).isoformat(),
            "steps": step_config(),
        },
    )
    return {"video_id": video_id, "metadata_key": metadata_key}
