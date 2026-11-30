"""Seed a governed repo with v3 REVIEWERS, CODEOWNERS, folders, workflows, pin."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from launchpad.v3.folders import seed_artifact_folders
from launchpad.v3.labels import labels_from_contract
from launchpad.v3.pin import PIN_CONTRACT, PIN_REF, render_v3_harness_pin
from launchpad.v3.reviewers import generate_codeowners, parse_reviewers
from launchpad.v3.ruleset import ruleset_payload

_TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
REVIEWERS_TEMPLATE = _TEMPLATES / "github" / "REVIEWERS"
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
    enforcement_profile: str = "mandate",
    stack_profile: str = "",
    apply: bool = True,
) -> dict[str, str]:
    """Write walking-skeleton v3 factory files. Returns relative paths written."""
    reviewers_text = REVIEWERS_TEMPLATE.read_text(encoding="utf-8")
    entries = parse_reviewers(reviewers_text)
    codeowners_text = generate_codeowners(entries)
    verify_text = VERIFY_TEMPLATE.read_text(encoding="utf-8")
    deploy_text = DEPLOY_TEMPLATE.read_text(encoding="utf-8")
    pin_profile = stack_profile or ("meta-pm" if role == "meta" else "python-backend")
    pin_text = render_v3_harness_pin(profile=pin_profile, role=role)
    names: list[str] = []
    for item in labels:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
        else:
            name = str(item).strip()
        if name:
            names.append(name)
    if not names:
        names = labels_from_contract()
    labels_payload = {"labels": names}
    ruleset = ruleset_payload(enforcement_profile)

    planned = {
        "REVIEWERS": "REVIEWERS",
        "CODEOWNERS": ".github/CODEOWNERS",
        "mandate-verify": ".github/workflows/mandate-verify.yml",
        "deploy-stub": ".github/workflows/deploy-stub.yml",
        "pin": ".harness-pin.yaml",
        "labels": ".launchpad/labels.yaml",
        "ruleset": ".launchpad/ruleset.yaml",
    }
    if not apply:
        seed_artifact_folders(repo_path, role, apply=False)
        return planned

    _write(repo_path / "REVIEWERS", reviewers_text, apply=True)
    _write(repo_path / ".github" / "CODEOWNERS", codeowners_text, apply=True)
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
    _write(repo_path / ".harness-pin.yaml", pin_text, apply=True)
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
    seed_artifact_folders(repo_path, role, apply=True)
    record = {
        "role": role,
        "enforcement_profile": enforcement_profile,
        "delivery_contract": PIN_CONTRACT,
        "pin": PIN_REF,
    }
    _write(
        repo_path / ".launchpad" / "record.json",
        json.dumps(record, indent=2) + "\n",
        apply=True,
    )
    return planned
