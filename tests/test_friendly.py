"""launchpad stays a friendly tool: every refusal says how to fix it, every command ends with NEXT.

Guards the style the forge gate checks (F7): a practitioner always knows the next command."""
from __future__ import annotations

from pathlib import Path

import pytest

from launchpad.v3 import team_check
from launchpad.v3.reviewers import ReviewersError, render_reviewers

ROOT = Path(__file__).resolve().parent.parent
FIX_WORDS = ("launchpad ", "gh api", "add ", "set ", "run ", "reinstall", "declare", "list them")


def _has_fix(msg: str) -> bool:
    return " — " in msg and any(w in msg.split(" — ", 1)[1] for w in FIX_WORDS)


def test_every_command_ends_with_a_next_box() -> None:
    mods = [p for p in (ROOT / "launchpad" / "commands").glob("*.py") if p.name != "__init__.py"]
    mods.append(ROOT / "launchpad" / "doctor.py")
    missing = [p.name for p in mods if "print_next_box" not in p.read_text(encoding="utf-8")]
    assert not missing, f"commands without a NEXT box: {missing}"


LOCK = {"reviewers": {"meta": [{"path": "docs/prd/", "decider": "intent-decider", "mode": "blocking"}]}}


@pytest.mark.parametrize("kwargs", [
    {"role": "meta", "org": "", "delivery_roles": {"intent-decider": "t"}},
    {"role": "nosuch", "org": "o", "delivery_roles": {"intent-decider": "t"}},
    {"role": "meta", "org": "o", "delivery_roles": {}},
    {"role": "meta", "org": "o", "delivery_roles": {"intent-decider": "t"}, "known_teams": {"other"}},
])
def test_reviewer_refusals_name_the_fix(kwargs) -> None:
    role = kwargs.pop("role")
    with pytest.raises(ReviewersError) as exc:
        render_reviewers(LOCK, role, **kwargs)
    assert _has_fix(str(exc.value)), str(exc.value)


class _GH:
    def __init__(self, teams: dict[str, tuple[list, list]]) -> None:
        self.teams = teams  # team -> (members, repos)

    def rest(self, method, path, **kwargs):
        parts = path.strip("/").split("/")
        team = parts[3]
        if team not in self.teams:
            raise RuntimeError(404)
        members, repos = self.teams[team]
        if path.endswith("/members"):
            return members
        if path.endswith("/repos"):
            return repos
        return {"slug": team}


WRITE = [{"name": "r", "role_name": "write"}]


def test_team_problems_name_the_fix() -> None:
    gh = _GH({"empty": ([], WRITE), "ro": ([{"login": "a"}], [{"name": "r", "role_name": "read"}])})
    msgs = (team_check.team_problems(gh, "o", "r", "missing") + team_check.team_problems(gh, "o", "r", "empty")
            + team_check.team_problems(gh, "o", "r", "ro"))
    assert len(msgs) == 3 and all(_has_fix(m) for m in msgs), msgs


def test_every_decider_team_is_checked_not_only_blocking_reviewers() -> None:
    """FG-02: an empty closure team must not wait for closure to surface."""
    gh = _GH({"intent": ([{"login": "a"}], WRITE), "housekeeping": ([], WRITE)})
    roles = {"intent-decider": "intent", "housekeeping-decider": "housekeeping"}
    probs = team_check.check_decider_teams(gh, "o", "r", roles, ["intent-decider", "housekeeping-decider"])
    assert len(probs) == 1 and probs[0].startswith("housekeeping-decider:") and "no members" in probs[0]
    # mandate: the attestation meets the line, so the team need only exist
    assert team_check.check_decider_teams(gh, "o", "r", roles, list(roles), "decider-attestation") == []
    missing = team_check.check_decider_teams(gh, "o", "r", {"intent-decider": "nosuch"}, ["intent-decider"],
                                             "decider-attestation")
    assert len(missing) == 1 and "does not exist" in missing[0]
    unbound = team_check.check_decider_teams(gh, "o", "r", {}, ["closure-x"])
    assert len(unbound) == 1 and "delivery_roles" in unbound[0]
