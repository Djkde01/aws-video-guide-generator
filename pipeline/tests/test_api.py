import base64
import io
import json
import unicodedata
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import boto3
import pytest
from botocore.exceptions import ClientError

from video_guide import api, config
from video_guide.script import transcript
from video_guide.stage import write_meta

FIXTURES = Path(__file__).parent / "fixtures"
BUCKET = "videoguide-test"
WORKFLOW_ARN = "arn:aws:states:us-west-2:ACCOUNT_ID:stateMachine:VideoGuide-Workflow"
CODE = "the-access-code"
DAILY_CAP = 2
DOCUMENT_ID = "a" * 32
DOCUMENT_KEY = f"uploads/{DOCUMENT_ID}/guide.md"
VIDEO_ID = f"{DOCUMENT_ID}-1"
METADATA = {
    "video_id": VIDEO_ID,
    "title": "Pruebas primero",
    "position": 1,
    "total": 2,
    "document_id": DOCUMENT_ID,
    "source_document": DOCUMENT_KEY,
    "video_key": f"videos/{VIDEO_ID}/video.mp4",
    "duration_seconds": 312.5,
    "cost_usd": "0.8125",
    "transcript": "Una vez, un equipo decidió escribir primero sus pruebas.",
    "created_at": "2026-11-04T10:00:00+00:00",
}
# A legacy record of another document's video, pointing at its own file.
OTHER_LEGACY = {
    **METADATA,
    "video_id": f"{'b' * 32}-1",
    "document_id": "b" * 32,
    "video_key": f"videos/{'b' * 32}-1/video.mp4",
}
REAL_CLIENT = boto3.client


def client_error(code):
    return ClientError({"Error": {"Code": code, "Message": code}}, "Operation")


class FakeS3:
    """Without list permission on a key's prefix, S3 answers a missing key with access denied."""

    def __init__(self):
        self.objects = {}
        self.signed = []

    def put_object(self, Bucket, Key, Body, ContentType=None):
        assert Bucket == BUCKET
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):
        assert Bucket == BUCKET
        if Key not in self.objects:
            raise client_error("AccessDenied")
        return {"Body": io.BytesIO(self.objects[Key])}

    def list_objects_v2(self, Bucket, Prefix, MaxKeys):
        keys = sorted(key for key in self.objects if key.startswith(Prefix))[:MaxKeys]
        return {"Contents": [{"Key": key} for key in keys]} if keys else {}

    def get_paginator(self, _name):
        return self

    def paginate(self, Bucket, Prefix):
        keys = [{"Key": key} for key in sorted(self.objects) if key.startswith(Prefix)]
        return [{"Contents": keys}] if keys else [{}]

    def generate_presigned_post(self, *args, **kwargs):
        self.signed.append(args)
        return self.signer.generate_presigned_post(*args, **kwargs)

    def generate_presigned_url(self, *args, **kwargs):
        self.signed.append(args)
        return self.signer.generate_presigned_url(*args, **kwargs)


class FakeStates:
    def __init__(self):
        self.executions = {}
        self.history = []

    def get_paginator(self, _name):
        return self

    def paginate(self, stateMachineArn):
        assert stateMachineArn == WORKFLOW_ARN
        newest_first = sorted(self.executions.values(), key=lambda e: e["startDate"], reverse=True)
        return [{"executions": newest_first[i : i + 1]} for i in range(len(newest_first))]

    def start_execution(self, stateMachineArn, name, input):
        assert stateMachineArn == WORKFLOW_ARN
        known = self.executions.get(name)
        if known and (known["input"] != input or known["status"] != "RUNNING"):
            raise client_error("ExecutionAlreadyExists")
        self.executions[name] = known or {
            "input": input,
            "status": "RUNNING",
            "startDate": datetime.now(UTC),
        }
        return {"executionArn": self._arn(name)}

    def _arn(self, name):
        return f"{WORKFLOW_ARN.replace(':stateMachine:', ':execution:')}:{name}"

    def describe_execution(self, executionArn):
        for name, execution in self.executions.items():
            if self._arn(name) == executionArn:
                return {**execution, "executionArn": executionArn}
        raise client_error("ExecutionDoesNotExist")

    def get_execution_history(self, executionArn, reverseOrder, maxResults, includeExecutionData):
        assert reverseOrder and not includeExecutionData
        return {"events": self.history[:maxResults]}


