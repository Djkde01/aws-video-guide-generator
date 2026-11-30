"""What every stage shares: reading and writing S3 by key, a typed early error, and its fragment.

A stage writes its metadata fragment at videos/<id>/meta/<stage>.json, or under documents/<id>/
for a document's stages, and never another stage's. S3 has no patch, so the API merges them.
"""

import json
import os
import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from video_guide.catalog import protagonist_of, setting_of

# Both become part of an S3 key, so neither may hold a slash, a dot or anything else.
STAGE_NAME = re.compile(r"[a-z][a-z_]{0,31}")
# A document id, or a video id: the document id and the video's position in the series, and
# -replay-<id> for a step replay.replay_step runs again apart from its run.
OWNER_ID = re.compile(r"[A-Za-z0-9]+(-\d+(-replay-[A-Za-z0-9]+)?)?")


class StageError(Exception):
    """A stage stopped before spending, with a reason that can be shown to the person."""

    def __init__(self, stage: str, reason: str):
        super().__init__(f"{stage}: {reason}")
        self.stage = stage
        self.reason = reason


def bucket() -> str:
    return os.environ["BUCKET"]


def read(s3: Any, key: str) -> bytes:
    return s3.get_object(Bucket=bucket(), Key=key)["Body"].read()


def read_json(s3: Any, key: str) -> Any:
    return json.loads(read(s3, key))


def planned_video(s3: Any, plan_key: str, video_id: str, stage: str) -> dict:
    """The Plan stage's entry for one video, read from plan.json by its id.

    A plan stored before settings existed, or naming one the catalog no longer holds, reads as
    the fallback setting and the first protagonist.
    """
    for video in read_json(s3, plan_key)["videos"]:
        if video["video_id"] == video_id:
            return {
                **video,
                "setting": setting_of(video.get("setting")),
                "protagonist": protagonist_of(video.get("protagonist")),
            }
    raise StageError(stage, f"The plan at {plan_key} holds no video {video_id}.")


def write_json(s3: Any, key: str, value: Any) -> None:
    s3.put_object(
        Bucket=bucket(),
        Key=key,
        Body=json.dumps(value, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json",
    )


def recorded_usd(s3: Any, prefix: str) -> Decimal:
    """Add up cost records, which hold their amount in the key so that listing is enough."""
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket(), Prefix=prefix)
    return sum(
        (
            Decimal(item["Key"].rsplit("/", 1)[1])
            for page in pages
            for item in page.get("Contents", [])
        ),
        Decimal(0),
    )


def meta_key(owner_id: str, stage: str) -> str:
    """Where a stage's fragment lives: under the video for a video id, else under the document."""
    if not STAGE_NAME.fullmatch(stage):
        raise ValueError(f"Not a stage name: {stage!r}")
    match = OWNER_ID.fullmatch(owner_id)
    if not match:
        raise ValueError(f"Not an owner id: {owner_id!r}")
    return f"{'videos' if match[1] else 'documents'}/{owner_id}/meta/{stage}.json"


def write_meta(s3: Any, owner_id: str, stage: str, data: dict) -> str:
    """Write the stage's own fragment once its artifact is stored, and return its key."""
    key = meta_key(owner_id, stage)
    written_at = datetime.now(UTC).isoformat()
    write_json(s3, key, {"stage": stage, "status": "done", "written_at": written_at, "data": data})
    return key
