#!/usr/bin/env bash
# Every check a full run needs, in the order CI runs them. None reaches AWS.
# Usage: bash scripts/ci.sh
set -euo pipefail

cd "$(dirname "$0")/.."

uv run --directory pipeline ruff check .
uv run --directory pipeline pytest -q
pnpm -r lint
pnpm -r typecheck
pnpm --filter infra exec vitest run
pnpm --filter web exec vitest run
# --fail-if-no-match keeps a missing package from passing as zero tests.
pnpm --filter video --fail-if-no-match exec vitest run
pnpm --filter video --fail-if-no-match run check:fixture
pnpm --filter infra exec cdk synth -q >/dev/null
bash scripts/test-e2e-gate.sh
bash scripts/e2e-gate.sh --all
