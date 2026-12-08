"""Issue forms per contract kind and board columns from the contract's ticket states (rc.7 L7, L8)."""

from __future__ import annotations

import yaml

from launchpad.github_ops import board_columns, ensure_board_columns, github_issue_state
from launchpad.v3.contract import load_lock
from launchpad.v3.issue_forms import issue_forms

LOCK = load_lock()


def test_one_form_per_kind_with_its_label() -> None:
    forms = issue_forms(LOCK, is_meta=False)
    assert set(forms) == {f".github/ISSUE_TEMPLATE/{k}.yml" for k in LOCK["kinds"]}
    form = yaml.safe_load(forms[".github/ISSUE_TEMPLATE/spike.yml"])
    assert form["labels"] == ["kind/spike"]
    opts = next(b for b in form["body"] if b["id"] == "attributes")["attributes"]["options"]
    assert [o["label"] for o in opts] == LOCK["attributes"]


def test_a_form_asks_for_the_id_only_when_triage_cannot_propose_it() -> None:
    """LK6: bug/chore ids carry the intake issue's number and the others the next free number, so the person
    filing cannot know the id: the form leaves it out and says triage proposes it."""
    forms = issue_forms(LOCK, is_meta=False)
    for kind in ("bug", "chore", "initiative", "spike"):
        form = yaml.safe_load(forms[f".github/ISSUE_TEMPLATE/{kind}.yml"])
        assert "work_item" not in [b["id"] for b in form["body"]], kind
        assert "triage proposes its id" in form["description"]
    fixed = yaml.safe_load(issue_forms(LOCK, is_meta=False, formats={"spike": "SPK-{prog}"})[
        ".github/ISSUE_TEMPLATE/spike.yml"])
    field = next(b for b in fixed["body"] if b["id"] == "work_item")
    assert field["validations"]["required"] is True  # no number triage could fill: the person names it


class FakeProjects:
    def __init__(self, options: list[str]) -> None:
        self.options, self.calls = options, []

    def graphql(self, query: str, variables: dict | None = None) -> dict:
        self.calls.append(variables)
        if "mutation" in query:
            self.options = [o["name"] for o in variables["o"]]
            return {}
        return {"organization": {"projectV2": {"id": "P", "fields": {"nodes": [
            {"id": "F", "name": "Status", "options": [{"name": n} for n in self.options]}]}}}}


def test_board_columns_follow_the_contract_and_are_idempotent() -> None:
    gh = FakeProjects(["Todo", "In Progress", "Done"])
    assert board_columns(gh, "org", 1) == ["Todo", "In Progress", "Done"]  # what status compares
    assert ensure_board_columns(gh, "org", 1, LOCK["board"]["states"]) is True
    assert gh.options == LOCK["board"]["states"] == board_columns(gh, "org", 1)
    assert ensure_board_columns(gh, "org", 1, LOCK["board"]["states"]) is False


def test_a_dry_run_names_the_board_column_rename_and_writes_nothing(capsys) -> None:
    """LP-8: the init-client plan shows the Status options the apply sets."""
    gh = FakeProjects(["Todo", "In Progress", "Done"])
    assert ensure_board_columns(gh, "org", 1, LOCK["board"]["states"], apply=False) is True
    assert gh.options == ["Todo", "In Progress", "Done"]
    assert "[dry-run] Board columns ['Todo', 'In Progress', 'Done'] → " in capsys.readouterr().out


def test_closed_states_come_from_the_contract() -> None:
    for state in LOCK["board"]["states"]:
        assert github_issue_state(state) == ("closed" if state in LOCK["board"]["closed"] else "open")
