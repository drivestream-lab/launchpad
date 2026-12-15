#!/usr/bin/env python3
"""v3human: a recorded programme config; governance read from the contract."""

from __future__ import annotations

import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("FAIL  PyYAML is required for prove_v3human.py")
    sys.exit(1)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIXTURE = ROOT / "tests" / "fixtures" / "v3human"


def fail(msg: str, errors: list[str]) -> None:
    errors.append(msg)


def main() -> int:
    errors: list[str] = []
    from launchpad.schema.governance import load_governance
    from launchpad.schema.harness import load_harness
    from launchpad.schema.programme import load_programme
    from launchpad.v3.ruleset import github_rulesets
    import json

    from launchpad.v3 import contract
    from launchpad.v3.contract import load_lock
    # the recorded programme pins prayog-skills; its lock is the test fixture's (offline, no shipped copy)
    contract._PROGRAMME_LOCK = json.loads((ROOT / "tests" / "fixtures" / "prayog-skills-v3" / contract.LOCK_NAME)
                                          .read_text(encoding="utf-8"))
    from launchpad.v3.policies import branch_names

    programme_path = FIXTURE / "programme.yaml"
    governance_path = FIXTURE / "governance-drivestream-lab.yaml"
    harness_path = FIXTURE / "harness-drivestream-lab.yaml"
    catalog_path = FIXTURE / "service-catalog-drivestream-lab.yaml"
    for path in (programme_path, governance_path, harness_path, catalog_path):
        if not path.is_file():
            fail(f"missing {path.relative_to(ROOT)}", errors)
    if errors:
        print("FAIL  v3human recorded config")
        for item in errors:
            print(f"  {item}")
        return 1

    from launchpad.schema.catalog import load_catalog

    programme = load_programme(programme_path)
    governance = load_governance(governance_path)
    harness = load_harness(harness_path)
    catalog = load_catalog(catalog_path)
    if set(catalog.services) != {"v3human-meta", "v3human-svc"}:
        fail(f"catalog services {sorted(catalog.services)}", errors)
    if programme.meta_repo != "v3human-meta":
        fail(f"meta_repo is {programme.meta_repo!r}", errors)
    if programme.programme_slug != "v3human":
        fail(f"slug {programme.programme_slug!r}", errors)
    if set(governance.repos) != {"v3human-meta", "v3human-svc"}:
        fail(f"repos {sorted(governance.repos)}", errors)
    if governance.task_gate("v3human-svc") != "reviewed" or governance.wave_signoff("v3human-svc") != "label":
        fail("v3human-svc must set task_gate reviewed and wave_signoff label", errors)
    if governance.autonomy_for("verify", "initiative") != "human":
        fail("v3human verify must be human", errors)
    if (governance.tracker or {}).get("kind") != "github":
        fail("tracker.kind must be github", errors)
    if harness.delivery_contract != "sdd-delivery/v3":
        fail(f"harness contract {harness.delivery_contract!r}", errors)
    for name, expected_role, stack in (
        ("v3human-meta", "meta", "meta-pm"),
        ("v3human-svc", "service", "python-backend"),
    ):
        entry = governance.repos[name]
        if entry.role != expected_role:
            fail(f"{name} role {entry.role!r}", errors)
        if entry.stack != stack:
            fail(f"{name} stack {entry.stack!r}", errors)
        if entry.visibility != "public":
            fail(f"{name} visibility {entry.visibility!r} must be public", errors)
        if "platform-engineer" not in entry.teams:
            fail(f"{name} must bind platform-engineer", errors)

    names = branch_names(load_lock(), governance.policy)
    bodies = {b["name"]: b for b in github_rulesets(names, extra_checks=governance.required_checks("v3human-svc"))}
    for body in bodies.values():
        pr_rule = next(rule for rule in body["rules"] if rule["type"] == "pull_request")
        if int((pr_rule.get("parameters") or {}).get("required_approving_review_count") or 0) != 0:
            fail(f"{body['name']}: native approvals must be 0 (policy-review / policy-gate decide)", errors)
        if body.get("bypass_actors"):
            fail("bypass must be empty", errors)
    feature = bodies.get("sdd-governed-feature") or {}
    checks = [c["context"] for r in feature.get("rules") or [] if r["type"] == "required_status_checks"
              for c in r["parameters"]["required_status_checks"]]
    if "pytest" not in checks:
        fail("the feature ruleset must require the programme's pytest check", errors)

    if errors:
        print("FAIL  v3human config")
        for item in errors:
            print(f"  {item}")
        return 1
    print("PASS  v3human is public, platform-engineer, task gate reviewed, people verify")
    return 0


if __name__ == "__main__":
    sys.exit(main())
