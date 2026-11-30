#!/usr/bin/env bash
# Proves the CI workflow runs the local checks on every push and pull request, and can reach no
# secret or AWS credential.
set -uo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
workflow="$repo/.github/workflows/ci.yml"
failures=0

check() {
  local name=$1
  shift
  if "$@" >/dev/null 2>&1; then
    echo "ok: $name"
  else
    echo "NOT OK: $name"
    failures=$((failures + 1))
  fi
}

check "the workflow exists" test -f "$workflow"
check "it runs on every push" grep -Eq '^  push:' "$workflow"
check "it runs on every pull request" grep -Eq '^  pull_request:' "$workflow"
check "its token can only read the repository" grep -Eq '^  contents: read$' "$workflow"
check "it runs the same checks as a person, through scripts/ci.sh" grep -Eq 'run: bash scripts/ci.sh$' "$workflow"
check "it names no secret" bash -c "! grep -q 'secrets\.' '$workflow'"
check "it names no AWS credential or action" bash -c "! grep -Eqi 'aws-actions|AWS_(ACCESS|SECRET|SESSION|PROFILE|ROLE)' '$workflow'"
check "every action is pinned to a full commit" bash -c "! grep -E 'uses: ' '$workflow' | grep -Evq '@[0-9a-f]{40}( |$)'"
check "scripts/ci.sh runs every check, and calls no AWS deploy" bash -c "
  for step in 'pytest' 'ruff check' 'vitest run' 'pnpm -r lint' 'pnpm -r typecheck' 'cdk synth' 'e2e-gate.sh --all' 'test-e2e-gate.sh'; do
    grep -q -- \"\$step\" '$repo/scripts/ci.sh' || exit 1
  done
  ! grep -Eq 'cdk deploy|cdk destroy|aws ' '$repo/scripts/ci.sh'"

if [ "$failures" -gt 0 ]; then
  echo "test-ci: $failures check(s) failed" >&2
  exit 1
fi
echo "test-ci: every check passed"
