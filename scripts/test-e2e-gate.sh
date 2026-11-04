#!/usr/bin/env bash
# Proves scripts/e2e-gate.sh passes on real evidence and fails without it.
set -uo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
gate="$repo/scripts/e2e-gate.sh"
export E2E_GATE_CONFIG="e2e-gate-fixtures/playwright.config.ts"
evidence=$(mktemp -d)
trap 'rm -rf "$evidence"' EXIT
export DWP_EVIDENCE_DIR="$evidence/run"
failures=0

check() {
  local expected=$1 name=$2
  shift 2
  bash "$gate" "$@" >"$evidence/output.log" 2>&1
  local actual=$?
  if { [ "$expected" = pass ] && [ "$actual" -eq 0 ]; } || { [ "$expected" = fail ] && [ "$actual" -ne 0 ]; }; then
    echo "ok: $name"
  else
    echo "NOT OK: $name (expected $expected, exit $actual)"
    tail -20 "$evidence/output.log"
    failures=$((failures + 1))
  fi
}

check pass "one criterion passes with its video" AC-fixture-pass
E2E_GATE_FIXTURE_MATCH=failing.spec.ts check fail "one criterion fails when its test fails" AC-fixture-fail
E2E_GATE_FIXTURE_VIDEO=off check fail "one criterion fails when its video is missing" AC-fixture-pass
check fail "one criterion fails when no test matches" AC-fixture-none
check pass "--all passes with videos and skips tests tagged @aws" --all
E2E_GATE_FIXTURE_MATCH="*.spec.ts" check fail "--all fails when a test fails" --all
E2E_GATE_FIXTURE_VIDEO=off check fail "--all fails when a video is missing" --all
check fail "no argument is rejected"

[ "$failures" -eq 0 ]
