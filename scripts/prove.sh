#!/usr/bin/env bash
# Prove launchpad: setup facts in, each pin's manifest applied as given. Checks only gain.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

python_bin() {
  if python3 -c 'import yaml' >/dev/null 2>&1; then
    command -v python3
    return
  fi
  if [[ -x "$ROOT/.venv/bin/python" ]] && "$ROOT/.venv/bin/python" -c 'import yaml' >/dev/null 2>&1; then
    echo "$ROOT/.venv/bin/python"
    return
  fi
  python3 -m venv "$ROOT/.venv"
  "$ROOT/.venv/bin/pip" -q install pyyaml
  echo "$ROOT/.venv/bin/python"
}

PYTHON="$(python_bin)"

pass=0
fail=0

check() {
  local name="$1"
  shift
  local out rc
  set +e
  out="$("$@" 2>&1)"
  rc=$?
  set -e
  if [[ "$rc" -eq 0 ]]; then
    printf 'PASS  %s\n' "$name"
    pass=$((pass + 1))
  else
    printf 'FAIL  %s\n' "$name"
    if [[ -n "$out" ]]; then
      printf '%s\n' "$out"
    fi
    fail=$((fail + 1))
  fi
}

# bootstrap
check "scripts/prove.sh is executable" test -x scripts/prove.sh

# setup-only: launchpad applies what each repo's pin declares and decides no rule
check "the setup file, apply, add-repo, archive-repo, status and the commands" "$PYTHON" -m pytest -q tests
check "launchpad never imports prayog" bash -c '! grep -rnE "^(from|import) prayog" launchpad'
check "no contract interpreter: no delivery file read or rendered" \
  bash -c '! grep -rnE "delivery-contract.yaml|governance-|harness-<org>|SUPPORTED_CONTRACTS" launchpad --include=*.py | grep -v "OLD_LAYOUT\|governance-\*"'
check "the lock is read for manifest_schema only, in one place" \
  bash -c 'test "$(grep -rn "LOCK_FILE\|lock.json" launchpad --include=*.py | wc -l)" -eq 2 && grep -q "lock.get(\"manifest_schema\")" launchpad/pins.py && test "$(grep -rn "lock\.get\|lock\[" launchpad --include=*.py | wc -l)" -eq 1'
check "the example setup file loads" "$PYTHON" -c "from pathlib import Path; from launchpad.setup_file import load_setup; load_setup(Path('examples/setup-example-org.yaml'))"
check "launchpad ships no templates of delivery content" test ! -e launchpad/templates
check "docs/setup-file.md, docs/migration-setup-file.md, docs/bootstrap.md and docs/kickoff.md exist" \
  test -f docs/setup-file.md -a -f docs/migration-setup-file.md -a -f docs/bootstrap.md -a -f docs/kickoff.md

printf '\npassed=%s failed=%s\n' "$pass" "$fail"
if [[ "$fail" -ne 0 ]]; then
  exit 1
fi
exit 0
