"""Run one step of a previous run again, under a new video id, and print its output state.

Usage, with the owner's authorization of the profile, the operation and the spend:
  uv run --directory pipeline python scripts/replay_step.py --bucket BUCKET \
    --step narrate --video-id DOC-1 --execution-arn ARN [--replay-id ID] [--out state.json]
A replayed script's printed state, saved with --out, feeds a replayed narration via --state-file.
"""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import boto3

from video_guide import config
from video_guide.replay import REPLAYABLE, ReplayRefused, replay_step, step_input


def history(execution_arn: str) -> list[dict]:
    pages = boto3.client("stepfunctions").get_paginator("get_execution_history")
    return [
        event for page in pages.paginate(executionArn=execution_arn) for event in page["events"]
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bucket", required=True, help="the stack's BucketName output")
    parser.add_argument("--step", required=True, choices=sorted(REPLAYABLE))
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--execution-arn", help="the run to take the step's input from")
    source.add_argument("--state-file", type=Path, help="an input state saved from a replay")
    parser.add_argument("--video-id", help="the video in that run; needed with --execution-arn")
    parser.add_argument("--replay-id", default=datetime.now(UTC).strftime("%Y%m%dt%H%M%S"))
    parser.add_argument("--out", type=Path, help="also write the output state here")
    args = parser.parse_args()

    os.environ["BUCKET"] = args.bucket
    # The deployed steps stop 1 USD short of the limit; a replay keeps the same margin.
    os.environ.setdefault("SPEND_LIMIT_USD", str(config.SPEND_LIMIT_USD - 1))
    try:
        if args.state_file:
            state = json.loads(args.state_file.read_text())
        else:
            if not args.video_id:
                parser.error("--video-id is needed with --execution-arn")
            state = step_input(history(args.execution_arn), args.step, args.video_id)
        result = replay_step(args.step, state, args.replay_id)
    except ReplayRefused as refusal:
        print(refusal, file=sys.stderr)
        return 1
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(output)
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
