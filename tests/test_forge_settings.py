"""The forge settings each repo's pin declares, applied as given and their drift named: the teams' permissions
(`github.team_access`, with the setup file's own grants), the Actions workflow permissions
(`github.workflow_permissions`) and the review settings of the rulesets (approvals, the last pusher, stale
approvals, up to date, merge methods, bypass)."""
from __future__ import annotations

import json

import pytest

from conftest import World, load, make_pin
from launchpad import programme
from launchpad.github import ForgeError
from launchpad.pins import RenderError
from launchpad.setup_file import SetupError


def move_pin(world: World, edit) -> None:
    make_pin(world.pin.parent, "3.0.0-rc.9.2", edit=edit)
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.1", "ref: v3.0.0-rc.9.2"))


def applied(world: World) -> None:
    programme.add_repo(load(world), "example-api", apply=True)
    programme.apply_programme(load(world), [], apply=True)


# ── the teams' permissions ───────────────────────────────────────────────────


def test_a_team_the_pin_grants_gets_its_permission_and_a_higher_setup_grant_stays(world) -> None:
    applied(world)
    assert world.gh.access[("pe-team", "example-api")] == "push", "the pin grants it; the setup file names it not"
    assert world.gh.access[("backend-devs", "example-api")] == "push", "the setup file's own grant"
    assert world.gh.access[("pm-team", "example-meta")] == "maintain", "the setup file's grant is above the pin's push"
    assert world.gh.access[("pe-team", "example-meta")] == "push"


def test_the_pin_grants_triage_on_the_other_lanes_repo(world) -> None:
    """The intent decider's team reads the solution-design repo with triage (comments and labels, no approval)."""
    applied(world)
    programme.add_repo(load(world), "example-design", apply=True)
    assert world.gh.access[("pm-team", "example-design")] == "triage"
    assert world.gh.access[("pe-team", "example-design")] == "push"
    world.gh.access[("pm-team", "example-design")] = "push"
    assert "team pm-team on example-design: push → triage" in \
        programme.status(load(world), ["example-design"])["example-design"]


@pytest.mark.parametrize("live", ["pull", "admin"])
def test_a_teams_permission_out_of_step_is_drift_and_apply_sets_it(world, live) -> None:
    applied(world)
    world.gh.access[("pe-team", "example-api")] = live
    assert f"team pe-team on example-api: {live} → push" in programme.status(load(world), ["example-api"])["example-api"]
    programme.apply_programme(load(world), ["example-api"], apply=True)
    assert world.gh.access[("pe-team", "example-api")] == "push"


def test_a_setup_grant_below_the_pins_is_refused(world) -> None:
    world.write_setup(world.setup_text().replace("teams: {backend-devs: push}", "teams: {backend-devs: push, pe-team: pull}"))
    with pytest.raises(SetupError, match=r"repos\.example-api\.teams\.pe-team: is pull, below the push the repo's pin "
                                         r"grants — raise it to push, or remove it"):
        load(world)


def test_a_team_the_setup_file_does_not_declare_is_refused(world) -> None:
    move_pin(world, lambda n, m: m["github"]["team_access"].__setitem__("ghost-team", "push"))
    with pytest.raises(SetupError, match="teams: does not declare ghost-team, which the pin of example-(api|meta) "
                                         "grants push — add ghost-team to teams:"):
        load(world)


def test_a_permission_launchpad_does_not_know_is_refused(world) -> None:
    move_pin(world, lambda n, m: m["github"]["team_access"].__setitem__("pe-team", "write"))
    with pytest.raises(RenderError, match="grants a team write — upgrade launchpad"):
        load(world)


@pytest.mark.parametrize("key", ["team_access", "workflow_permissions"])
def test_a_manifest_without_a_github_key_launchpad_applies_is_refused(world, key) -> None:
    move_pin(world, lambda n, m: m["github"].pop(key))
    with pytest.raises(RenderError, match=f"has no github.{key} — raise repos.example-(meta|api).prayog.ref"):
        load(world)


# ── the Actions workflow permissions ─────────────────────────────────────────


