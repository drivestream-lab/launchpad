#!/usr/bin/env bash
# Wave oracle for contract-v3. Checks only gain; undoing a slice must fail.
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

# Slice 0 — bootstrap
check "scripts/prove.sh is executable" test -x scripts/prove.sh

# Slice 4 — v3 factory: pin, labels, REVIEWERS/CODEOWNERS, folders, generated policy checks, readiness
check "scripts/prove_factory.py is executable" test -x scripts/prove_factory.py
check "v3 factory fixture and ruleset defaults" "$PYTHON" scripts/prove_factory.py

# rc.7 — launchpad reads the delivery model from the pinned contract
check "shipped contract lock matches the recorded pin" "$PYTHON" scripts/sync_contract_lock.py --check
check "reviewer teams are checked against GitHub" "$PYTHON" -m pytest -q tests/test_v3_team_check.py tests/test_v3_contract_lock.py
check "policy checks, rulesets and event policies come from the contract" "$PYTHON" -m pytest -q tests/test_v3_policies.py tests/test_policy_eval.py
check "issue forms and board columns come from the contract" "$PYTHON" -m pytest -q tests/test_v3_forms_board.py

# rc.2 slice 1 — v3human recorded config (no Mandate); rc.8 governance from the contract
check "scripts/prove_v3human.py is executable" test -x scripts/prove_v3human.py
check "v3human config" "$PYTHON" scripts/prove_v3human.py
check "github_ops maps done to closed" grep -q "github_issue_state" launchpad/github_ops.py
check "docs/bootstrap.md and docs/join.md exist" test -f docs/bootstrap.md -a -f docs/join.md
check "no v2 migration doc (greenfield v3)" test ! -e docs/v2-to-v3.md
PIN=$("$PYTHON" -c 'from launchpad.v3.pin import PIN_REF; print(PIN_REF)')
check "README names the pin $PIN" grep -q "$PIN" README.md

printf '\npassed=%s failed=%s\n' "$pass" "$fail"
if [[ "$fail" -ne 0 ]]; then
  exit 1
fi
exit 0
