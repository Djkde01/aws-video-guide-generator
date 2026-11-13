#!/usr/bin/env bash
# Evidence gate. Usage: e2e-gate.sh <AC-id> | --all
# Fails when a selected test fails, when no test is selected, or when a video is missing.
set -euo pipefail

target=${1:-}
if [ -z "$target" ]; then
  echo "usage: e2e-gate.sh <AC-id> | --all" >&2
  exit 2
fi

repo=$(cd "$(dirname "$0")/.." && pwd)
if [ "$target" = "--all" ]; then
  label=all
  select_tests=(--grep-invert @aws)
else
  label=$target
  select_tests=(--grep "$target:")
fi

export DWP_EVIDENCE_DIR=${DWP_EVIDENCE_DIR:-$repo/tmp/e2e-evidence/$label}
rm -rf "$DWP_EVIDENCE_DIR"
mkdir -p "$DWP_EVIDENCE_DIR"
report=$(mktemp)
trap 'rm -f "$report"' EXIT

status=0
(
  cd "$repo/web"
  PLAYWRIGHT_JSON_OUTPUT_NAME="$report" pnpm exec playwright test \
    --config "${E2E_GATE_CONFIG:-playwright.config.ts}" \
    --reporter=list,json \
    "${select_tests[@]}"
) || status=$?
# A failed test's error context snapshots the page with typed values in plain text, such as the
# access code. The screenshot and the video, which mask password fields, stay as evidence.
find "$DWP_EVIDENCE_DIR" -name error-context.md -delete

if [ "$status" -ne 0 ]; then
  echo "e2e-gate: Playwright exited $status" >&2
  exit "$status"
fi
node "$repo/scripts/check-e2e-report.mjs" "$report"
