"""Invoke the deployed render spike, and check its clip with ffprobe.

It exits 0 only when the clip has video and audio with the expected duration, and a result file
holds the time and memory. The stack is deployed separately; see docs/DEVELOPMENT_COMMANDS.md.
"""

import base64
import json
import re
import subprocess
import time

from aws_session import OUTPUT, open_session
from botocore.config import Config
from render_handler import STAGE_SECONDS, STAGES, ZOOM_SECONDS

STACK = "VideoGuideRenderSpike"
EXPECTED_SECONDS = ZOOM_SECONDS + STAGES * STAGE_SECONDS


def main() -> None:
    session = open_session()
    stack = session.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]
    outputs = {item["OutputKey"]: item["OutputValue"] for item in stack["Outputs"]}

    started = time.monotonic()
    response = session.client(
        "lambda", config=Config(read_timeout=900, retries={"total_max_attempts": 1})
    ).invoke(FunctionName=outputs["FunctionName"], LogType="Tail")
    seconds = round(time.monotonic() - started, 1)
    payload = json.loads(response["Payload"].read())
    if "FunctionError" in response:
        raise SystemExit(f"The Lambda failed: {payload}")
    report = base64.b64decode(response["LogResult"]).decode()

    OUTPUT.mkdir(parents=True, exist_ok=True)
    clip = OUTPUT / "render-clip.mp4"
    session.client("s3").download_file(outputs["BucketName"], payload["key"], str(clip))
    probe = json.loads(
        subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(clip)],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )
    streams = {stream["codec_type"] for stream in probe["streams"]}
    duration = float(probe["format"]["duration"])
    if streams != {"video", "audio"} or abs(duration - EXPECTED_SECONDS) > 1:
        raise SystemExit(f"Unexpected clip: streams {streams}, duration {duration}")

    result = {
        "invoke_seconds": seconds,
        "billed_ms": int(re.search(r"Billed Duration: (\d+) ms", report)[1]),
        "memory_size_mb": int(re.search(r"Memory Size: (\d+) MB", report)[1]),
        "max_memory_used_mb": int(re.search(r"Max Memory Used: (\d+) MB", report)[1]),
        "clip_seconds": duration,
        **payload,
    }
    (OUTPUT / "render-result.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
