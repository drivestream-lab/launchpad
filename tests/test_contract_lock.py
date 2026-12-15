"""Launchpad reads the delivery model from the pinned contract lock, never from its own code."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from launchpad.v3.contract import KEYS, SHIPPED_LOCK, ContractError, contract_id, deciders, load_lock, lock_path


def test_shipped_lock_carries_what_launchpad_reads() -> None:
    lock = load_lock()
    assert contract_id(lock) == "sdd-delivery/v3"
    assert deciders(lock) == ["intent-decider", "design-decider", "release-decider", "housekeeping-decider"]
    assert set(lock["repo_layout"]) == set(lock["repo_roles"])
    assert "sync_board" in lock["forge_actions"]


def test_shipped_lock_carries_exactly_the_keys_launchpad_reads() -> None:
    """Only what launchpad reads ships: an upstream change to anything else never changes launchpad."""
    assert list(json.loads(SHIPPED_LOCK.read_text(encoding="utf-8"))) == list(KEYS)


def test_pinned_submodule_lock_wins(tmp_path: Path) -> None:
    data = json.loads(SHIPPED_LOCK.read_text(encoding="utf-8"))
    data["deciders"] = ["intent-decider"]
    (tmp_path / "delivery-contract.lock.json").write_text(json.dumps(data), encoding="utf-8")
    assert lock_path(tmp_path) == tmp_path / "delivery-contract.lock.json"
    assert deciders(load_lock(tmp_path)) == ["intent-decider"]
    assert lock_path(tmp_path / "missing") == SHIPPED_LOCK


def test_an_older_lock_is_refused_by_name(tmp_path: Path) -> None:
    (tmp_path / "delivery-contract.lock.json").write_text(json.dumps({"contract": "sdd-delivery/v3"}), encoding="utf-8")
    with pytest.raises(ContractError, match="older than this launchpad expects"):
        load_lock(tmp_path)
