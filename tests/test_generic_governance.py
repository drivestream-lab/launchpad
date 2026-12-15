"""A governance key prayog-skills adds reaches the programme with no launchpad change (#195): the interview asks it
in the contract's words, governance checks it against the contract's values, and policy.json carries it wherever
the contract's policy_json.shape names it."""

from __future__ import annotations

import copy
from io import StringIO

import pytest

from launchpad.onboarding.interview import _ask_contract_choice
from launchpad.schema.governance import GovernanceSchema, SchemaError, choice_keys
from launchpad.v3.contract import load_lock
from launchpad.v3.policies import governance_fields

NEW = {"scope": "programme", "values": [True, False], "default": False,
       "ask": "Escalate a held item to its decider", "explain": "a hold older than a day pings the gate's decider",
       "recommend": "on once the programme has more than one decider"}
BASE = {"org": "acme", "programme_code": "SHOP", "stack_profiles": {"python-backend": "p"},
        "teams": [{"name": "t", "members": ["ana"]}]}


@pytest.fixture
def lock():
    data = copy.deepcopy(load_lock())
    data["governance"]["escalate_holds"] = NEW
    data["policy_json"]["shape"]["escalate"] = "governance escalate_holds — a hold escalates to the decider"
    return data


def test_a_new_choice_key_is_asked_in_the_contracts_words(lock) -> None:
    assert list(choice_keys(lock)) == ["verify_independent", "gate_self_sign", "escalate_holds"]
    out = StringIO()
    answer = _ask_contract_choice(lock, "escalate_holds", choice_keys(lock)["escalate_holds"],
                                  input_fn=lambda prompt: "true", out=out)
    said = out.getvalue()
    assert answer is True
    assert "Escalate a held item to its decider (escalate_holds) — a hold older than a day pings" in said
    assert "Recommended: false (on once the programme has more than one decider)." in said


def test_without_ask_text_the_keys_name_is_the_question(lock) -> None:
    del lock["governance"]["escalate_holds"]["ask"]
    out = StringIO()
    assert _ask_contract_choice(lock, "escalate_holds", [True, False], input_fn=lambda prompt: "", out=out) is False
    assert "Escalate holds (escalate_holds)" in out.getvalue()


def test_a_new_choice_key_is_checked_against_the_contracts_values(lock) -> None:
    assert GovernanceSchema({**BASE, "escalate_holds": True}, lock=lock).setting("escalate_holds") is True
    with pytest.raises(SchemaError, match="escalate_holds"):
        GovernanceSchema({**BASE, "escalate_holds": "sometimes"}, lock=lock)


def test_a_new_choice_key_reaches_policy_json_where_the_contract_names_it(lock) -> None:
    gov = GovernanceSchema({**BASE, "escalate_holds": True, "gate_self_sign": True}, lock=lock)
    assert governance_fields(lock, gov) == {"independent": True, "gate_self_sign": True, "escalate": True}
    del lock["policy_json"]["shape"]["escalate"]  # not in the shape: not in policy.json
    assert "escalate" not in governance_fields(lock, gov)
