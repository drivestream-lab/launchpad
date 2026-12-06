"""Local readiness checks for a governed v3 repo (#98). Names each missing item."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from launchpad.v3.contract import load_lock
from launchpad.v3.folders import artifact_layout
from launchpad.v3.pin import PIN_CONTRACT, recorded_pin_ref
from launchpad.v3.reviewers import ReviewersError, generate_codeowners, parse_reviewers
from launchpad.v3.ruleset import MANDATE_GATE_CHECK, V2_LABELS, ruleset_payload

GITHUB_VERIFY_MARKERS = (
    "workflow_dispatch",
    "github profile",
)
FORBIDDEN_VERIFY_MARKERS = (
    "verify.yml@main",
)
DEPLOY_FIELDS = (
    "commit",
    "environment",
    "started-at",
    "finished-at",
    "result",
)


def _missing(name: str, errors: list[str]) -> None:
    errors.append(name)


def check_governed_readiness(
    repo_path: Path,
    *,
    role: str,
    expected_labels: list[str],
    enforcement_profile: str = "mandate",
    tracker: dict[str, Any] | None = None,
    declared_role: str = "",
    stack_profile: str = "",
    status_check_apps: dict[str, int] | None = None,
) -> list[str]:
    """Return named gaps. Empty list means the repo is ready."""
    errors: list[str] = []
    reviewers_path = repo_path / "REVIEWERS"
    codeowners_path = repo_path / ".github" / "CODEOWNERS"
    verify_path = repo_path / ".github" / "workflows" / "mandate-verify.yml"
    deploy_path = repo_path / ".github" / "workflows" / "deploy-stub.yml"
    pin_path = repo_path / ".harness-pin.yaml"
    labels_path = repo_path / ".launchpad" / "labels.yaml"
    ruleset_path = repo_path / ".launchpad" / "ruleset.yaml"

    if not reviewers_path.is_file():
        _missing("REVIEWERS", errors)
        entries = []
    else:
        try:
            entries = parse_reviewers(reviewers_path.read_text(encoding="utf-8"))
        except ReviewersError as exc:
            _missing(f"REVIEWERS ({exc})", errors)
            entries = []

    if not codeowners_path.is_file():
        _missing("CODEOWNERS", errors)
    elif entries:
        expected = generate_codeowners(entries)
        got = codeowners_path.read_text(encoding="utf-8")
        if got != expected:
            _missing("CODEOWNERS (does not match REVIEWERS blocking entries)", errors)
        if ".github/workflows/" not in got:
            _missing(".github/workflows/ CODEOWNERS entry", errors)

    folders, files = artifact_layout(load_lock(repo_path / "prayog-skills"), role)
    for rel in folders:
        if not (repo_path / rel).is_dir():
            _missing(rel, errors)
    for rel in files:
        if not (repo_path / rel).is_file():
            _missing(rel, errors)

    if enforcement_profile == "mandate":
        if verify_path.is_file():
            _missing("mandate-verify caller (must not seed under mandate)", errors)
        if deploy_path.is_file():
            _missing("deploy pipeline (must not seed under mandate)", errors)
    else:
        if not verify_path.is_file():
            _missing("mandate-verify caller", errors)
        else:
            text = verify_path.read_text(encoding="utf-8")
            for marker in FORBIDDEN_VERIFY_MARKERS:
                if marker in text:
                    _missing(f"mandate-verify caller (must not call {marker})", errors)
                    break
            for marker in GITHUB_VERIFY_MARKERS:
                if marker not in text:
                    _missing(f"mandate-verify caller ({marker})", errors)
                    break

        if not deploy_path.is_file():
            _missing("deploy pipeline", errors)
        else:
            text = deploy_path.read_text(encoding="utf-8")
            for field in DEPLOY_FIELDS:
                if field not in text:
                    _missing(f"deploy pipeline ({field})", errors)

    if not pin_path.is_file():
        _missing("v3 pin", errors)
    else:
        pin = yaml.safe_load(pin_path.read_text(encoding="utf-8")) or {}
        if pin.get("delivery_contract") != PIN_CONTRACT:
            _missing("v3 pin (delivery_contract)", errors)
        skills = pin.get("agent_skills") or {}
        ref = str(skills.get("ref") or "").strip()
        if not ref:
            _missing("v3 pin (ref)", errors)
        elif not recorded_pin_ref(ref):
            _missing("v3 pin (ref must be the recorded tag or local_sha)", errors)

    if enforcement_profile == "mandate":
        apps = status_check_apps or {}
        if MANDATE_GATE_CHECK not in apps:
            _missing(f"status_check_apps {MANDATE_GATE_CHECK}", errors)

    if not labels_path.is_file():
        _missing("labels", errors)
    else:
        raw = yaml.safe_load(labels_path.read_text(encoding="utf-8")) or {}
        names = [str(item) for item in (raw.get("labels") or [])]
        expected = [str(item) for item in expected_labels]
        if not expected:
            _missing("labels (no profile-scoped expected set)", errors)
        overlap = set(names) & V2_LABELS
        if overlap:
            _missing(f"labels (v2 leftovers {sorted(overlap)})", errors)
        missing_names = sorted(set(expected) - set(names))
        extra = sorted(set(names) - set(expected))
        for name in missing_names:
            _missing(f"label {name}", errors)
        if extra:
            _missing(f"labels (unexpected {extra})", errors)

    if not ruleset_path.is_file():
        _missing("governed ruleset", errors)
    else:
        got = yaml.safe_load(ruleset_path.read_text(encoding="utf-8")) or {}
        want = ruleset_payload(enforcement_profile, load_lock(repo_path / "prayog-skills"))
        if got.get("bypass"):
            _missing("governed ruleset (bypass must be empty)", errors)
        if got.get("merge_method") != want.get("merge_method"):
            _missing("governed ruleset (merge_method)", errors)
        if got.get("enforcement") != "active":
            _missing("governed ruleset (enforcement)", errors)
        if enforcement_profile == "mandate" and "mandate/gate-decision" not in (
            got.get("required_status_checks") or []
        ):
            _missing("governed ruleset (mandate/gate-decision)", errors)
        if enforcement_profile == "github" and "mandate/gate-decision" in (
            got.get("required_status_checks") or []
        ):
            _missing("governed ruleset (github profile must not require mandate/gate-decision)", errors)

    if not declared_role:
        _missing("repo role", errors)
    elif declared_role != role:
        _missing(f"repo role ({declared_role!r} != {role!r})", errors)
    if not stack_profile:
        _missing("stack profile", errors)
    tracker = tracker or {}
    if not tracker.get("kind"):
        _missing("tracker", errors)
    if enforcement_profile not in ("mandate", "github"):
        _missing("enforcement profile", errors)

    return errors
