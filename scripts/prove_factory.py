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

    from launchpad.v3.contract import load_lock as _load_lock
    from launchpad.v3.ruleset import ruleset_payload
    for role in _load_lock()["rulesets"]["roles"]:
        payload = ruleset_payload(role)
        if payload.get("merge_method") != "merge-commit-only":
            fail(f"{role} ruleset merge_method must be merge-commit-only (contract rulesets.common)", errors)
        if payload.get("bypass") != []:
            fail(f"{role} ruleset bypass must be empty by default (contract rulesets.common)", errors)
        if payload.get("enforcement") != "active":
            fail(f"{role} ruleset enforcement must be active", errors)
        if "mandate/gate-decision" in payload.get("required_status_checks"):
            fail(f"{role} ruleset must not require the retired mandate/gate-decision", errors)

    pin_decision = ROOT / "decisions" / "pin-prayog-skills-v3.yaml"
    packaged_pin = ROOT / "launchpad" / "decisions" / "pin-prayog-skills-v3.yaml"
    for path, label in (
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
        from launchpad.v3.pin import PIN_REF
        if pin.get("ref") != PIN_REF:
            fail(f"pin ref is {pin.get('ref')!r}, want {PIN_REF} (launchpad/v3/pin.py)", errors)
        if pin.get("delivery_contract") != "sdd-delivery/v3":
            fail("pin delivery_contract must be sdd-delivery/v3", errors)
        if pin.get("ticket") != 96:
            fail("pin ticket must be 96", errors)

    try:
        from launchpad.harness.skills_resolve import resolve_gate_resources
        from launchpad.v3.readiness import check_governed_readiness
        from launchpad.v3.contract import load_lock
        from launchpad.v3.reviewers import ReviewersError, parse_reviewers, render_reviewers
        from launchpad.v3.ruleset import github_ruleset_body
        from launchpad.v3.scaffold import seed_governed_repo
        from launchpad.schema.governance import GovernanceSchema
        from launchpad.v3.policies import generated_files, policy_config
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

    gh_body = github_ruleset_body("integration", refs=["develop"])
    if gh_body.get("bypass_actors") != []:
        fail("integration ruleset bypass_actors must be empty", errors)
    pins = {c["context"]: c.get("integration_id") for r in gh_body.get("rules") or []
            if r.get("type") == "required_status_checks" for c in r["parameters"]["required_status_checks"]}
    if pins.get("policy-review") != 15368 or pins.get("policy-gate") != 15368:
        fail("policy-review and policy-gate must be pinned to the GitHub Actions App (15368)", errors)
    pr_rule = next(
        (item for item in gh_body.get("rules") or [] if item.get("type") == "pull_request"),
        {},
    )
    methods = (pr_rule.get("parameters") or {}).get("allowed_merge_methods")
    if methods != ["merge"]:
        fail(f"integration ruleset allowed_merge_methods {methods!r}, want ['merge']", errors)

    bound = render_reviewers(
        load_lock(),
        "meta",
        org="drivestream-lab",
        delivery_roles={d: "v3live-owners" for d in load_lock()["deciders"]},
        known_teams={"v3live-owners"},
    )
    if "@drivestream-lab/v3live-owners" not in bound or "docs/prd/" not in bound:
        fail("REVIEWERS were not generated from the contract with deciders bound to teams", errors)
    if "docs/spec/" in bound:
        fail("a meta repo's REVIEWERS must not name docs/spec/", errors)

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
            gov = GovernanceSchema({"org": "drivestream-lab", "programme_code": "DL", "stack_profiles": {profile: "p"},
                                    "teams": [{"name": "v3live-owners", "members": ["owner"]}]})
            roles = {d: "v3live-owners" for d in load_lock()["deciders"]}
            cfg = policy_config(load_lock(), gov, repo.name, repo_role=role, delivery_roles=roles,
                                reviewers_text=(repo / "REVIEWERS").read_text(encoding="utf-8"),
                                members=lambda t: ["owner"])
            for rel, text in generated_files(load_lock(), gov, cfg).items():
                (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                (repo / rel).write_text(text, encoding="utf-8")
            gaps = check_governed_readiness(
                repo,
                role=role,
                expected_labels=label_names,
                tracker={"kind": "github", "project": "prove"},
                declared_role=role,
                stack_profile=profile,
            )
            if gaps:
                fail(f"seeded {role} repo is not ready: {gaps}", errors)
            if role == "service":
                (repo / "REVIEWERS").unlink()
                gaps = check_governed_readiness(
                    repo,
                    role=role,
                    expected_labels=label_names,
                    tracker={"kind": "github", "project": "prove"},
                    declared_role=role,
                    stack_profile=profile,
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
    print("PASS  ruleset per branch role: merge-commit-only, empty bypass, policy checks pinned, no mandate/gate-decision")
    from launchpad.v3.pin import PIN_REF
    print(f"PASS  pin decision records {PIN_REF} as sdd-delivery/v3")
    print("PASS  REVIEWERS, CODEOWNERS, folders, generated policy checks, readiness")
    return 0


if __name__ == "__main__":
    sys.exit(main())
