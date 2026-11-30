"""Run the script step alone, several times per fixed document, and store the bench report.

Usage, with the owner's authorization of the profile, the operation and the spend:
  AWS_PROFILE=... uv run --directory pipeline python scripts/bench_script.py --bucket BUCKET
Each run records its cost in the bucket, as a step does, so the spend limit sees it. The bench
refuses any call that would take its own spend past --max-usd, and an error stops it with the
finished runs still in the report. The report is rewritten after every finished run, marked partial
until the bench ends, so stopping the process loses at most the run in flight.
"""

import argparse
import json
import os
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import boto3

from video_guide import config
from video_guide.bench import BenchCase, bench_script, report_markdown
from video_guide.handlers import steps
from video_guide.series import PlannedVideo
from video_guide.step_config import step_config

ROOT = Path(__file__).resolve().parents[2]


def cases(path: Path) -> list[BenchCase]:
    return [
        BenchCase(
            name=case["name"],
            document_text=(ROOT / case["document"]).read_text(encoding="utf-8"),
            video=PlannedVideo(case["title"], case["summary"], case["minutes"]),
        )
        for case in json.loads(path.read_text(encoding="utf-8"))
    ]


def write_atomically(path: Path, text: str) -> None:
    """Replace path with text, so a kill mid-write never leaves it truncated."""
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def write_report(out: Path, report: dict) -> None:
    report["created_at"] = datetime.now(UTC).isoformat()
    report["config"] = step_config()["script"]
    write_atomically(out / "report.json", json.dumps(report, ensure_ascii=False, indent=2))
    write_atomically(out / "report.md", report_markdown(report))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bucket", required=True, help="the stack's BucketName output")
    parser.add_argument("--cases", type=Path, default=ROOT / "samples" / "bench.json")
    parser.add_argument("--runs", type=int, default=5, help="runs per document")
    parser.add_argument("--out", type=Path, default=ROOT / "tmp" / "bench")
    parser.add_argument(
        "--max-usd", type=Decimal, default=Decimal("0.5"), help="the most this bench may spend"
    )
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least 1")

    os.environ["BUCKET"] = args.bucket
    # The deployed steps stop 1 USD short of the limit; the bench keeps the same margin.
    os.environ.setdefault("SPEND_LIMIT_USD", str(config.SPEND_LIMIT_USD - 1))
    s3 = boto3.client("s3")
    client = boto3.client("bedrock-runtime", config=steps.BEDROCK_CONFIG)
    args.out.mkdir(parents=True, exist_ok=True)
    # Each cost record has its own key, so runs of different benches never overwrite each other.
    report = bench_script(
        client,
        lambda owner_id: steps.step_ledger(s3, owner_id, "script"),
        cases(args.cases),
        args.runs,
        args.max_usd,
        on_report=lambda so_far: write_report(args.out, so_far),
    )
    write_report(args.out, report)
    print(report_markdown(report))


if __name__ == "__main__":
    main()
