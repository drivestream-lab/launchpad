"""Recorded v3 prayog-skills pin (#96)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

PIN_CONTRACT = "sdd-delivery/v3"
PIN_REF = "v3.0.0-rc.7"
_PACKAGE_DECISION = (
    Path(__file__).resolve().parent.parent / "decisions" / "pin-prayog-skills-v3.yaml"
)
_REPO_DECISION = (
    Path(__file__).resolve().parents[2] / "decisions" / "pin-prayog-skills-v3.yaml"
)
PIN_DECISION = _PACKAGE_DECISION
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_RELEASE_RE = re.compile(r"^v\d+\.\d+\.\d+$")

# The programme's channel (harness-<org>.yaml `channel:`): stable programmes pin release tags only;
# pre-release programmes opt into rc tags and branches (work in progress).
CHANNELS = ("stable", "pre-release")
DEFAULT_CHANNEL = "stable"


def load_pin_decision(path: Path | None = None) -> dict[str, Any]:
    """Load the recorded pin. Packaged copy wins after pip install."""
    candidates: list[Path] = []
    if path is not None:
        candidates.append(path)
    candidates.extend(
        (
            _PACKAGE_DECISION,
            _REPO_DECISION,
            Path.cwd() / "decisions" / "pin-prayog-skills-v3.yaml",
        )
    )
    target = next((item for item in candidates if item.is_file()), None)
    if target is None:
        raise FileNotFoundError(
            "pin decision not found at "
            + ", ".join(str(item) for item in candidates)
        )
    raw = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError("pin decision must be a mapping")
    return raw


def recorded_pin_ref(ref: str, decision: dict[str, Any] | None = None) -> bool:
    """True when ref is the decision's tag or its recorded local_sha."""
    try:
        recorded = decision if decision is not None else load_pin_decision()
    except FileNotFoundError:
        return False
    value = (ref or "").strip()
    tag = str(recorded.get("ref") or "").strip()
    local_sha = str(recorded.get("local_sha") or "").strip()
    if value and value == tag:
        return True
    return bool(_SHA_RE.fullmatch(value) and value == local_sha)


def render_v3_harness_pin(*, profile: str, role: str, ref: str | None = None) -> str:
    pin_ref = (ref or "").strip() or str(load_pin_decision().get("ref") or "").strip()
    return (
        f"profile: {profile}\n"
        f"delivery_contract: {PIN_CONTRACT}\n"
        f"role: {role}\n"
        "agent_skills:\n"
        "  repo: drivestream-lab/prayog-skills\n"
        f"  ref: {pin_ref}\n"
    )


def supported_pin() -> str:
    """The prayog ref whose contract lock this launchpad ships — the only pin it may recommend.

    The pin decision records a release ref and the ref its shipped lock was synced from; until a
    release syncs the lock from the tag, those differ, and the lock's ref is what this build reads."""
    try:
        d = load_pin_decision()
    except FileNotFoundError:
        return ""
    return str(d.get("lock_ref") or d.get("ref") or "").strip()


def is_release(ref: str) -> bool:
    """True for a stable release tag (vX.Y.Z); an rc tag or a branch is pre-release work."""
    return bool(_RELEASE_RE.fullmatch((ref or "").strip()))


def channel_pin(channel: str) -> str:
    """The ref this launchpad build recommends on a channel ("" when it pairs with none on it).

    From the pin decision: a pre-release programme may take any recorded pin; a stable one only a
    release tag."""
    use = supported_pin()
    return use if channel == "pre-release" or is_release(use) else ""