class FakeSecrets:
    def __init__(self):
        self.reads = 0

    def get_secret_value(self, SecretId):
        assert SecretId == "secret-arn"
        self.reads += 1
        return {"SecretString": CODE}


@pytest.fixture
def s3():
    return FakeS3()


@pytest.fixture
def states():
    return FakeStates()


@pytest.fixture(autouse=True)
def deployment(monkeypatch, s3, states):
    secrets = FakeSecrets()
    clients = {"s3": s3, "stepfunctions": states, "secretsmanager": secrets}

    def client(service, **options):
        if service == "s3":
            # Signing needs no network, so the code's own client settings are what gets tested.
            s3.signer = REAL_CLIENT("s3", **options)
        return clients[service]

    monkeypatch.setattr(api.boto3, "client", client)
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("BUCKET", BUCKET)
    monkeypatch.setenv("WORKFLOW_ARN", WORKFLOW_ARN)
    monkeypatch.setenv("ACCESS_CODE_SECRET", "secret-arn")
    monkeypatch.setenv("DAILY_GENERATION_CAP", str(DAILY_CAP))
    api._access_code.cache_clear()
    return secrets


def call(method, path, body=None, code=CODE, raw_body=None):
    return api.handler(
        {
            "rawPath": path,
            "requestContext": {"http": {"method": method}},
            "headers": {} if code is None else {"x-access-code": code},
            "body": raw_body if raw_body is not None else body and json.dumps(body),
        },
        None,
    )


def payload(response):
    return json.loads(response["body"])


def store(s3, metadata=METADATA):
    s3.objects[f"videos/{metadata['video_id']}/metadata.json"] = json.dumps(metadata).encode()


ROUTES = [
    ("POST", "/uploads", {"filename": "guide.md", "size": 10}),
    ("POST", "/generations", {"document_key": DOCUMENT_KEY}),
    ("GET", f"/generations/{DOCUMENT_ID}", None),
    ("GET", "/videos", None),
    ("GET", f"/videos/{VIDEO_ID}", None),
]


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
@pytest.mark.parametrize(
    "code", [None, "", "wrong", "clavé-errónea", CODE[0], CODE[:-1], f"{CODE}x", CODE.upper()]
)
def test_access_code_missing_or_wrong_gets_401_and_changes_nothing(
    s3, states, method, path, body, code
):
    s3.objects[DOCUMENT_KEY] = b"text"
    store(s3)
    states.start_execution(WORKFLOW_ARN, DOCUMENT_ID, "{}")
    objects, executions = dict(s3.objects), dict(states.executions)

    response = call(method, path, body, code=code)

    assert response["statusCode"] == 401
    assert "transcript" not in response["body"]
    assert (s3.objects, states.executions, s3.signed) == (objects, executions, [])


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_access_code_right_opens_every_route(s3, states, method, path, body):
    s3.objects[DOCUMENT_KEY] = b"text"
    store(s3)
    if path == f"/generations/{DOCUMENT_ID}":
        states.start_execution(WORKFLOW_ARN, DOCUMENT_ID, "{}")

    assert call(method, path, body)["statusCode"] < 300


def test_access_code_is_read_once_from_the_secret_store(deployment):
    call("GET", "/videos")
    call("GET", "/videos")

    assert deployment.reads == 1


def test_daily_cap_rejects_a_generation_over_it_and_starts_nothing(s3, states):
    s3.objects[DOCUMENT_KEY] = b"text"
    now = datetime.now(UTC)
    states.executions = {
        name: {"input": "{}", "status": "SUCCEEDED", "startDate": now} for name in ("one", "two")
    }

    response = call("POST", "/generations", {"document_key": DOCUMENT_KEY})

    assert response["statusCode"] == 429
    assert "limit" in payload(response)["message"]
    assert set(states.executions) == {"one", "two"}


def test_daily_cap_counts_failed_generations_because_they_also_spent(s3, states):
    s3.objects[DOCUMENT_KEY] = b"text"
    now = datetime.now(UTC)
    states.executions = {
        name: {"input": "{}", "status": "FAILED", "startDate": now} for name in ("one", "two")
    }

    assert call("POST", "/generations", {"document_key": DOCUMENT_KEY})["statusCode"] == 429


