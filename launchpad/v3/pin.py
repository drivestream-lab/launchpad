"""Recorded v3 prayog-skills pin (#96)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

PIN_REF = "v3.0.0-rc.1"
PIN_CONTRACT = "sdd-delivery/v3"
PIN_DECISION = Path(__file__).resolve().parents[2] / "decisions" / "pin-prayog-skills-v3.yaml"


def load_pin_decision(path: Path | None = None) -> dict[str, Any]:
    target = path or PIN_DECISION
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
