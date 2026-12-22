"""The commands: a dry run changes nothing, status exits 1 on drift, every refusal is one `FAIL  where: problem — fix`
line; the token is always the org's (env.d/<org>.env), and the kickoff stores and checks it."""
from __future__ import annotations

import pytest

from conftest import ORG
from launchpad import cli


@pytest.fixture
def config(tmp_path, monkeypatch):
    """~/.config/launchpad in the test's directory, with the org's setup token."""
    from launchpad import clients
    monkeypatch.setattr(clients, "CLIENTS_FILE", tmp_path / "config" / "clients.yaml")
    monkeypatch.setattr(clients, "ENV_D_DIR", tmp_path / "config" / "env.d")
    clients.write_org_token(ORG, "github_pat_ORG")
    return clients


@pytest.fixture
def run(world, config, monkeypatch, capsys):
    tokens: list[str] = []

    def client(token, host="github.com", dry_run=True):
        tokens.append(token)
        world.gh.host = host
        return world.gh
    monkeypatch.setattr(cli, "GitHubClient", client)
    monkeypatch.setenv("GITHUB_TOKEN", "github_pat_EXPORTED")
    world.tokens = tokens

    def go(*argv: str, meta: bool = True) -> tuple[int, str, str]:
        rc = cli.main([*(["--meta", str(world.meta)] if meta else []), *argv])
        out = capsys.readouterr()
        return rc, out.out, out.err
    return go


def test_a_dry_run_changes_nothing(run, world) -> None:
    rc, out, _ = run("add-repo", "example-api")
    assert rc == 0 and "would change: repo example-org/example-api: missing (create)" in out
    assert "example-api" not in world.gh.repos


def test_status_exits_one_on_drift_and_zero_in_step(run) -> None:
    rc, out, _ = run("status", "--repo", "example-api")
    assert rc == 1 and "drift: repo example-api: not created — run launchpad add-repo example-api" in out
    run("add-repo", "example-api", "--apply")
    run("apply", "--apply")
    rc, out, _ = run("status", "--repo", "example-api")
    assert rc == 0 and "example-api: in step" in out


def test_a_refusal_is_one_fail_line_with_its_fix(run, world) -> None:
    (world.meta / ".prayog" / f"governance-{ORG}.yaml").write_text("{}\n")
    rc, _, err = run("status")
    assert rc == 1 and err.startswith("FAIL  example-meta/.prayog: holds the old layout") and " — " in err


def test_the_token_is_the_orgs_for_meta_and_client_alike(run, world, config) -> None:
    """--meta and --client resolve the same token: the setup file's org's, never an exported GITHUB_TOKEN."""
    run("status")
    config.register("example", world.meta)
    run("--client", "example", "status", meta=False)
    assert world.tokens == ["github_pat_ORG", "github_pat_ORG"]


def test_an_org_without_a_token_is_refused_naming_the_kickoff(run, config) -> None:
    config.token_file(ORG).unlink()
    rc, _, err = run("status")
    assert rc == 1 and f"FAIL  no setup token for the org {ORG}" in err and f"launchpad org add {ORG}" in err


def test_org_add_stores_a_checked_token(run, config, monkeypatch) -> None:
    import io
    config.token_file(ORG).unlink()
    monkeypatch.setattr("sys.stdin", io.StringIO("github_pat_NEW\n"))
    rc, out, _ = run("org", "add", ORG, meta=False)
    assert rc == 0 and "token of operator stored" in out
    assert config.org_token(ORG) == "github_pat_NEW" and oct(config.token_file(ORG).stat().st_mode)[-3:] == "600"


def test_org_add_stores_nothing_for_a_token_that_cannot_set_the_org_up(run, world, config, monkeypatch) -> None:
    import io
    config.token_file(ORG).unlink()
    world.gh.scopes = {"repo"}
    monkeypatch.setattr("sys.stdin", io.StringIO("github_pat_WEAK\n"))
    rc, _, err = run("org", "add", ORG, meta=False)
    assert rc == 1 and "the classic token lacks admin:org, workflow, project" in err
    assert not config.token_file(ORG).exists()


def test_a_fine_grained_token_is_checked_by_what_it_may_read(run, world, monkeypatch) -> None:
    world.gh.scopes = None
    world.gh.forbidden = {f"/orgs/{ORG}/teams": ""}
    rc, out, _ = run("doctor")
    assert rc == 1 and "a fine-grained token" in out and f"FAIL  the token cannot read Members (teams) in {ORG}" in out


def test_doctor_names_the_plan_ownership_and_the_orgs_other_programmes(run, world, config, tmp_path) -> None:
    import shutil
    world.gh.plan, world.gh.role = "free", "member"
    other = tmp_path / "other" / "other-meta"
    shutil.copytree(world.meta / ".prayog", other / ".prayog")
    config.register("other", other)
    rc, out, _ = run("doctor")
    assert rc == 0 and "on GitHub Free: rulesets need public repos" in out
    assert "operator is not an owner of" in out
    assert "programme other is in example-org too: shares the teams backend-devs, pe-team, pm-team" in out


def test_org_add_keeps_the_orgs_host(run, world, config, monkeypatch) -> None:
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("github_pat_GHES\n"))
    rc, out, _ = run("org", "add", ORG, "--host", "git.acme.test", meta=False)
    assert rc == 0 and world.gh.host == "git.acme.test" and config.org_host(ORG) == "git.acme.test"
    rc, out, _ = run("doctor")
    assert world.gh.host == "git.acme.test" and f"org {ORG} on git.acme.test" in out


