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

from video_guide import config

UPLOAD_SECONDS = 300
PLAYBACK_SECONDS = 3600
# Slashes would change the key, and S3 reads ${filename} in a post as a variable.
FILE_NAME = re.compile(r"[^/\\$\x00-\x1f\x7f]{1,200}\.(pdf|txt|md)", re.IGNORECASE)
DOCUMENT_KEY = re.compile(r"uploads/([0-9a-f]{32})/[^/]+")
METADATA_FILE = "/metadata.json"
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


def _read_metadata(s3: Any, key: str) -> dict:
    return json.loads(s3.get_object(Bucket=_bucket(), Key=key)["Body"].read())


def _stored_videos(s3: Any, prefix: str) -> list[dict]:
    # ponytail: one read per video and a scan of every media key, fine for a handful of videos.
    # Move metadata to DynamoDB if this gets slow.
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=_bucket(), Prefix=prefix)
    return [
        _read_metadata(s3, item["Key"])
        for page in pages
        for item in page.get("Contents", [])
        if item["Key"].endswith(METADATA_FILE)
    ]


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


def _generation_status(_event: dict, generation_id: str) -> dict:
    states = boto3.client("stepfunctions")
    execution = _find_execution(states, generation_id)
    if not execution:
        raise ApiError(404, "There is no such generation.")
    videos = _stored_videos(_s3(), f"videos/{generation_id}-")
    result = {
        "status": execution["status"],
        # The count comes from the first finished video, because planning stores none of its own.
        "videos_total": videos[0]["total"] if videos else None,
        "videos": [_summary(video) for video in videos],
    }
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
    key = f"videos/{video_id}{METADATA_FILE}"
    if not _exists(s3, key):
        raise ApiError(404, "There is no such video.")
    metadata = _read_metadata(s3, key)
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
