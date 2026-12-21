"""The evaluator's credential (rc.9.2, signing is Approve): the setup file's choice (an App by default, or a token)
reaches the renderer; the pin's manifest declares what the evaluator needs (`evaluator`) and the files it owns
(`owned`); launchpad provisions the Environment limited to the default branch, checks the App and the secrets, pins
the check to the App, refuses what cannot hold, and retires owned files the pin no longer produces."""
from __future__ import annotations

import json

import pytest

from conftest import World, git, load, make_pin
from launchpad import cli, programme
from launchpad.github import ForgeError
from launchpad.pins import RenderError
from launchpad.setup_file import SetupError, find_setup_file, load_setup

ENV = ("example-api", "prayog")


def move_pin(world: World, edit, version: str = "3.0.0-rc.9.2") -> None:
    make_pin(world.pin.parent, version, edit=edit)
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.1", f"ref: v{version}"))


def to_token(name, m) -> None:
    """The manifest a pin renders for a token credential: no App, the check pinned to no identity."""
    cred = m["evaluator"]["credential"]
    cred.update(kind="token", secrets=["PRAYOG_TOKEN"])
    del cred["app"], cred["app_id_variable"]
    for rs in m["github"]["rulesets"]:
        for rule in rs["rules"]:
            for c in (rule.get("parameters") or {}).get("required_status_checks") or []:
                if c["context"] == "prayog":
                    del c["app"]


# ── the setup file's choice ──────────────────────────────────────────────────


@pytest.mark.parametrize("old, new, match", [
    ("evaluator: {credential: app, app: example-prayog}\n", "", r"evaluator: is \{credential, app\}"),
    ("{credential: app, app: example-prayog}", "{credential: app}", "evaluator.app: None is not a GitHub App slug"),
    ("{credential: app, app: example-prayog}", "{app: Example_Prayog}", "is not a GitHub App slug"),
    ("{credential: app, app: example-prayog}", "{credential: token, app: example-prayog}",
     "names an App for a token credential"),
    ("{credential: app, app: example-prayog}", "{credential: pat}", "credential: 'pat' is not supported"),
    ("{credential: app, app: example-prayog}", "{credential: app, app: example-prayog, secret: X}",
     r"is \{credential, app\}"),
])
def test_the_evaluator_choice_is_refused_unless_whole(world, old, new, match) -> None:
    world.write_setup(world.setup_text().replace(old, new), commit=False)
    with pytest.raises(SetupError, match=match):
        load_setup(find_setup_file(world.meta))


def test_the_choice_reaches_the_renderer_and_an_app_is_the_default(world) -> None:
    world.write_setup(world.setup_text().replace("{credential: app, app: example-prayog}", "{app: example-prayog}"))
    seen = load(world).checkouts["example-api"].path / "seen" / "example-api.json"
    assert json.loads(seen.read_text())["facts"]["evaluator"] == {"credential": "app", "app": "example-prayog"}
    world.write_setup(world.setup_text().replace("{app: example-prayog}", "{credential: token}"))
    assert load_setup(find_setup_file(world.meta)).facts()["evaluator"] == {"credential": "token"}


# ── the manifest's promises ──────────────────────────────────────────────────


def _pinned_to(app):
    def edit(name, m):
        for rs in m["github"]["rulesets"]:
            for rule in rs["rules"]:
                for c in (rule.get("parameters") or {}).get("required_status_checks") or []:
                    if c["context"] == "prayog":
                        c.pop("app", None)
                        if app:
                            c["app"] = app
    return edit


@pytest.mark.parametrize("edit, match", [
    (lambda n, m: m["files"].__setitem__("docs/README.md", "x\n"),
     "writes docs/README.md, which no owned glob covers"),
    (_pinned_to("github-actions"), "requires prayog in sdd-governed-integration from App github-actions, not from the app"),
    (_pinned_to(None), "requires prayog in sdd-governed-integration from any identity, not from the app"),
    (lambda n, m: m["evaluator"]["credential"].update(kind="oidc"), "evaluator credential 'oidc' — upgrade launchpad"),
    (lambda n, m: m["evaluator"]["credential"].update(secrets=[]), "declares an evaluator without secrets"),
    (lambda n, m: m["evaluator"]["credential"].pop("app_id_variable"), "without app_id_variable"),
    (lambda n, m: m["evaluator"].pop("check"), "declares an evaluator without check"),
    (lambda n, m: m["evaluator"]["credential"]["permissions"].update(statuses="maintain"),
     "for maintain access — upgrade launchpad"),
])
def test_a_manifest_whose_promises_cannot_hold_is_refused(world, edit, match) -> None:
    move_pin(world, edit)
    with pytest.raises(RenderError, match=match):
        load(world)


def test_a_token_manifest_with_its_check_pinned_to_an_app_is_refused(world) -> None:
    def token_pinned(name, m):
        to_token(name, m)
        _pinned_to("github-actions")(name, m)
    world.write_setup(world.setup_text().replace("{credential: app, app: example-prayog}", "{credential: token}"))
    move_pin(world, token_pinned)
    with pytest.raises(RenderError, match="from App github-actions, not from the token that posts it"):
        load(world)


