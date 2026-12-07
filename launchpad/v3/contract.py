"""The pinned prayog-skills delivery contract, as launchpad reads it.

prayog-skills decides the delivery (roles, deciders, gates, artifacts, branch
model, reviewer rules, rulesets, board, forge actions); launchpad only sets it
up. Launchpad therefore never names a role, decider, path or rule itself: it
reads them here.

Two sources, one shape (`delivery-contract.lock.json`):
- the pinned submodule's lock, once a repo carries `prayog-skills/` (from
  apply-harness on);
- the lock shipped inside launchpad, copied from the recorded pin by
  `scripts/sync_contract_lock.py`, for steps that run before any repo exists
  (the onboarding interview, init-client).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

SHIPPED_LOCK = Path(__file__).resolve().parent.parent / "contract" / "delivery-contract.lock.json"
LOCK_NAME = "delivery-contract.lock.json"
REQUIRED_KEYS = ("contract", "deciders", "repo_roles", "enforcement_profiles", "branches",
                 "repo_layout", "reviewers", "rulesets", "review_roles", "forge_actions", "board")


class ContractError(ValueError):
    """The contract lock is missing or lacks what launchpad reads."""


def lock_path(submodule_root: Path | None = None) -> Path:
    """The pinned submodule's lock when present, else the shipped lock."""
    if submodule_root is not None and (submodule_root / LOCK_NAME).is_file():
        return submodule_root / LOCK_NAME
    return SHIPPED_LOCK


def load_lock(submodule_root: Path | None = None) -> dict[str, Any]:
    path = lock_path(submodule_root)
    if not path.is_file():
        raise ContractError(f"contract lock not found: {path} — run launchpad apply-harness --apply so the pinned "
                            f"prayog-skills is present, or reinstall launchpad")
    data = json.loads(path.read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED_KEYS if k not in data]
    if missing:
        raise ContractError(
            f"{path} lacks {missing}: the pinned prayog-skills is older than this launchpad expects"
        )
    return data


def lock_sha256(path: Path | None = None) -> str:
    return hashlib.sha256((path or SHIPPED_LOCK).read_bytes()).hexdigest()


def deciders(lock: dict[str, Any]) -> list[str]:
    return list(lock["deciders"])


def contract_id(lock: dict[str, Any]) -> str:
    return str(lock["contract"])