def test_daily_cap_leaves_out_earlier_days_and_allows_the_last_one(s3, states):
    s3.objects[DOCUMENT_KEY] = b"text"
    now = datetime.now(UTC)
    states.executions = {
        "today": {"input": "{}", "status": "RUNNING", "startDate": now},
        "old1": {"input": "{}", "status": "SUCCEEDED", "startDate": now - timedelta(days=1)},
        "old2": {"input": "{}", "status": "SUCCEEDED", "startDate": now - timedelta(days=2)},
    }

    response = call("POST", "/generations", {"document_key": DOCUMENT_KEY})

    assert response["statusCode"] == 202
    assert payload(response) == {"generation_id": DOCUMENT_ID}
    assert json.loads(states.executions[DOCUMENT_ID]["input"]) == {"document_key": DOCUMENT_KEY}


def test_start_twice_while_running_keeps_one_execution(s3, states):
    s3.objects[DOCUMENT_KEY] = b"text"

    first = call("POST", "/generations", {"document_key": DOCUMENT_KEY})
    second = call("POST", "/generations", {"document_key": DOCUMENT_KEY})

    assert payload(first) == payload(second)
    assert list(states.executions) == [DOCUMENT_ID]


def test_start_again_at_the_cap_keeps_answering_for_the_running_document(s3, states):
    s3.objects[DOCUMENT_KEY] = b"text"
    states.executions["other"] = {
        "input": "{}",
        "status": "RUNNING",
        "startDate": datetime.now(UTC),
    }
    first = call("POST", "/generations", {"document_key": DOCUMENT_KEY})

    second = call("POST", "/generations", {"document_key": DOCUMENT_KEY})

    assert (first["statusCode"], second["statusCode"]) == (202, 202)
    assert payload(second) == {"generation_id": DOCUMENT_ID}
    assert set(states.executions) == {"other", DOCUMENT_ID}


def test_start_of_a_finished_document_at_the_cap_is_still_a_conflict(s3, states):
    s3.objects[DOCUMENT_KEY] = b"text"
    states.executions["other"] = {
        "input": "{}",
        "status": "RUNNING",
        "startDate": datetime.now(UTC),
    }
    call("POST", "/generations", {"document_key": DOCUMENT_KEY})
    states.executions[DOCUMENT_ID]["status"] = "FAILED"

    assert call("POST", "/generations", {"document_key": DOCUMENT_KEY})["statusCode"] == 409


def test_start_of_a_finished_document_is_a_conflict(s3, states):
    s3.objects[DOCUMENT_KEY] = b"text"
    call("POST", "/generations", {"document_key": DOCUMENT_KEY})
    states.executions[DOCUMENT_ID]["status"] = "SUCCEEDED"

    response = call("POST", "/generations", {"document_key": DOCUMENT_KEY})

    assert response["statusCode"] == 409


def test_start_of_a_finished_document_is_a_conflict_when_the_lookup_lags(s3, states, monkeypatch):
    s3.objects[DOCUMENT_KEY] = b"text"
    call("POST", "/generations", {"document_key": DOCUMENT_KEY})
    states.executions[DOCUMENT_ID]["status"] = "SUCCEEDED"

    def lagging(executionArn):
        raise client_error("ExecutionDoesNotExist")

    monkeypatch.setattr(states, "describe_execution", lagging)

    assert call("POST", "/generations", {"document_key": DOCUMENT_KEY})["statusCode"] == 409


def test_start_without_the_upload_is_not_found_and_starts_nothing(states):
    response = call("POST", "/generations", {"document_key": DOCUMENT_KEY})

    assert response["statusCode"] == 404
    assert states.executions == {}


@pytest.mark.parametrize(
    "key",
    [
        None,
        7,
        "videos/x/metadata.json",
        f"uploads/{DOCUMENT_ID}/a/b.md",
        f"uploads/{DOCUMENT_ID}/",
        "uploads/not-an-id/guide.md",
    ],
)
def test_start_with_a_key_outside_the_uploads_is_rejected(s3, states, key):
    s3.objects["videos/x/metadata.json"] = b"{}"

    assert call("POST", "/generations", {"document_key": key})["statusCode"] == 400
    assert states.executions == {}