# ── the App ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("break_it, match", [
    (lambda gh: gh.installations.clear(), "GitHub App example-prayog is not installed on example-org"),
    (lambda gh: gh.installations["example-prayog"]["permissions"].update(statuses="read"),
     "GitHub App example-prayog lacks statuses: write on example-org"),
    (lambda gh: gh.installations["example-prayog"]["permissions"].pop("members"),
     "lacks members: read on example-org"),
])
def test_apply_refuses_an_app_that_cannot_post_before_anything_changes(world, break_it, match) -> None:
    break_it(world.gh)
    with pytest.raises(ForgeError, match=match):
        programme.add_repo(load(world), "example-api", apply=True)
    assert "example-api" not in world.gh.repos, "nothing changed"
    with pytest.raises(ForgeError, match=match):
        programme.apply_programme(load(world), [], apply=True)


def test_an_app_that_does_not_exist_is_refused(world) -> None:
    world.write_setup(world.setup_text().replace("app: example-prayog", "app: no-such-app"))

    def other_app(name, m):
        m["evaluator"]["credential"]["app"] = "no-such-app"
        _pinned_to("no-such-app")(name, m)
    move_pin(world, other_app)
    with pytest.raises(ForgeError, match="GitHub App no-such-app does not exist — create it"):
        programme.apply_programme(load(world), [], apply=False)


def test_an_app_on_selected_repos_must_reach_the_repo(world, run_cli) -> None:
    """Installed on selected repos without this one: the repo is refused and named, its protection waits, apply
    exits 1; once added, apply protects."""
    world.gh.installations["example-prayog"]["repository_selection"] = "selected"
    world.gh.installed_on[7001] = {"example-meta"}
    out = programme.add_repo(load(world), "example-api", apply=True)
    assert ("refused: evaluator: GitHub App example-prayog is not installed on example-api — add example-api to the "
            "App's installation on example-org") in out
    assert "example-api" not in world.gh.rulesets
    rc, text = run_cli("apply", "--apply")
    assert rc == 1 and "refused: evaluator: GitHub App example-prayog is not installed on example-api" in text
    world.gh.installed_on[7001].add("example-api")
    programme.apply_programme(load(world), ["example-api"], apply=True)
    assert "example-api" in world.gh.rulesets


def test_selected_repos_this_token_cannot_read_are_said_so(world) -> None:
    world.gh.installations["example-prayog"]["repository_selection"] = "selected"
    world.gh.forbidden["/user/installations/7001/repositories"] = ""
    out = programme.add_repo(load(world), "example-api", apply=True)
    assert ("manual: evaluator: this token cannot read which repos GitHub App example-prayog is installed on — if "
            "example-api is not one, add it to the App's installation") in out
    assert "example-api" in world.gh.rulesets, "an unreadable list is not a refusal"


# ── the Environment and its secret ───────────────────────────────────────────


def test_the_environment_is_limited_to_the_default_branch_and_holds_the_apps_id(world) -> None:
    programme.add_repo(load(world), "example-api", apply=True)
    env = world.gh.environments[ENV]
    assert env["deployment_branch_policy"] == {"protected_branches": False, "custom_branch_policies": True}
    assert [(b["name"], b["type"]) for b in env["branches"].values()] == [("develop", "branch")]
    assert env["variables"] == {"PRAYOG_APP_ID": "900001"}
    assert programme.apply_programme(load(world), ["example-api"], apply=False)["example-api"] == []


def test_an_environment_opened_to_other_branches_is_limited_again(world) -> None:
    programme.add_repo(load(world), "example-api", apply=True)
    env = world.gh.environments[ENV]
    env["branches"][1] = {"id": 1, "name": "feature/*", "type": "branch"}
    env["deployment_branch_policy"] = None
    env["variables"]["PRAYOG_APP_ID"] = "1"
    out = programme.status(load(world), ["example-api"])["example-api"]
    assert {"environment prayog: not limited to chosen branches (limit it)",
            "environment prayog: deploys from feature/* (remove it)",
            "environment prayog: variable PRAYOG_APP_ID differs (the App's id)"} <= set(out)
    programme.apply_programme(load(world), ["example-api"], apply=True)
    assert [b["name"] for b in env["branches"].values()] == ["develop"]
    assert env["variables"]["PRAYOG_APP_ID"] == "900001"
    assert programme.status(load(world), ["example-api"])["example-api"] == []


