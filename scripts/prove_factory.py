#!/usr/bin/env python3
"""Slice 4: v3 factory fixture, pin, REVIEWERS/CODEOWNERS, folders, readiness."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

try:
    import yaml
except ImportError:
    print("FAIL  PyYAML is required for prove_factory.py")
    sys.exit(1)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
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
    if "workflows_codeowner" in ruleset:
        fail("workflows_codeowner must not be recorded; CODEOWNERS binds workflows", errors)
    if ruleset.get("enforcement") != "active":
        fail("ruleset enforcement must be active", errors)
    checks = (ruleset.get("required_status_checks") or {}).get("mandate") or []
    if "mandate/gate-decision" not in checks:
        fail("mandate profile must require mandate/gate-decision", errors)

    reviewers_tpl = ROOT / "launchpad" / "templates" / "github" / "REVIEWERS"
    verify_tpl = (
        ROOT / "launchpad" / "templates" / "github" / "workflows" / "mandate-verify.yml"
    )
    deploy_tpl = (
        ROOT / "launchpad" / "templates" / "github" / "workflows" / "deploy-stub.yml"
    )
    pin_decision = ROOT / "decisions" / "pin-prayog-skills-v3.yaml"
    packaged_pin = ROOT / "launchpad" / "decisions" / "pin-prayog-skills-v3.yaml"
    for path, label in (
        (reviewers_tpl, "REVIEWERS template"),
        (verify_tpl, "mandate-verify workflow template"),
        (deploy_tpl, "deploy-stub workflow template"),
        (pin_decision, "pin decision"),
        (packaged_pin, "packaged pin decision"),
    ):
        if not path.is_file():
            fail(f"missing {label}: {path.relative_to(ROOT)}", errors)

    if pin_decision.is_file() and packaged_pin.is_file():
        if pin_decision.read_text(encoding="utf-8") != packaged_pin.read_text(
            encoding="utf-8"
        ):
            fail("packaged pin decision must match decisions/pin-prayog-skills-v3.yaml", errors)
    if pin_decision.is_file():
        pin = yaml.safe_load(pin_decision.read_text(encoding="utf-8")) or {}
        if pin.get("ref") != "v3.0.0-rc.4":
            fail(f"pin ref is {pin.get('ref')!r}, want v3.0.0-rc.4", errors)
        if pin.get("delivery_contract") != "sdd-delivery/v3":
            fail("pin delivery_contract must be sdd-delivery/v3", errors)
        if pin.get("ticket") != 96:
            fail("pin ticket must be 96", errors)

    if verify_tpl.is_file():
        verify_text = verify_tpl.read_text(encoding="utf-8")
        if "verify.yml@main" in verify_text:
            fail("github stub must not call mandate-verify verify.yml", errors)
        if "workflow_dispatch" not in verify_text:
            fail("github stub must be workflow_dispatch only", errors)
        if "push:" in verify_text:
            fail("github stub must not trigger on push", errors)
    if deploy_tpl.is_file():
        deploy_text = deploy_tpl.read_text(encoding="utf-8")
        for field in ("commit", "environment", "started-at", "finished-at", "result"):
            if field not in deploy_text:
                fail(f"deploy-stub missing field {field}", errors)

    try:
        from launchpad.harness.skills_resolve import resolve_gate_resources
        from launchpad.v3.readiness import check_governed_readiness
        from launchpad.v3.reviewers import ReviewersError, bind_reviewers, parse_reviewers
        from launchpad.v3.ruleset import github_ruleset_body
        from launchpad.v3.scaffold import seed_governed_repo
    except Exception as exc:  # noqa: BLE001 — oracle must name import gaps
        fail(f"v3 factory import failed: {exc}", errors)
        print("FAIL  v3 factory fixture")
        for item in errors:
            print(f"  {item}")
        return 1

    try:
        parse_reviewers("* @x blocking\n")
        fail("catch-all blocking was accepted", errors)
    except ReviewersError:
        pass

    gh_body = github_ruleset_body("github")
    if gh_body.get("bypass_actors") != []:
        fail("github ruleset bypass_actors must be empty", errors)
    pr_rule = next(
        (item for item in gh_body.get("rules") or [] if item.get("type") == "pull_request"),
        {},
    )
    methods = (pr_rule.get("parameters") or {}).get("allowed_merge_methods")
    if methods != ["merge"]:
        fail(f"github ruleset allowed_merge_methods {methods!r}, want ['merge']", errors)

    bound = bind_reviewers(
        "docs/outline/ @product-manager blocking\n.github/workflows/ @platform-engineer blocking\n",
        org="drivestream-lab",
        delivery_roles={
            "intent-decider": "v3live-owners",
            "release-decider": "v3live-owners",
        },
        known_teams={"v3live-owners"},
    )
    if "@drivestream-lab/v3live-owners" not in bound:
        fail("bind_reviewers did not map portable owners to org teams", errors)
    if "@product-manager" in bound:
        fail("bind_reviewers left portable @product-manager in place", errors)

    if reviewers_tpl.is_file() and verify_tpl.is_file() and deploy_tpl.is_file():
        role_profiles = (("service", "python-backend"), ("meta", "meta-pm"))
        for role, profile in role_profiles:
            labels, _roles = resolve_gate_resources(FIXTURE, profile)
            label_names = [item["name"] for item in labels]
            if len(label_names) == 32:
                fail(f"{profile} labels must be profile-scoped, not the full 32", errors)
            if role == "service" and "prd/approved" in label_names:
                fail("service labels must not include prd/*", errors)
            if role == "meta" and "spec/approved" in label_names:
                fail("meta labels must not include spec/*", errors)
            with tempfile.TemporaryDirectory() as tmp:
                repo = Path(tmp)
                seed_governed_repo(
                    repo,
                    role=role,
                    labels=label_names,
                    enforcement_profile="mandate",
                    apply=True,
                    org="drivestream-lab",
                    delivery_roles={
                        "intent-decider": "v3live-owners",
                        "design-decider": "v3live-owners",
                        "release-decider": "v3live-owners",
                        "housekeeping-decider": "v3live-owners",
                    },
                    known_teams={"v3live-owners"},
                )
                gaps = check_governed_readiness(
                    repo,
                    role=role,
                    expected_labels=label_names,
                    enforcement_profile="mandate",
                    tracker={"kind": "github", "project": "prove"},
                    declared_role=role,
                    stack_profile=profile,
                    status_check_apps={"mandate/gate-decision": 4242},
                )
                if gaps:
                    fail(f"seeded {role} repo is not ready: {gaps}", errors)
                if role == "service":
                    (repo / "REVIEWERS").unlink()
                    gaps = check_governed_readiness(
                        repo,
                        role=role,
                        expected_labels=label_names,
                        enforcement_profile="mandate",
                        tracker={"kind": "github", "project": "prove"},
                        declared_role=role,
                        stack_profile=profile,
                        status_check_apps={"mandate/gate-decision": 4242},
                    )
                    if not any("REVIEWERS" in item for item in gaps):
                        fail("readiness did not name missing REVIEWERS", errors)

    if errors:
        print("FAIL  v3 factory fixture")
        for item in errors:
            print(f"  {item}")
        return 1
    print("PASS  v3 fixture contract is sdd-delivery/v3 with 32 labels")
    print("PASS  readiness expects profile-scoped labels, not 32 on every repo")
    print("PASS  ruleset defaults: merge-commit-only, empty bypass, mandate/gate-decision")
    print("PASS  pin decision records v3.0.0-rc.4 as sdd-delivery/v3")
    print("PASS  REVIEWERS, CODEOWNERS, folders, mandate skips verify/deploy, readiness")
    return 0


if __name__ == "__main__":
    sys.exit(main())
