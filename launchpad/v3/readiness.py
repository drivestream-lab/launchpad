"""Local readiness checks for a governed v3 repo. Names each missing item."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from launchpad.v3.contract import load_lock
from launchpad.v3.folders import artifact_layout
from launchpad.v3.contract import SUPPORTED_CONTRACTS
from launchpad.v3.pin import is_commit
from launchpad.v3.policies import BRANCH_CHECKS
from launchpad.v3.rules import evaluator_files
from launchpad.v3.codeowners import CodeOwnersError, parse_codeowners
from launchpad.v3.ruleset import ruleset_payload


def _missing(name: str, errors: list[str]) -> None:
    errors.append(name)


def check_governed_readiness(
    repo_path: Path,
    *,
    role: str,
    expected_labels: list[str],
    tracker: dict[str, Any] | None = None,
    declared_role: str = "",
    stack_profile: str = "",
) -> list[str]:
    """Return named gaps. Empty list means the repo is ready."""
    errors: list[str] = []
    codeowners_path = repo_path / ".github" / "CODEOWNERS"
    pin_path = repo_path / ".harness-pin.yaml"
    labels_path = repo_path / ".launchpad" / "labels.yaml"
    ruleset_path = repo_path / ".launchpad" / "ruleset.yaml"

    if not codeowners_path.is_file():
        _missing("CODEOWNERS", errors)
    else:
        try:
            parse_codeowners(codeowners_path.read_text(encoding="utf-8"))
        except CodeOwnersError as exc:
            _missing(f"CODEOWNERS ({exc})", errors)

    folders, files = artifact_layout(load_lock(repo_path / "prayog-skills"), role)
    for rel in folders:
        if not (repo_path / rel).is_dir():
            _missing(rel, errors)
    for rel in files:
        if not (repo_path / rel).is_file():
            _missing(rel, errors)

    lock_ = load_lock(repo_path / "prayog-skills")
    generated = [lock_["policy_json"]["path"], *evaluator_files(lock_),
                 *[w["file"] for w in lock_["generated_workflows"].values()],
                 *[f".github/workflows/{c}.yml" for c in BRANCH_CHECKS]]
    for rel in generated:
        if not (repo_path / rel).is_file():
            _missing(f"generated policy check {rel}", errors)

    if not pin_path.is_file():
        _missing("v3 pin", errors)
    else:
        pin = yaml.safe_load(pin_path.read_text(encoding="utf-8")) or {}
        if pin.get("delivery_contract") not in SUPPORTED_CONTRACTS:
            _missing("v3 pin (delivery_contract)", errors)
        skills = pin.get("agent_skills") or {}
        ref = str(skills.get("ref") or "").strip()
        if not ref:
            _missing("v3 pin (ref)", errors)
        elif ref.lower() == "latest" or is_commit(ref):
            _missing("v3 pin (ref must be a release tag or, on pre-release, a branch)", errors)

    if not labels_path.is_file():
        _missing("labels", errors)
    else:
        raw = yaml.safe_load(labels_path.read_text(encoding="utf-8")) or {}
        names = [str(item) for item in (raw.get("labels") or [])]
        expected = [str(item) for item in expected_labels]
        if not expected:
            _missing("labels (no profile-scoped expected set)", errors)
        missing_names = sorted(set(expected) - set(names))
        extra = sorted(set(names) - set(expected))
        for name in missing_names:
            _missing(f"label {name}", errors)
        if extra:
            _missing(f"labels (unexpected {extra})", errors)

    if not ruleset_path.is_file():
        _missing("governed ruleset", errors)
    else:
        got_all = yaml.safe_load(ruleset_path.read_text(encoding="utf-8")) or {}
        lock = load_lock(repo_path / "prayog-skills")
        for branch_role in lock["rulesets"]["roles"]:
            got = got_all.get(branch_role)
            if not isinstance(got, dict):
                _missing(f"governed ruleset ({branch_role})", errors)
                continue
            want = ruleset_payload(branch_role, lock)
            if got.get("bypass"):
                _missing(f"governed ruleset ({branch_role}: bypass must be empty)", errors)
            if got.get("merge_method") != want.get("merge_method"):
                _missing(f"governed ruleset ({branch_role}: merge_method)", errors)
            if got.get("enforcement") != "active":
                _missing(f"governed ruleset ({branch_role}: enforcement)", errors)
            gone = [c for c in want["required_status_checks"] if c not in (got.get("required_status_checks") or [])]
            if gone:
                _missing(f"governed ruleset ({branch_role}: checks {', '.join(gone)})", errors)

    if not declared_role:
        _missing("repo role", errors)
    elif declared_role != role:
        _missing(f"repo role ({declared_role!r} != {role!r})", errors)
    if not stack_profile:
        _missing("stack profile", errors)
    tracker = tracker or {}
    if not tracker.get("kind"):
        _missing("tracker", errors)

    return errors
