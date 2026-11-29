#!/usr/bin/env bash
# Wave oracle for contract-v3. Checks only gain; undoing a slice must fail.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

pass=0
fail=0

check() {
  local name="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    printf 'PASS  %s\n' "$name"
    pass=$((pass + 1))
  else
    printf 'FAIL  %s\n' "$name"
    fail=$((fail + 1))
  fi
}

# Slice 0 — bootstrap
check "PLAN.md exists" test -f PLAN.md
check "PLAN.md names contract-v3" grep -q "contract-v3" PLAN.md
check "PLAN.md lists slice 0" grep -q "scripts/prove.sh" PLAN.md
check "reports/ exists" test -d reports
check "scripts/prove.sh is executable" test -x scripts/prove.sh

# Later slices append checks below this line.

printf '\npassed=%s failed=%s\n' "$pass" "$fail"
if [[ "$fail" -ne 0 ]]; then
  exit 1
fi
exit 0
