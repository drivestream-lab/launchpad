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
check "PLAN.md exists" test -f PLAN.md
check "PLAN.md names contract-v3" grep -q "contract-v3" PLAN.md
check "PLAN.md lists slice 0" grep -q "scripts/prove.sh" PLAN.md
check "reports/ exists" test -d reports
check "scripts/prove.sh is executable" test -x scripts/prove.sh

# Slice 4 — v3 factory: pin, labels, REVIEWERS/CODEOWNERS, folders, verify, deploy, readiness
check "scripts/prove_factory.py is executable" test -x scripts/prove_factory.py
check "v3 factory fixture and ruleset defaults" "$PYTHON" scripts/prove_factory.py

# rc.7 — launchpad reads the delivery model from the pinned contract
check "shipped contract lock matches the recorded pin" "$PYTHON" scripts/sync_contract_lock.py --check
check "reviewer teams are checked against GitHub" "$PYTHON" -m pytest -q tests/test_v3_team_check.py tests/test_v3_contract_lock.py
check "branch policies and rulesets come from the contract" "$PYTHON" -m pytest -q tests/test_v3_policies.py
check "issue forms and board columns come from the contract" "$PYTHON" -m pytest -q tests/test_v3_forms_board.py

# Slice 5 — mandate-sandbox recorded config + dry-run readiness
check "scripts/prove_sandbox.py is executable" test -x scripts/prove_sandbox.py
check "mandate-sandbox dry-run readiness" "$PYTHON" scripts/prove_sandbox.py

# rc.2 slice 1 — v3human github-profile recorded config (no Mandate)
check "scripts/prove_v3human.py is executable" test -x scripts/prove_v3human.py
check "v3human github-profile config" "$PYTHON" scripts/prove_v3human.py
check "github_ops maps done to closed" grep -q "github_issue_state" launchpad/github_ops.py
check "docs/contract-v3.md exists" test -f docs/contract-v3.md
check "docs/v2-to-v3.md exists" test -f docs/v2-to-v3.md
check "README names v3.0.0-rc.6" grep -q "v3.0.0-rc.6" README.md

printf '\npassed=%s failed=%s\n' "$pass" "$fail"
if [[ "$fail" -ne 0 ]]; then
  exit 1
fi
exit 0
