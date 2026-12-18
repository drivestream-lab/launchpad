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

    def client(token, dry_run=True):
        tokens.append(token)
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
    world.gh.forbidden = {f"/orgs/{ORG}/actions/secrets"}
    rc, out, _ = run("doctor")
    assert rc == 1 and "a fine-grained token" in out and f"FAIL  the token cannot read Secrets (the policy token) in {ORG}" in out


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


def test_register_names_the_programme_once(run, world, config) -> None:
    rc, out, _ = run("register", "example", "--meta", str(world.meta), meta=False)
    assert rc == 0 and f"programme example: {world.meta} (org {ORG})" in out
    rc, _, err = run("register", "again", "--meta", str(world.meta), meta=False)
    assert rc == 1 and "is registered already as example" in err
