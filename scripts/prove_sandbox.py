#!/usr/bin/env python3
"""Slice 5: mandate-sandbox recorded config and dry-run readiness (#99)."""

from __future__ import annotations

import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("FAIL  PyYAML is required for prove_sandbox.py")
    sys.exit(1)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SANDBOX = ROOT / "tests" / "fixtures" / "mandate-sandbox"
V3_FIXTURE = ROOT / "tests" / "fixtures" / "prayog-skills-v3"
V2_LABELS = {"impact-map-lgtm", "spec-lgtm", "wave-accepted"}
REPOS = (
    ("mandate-sandbox-meta", "meta", "meta-pm"),
    ("mandate-sandbox-svc", "service", "python-backend"),
)


def fail(msg: str, errors: list[str]) -> None:
    errors.append(msg)


def main() -> int:
    errors: list[str] = []
    from launchpad.schema.governance import load_governance
    from launchpad.schema.harness import load_harness
    from launchpad.schema.programme import load_programme
    from launchpad.harness.skills_resolve import resolve_gate_resources
    from launchpad.v3.readiness import check_governed_readiness

    programme_path = SANDBOX / "programme.yaml"
    governance_path = SANDBOX / "governance-drivestream-lab.yaml"
    harness_path = SANDBOX / "harness-drivestream-lab.yaml"
    plan_path = SANDBOX / "apply-plan.md"
    for path in (programme_path, governance_path, harness_path, plan_path):
        if not path.is_file():
            fail(f"missing {path.relative_to(ROOT)}", errors)
    if errors:
        print("FAIL  mandate-sandbox recorded config")
        for item in errors:
            print(f"  {item}")
        return 1

    programme = load_programme(programme_path)
    governance = load_governance(governance_path)
    harness = load_harness(harness_path)
    if programme.meta_repo != "mandate-sandbox-meta":
        fail(f"meta_repo is {programme.meta_repo!r}", errors)
    if set(governance.repos) != {"mandate-sandbox-meta", "mandate-sandbox-svc"}:
        fail(f"sandbox repos {sorted(governance.repos)}", errors)
    if governance.profile != "mandate":
        fail("sandbox enforcement profile must be mandate", errors)
    if (governance.tracker or {}).get("kind") != "github":
        fail("sandbox tracker.kind must be github", errors)
    if harness.delivery_contract != "sdd-delivery/v3":
        fail(f"sandbox harness contract {harness.delivery_contract!r}", errors)
    for name, expected_role, stack in REPOS:
        entry = governance.repos.get(name)
        if entry is None:
            fail(f"missing governance repo {name}", errors)
            continue
        if entry.role != expected_role:
            fail(f"{name} role {entry.role!r} != {expected_role}", errors)
        if entry.stack != stack:
            fail(f"{name} stack {entry.stack!r} != {stack}", errors)

    for name, role, stack in REPOS:
        repo = SANDBOX / "repos" / name
        if not repo.is_dir():
            fail(f"missing dry-run tree {repo.relative_to(ROOT)}", errors)
            continue
        tree_text = "\n".join(p.as_posix() for p in repo.rglob("*"))
        overlap = [label for label in V2_LABELS if label in tree_text]
        if overlap:
            fail(f"{name} still names v2 labels {overlap}", errors)
        scoped, _roles = resolve_gate_resources(V3_FIXTURE, stack)
        expected = [item["name"] for item in scoped]
        if len(expected) == 32:
            fail(f"{name} expected labels must be profile-scoped, not 32", errors)
        gaps = check_governed_readiness(
            repo,
            role=role,
            expected_labels=expected,
            enforcement_profile=governance.profile,
            tracker=governance.tracker,
            declared_role=role,
            stack_profile=stack,
            status_check_apps=governance.status_check_apps,
        )
        if gaps:
            fail(f"{name} not ready: {gaps}", errors)

    from launchpad.v3.pin import PIN_REF
    if PIN_REF not in plan_path.read_text(encoding="utf-8"):
        fail(f"apply-plan.md must name the pin {PIN_REF}", errors)

    if errors:
        print("FAIL  mandate-sandbox dry-run")
        for item in errors:
            print(f"  {item}")
        return 1
    print("PASS  mandate-sandbox governance names roles, tracker, mandate profile")
    print("PASS  both sandbox repos pass local readiness with no v2 labels")
    return 0


if __name__ == "__main__":
    sys.exit(main())
