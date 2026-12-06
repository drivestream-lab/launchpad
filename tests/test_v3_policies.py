"""Branch policies and rulesets come from the pinned contract (rc.7 L4-L6)."""

from __future__ import annotations

import subprocess

import pytest

from launchpad.v3.contract import load_lock
from launchpad.v3.policies import branch_names, render_branch_name_policy, render_merge_source_policy, work_branch_regex
from launchpad.v3.ruleset import ruleset_payload

LOCK = load_lock()


def _bash_match(regex: str, head: str) -> bool:
    return subprocess.run(["bash", "-c", f'[[ "$0" =~ {regex} ]]', head]).returncode == 0


@pytest.mark.parametrize("head, ok", [
    ("initiative/INIT-ORANGE-023", True),
    ("initiative/INIT-ORANGE-023-season-watch", True),
    ("bug/checkout-v2", True),
    ("spike/INIT-HK-001", True),
    ("feature/INIT-ORANGE-023", False),
    ("initiative/x", False),
    ("develop", False),
])
def test_work_branches_follow_the_contract(head: str, ok: bool) -> None:
    assert _bash_match(work_branch_regex(LOCK), head) is ok


def test_programme_names_its_branches() -> None:
    assert branch_names(LOCK, {}) == {"integration": "develop", "release": "main"}
    names = branch_names(LOCK, {"integration_branch": "integration", "default_branch": "trunk"})
    assert names == {"integration": "integration", "release": "trunk"}
    policy = render_branch_name_policy(LOCK, names)
    assert "branches: [integration]" in policy and "integration|trunk)" in policy
    merge = render_merge_source_policy(LOCK, names)
    assert "branches: [trunk]" in merge and "integration) echo" in merge
    for kind in LOCK["kinds"]:
        assert kind in policy


def test_rulesets_come_from_the_contract() -> None:
    gh, mandate = ruleset_payload("github"), ruleset_payload("mandate")
    assert gh["required_approvals"] == LOCK["rulesets"]["github"]["required_approvals"]
    assert gh["require_code_owner_reviews"] is True and mandate["require_code_owner_reviews"] is False
    assert mandate["required_status_checks"] == ["mandate/gate-decision"]
    assert gh["allowed_merge_methods"] == ["merge"] and gh["merge_method"] == "merge-commit-only"
    with pytest.raises(ValueError, match="unknown enforcement profile"):
        ruleset_payload("gitlab")
