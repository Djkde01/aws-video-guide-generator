"""The web app's routes, on one Lambda behind a function URL, which leaves all checks to this code.

A generation is named after its document, so starting one twice cannot spend twice.
"""

import base64
import hmac
import json
import os
import re
import unicodedata
from datetime import UTC, datetime
from functools import cache
from pathlib import PurePath
from typing import Any
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from video_guide import config, progress
from video_guide.stage import meta_key, read_json, recorded_usd

UPLOAD_SECONDS = 300
PLAYBACK_SECONDS = 3600
# Slashes would change the key, and S3 reads ${filename} in a post as a variable.
FILE_NAME = re.compile(r"[^/\\$\x00-\x1f\x7f]{1,200}\.(pdf|txt|md)", re.IGNORECASE)
DOCUMENT_KEY = re.compile(r"uploads/([0-9a-f]{32})/[^/]+")
METADATA_FILE = "/metadata.json"
# A video built from stage fragments is finished once Concat has written its own.
FINISHED_FILE = "/meta/concat.json"
VIDEO_KEY = re.compile(r"videos/([^/]+)/(?:metadata\.json|meta/concat\.json)")
SUMMARY_FIELDS = (
    "video_id",
    "title",
    "position",
    "total",
    "document_id",
    "duration_seconds",
    "cost_usd",
    "created_at",
)


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _bucket() -> str:
    return os.environ["BUCKET"]


def _s3() -> Any:
    # The regional address, because a new bucket's global one redirects, and a browser's post
    # does not survive that redirect.
    return boto3.client(
        "s3",
        endpoint_url=f"https://s3.{os.environ['AWS_REGION']}.amazonaws.com",
        config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
    )


@cache
def _access_code() -> str:
    """Read once per Lambda instance, so a changed code applies from the next cold start."""
    secret = boto3.client("secretsmanager").get_secret_value(
        SecretId=os.environ["ACCESS_CODE_SECRET"]
    )
    return secret["SecretString"]


def _authorized(event: dict) -> bool:
    given = event.get("headers", {}).get("x-access-code", "")
    return bool(given) and hmac.compare_digest(given.encode(), _access_code().encode())


def _response(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(body, ensure_ascii=False),
    }


def _body(event: dict) -> dict:
    raw = event.get("body") or ""
    try:
        # Function URLs encode bodies with a content type they do not take for text.
        body = json.loads(base64.b64decode(raw) if event.get("isBase64Encoded") else raw)
    except ValueError as error:
        raise ApiError(400, "The request body must be JSON.") from error
    if not isinstance(body, dict):
        raise ApiError(400, "The request body must be a JSON object.")
    return body


def _exists(s3: Any, key: str) -> bool:
    # Reading a missing key would answer access denied, because the role cannot list by key alone.
    listed = s3.list_objects_v2(Bucket=_bucket(), Prefix=key, MaxKeys=1)
    return any(item["Key"] == key for item in listed.get("Contents", []))


def _fragment(s3: Any, owner_id: str, stage: str) -> dict:
    fragment = read_json(s3, meta_key(owner_id, stage))
    if not isinstance(fragment, dict) or not isinstance(fragment.get("data"), dict):
        raise ValueError(f"The {stage} fragment of {owner_id} is not an object with data")
    return fragment


def _checked(value: Any, kind: type | tuple[type, ...]) -> Any:
    if isinstance(value, bool) or not isinstance(value, kind):
        raise TypeError(f"{value!r} is not a {kind}")
    return value


def _own_video_key(video_id: str) -> str:
    return f"videos/{video_id}/video.mp4"


def _from_fragments(s3: Any, video_id: str) -> dict:
    """The same record the legacy metadata file holds, merged from the stages' fragments.

    Fragments are untrusted data: a missing or malformed one raises, and the video is left out.
    """
    document_id = video_id.rsplit("-", 1)[0]
    concat = _fragment(s3, video_id, "concat")
    finished = concat["data"]
    planned = _fragment(s3, document_id, "plan")["data"]["videos"]
    video = next((v for v in _checked(planned, list) if v["video_id"] == video_id), None)
    if video is None:
        raise KeyError(f"The plan has no video {video_id}")
    # The signed URL may only ever point at this video's own file.
    video_key = _checked(finished["video_key"], str)
    if video_key != _own_video_key(video_id):
        raise ValueError(f"{video_id} names a video outside its own: {video_key!r}")
    total = _checked(video["total"], int)
    if total < 1:
        raise ValueError(f"The plan of {video_id} counts {total} videos")
    # Planning served every video of the series, so each carries an equal share of its cost.
    share = recorded_usd(s3, f"costs/{document_id}/") / total
    cost = recorded_usd(s3, f"costs/{video_id}/") + share
    ingested = _fragment(s3, document_id, "ingest")["data"]
    return {
        "video_id": video_id,
        "title": _checked(video["title"], str),
        "position": _checked(video["position"], int),
        "total": total,
        "document_id": document_id,
        "source_document": _checked(ingested["source_document"], str),
        "video_key": video_key,
        "duration_seconds": _checked(finished["duration_seconds"], (int, float)),
        "cost_usd": str(cost),
        "transcript": _checked(_fragment(s3, video_id, "script")["data"]["transcript"], str),
        "created_at": _checked(concat["written_at"], str),
    }


