"""Code-owner and decider teams must exist on GitHub, have members and write access, and hold no agent. People are
added to teams by hand in GitHub; launchpad never lists or adds them (#203)."""

from __future__ import annotations

from pathlib import Path

import pytest

from launchpad.commands.apply_harness import _seed_v3_governed
from launchpad.v3.codeowners import CodeOwner, CodeOwnersError
from launchpad.v3.team_check import check_code_owner_teams, check_decider_teams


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
            return [{"login": m} for m in team["members"]]
        if path.endswith("/repos"):
            return [] if team["perms"] is None else [{"name": "svc", "permissions": team["perms"]}]
        return {"slug": slug}


ENTRIES = [CodeOwner("docs/spec/", "@org/design"),
           CodeOwner(".github/workflows/", "@org/release")]


def test_ready_teams_pass() -> None:
    gh = FakeGitHub({"design": {"members": ["a"], "perms": {"push": True}},
                     "release": {"members": ["b"], "perms": {"admin": True}}})
    assert check_code_owner_teams(gh, "org", "svc", ENTRIES) == []


@pytest.mark.parametrize("teams, want", [
    ({"release": {"members": ["b"], "perms": {"push": True}}}, "does not exist"),
    ({"design": {"members": [], "perms": {"push": True}}, "release": {"members": ["b"], "perms": {"push": True}}}, "has no members"),
    ({"design": {"members": ["a"], "perms": {"pull": True}}, "release": {"members": ["b"], "perms": {"push": True}}}, "cannot write"),
    ({"design": {"members": ["a"], "perms": None}, "release": {"members": ["b"], "perms": {"push": True}}}, "cannot write"),
])
def test_unready_teams_are_named_with_the_fix(teams, want) -> None:
    problems = check_code_owner_teams(FakeGitHub(teams), "org", "svc", ENTRIES)
    assert any(want in p and p.endswith("(it owns docs/spec/)") for p in problems), problems


ROLES = {"intent-decider": "design", "release-decider": "release"}


def test_an_empty_decider_team_names_the_manual_step() -> None:
    gh = FakeGitHub({"design": {"members": [], "perms": {"push": True}}, "release": {"members": ["b"], "perms": {"push": True}}})
    problems = check_decider_teams(gh, "org", "svc", ROLES, list(ROLES))
    assert problems == ["intent-decider: team org/design has no members — add at least one person to org/design in "
                        "GitHub (Organization → Teams); people are added there by hand"]


def test_an_agent_in_a_decider_team_is_flagged() -> None:
    """Negative test: agents never sign gates, so an agent login in a decider team is a problem with the fix."""
    gh = FakeGitHub({"design": {"members": ["ana", "Shop-Bot[bot]"], "perms": {"push": True}},
                     "release": {"members": ["b"], "perms": {"push": True}}})
    problems = check_decider_teams(gh, "org", "svc", ROLES, list(ROLES), agents=["shop-bot[bot]"])
    assert problems == ["intent-decider: agent Shop-Bot[bot] is a member of org/design — remove it from the team in "
                        "GitHub; agents never sign gates"]
    assert check_decider_teams(gh, "org", "svc", ROLES, list(ROLES)) == []  # no agents listed: nothing to flag


def test_no_launchpad_code_adds_people_to_a_team() -> None:
    """Negative test: launchpad creates teams and never adds or removes their people."""
    import re
    write = re.compile(r"""rest\(\s*["'](?:PUT|POST|DELETE|PATCH)["'][^)]*teams/[^)]*/memberships/""", re.S)
    root = Path(__file__).resolve().parents[1] / "launchpad"
    offenders = [str(p.relative_to(root)) for p in root.rglob("*.py") if write.search(p.read_text(encoding="utf-8"))]
    assert offenders == []
    assert write.search('client.rest("PUT", f"/orgs/{org}/teams/{t}/memberships/{login}")')  # the check bites


def _seed(tmp_path: Path, apply: bool, checker) -> None:
    (tmp_path / ".harness-pin.yaml").write_text("profile: python-backend\n", encoding="utf-8")
    roles = {d: "owners" for d in ("intent-decider", "design-decider", "release-decider", "housekeeping-decider")}
    _seed_v3_governed(tmp_path, delivery_contract="sdd-delivery/v3", profile_name="python-backend", role="service",
                      labels=[{"name": "kind/initiative"}], apply=apply,
                      org="org", delivery_roles=roles, known_teams={"owners"}, pin_ref="contract-v3",
                      team_checker=checker)


def test_apply_refuses_to_write_codeowners_for_unready_teams(tmp_path: Path) -> None:
    with pytest.raises(CodeOwnersError, match="not ready on GitHub"):
        _seed(tmp_path, True, lambda entries: ["docs/spec/: team org/owners has no members"])
    assert not (tmp_path / ".github" / "CODEOWNERS").exists()


def test_dry_run_refuses_like_apply_and_apply_writes_when_ready(tmp_path: Path) -> None:
    with pytest.raises(CodeOwnersError, match="would not be written"):
        _seed(tmp_path, False, lambda entries: ["team org/owners has no members"])
    assert not (tmp_path / ".github" / "CODEOWNERS").is_file()
    _seed(tmp_path, True, lambda entries: [])
    assert (tmp_path / ".github" / "CODEOWNERS").is_file()


@pytest.mark.parametrize("role", ["meta", "service"])
def test_an_undeclared_decider_team_is_refused_on_every_repo_role(tmp_path: Path, role: str) -> None:
    roles = {d: "owners" for d in ("intent-decider", "design-decider", "release-decider")}
    roles["housekeeping-decider"] = "nosuch"
    (tmp_path / ".harness-pin.yaml").write_text("profile: x\n", encoding="utf-8")
    with pytest.raises(CodeOwnersError, match="team org/nosuch is not declared"):
        _seed_v3_governed(tmp_path, delivery_contract="sdd-delivery/v3", profile_name="python-backend", role=role,
                          labels=[], apply=False, org="org", delivery_roles=roles,
                          known_teams={"owners"}, pin_ref="contract-v3", team_checker=lambda e: [])