def test_an_org_on_github_com_names_no_host(config) -> None:
    assert config.org_host(ORG) == "github.com" and "GITHUB_HOST" not in config.token_file(ORG).read_text()


def test_org_add_names_the_org_policy_that_refuses_the_token(run, world, config, monkeypatch) -> None:
    import io
    config.token_file(ORG).unlink()
    world.gh.forbidden = {f"/orgs/{ORG}": "the org enforces SAML single sign-on — authorise the token for it"}
    monkeypatch.setattr("sys.stdin", io.StringIO("github_pat_SSO\n"))
    rc, _, err = run("org", "add", ORG, meta=False)
    assert rc == 1 and "FAIL  the org enforces SAML single sign-on" in err and not config.token_file(ORG).exists()


def test_a_classic_token_missing_one_scope_is_told_to_add_it(run, world) -> None:
    world.gh.scopes = {"repo", "workflow", "project"}
    rc, out, _ = run("doctor")
    assert rc == 1 and "the classic token lacks admin:org — add it, or use a fine-grained token" in out


def _with_api(run, world) -> None:
    run("add-repo", "example-api", "--apply")


def test_doctor_needs_admin_of_each_existing_repo(run, world) -> None:
    _with_api(run, world)
    world.gh.not_admin = {"example-api"}
    rc, out, _ = run("doctor")
    assert rc == 1 and "FAIL  operator is not an admin of example-api" in out


def test_doctor_names_what_a_non_owner_needs_delegated(run, world) -> None:
    world.gh.role = "member"
    world.gh.maintainers = {"pm-team": ["operator"]}
    world.gh.teams.update({"pm-team": 1, "pe-team": 2})
    rc, out, _ = run("doctor")
    assert rc == 0 and "example-api is not created yet: creating it needs the right to create repos" in out
    assert "operator is not a maintainer of team pe-team" in out and "maintainer of team pm-team" not in out
    assert "team backend-devs is not created yet" in out


def test_an_owner_is_told_nothing_to_delegate(run, world) -> None:
    rc, out, _ = run("doctor")
    assert rc == 0 and "not created yet" not in out and "maintainer" not in out


def test_doctor_fails_when_the_actions_policy_blocks_a_used_action(run, world) -> None:
    _with_api(run, world)
    world.gh.actions["example-api"] = {"enabled": True, "allowed_actions": "local_only"}
    rc, out, _ = run("doctor")
    assert rc == 1 and "FAIL  the Actions policy of example-api blocks actions/checkout@v4" in out


def test_selected_actions_pass_by_github_owned_or_pattern_and_fail_otherwise(run, world) -> None:
    _with_api(run, world)
    world.gh.actions["example-api"] = {"enabled": True, "allowed_actions": "selected"}
    world.gh.selected["example-api"] = {"github_owned_allowed": True, "patterns_allowed": []}
    assert run("doctor")[0] == 0
    world.gh.selected["example-api"] = {"github_owned_allowed": False, "patterns_allowed": ["actions/*"]}
    assert run("doctor")[0] == 0
    world.gh.selected["example-api"] = {"github_owned_allowed": False, "patterns_allowed": ["acme/*"]}
    rc, out, _ = run("doctor")
    assert rc == 1 and "blocks actions/checkout@v4" in out
    world.gh.selected["example-api"] = {"github_owned_allowed": False, "verified_allowed": True, "patterns_allowed": []}
    rc, out, _ = run("doctor")
    assert rc == 0 and "example-api: it allows verified creators' actions: check that actions/checkout@v4 are" in out


def test_actions_turned_off_fail(run, world) -> None:
    _with_api(run, world)
    world.gh.actions["example-api"] = {"enabled": False}
    rc, out, _ = run("doctor")
    assert rc == 1 and "FAIL  Actions are off in example-api" in out


def test_a_repo_not_created_yet_is_checked_against_the_orgs_actions_policy(run, world) -> None:
    world.gh.org_actions = {"enabled_repositories": "none"}
    rc, out, _ = run("doctor")
    assert rc == 1 and f"FAIL  {ORG} has Actions turned off — the policy checks of example-api cannot run" in out
    world.gh.org_actions = {"enabled_repositories": "selected", "allowed_actions": "all"}
    rc, out, _ = run("doctor")
    assert rc == 0 and f"{ORG} runs Actions in selected repos only — the owner adds example-api once created" in out
    world.gh.forbidden = {f"/orgs/{ORG}/actions/permissions": ""}
    rc, out, _ = run("doctor")
    assert rc == 0 and f"example-api: cannot read {ORG}'s Actions policy — the owner allows actions/checkout@v4" in out


def test_register_names_the_programme_once(run, world, config) -> None:
    rc, out, _ = run("register", "example", "--meta", str(world.meta), meta=False)
    assert rc == 0 and f"programme example: {world.meta} (org {ORG})" in out
    rc, _, err = run("register", "again", "--meta", str(world.meta), meta=False)
    assert rc == 1 and "is registered already as example" in err


def test_doctor_notes_an_org_whose_workflows_may_approve_pull_requests(run, world) -> None:
    rc, out, _ = run("doctor")
    assert rc == 0 and "can_approve_pull_request_reviews" not in out
    world.gh.org_workflow["can_approve_pull_request_reviews"] = True
    rc, out, _ = run("doctor")
    assert rc == 0 and (f"note: {ORG} sets can_approve_pull_request_reviews to True for its repos; the pins declare "
                        f"False: apply sets it in each programme repo") in out
