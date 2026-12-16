"""A governance key prayog-skills adds reaches the programme with no launchpad change (#195): governance checks it
against the contract's values, and policy.json carries it wherever the contract's policy_json.shape names it. The
interview never asks it (launchpad asks setup facts only, #201)."""

from __future__ import annotations

import copy

import pytest

from launchpad.schema.governance import GovernanceSchema, SchemaError, choice_keys
from launchpad.v3.contract import load_lock
from launchpad.v3.policies import governance_fields

NEW = {"scope": "programme", "values": [True, False], "default": False}
BASE = {"org": "acme", "programme_code": "SHOP", "stack_profiles": {"python-backend": "p"},
        "teams": [{"name": "t"}]}


@pytest.fixture
def lock():
    data = copy.deepcopy(load_lock())
    data["governance"]["escalate_holds"] = NEW
    data["policy_json"]["shape"]["escalate"] = "governance escalate_holds — a hold escalates to the decider"
    return data


def test_contract_choice_keys_are_found_generically(lock) -> None:
    assert list(choice_keys(lock)) == ["verify_independent", "gate_self_sign", "escalate_holds"]


def test_a_new_choice_key_is_checked_against_the_contracts_values(lock) -> None:
    assert GovernanceSchema({**BASE, "escalate_holds": True}, lock=lock).setting("escalate_holds") is True
    with pytest.raises(SchemaError, match="escalate_holds"):
        GovernanceSchema({**BASE, "escalate_holds": "sometimes"}, lock=lock)


def test_a_new_choice_key_reaches_policy_json_where_the_contract_names_it(lock) -> None:
    gov = GovernanceSchema({**BASE, "escalate_holds": True, "gate_self_sign": True}, lock=lock)
    assert governance_fields(lock, gov) == {"independent": True, "gate_self_sign": True, "escalate": True}
    del lock["policy_json"]["shape"]["escalate"]  # not in the shape: not in policy.json
    assert "escalate" not in governance_fields(lock, gov)
