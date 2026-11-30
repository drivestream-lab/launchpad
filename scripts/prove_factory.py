#!/usr/bin/env python3
"""Slice 4 start: v3 contract fixture is readable and ruleset defaults are recorded."""

from __future__ import annotations

import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("FAIL  PyYAML is required for prove_factory.py")
    sys.exit(1)

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "prayog-skills-v3"
CONTRACT = FIXTURE / "delivery-contract.yaml"
WORKFLOW = FIXTURE / "workflow.yaml"
RULESET = ROOT / "launchpad" / "templates" / "github" / "ruleset-defaults.yaml"
V2_LABELS = {
    "impact-map-lgtm",
    "spec-lgtm",
    "wave-accepted",
}


def fail(msg: str, errors: list[str]) -> None:
    errors.append(msg)


def main() -> int:
    errors: list[str] = []
    if not CONTRACT.is_file():
        fail("missing tests/fixtures/prayog-skills-v3/delivery-contract.yaml", errors)
    if not WORKFLOW.is_file():
        fail("missing tests/fixtures/prayog-skills-v3/workflow.yaml", errors)
    if not RULESET.is_file():
        fail("missing launchpad/templates/github/ruleset-defaults.yaml", errors)
    if errors:
        print("FAIL  v3 factory fixture")
        for item in errors:
            print(f"  {item}")
        return 1

    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8")) or {}
    if contract.get("id") != "sdd-delivery":
        fail(f"fixture id {contract.get('id')!r}", errors)
    if contract.get("version") != 3:
        fail(f"fixture version {contract.get('version')!r}, want 3", errors)
    labels = (contract.get("github") or {}).get("labels") or []
    names = {str(item.get("name") or "") for item in labels}
    if len(labels) != 32:
        fail(f"fixture label count {len(labels)} != 32", errors)
    overlap = names & V2_LABELS
    if overlap:
        fail(f"v2 labels in v3 fixture: {sorted(overlap)}", errors)
    for needed in ("prd/approved", "spec/approved", "wave/approved", "hold"):
        if needed not in names:
            fail(f"missing label {needed}", errors)

    ruleset = yaml.safe_load(RULESET.read_text(encoding="utf-8")) or {}
    if ruleset.get("merge_method") != "merge-commit-only":
        fail("ruleset merge_method must be merge-commit-only", errors)
    bypass = ruleset.get("bypass")
    if not isinstance(bypass, list) or bypass:
        fail("ruleset bypass must be empty", errors)
    if ruleset.get("workflows_codeowner") != "@platform-engineer":
        fail("workflows_codeowner must be @platform-engineer", errors)
    if ruleset.get("enforcement") != "active":
        fail("ruleset enforcement must be active", errors)
    checks = (ruleset.get("required_status_checks") or {}).get("mandate") or []
    if "mandate/gate-decision" not in checks:
        fail("mandate profile must require mandate/gate-decision", errors)

    if errors:
        print("FAIL  v3 factory fixture")
        for item in errors:
            print(f"  {item}")
        return 1
    print("PASS  v3 fixture contract is sdd-delivery/v3 with 32 labels")
    print("PASS  ruleset defaults: merge-commit-only, empty bypass, mandate/gate-decision")
    return 0


if __name__ == "__main__":
    sys.exit(main())
