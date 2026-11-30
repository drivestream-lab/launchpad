#!/usr/bin/env python3
"""rc.2 slice 1: v3human github-profile recorded config (no Mandate)."""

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
    from launchpad.v3.ruleset import github_ruleset_body, require_mandate_check_app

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
    if governance.profile != "github":
        fail("v3human enforcement profile must be github", errors)
    if governance.status_check_apps:
        fail("github profile must not set status_check_apps", errors)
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

    try:
        require_mandate_check_app(governance.profile, governance.status_check_apps)
    except ValueError as exc:
        fail(str(exc), errors)

    body = github_ruleset_body(governance.profile, check_apps=governance.status_check_apps)
    check_types = [rule.get("type") for rule in body.get("rules") or []]
    if "required_status_checks" in check_types:
        fail("github ruleset must not require status checks", errors)
    pr_rule = next(rule for rule in body["rules"] if rule["type"] == "pull_request")
    params = pr_rule.get("parameters") or {}
    if int(params.get("required_approving_review_count") or 0) != 1:
        fail("github ruleset must require 1 approval", errors)
    if not params.get("require_code_owner_review"):
        fail("github ruleset must require code owner review", errors)
    if body.get("bypass_actors"):
        fail("bypass must be empty", errors)

    if errors:
        print("FAIL  v3human github-profile config")
        for item in errors:
            print(f"  {item}")
        return 1
    print("PASS  v3human is public, github-profile, platform-engineer, no Mandate check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