def test_a_missing_secret_refuses_protection_and_status_names_the_repo(world, run_cli) -> None:
    world.gh.env_secrets.discard(("example-api", "prayog", "PRAYOG_APP_KEY"))
    out = programme.add_repo(load(world), "example-api", apply=True)
    refusal = ("refused: evaluator: secret PRAYOG_APP_KEY is not in the prayog environment of example-api — store "
               "the App's private key in it: gh secret set PRAYOG_APP_KEY --env prayog --repo example-org/example-api")
    assert refusal in out
    assert "protection: refused until the evaluator's credential is in place — then run apply again" in out
    assert "example-api" not in world.gh.rulesets, "no required check that nothing can post"
    assert ENV in world.gh.environments, "the environment is there for the person to fill"
    assert refusal in programme.status(load(world), ["example-api"])["example-api"]
    rc, text = run_cli("status")
    assert rc == 1 and "example-api:" in text and refusal in text
    world.gh.env_secrets.add(("example-api", "prayog", "PRAYOG_APP_KEY"))
    programme.apply_programme(load(world), ["example-api"], apply=True)
    assert "example-api" in world.gh.rulesets


def test_a_secret_this_token_cannot_read_is_said_so(world) -> None:
    programme.add_repo(load(world), "example-api", apply=True)
    world.gh.forbidden["/repos/example-org/example-api/environments/prayog/secrets/PRAYOG_APP_KEY"] = ""
    out = programme.status(load(world), ["example-api"])["example-api"]
    assert out == ["manual: evaluator: this token cannot read the prayog environment's secrets — if PRAYOG_APP_KEY "
                   "is not in it, store the App's private key in it: gh secret set PRAYOG_APP_KEY --env prayog "
                   "--repo example-org/example-api"]


def test_a_token_credential_needs_its_secret_and_its_check_is_pinned_to_no_app(world) -> None:
    world.write_setup(world.setup_text().replace("{credential: app, app: example-prayog}", "{credential: token}"))
    move_pin(world, to_token)
    world.gh.installations.clear()  # a token needs no App
    out = programme.add_repo(load(world), "example-api", apply=True)
    assert any(l.startswith("refused: evaluator: secret PRAYOG_TOKEN is not in the prayog environment of "
                            "example-api — store a token with contents: read, pull_requests: read") for l in out)
    world.gh.env_secrets.add(("example-api", "prayog", "PRAYOG_TOKEN"))
    programme.apply_programme(load(world), ["example-api"], apply=True)
    integration = next(r for r in world.gh.rulesets["example-api"].values() if r["name"] == "sdd-governed-integration")
    checks = next(r for r in integration["rules"] if r["type"] == "required_status_checks")
    assert {"context": "prayog"} in checks["parameters"]["required_status_checks"]
    assert "variables" not in str(world.gh.calls), "no App id to store"
    assert world.gh.environments[ENV]["variables"] == {}


def test_doctor_names_an_app_apply_would_refuse(world, run_cli) -> None:
    world.gh.installations.clear()
    rc, text = run_cli("doctor")
    assert rc == 1 and "FAIL  evaluator: GitHub App example-prayog is not installed on example-org" in text


# ── the owned files ──────────────────────────────────────────────────────────


def test_an_owned_file_the_pin_no_longer_produces_is_removed_and_others_are_kept(world) -> None:
    def older(name, m):
        m["files"][".github/workflows/policy-audit.yml"] = "name: policy-audit\n"
    make_pin(world.pin.parent, "3.0.0-rc.9.0", edit=older)
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.1", "ref: v3.0.0-rc.9.0"))
    programme.add_repo(load(world), "example-api", apply=True)
    clone, bare = world.meta.parent / "example-api", world.gh.bare("example-api")
    (clone / ".github" / "workflows" / "ci.yml").write_text("name: ci\n")  # the team's own workflow
    git(clone, "add", "-A")
    git(clone, "commit", "-qm", "ci")
    git(clone, "push", "-q", "origin", "develop")
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.0", "ref: v3.0.0-rc.9.1"))
    out = programme.status(load(world), ["example-api"])["example-api"]
    assert "file .github/workflows/policy-audit.yml: not declared" in out
    assert not [l for l in out if "ci.yml" in l]
    programme.apply_programme(load(world), ["example-api"], apply=True)
    head = world.gh.pulls[-1]["head"]
    tree = git(bare, "ls-tree", "-r", "--name-only", head).split()
    assert ".github/workflows/policy-audit.yml" not in tree and ".github/workflows/ci.yml" in tree


@pytest.fixture
def run_cli(world, tmp_path, monkeypatch, capsys):
    """The CLI on the world's meta clone and fake GitHub, its config in the test's directory."""
    from launchpad import clients
    monkeypatch.setattr(clients, "CLIENTS_FILE", tmp_path / "config" / "clients.yaml")
    monkeypatch.setattr(clients, "ENV_D_DIR", tmp_path / "config" / "env.d")
    clients.write_org_token("example-org", "github_pat_ORG")
    monkeypatch.setattr(cli, "GitHubClient", lambda token, host="github.com", dry_run=True: world.gh)

    def go(*argv: str) -> tuple[int, str]:
        rc = cli.main(["--meta", str(world.meta), *argv])
        got = capsys.readouterr()
        return rc, got.out + got.err
    return go
