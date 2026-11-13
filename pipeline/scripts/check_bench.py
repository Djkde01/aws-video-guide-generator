"""Exit 0 only when a stored bench report holds enough runs under the cost limit."""

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from video_guide.bench import check_report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--max-usd", type=Decimal, required=True)
    parser.add_argument("--min-runs", type=int, required=True)
    args = parser.parse_args()
    if not args.report.exists():
        print(f"No bench report at {args.report}", file=sys.stderr)
        return 1
    problems = check_report(
        json.loads(args.report.read_text()), max_usd=args.max_usd, min_runs=args.min_runs
    )
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
