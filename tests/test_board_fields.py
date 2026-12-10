"""#185: the board fields the contract declares are created (setup); /sync-board fills them."""
from launchpad.github_ops import board_field_plan, ensure_board_fields
from launchpad.v3.contract import load_lock


class Fake:
    def __init__(self, have):
        self.have, self.calls = have, []

    def graphql(self, q, v):
        if "createProjectV2Field" in q:
            self.calls.append(v)
            return {}
        return {"organization": {"projectV2": {"id": "P1", "fields": {"nodes": [{"name": n} for n in self.have]}}}}


def test_the_plan_comes_from_the_contract():
    plan = board_field_plan(load_lock())
    assert plan["Lane"]["type"] == "SINGLE_SELECT" and {"solution", "contract", "plan"} <= set(plan["Lane"]["options"])
    assert plan["Contract"] == {"type": "TEXT", "options": []}


def test_only_missing_fields_are_created_and_dry_run_writes_nothing():
    f = Fake(["Status", "Lane"])
    assert ensure_board_fields(f, "acme", 1, load_lock(), apply=False) == ["Contract"] and not f.calls
    assert ensure_board_fields(f, "acme", 1, load_lock()) == ["Contract"]
    assert f.calls[0]["name"] == "Contract" and f.calls[0]["type"] == "TEXT"