def test_upload_signs_a_post_limited_to_one_key_and_the_size_limit(s3):
    response = call("POST", "/uploads", {"filename": "Guía de trabajo (v2).PDF", "size": 1024})

    assert response["statusCode"] == 201
    result = payload(response)
    assert result["document_key"].startswith("uploads/")
    assert result["document_key"].endswith("/Guía de trabajo (v2).PDF")
    assert result["fields"]["key"] == result["document_key"]
    policy = json.loads(base64.b64decode(result["fields"]["policy"]))
    assert ["content-length-range", 1, config.MAX_DOCUMENT_BYTES] in policy["conditions"]
    assert {"key": result["document_key"]} in policy["conditions"]
    assert {"bucket": BUCKET} in policy["conditions"]
    expires = datetime.strptime(policy["expiration"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    assert expires - datetime.now(UTC) <= timedelta(seconds=api.UPLOAD_SECONDS)
    assert result["upload_url"] == f"https://{BUCKET}.s3.us-west-2.amazonaws.com/"
    assert s3.objects == {}


@pytest.mark.parametrize(
    "filename",
    [
        "O'Reilly.pdf",
        "Manual, v2.pdf",
        "a&b.pdf",
        "doc [final].pdf",
        "a+b.pdf",
        "informe#1.pdf",
        "50%.md",
    ],
)
def test_upload_accepts_the_names_real_files_have(filename):
    response = call("POST", "/uploads", {"filename": filename, "size": 10})

    assert response["statusCode"] == 201
    assert payload(response)["document_key"].endswith(f"/{filename}")


def test_upload_normalizes_the_accents_of_macos_file_names():
    decomposed = unicodedata.normalize("NFD", "Guía.pdf")

    result = payload(call("POST", "/uploads", {"filename": decomposed, "size": 10}))

    assert result["document_key"].endswith("/Guía.pdf")
    assert result["fields"]["key"] == result["document_key"]


def test_upload_gets_a_new_document_each_time():
    body = {"filename": "guide.md", "size": 10}

    first = payload(call("POST", "/uploads", body))["document_key"]
    second = payload(call("POST", "/uploads", body))["document_key"]

    assert first != second


@pytest.mark.parametrize(
    "body",
    [
        {"filename": "virus.exe", "size": 10},
        {"filename": "guide.md.exe", "size": 10},
        {"filename": "../guide.md", "size": 10},
        {"filename": "a/guide.md", "size": 10},
        {"filename": "a\\guide.md", "size": 10},
        {"filename": "${filename}.md", "size": 10},
        {"filename": "a\x00b.md", "size": 10},
        {"filename": f"{'a' * 201}.md", "size": 10},
        {"filename": "guide.md\n", "size": 10},
        {"filename": 7, "size": 10},
        {"size": 10},
        {"filename": "guide.md", "size": 0},
        {"filename": "guide.md", "size": config.MAX_DOCUMENT_BYTES + 1},
        {"filename": "guide.md", "size": "10"},
        {"filename": "guide.md"},
    ],
)
def test_upload_rejects_a_wrong_type_or_size_and_signs_nothing(s3, body):
    assert call("POST", "/uploads", body)["statusCode"] == 400
    assert s3.signed == []


def test_upload_allows_a_file_exactly_at_the_limit():
    body = {"filename": "guide.txt", "size": config.MAX_DOCUMENT_BYTES}

    assert call("POST", "/uploads", body)["statusCode"] == 201


def test_a_base64_body_is_read_like_any_other():
    body = base64.b64encode(json.dumps({"filename": "guide.md", "size": 10}).encode()).decode()
    event = {
        "rawPath": "/uploads",
        "requestContext": {"http": {"method": "POST"}},
        "headers": {"x-access-code": CODE},
        "body": body,
        "isBase64Encoded": True,
    }

    assert api.handler(event, None)["statusCode"] == 201


@pytest.mark.parametrize("raw", ["not json", "[1, 2]", "null", ""])
def test_a_body_that_is_not_an_object_is_rejected(raw):
    assert call("POST", "/uploads", raw_body=raw)["statusCode"] == 400


def test_signed_urls_expire_and_point_at_the_video(s3):
    store(s3)

    result = payload(call("GET", f"/videos/{VIDEO_ID}"))

    url = urlparse(result["video_url"])
    query = parse_qs(url.query)
    assert url.netloc == f"{BUCKET}.s3.us-west-2.amazonaws.com"
    assert url.path == f"/videos/{VIDEO_ID}/video.mp4"
    assert query["X-Amz-Expires"] == [str(api.PLAYBACK_SECONDS)]
    assert "X-Amz-Signature" in query
    assert result["url_expires_in"] == api.PLAYBACK_SECONDS


@pytest.mark.parametrize("video_id", [f"{DOCUMENT_ID}-9", "../secret", "a-1"])
def test_signed_urls_are_not_given_for_an_unknown_video(s3, video_id):
    assert call("GET", f"/videos/{video_id}")["statusCode"] == 404
    assert s3.signed == []


def test_video_details_return_the_stored_transcript_and_real_cost(s3):
    store(s3)

    result = payload(call("GET", f"/videos/{VIDEO_ID}"))

    assert result["transcript"] == METADATA["transcript"]
    assert result["cost_usd"] == METADATA["cost_usd"]
    assert result["title"] == METADATA["title"]
    assert result["duration_seconds"] == METADATA["duration_seconds"]
    assert result["document_name"] == "guide.md"


def test_video_details_serve_what_the_pipeline_really_stores(s3):
    script = json.loads((FIXTURES / "script_cycles.json").read_text())
    store_fragments(s3)
    # The Script stage's fragment holds the transcript of the script it stored.
    write_meta(s3, VIDEO_ID, "script", {"transcript": transcript(script), "steps": {}})

    details = payload(call("GET", f"/videos/{VIDEO_ID}"))
    listed = payload(call("GET", "/videos"))["videos"]

    assert details["transcript"] == transcript(script)
    # The video's script and concat records, and half of the 2-video series' plan.
    assert Decimal(details["cost_usd"]) == Decimal("0.85")
    assert details["document_name"] == "guide.md"
    assert urlparse(details["video_url"]).path == f"/videos/{VIDEO_ID}/video.mp4"
    assert [video["video_id"] for video in listed] == [VIDEO_ID]


def test_list_gives_stored_videos_newest_first_without_transcripts(s3):
    store(s3)
    later = {
        **METADATA,
        "video_id": f"{'b' * 32}-1",
        "document_id": "b" * 32,
        "video_key": f"videos/{'b' * 32}-1/video.mp4",
        "source_document": f"uploads/{'b' * 32}/otro.pdf",
        "created_at": "2026-11-05T10:00:00+00:00",
    }
    store(s3, later)
    s3.objects[f"videos/{VIDEO_ID}/video.mp4"] = b"media"
    s3.objects[f"videos/{'c' * 32}-1/script.json"] = b"{}"

    response = call("GET", "/videos")

    videos = payload(response)["videos"]
    assert [video["video_id"] for video in videos] == [later["video_id"], VIDEO_ID]
    assert [video["document_name"] for video in videos] == ["otro.pdf", "guide.md"]
    assert videos[0]["cost_usd"] == METADATA["cost_usd"]
    assert "transcript" not in response["body"]
    assert s3.signed == []


def test_list_with_no_videos_is_empty():
    assert payload(call("GET", "/videos")) == {"videos": []}


def store_fragments(s3, video_id=VIDEO_ID, title="Pruebas primero", concat=True):
    """The fragments each stage writes for one video of a 2-video series, and their cost records."""
    document_id = video_id.rsplit("-", 1)[0]
    write_meta(s3, document_id, "ingest", {"source_document": f"uploads/{document_id}/guide.md"})
    planned = [
        {"video_id": f"{document_id}-{n}", "title": title, "position": n, "total": 2}
        for n in (1, 2)
    ]
    write_meta(s3, document_id, "plan", {"videos": planned})
    write_meta(s3, video_id, "script", {"transcript": METADATA["transcript"], "steps": {}})
    s3.objects[f"costs/{video_id}/script/one/0.50"] = b""
    s3.objects[f"costs/{video_id}/concat/two/0.25"] = b""
    s3.objects[f"costs/{document_id}/plan/one/0.20"] = b""
    if concat:
        video = {"video_key": f"videos/{video_id}/video.mp4", "duration_seconds": 312.5}
        write_meta(s3, video_id, "concat", video)


def test_fragments_list_a_video_only_once_its_concat_fragment_exists(s3):
    store_fragments(s3, concat=False)

    assert payload(call("GET", "/videos")) == {"videos": []}
    assert call("GET", f"/videos/{VIDEO_ID}")["statusCode"] == 404

    store_fragments(s3)
    listed = payload(call("GET", "/videos"))["videos"]

    assert [video["video_id"] for video in listed] == [VIDEO_ID]


def test_fragments_give_the_same_fields_as_the_legacy_metadata(s3):
    store(s3, OTHER_LEGACY)
    store_fragments(s3)

    listed = {video["video_id"]: video for video in payload(call("GET", "/videos"))["videos"]}
    details = payload(call("GET", f"/videos/{VIDEO_ID}"))
    legacy = payload(call("GET", f"/videos/{'b' * 32}-1"))

    fragment = listed[VIDEO_ID]
    assert set(fragment) == set(listed[f"{'b' * 32}-1"])
    assert set(details) == set(legacy)
    assert fragment == {
        "video_id": VIDEO_ID,
        "title": "Pruebas primero",
        "position": 1,
        "total": 2,
        "document_id": DOCUMENT_ID,
        "duration_seconds": 312.5,
        # Its own records and half of the plan's, which served both videos of the series.
        "cost_usd": "0.85",
        "created_at": json.loads(s3.objects[f"videos/{VIDEO_ID}/meta/concat.json"])["written_at"],
        "document_name": "guide.md",
    }
    assert details["transcript"] == METADATA["transcript"]
    assert urlparse(details["video_url"]).path == f"/videos/{VIDEO_ID}/video.mp4"


def test_a_video_with_fragments_and_legacy_metadata_shows_the_fragments(s3):
    store(s3, {**METADATA, "title": "Viejo"})
    store_fragments(s3, title="Nuevo")

    listed = payload(call("GET", "/videos"))["videos"]

    assert [video["title"] for video in listed] == ["Nuevo"]
    assert payload(call("GET", f"/videos/{VIDEO_ID}"))["title"] == "Nuevo"


def test_status_counts_and_shows_videos_built_from_fragments(s3, states):
    states.start_execution(WORKFLOW_ARN, DOCUMENT_ID, "{}")
    store_fragments(s3)
    store_fragments(s3, f"{DOCUMENT_ID}-2", concat=False)

    result = payload(call("GET", f"/generations/{DOCUMENT_ID}"))

    assert result["videos_total"] == 2
    assert [video["video_id"] for video in result["videos"]] == [VIDEO_ID]


@pytest.mark.parametrize(
    "spoil",
    [
        lambda s3: s3.objects.update({f"videos/{VIDEO_ID}/meta/concat.json": b"not json"}),
        lambda s3: s3.objects.update({f"videos/{VIDEO_ID}/meta/concat.json": b"[1]"}),
        lambda s3: s3.objects.pop(f"videos/{VIDEO_ID}/meta/script.json"),
        lambda s3: s3.objects.pop(f"documents/{DOCUMENT_ID}/meta/plan.json"),
        lambda s3: write_meta(s3, DOCUMENT_ID, "plan", {"videos": "Pruebas"}),
        lambda s3: write_meta(s3, DOCUMENT_ID, "plan", {"videos": []}),
        lambda s3: write_meta(
            s3,
            DOCUMENT_ID,
            "plan",
            {"videos": [{"video_id": VIDEO_ID, "title": "T", "position": 1, "total": 0}]},
        ),
        lambda s3: write_meta(s3, VIDEO_ID, "concat", {"video_key": f"videos/{VIDEO_ID}/v.mp4"}),
        lambda s3: write_meta(
            s3, VIDEO_ID, "concat", {"video_key": {"x": 1}, "duration_seconds": 1}
        ),
        lambda s3: write_meta(s3, VIDEO_ID, "script", {"transcript": ["no es texto"], "steps": {}}),
    ],
)
def test_a_malformed_fragment_hides_only_its_own_video(s3, spoil):
    other = OTHER_LEGACY
    store(s3, other)
    store_fragments(s3)
    spoil(s3)

    listed = payload(call("GET", "/videos"))["videos"]

    assert [video["video_id"] for video in listed] == [other["video_id"]]
    assert call("GET", f"/videos/{VIDEO_ID}")["statusCode"] == 404
    assert s3.signed == [] or all(VIDEO_ID not in str(args) for args in s3.signed)


@pytest.mark.parametrize("key", ["uploads/secret/doc.pdf", f"videos/{'b' * 32}-1/video.mp4"])
def test_a_fragment_cannot_point_the_signed_url_outside_its_own_video(s3, key):
    store_fragments(s3)
    write_meta(s3, VIDEO_ID, "concat", {"video_key": key, "duration_seconds": 1.0})

    assert call("GET", f"/videos/{VIDEO_ID}")["statusCode"] == 404
    assert s3.signed == []


@pytest.mark.parametrize("key", ["uploads/secret/doc.pdf", f"videos/{'b' * 32}-1/video.mp4"])
def test_legacy_metadata_cannot_point_the_signed_url_outside_its_own_video(s3, key):
    store(s3, {**METADATA, "video_key": key})

    assert call("GET", f"/videos/{VIDEO_ID}")["statusCode"] == 404
    assert payload(call("GET", "/videos")) == {"videos": []}
    assert s3.signed == []


def test_status_shows_the_running_step_and_the_finished_videos(s3, states):
    states.start_execution(WORKFLOW_ARN, DOCUMENT_ID, "{}")
    states.history = [
        {"type": "LambdaFunctionScheduled"},
        {"type": "TaskStateEntered", "stateEnteredEventDetails": {"name": "Narrate"}},
        {"type": "TaskStateEntered", "stateEnteredEventDetails": {"name": "Maps"}},
    ]
    store(s3)
    s3.objects[f"videos/{DOCUMENT_ID}-2/script.json"] = b"{}"

    result = payload(call("GET", f"/generations/{DOCUMENT_ID}"))

    assert result["status"] == "RUNNING"
    assert result["step"] == "Narrate"
    assert result["videos_total"] == 2
    assert [video["video_id"] for video in result["videos"]] == [VIDEO_ID]


def test_status_before_any_video_finishes_has_no_total(states):
    states.start_execution(WORKFLOW_ARN, DOCUMENT_ID, "{}")

    result = payload(call("GET", f"/generations/{DOCUMENT_ID}"))

    kept = {key: result[key] for key in ("status", "step", "videos", "videos_total")}
    assert kept == {"status": "RUNNING", "step": None, "videos": [], "videos_total": None}
    assert result["progress"]["percent"] == 0


def test_status_of_a_rejected_document_says_why(states):
    states.executions[DOCUMENT_ID] = {
        "input": "{}",
        "status": "FAILED",
        "startDate": datetime.now(UTC),
        "error": "DocumentRejected",
        "cause": json.dumps(
            {"errorMessage": "The file is too large.", "errorType": "DocumentRejected"}
        ),
    }

    result = payload(call("GET", f"/generations/{DOCUMENT_ID}"))

    assert result["status"] == "FAILED"
    assert result["error"] == "DocumentRejected"
    assert result["message"] == "The file is too large."


def test_status_of_any_other_failure_keeps_its_cause_private(states):
    states.executions[DOCUMENT_ID] = {
        "input": "{}",
        "status": "FAILED",
        "startDate": datetime.now(UTC),
        "error": "ValueError",
        "cause": json.dumps({"errorMessage": "private model text", "errorType": "ValueError"}),
    }

    response = call("GET", f"/generations/{DOCUMENT_ID}")

    assert payload(response)["error"] == "ValueError"
    assert "private model text" not in response["body"]


def test_status_of_an_unknown_generation_is_not_found():
    assert call("GET", f"/generations/{'f' * 32}")["statusCode"] == 404


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/"), ("DELETE", "/videos"), ("GET", "/uploads"), ("GET", "/generations/nope")],
)
def test_unknown_routes_are_not_found(method, path):
    assert call(method, path)["statusCode"] == 404


def test_responses_are_json_and_never_cached():
    headers = call("GET", "/videos")["headers"]

    assert headers["content-type"] == "application/json"
    assert headers["cache-control"] == "no-store"
