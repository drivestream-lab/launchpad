"""Reviewer teams must exist on GitHub, have members and write access (Mandate L1)."""

from __future__ import annotations

from pathlib import Path

import pytest

from launchpad.commands.apply_harness import _seed_v3_governed
from launchpad.v3.reviewers import ReviewerEntry, ReviewersError
from launchpad.v3.team_check import check_reviewer_teams


class FakeGitHub:
    def __init__(self, teams: dict[str, dict]) -> None:
        self.teams = teams  # slug -> {"members": [...], "perms": {...} | None}

    def rest(self, method: str, path: str, **kwargs):
        parts = path.strip("/").split("/")
        slug = parts[3]
        team = self.teams.get(slug)
        if team is None:
            raise RuntimeError("404")
        if path.endswith("/members"):
            return team["members"]
        if path.endswith("/repos"):
            return [] if team["perms"] is None else [{"name": "svc", "permissions": team["perms"]}]
        return {"slug": slug}


ENTRIES = [ReviewerEntry("docs/spec/", "@org/design", "blocking"),
           ReviewerEntry("docs/incident/", "@org/ops", "advisory"),
           ReviewerEntry(".github/workflows/", "@org/release", "blocking")]


def test_ready_teams_pass() -> None:
    gh = FakeGitHub({"design": {"members": ["a"], "perms": {"push": True}},
                     "release": {"members": ["b"], "perms": {"admin": True}}})
    assert check_reviewer_teams(gh, "org", "svc", ENTRIES) == []


@pytest.mark.parametrize("teams, want", [
    ({"release": {"members": ["b"], "perms": {"push": True}}}, "does not exist"),
    ({"design": {"members": [], "perms": {"push": True}}, "release": {"members": ["b"], "perms": {"push": True}}}, "has no members"),
    ({"design": {"members": ["a"], "perms": {"pull": True}}, "release": {"members": ["b"], "perms": {"push": True}}}, "cannot write"),
    ({"design": {"members": ["a"], "perms": None}, "release": {"members": ["b"], "perms": {"push": True}}}, "cannot write"),
])
def test_unready_teams_are_named_with_the_fix(teams, want) -> None:
    problems = check_reviewer_teams(FakeGitHub(teams), "org", "svc", ENTRIES)
    assert any(want in p and p.endswith("(it reviews docs/spec/)") for p in problems), problems
    assert not any("ops" in p for p in problems)  # advisory owners are not checked


def _seed(tmp_path: Path, apply: bool, checker) -> None:
    (tmp_path / ".harness-pin.yaml").write_text("profile: python-backend\n", encoding="utf-8")
    roles = {d: "owners" for d in ("intent-decider", "design-decider", "release-decider", "housekeeping-decider")}
    _seed_v3_governed(tmp_path, delivery_contract="sdd-delivery/v3", profile_name="python-backend", role="service",
                      labels=[{"name": "kind/initiative"}], enforcement_profile="github", apply=apply,
                      org="org", delivery_roles=roles, known_teams={"owners"}, pin_ref="contract-v3",
                      team_checker=checker)


def test_apply_refuses_to_write_reviewers_for_unready_teams(tmp_path: Path) -> None:
    with pytest.raises(ReviewersError, match="not ready on GitHub"):
        _seed(tmp_path, True, lambda entries: ["docs/spec/: team org/owners has no members"])
    assert not (tmp_path / "REVIEWERS").exists()


def test_dry_run_refuses_like_apply_and_apply_writes_when_ready(tmp_path: Path) -> None:
    with pytest.raises(ReviewersError, match="would not be written"):
        _seed(tmp_path, False, lambda entries: ["team org/owners has no members"])
    assert not (tmp_path / "REVIEWERS").is_file()
    _seed(tmp_path, True, lambda entries: [])
    assert (tmp_path / "REVIEWERS").is_file()


@pytest.mark.parametrize("role", ["meta", "service"])
def test_an_undeclared_decider_team_is_refused_on_every_repo_role(tmp_path: Path, role: str) -> None:
    roles = {d: "owners" for d in ("intent-decider", "design-decider", "release-decider")}
    roles["housekeeping-decider"] = "nosuch"
    (tmp_path / ".harness-pin.yaml").write_text("profile: x\n", encoding="utf-8")
    with pytest.raises(ReviewersError, match="team org/nosuch is not declared"):
        _seed_v3_governed(tmp_path, delivery_contract="sdd-delivery/v3", profile_name="python-backend", role=role,
                          labels=[], enforcement_profile="github", apply=False, org="org", delivery_roles=roles,
                          known_teams={"owners"}, pin_ref="contract-v3", team_checker=lambda e: [])
