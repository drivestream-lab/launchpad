"""Seed a governed repo with v3 REVIEWERS, CODEOWNERS, folders, workflows, pin."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from launchpad.v3.folders import seed_artifact_folders
from launchpad.v3.pin import PIN_CONTRACT, PIN_REF, render_v3_harness_pin
from launchpad.v3.reviewers import generate_codeowners, parse_reviewers, render_reviewers
from launchpad.v3.ruleset import ruleset_payload

_TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
VERIFY_TEMPLATE = _TEMPLATES / "github" / "workflows" / "mandate-verify.yml"
DEPLOY_TEMPLATE = _TEMPLATES / "github" / "workflows" / "deploy-stub.yml"


def _write(path: Path, text: str, *, apply: bool) -> None:
    if not apply:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def seed_governed_repo(
    repo_path: Path,
    *,
    role: str,
    labels: list[dict[str, str]] | list[str],
    enforcement_profile: str,
    stack_profile: str = "",
    apply: bool = True,
    org: str = "",
    delivery_roles: dict[str, str] | None = None,
    known_teams: set[str] | None = None,
    pin_ref: str | None = None,
) -> dict[str, str]:
    """Write walking-skeleton v3 factory files. Returns relative paths written."""
    from launchpad.harness.paths import PRAYOG_SKILLS_SUBMODULE_REL
    from launchpad.v3.contract import load_lock
    lock = load_lock(repo_path / PRAYOG_SKILLS_SUBMODULE_REL)
    reviewers_text = render_reviewers(
        lock,
        role,
        org=org,
        delivery_roles=delivery_roles or {},
        known_teams=known_teams,
    )
    entries = parse_reviewers(reviewers_text)
    codeowners_text = generate_codeowners(entries)
    verify_text = VERIFY_TEMPLATE.read_text(encoding="utf-8")
    deploy_text = DEPLOY_TEMPLATE.read_text(encoding="utf-8")
    seed_verify_deploy = enforcement_profile != "mandate"
    pin_profile = stack_profile or ("meta-pm" if role == "meta" else "python-backend")
    pin_path = repo_path / ".harness-pin.yaml"
    keep_existing_pin = pin_path.is_file()
    pin_text = render_v3_harness_pin(
        profile=pin_profile,
        role=role,
        ref=pin_ref,
    )
    names: list[str] = []
    for item in labels:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
        else:
            name = str(item).strip()
        if name:
            names.append(name)
    if not names:
        if apply:
            raise ValueError(
                "v3 seed requires profile-scoped labels from the pinned "
                "delivery-contract; missing contract is a hard fail"
            )
        names = []
    labels_payload = {"labels": names}
    ruleset = ruleset_payload(enforcement_profile, lock)

    planned = {
        "REVIEWERS": "REVIEWERS",
        "CODEOWNERS": ".github/CODEOWNERS",
        "pin": ".harness-pin.yaml",
        "labels": ".launchpad/labels.yaml",
        "ruleset": ".launchpad/ruleset.yaml",
    }
    if seed_verify_deploy:
        planned["mandate-verify"] = ".github/workflows/mandate-verify.yml"
        planned["deploy-stub"] = ".github/workflows/deploy-stub.yml"
    if not apply:
        planned["folders"] = ", ".join(seed_artifact_folders(repo_path, role, apply=False, lock=lock))
        return planned

    _write(repo_path / "REVIEWERS", reviewers_text, apply=True)
    _write(repo_path / ".github" / "CODEOWNERS", codeowners_text, apply=True)
    if seed_verify_deploy:
        _write(
            repo_path / ".github" / "workflows" / "mandate-verify.yml",
            verify_text,
            apply=True,
        )
        _write(
            repo_path / ".github" / "workflows" / "deploy-stub.yml",
            deploy_text,
            apply=True,
        )
    if keep_existing_pin:
        planned.pop("pin", None)
    else:
        _write(pin_path, pin_text, apply=True)
    _write(
        repo_path / ".launchpad" / "labels.yaml",
        yaml.safe_dump(labels_payload, sort_keys=False),
        apply=True,
    )
    _write(
        repo_path / ".launchpad" / "ruleset.yaml",
        yaml.safe_dump(ruleset, sort_keys=False),
        apply=True,
    )
    seed_artifact_folders(repo_path, role, apply=True, lock=lock)
    record = {
        "role": role,
        "enforcement_profile": enforcement_profile,
        "delivery_contract": PIN_CONTRACT,
        "pin": pin_ref or PIN_REF,
    }
    _write(
        repo_path / ".launchpad" / "record.json",
        json.dumps(record, indent=2) + "\n",
        apply=True,
    )
    return planned
