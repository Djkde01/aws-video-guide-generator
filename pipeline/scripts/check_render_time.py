"""Exit 0 only when a stored run report shows a finished video, rendered within the limit."""

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--max-minutes", type=float, required=True)
    args = parser.parse_args()
    if not args.report.exists():
        print(f"No run report at {args.report}", file=sys.stderr)
        return 1
    report = json.loads(args.report.read_text())
    problems = []
    if report["status"] != "SUCCEEDED":
        problems.append(f"The run ended {report['status']}")
    if not report["video"].get("video_key"):
        problems.append("The run stored no video")
    minutes = report["render_seconds"] / 60
    if minutes > args.max_minutes:
        problems.append(f"The render took {minutes:.1f} minutes, over {args.max_minutes:g}")
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