def _video(s3: Any, video_id: str, finished: bool, legacy: bool) -> dict | None:
    """A finished video from its fragments, else from the metadata file stored before them."""
    if finished:
        try:
            return _from_fragments(s3, video_id)
        # ponytail: an unreadable key also lands here, so a throttled read hides a video until the
        # next request. Log it if that ever happens on stage.
        except (ClientError, LookupError, TypeError, ValueError):
            pass
    if not legacy:
        return None
    metadata = read_json(s3, f"videos/{video_id}{METADATA_FILE}")
    # The same rule as the fragments: the signed URL may only ever point at this video's own file.
    if not isinstance(metadata, dict) or metadata.get("video_key") != _own_video_key(video_id):
        return None
    return metadata


def _stored_videos(s3: Any, prefix: str) -> list[dict]:
    # ponytail: a few reads per video and a scan of every media key, fine for a handful of videos.
    # Move metadata to DynamoDB if this gets slow.
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=_bucket(), Prefix=prefix)
    found: dict[str, set[str]] = {}
    for page in pages:
        for item in page.get("Contents", []):
            match = VIDEO_KEY.fullmatch(item["Key"])
            if match:
                found.setdefault(match[1], set()).add(item["Key"])
    videos = [
        _video(s3, video_id, f"videos/{video_id}{FINISHED_FILE}" in keys,
               f"videos/{video_id}{METADATA_FILE}" in keys)
        for video_id, keys in found.items()
    ]  # fmt: skip
    return [video for video in videos if video]


def _summary(metadata: dict) -> dict:
    return {
        **{field: metadata[field] for field in SUMMARY_FIELDS},
        "document_name": PurePath(metadata["source_document"]).name,
    }


def _create_upload(event: dict) -> dict:
    body = _body(event)
    filename, size = body.get("filename"), body.get("size")
    if not isinstance(filename, str) or not FILE_NAME.fullmatch(filename):
        raise ApiError(400, "Upload a PDF, TXT or MD file, with no / \\ or $ in its name.")
    if not isinstance(size, int) or not 0 < size <= config.MAX_DOCUMENT_BYTES:
        limit_mb = config.MAX_DOCUMENT_BYTES // (1024 * 1024)
        raise ApiError(400, f"The file must not be empty, and the limit is {limit_mb} MB.")
    key = f"uploads/{uuid4().hex}/{unicodedata.normalize('NFC', filename)}"
    # The size given above only saves a wasted upload. This signed condition is what S3 enforces.
    post = _s3().generate_presigned_post(
        _bucket(),
        key,
        Conditions=[["content-length-range", 1, config.MAX_DOCUMENT_BYTES]],
        ExpiresIn=UPLOAD_SECONDS,
    )
    return _response(
        201, {"document_key": key, "upload_url": post["url"], "fields": post["fields"]}
    )


def _find_execution(states: Any, generation_id: str) -> dict | None:
    machine = os.environ["WORKFLOW_ARN"].replace(":stateMachine:", ":execution:")
    try:
        return states.describe_execution(executionArn=f"{machine}:{generation_id}")
    except ClientError as error:
        if error.response["Error"]["Code"] != "ExecutionDoesNotExist":
            raise
        return None


def _started_today(states: Any, workflow: str) -> int:
    """Count every start, failed ones too, because they also spent. A day is a UTC day."""
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    count = 0
    # The newest come first, so the scan ends at the first earlier day.
    for page in states.get_paginator("list_executions").paginate(stateMachineArn=workflow):
        for execution in page["executions"]:
            if execution["startDate"] < today:
                return count
            count += 1
    return count


