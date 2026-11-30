"""v3 label names from a delivery-contract.yaml."""

from __future__ import annotations

from pathlib import Path

import yaml

V3_CONTRACT_FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "tests"
    / "fixtures"
    / "prayog-skills-v3"
    / "delivery-contract.yaml"
)


def labels_from_contract(path: Path | None = None) -> list[str]:
    target = path or V3_CONTRACT_FIXTURE
    raw = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    github = raw.get("github") or {}
    names: list[str] = []
    for entry in github.get("labels") or []:
        if isinstance(entry, dict):
            name = str(entry.get("name") or "").strip()
            if name:
                names.append(name)
    return names
