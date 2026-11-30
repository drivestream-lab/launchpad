"""Recorded v3 prayog-skills pin (#96)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

PIN_REF = "v3.0.0-rc.1"
PIN_CONTRACT = "sdd-delivery/v3"
PIN_DECISION = Path(__file__).resolve().parents[2] / "decisions" / "pin-prayog-skills-v3.yaml"
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def recorded_pin_ref(ref: str) -> bool:
    """True when ref is the recorded tag or a commit SHA. Branch names fail."""
    value = (ref or "").strip()
    return value == PIN_REF or bool(_SHA_RE.fullmatch(value))


def load_pin_decision(path: Path | None = None) -> dict[str, Any]:
    """Load the recorded pin. After pip install, prefer an explicit path or cwd."""
    target = path or PIN_DECISION
    if not target.is_file():
        fallback = Path.cwd() / "decisions" / "pin-prayog-skills-v3.yaml"
        if fallback.is_file():
            target = fallback
        else:
            raise FileNotFoundError(
                f"pin decision not found at {target} or {fallback}"
            )
    raw = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError("pin decision must be a mapping")
    return raw


def render_v3_harness_pin(*, profile: str, role: str, ref: str | None = None) -> str:
    pin_ref = (ref or "").strip() or PIN_REF
    return (
        f"profile: {profile}\n"
        f"delivery_contract: {PIN_CONTRACT}\n"
        f"role: {role}\n"
        "agent_skills:\n"
        "  repo: drivestream-lab/prayog-skills\n"
        f"  ref: {pin_ref}\n"
    )