def _start_generation(event: dict) -> dict:
    key = _body(event).get("document_key")
    match = DOCUMENT_KEY.fullmatch(key) if isinstance(key, str) else None
    if not match:
        raise ApiError(400, "Give the document key returned by the upload.")
    if not _exists(_s3(), key):
        raise ApiError(404, "The document was not uploaded.")
    states = boto3.client("stepfunctions")
    # Before the cap, so a repeated click gets its own answer even when the day's cap is used up.
    existing = _find_execution(states, match[1])
    if existing and existing["status"] != "RUNNING":
        raise ApiError(409, "This document was already generated. Upload it again.")
    if existing:
        return _response(202, {"generation_id": match[1]})
    workflow = os.environ["WORKFLOW_ARN"]
    # ponytail: requests at once all read the same count, so each can pass the cap, for different
    # documents. One presenter generates at a time, and the spend limit still stops them all.
    if _started_today(states, workflow) >= int(os.environ["DAILY_GENERATION_CAP"]):
        raise ApiError(429, "The daily limit of generations was reached. Try again tomorrow.")
    try:
        states.start_execution(
            stateMachineArn=workflow,
            name=match[1],
            input=json.dumps({"document_key": key}),
        )
    except ClientError as error:
        # The lookup above is eventually consistent, so it can miss a finished execution.
        if error.response["Error"]["Code"] != "ExecutionAlreadyExists":
            raise
        raise ApiError(409, "This document was already generated. Upload it again.") from error
    return _response(202, {"generation_id": match[1]})


def _keys(s3: Any, prefix: str) -> set[str]:
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=_bucket(), Prefix=prefix)
    return {item["Key"] for page in pages for item in page.get("Contents", [])}


def _progress(s3: Any, generation_id: str, execution: dict) -> dict | None:
    """The step, message and percent, from the fragments and chunks the stages have written."""
    try:
        keys = _keys(s3, f"documents/{generation_id}/meta/") | _keys(s3, f"videos/{generation_id}-")
        return progress.report(
            generation_id,
            keys,
            lambda key: read_json(s3, key),
            execution["status"],
            execution.get("error"),
        )
    # ponytail: like _video, a throttled read hides the progress until the next poll.
    except (AttributeError, ClientError, LookupError, TypeError, ValueError):
        return None


def _generation_status(_event: dict, generation_id: str) -> dict:
    states = boto3.client("stepfunctions")
    execution = _find_execution(states, generation_id)
    if not execution:
        raise ApiError(404, "There is no such generation.")
    s3 = _s3()
    videos = _stored_videos(s3, f"videos/{generation_id}-")
    result = {
        "status": execution["status"],
        # The count comes from the first finished video, because planning stores none of its own.
        "videos_total": videos[0]["total"] if videos else None,
        "videos": [_summary(video) for video in videos],
        "progress": _progress(s3, generation_id, execution),
        # The page counts the elapsed time from these, and stops counting once the run stops.
        "started_at": execution["startDate"].isoformat(),
    }
    if "stopDate" in execution:
        result["stopped_at"] = execution["stopDate"].isoformat()
    if execution["status"] == "RUNNING":
        history = states.get_execution_history(
            executionArn=execution["executionArn"],
            reverseOrder=True,
            maxResults=20,
            includeExecutionData=False,
        )
        entered = (e for e in history["events"] if e["type"] == "TaskStateEntered")
        event = next(entered, None)
        result["step"] = event["stateEnteredEventDetails"]["name"] if event else None
    if "error" in execution:
        result["error"] = execution["error"]
    # Only this error's message is written for people. Others can quote model text.
    if execution.get("error") == "DocumentRejected":
        result["message"] = json.loads(execution["cause"])["errorMessage"]
    return _response(200, result)


def _list_videos(_event: dict) -> dict:
    videos = sorted(_stored_videos(_s3(), "videos/"), key=lambda v: v["created_at"], reverse=True)
    return _response(200, {"videos": [_summary(video) for video in videos]})


def _video_details(_event: dict, video_id: str) -> dict:
    s3 = _s3()
    finished = _exists(s3, f"videos/{video_id}{FINISHED_FILE}")
    metadata = _video(s3, video_id, finished, _exists(s3, f"videos/{video_id}{METADATA_FILE}"))
    if not metadata:
        raise ApiError(404, "There is no such video.")
    url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": _bucket(), "Key": metadata["video_key"]},
        ExpiresIn=PLAYBACK_SECONDS,
    )
    return _response(
        200,
        {
            **_summary(metadata),
            "transcript": metadata["transcript"],
            "video_url": url,
            "url_expires_in": PLAYBACK_SECONDS,
        },
    )


ROUTES = (
    ("POST", re.compile(r"/uploads"), _create_upload),
    ("POST", re.compile(r"/generations"), _start_generation),
    ("GET", re.compile(r"/generations/([0-9a-f]{32})"), _generation_status),
    ("GET", re.compile(r"/videos"), _list_videos),
    ("GET", re.compile(r"/videos/([0-9a-f]{32}-\d+)"), _video_details),
)


def handler(event: dict, _context: object) -> dict:
    if not _authorized(event):
        return _response(401, {"message": "The access code is wrong."})
    method = event["requestContext"]["http"]["method"]
    for verb, path, route in ROUTES:
        match = path.fullmatch(event["rawPath"])
        if match and verb == method:
            try:
                return route(event, *match.groups())
            except ApiError as error:
                return _response(error.status, {"message": error.message})
    return _response(404, {"message": "There is no such route."})