def test_workflows_that_may_approve_pull_requests_are_drift_and_apply_turns_it_off(world) -> None:
    applied(world)
    world.gh.workflow["example-api"]["can_approve_pull_request_reviews"] = True
    out = programme.status(load(world), ["example-api"])["example-api"]
    assert "workflow permissions: can_approve_pull_request_reviews True → False" in out
    programme.apply_programme(load(world), ["example-api"], apply=True)
    assert world.gh.workflow["example-api"]["can_approve_pull_request_reviews"] is False
    assert world.gh.workflow["example-api"]["default_workflow_permissions"] == "read", "a setting not named is kept"
    assert programme.status(load(world), ["example-api"])["example-api"] == []


def test_a_new_repo_gets_the_declared_workflow_permissions(world) -> None:
    world.gh.org_workflow["can_approve_pull_request_reviews"] = True  # a new repo takes the org's
    programme.add_repo(load(world), "example-api", apply=True)
    assert world.gh.workflow["example-api"]["can_approve_pull_request_reviews"] is False


# ── the rulesets' review settings ────────────────────────────────────────────


def _rule(rs: dict, kind: str) -> dict:
    return next(r for r in rs["rules"] if r["type"] == kind)["parameters"]


def _release(world) -> tuple[int, dict]:
    return next((i, r) for i, r in world.gh.rulesets["example-api"].items() if r["name"] == "sdd-governed-release")


def test_only_the_release_ruleset_requires_the_release_teams_review(world) -> None:
    applied(world)
    by_name = {r["name"]: _rule(r, "pull_request") for r in world.gh.rulesets["example-api"].values()}
    assert by_name["sdd-governed-release"]["required_reviewers"] == [
        {"reviewer": {"id": world.gh.teams["pe-team"], "type": "Team"}, "file_patterns": ["*"], "minimum_approvals": 1}]
    assert all("required_reviewers" not in by_name[n] for n in ("sdd-governed-integration", "sdd-governed-feature"))


@pytest.mark.parametrize("change", [
    lambda pr: pr.pop("required_reviewers"),
    lambda pr: pr["required_reviewers"][0]["reviewer"].__setitem__("id", 999),
    lambda pr: pr["required_reviewers"][0].__setitem__("minimum_approvals", 0),
], ids=["removed", "other-team", "no-approval"])
def test_a_changed_release_reviewer_on_main_is_drift_and_apply_restores_it(world, change) -> None:
    applied(world)
    rid, rs = _release(world)
    want = json.loads(json.dumps(rs))
    change(_rule(rs, "pull_request"))
    assert "ruleset sdd-governed-release: differs" in programme.status(load(world), ["example-api"])["example-api"]
    programme.apply_programme(load(world), ["example-api"], apply=True)
    assert world.gh.rulesets["example-api"][rid] == want


def test_a_dry_run_names_a_missing_release_team(world) -> None:
    """apply creates the team before the rulesets; a dry run, which creates nothing, refuses to resolve it."""
    applied(world)
    del world.gh.teams["pe-team"]
    with pytest.raises(ForgeError, match="team 'pe-team' does not exist on example-org"):
        programme.apply_programme(load(world), ["example-api"], apply=False)


@pytest.mark.parametrize("loosen", [
    lambda rs: _rule(rs, "pull_request").__setitem__("required_approving_review_count", 0),
    lambda rs: _rule(rs, "pull_request").__setitem__("require_last_push_approval", False),
    lambda rs: _rule(rs, "pull_request").__setitem__("dismiss_stale_reviews_on_push", False),
    lambda rs: _rule(rs, "pull_request").__setitem__("allowed_merge_methods", ["merge", "squash", "rebase"]),
    lambda rs: _rule(rs, "required_status_checks").__setitem__("strict_required_status_checks_policy", False),
    lambda rs: rs["bypass_actors"].append({"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}),
], ids=["approvals", "last-push", "stale", "merge-methods", "up-to-date", "bypass"])
def test_a_loosened_review_setting_is_drift_and_apply_restores_it(world, loosen) -> None:
    applied(world)
    rid, rs = next((i, r) for i, r in world.gh.rulesets["example-api"].items() if r["name"] == "sdd-governed-integration")
    want = {**rs, "bypass_actors": list(rs["bypass_actors"]),
            "rules": [{**r, "parameters": dict(r["parameters"])} if "parameters" in r else dict(r) for r in rs["rules"]]}
    loosen(rs)
    assert "ruleset sdd-governed-integration: differs" in programme.status(load(world), ["example-api"])["example-api"]
    programme.apply_programme(load(world), ["example-api"], apply=True)
    assert world.gh.rulesets["example-api"][rid] == want
