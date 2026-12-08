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
    missing = team_check.check_decider_teams(gh, "o", "r", {"intent-decider": "nosuch"}, ["intent-decider"])
    assert len(missing) == 1 and "does not exist" in missing[0]
    unbound = team_check.check_decider_teams(gh, "o", "r", {}, ["closure-x"])
    assert len(unbound) == 1 and "delivery_roles" in unbound[0]


def test_clients_and_whoami_end_with_next(monkeypatch, capsys) -> None:
    from launchpad import cli

    monkeypatch.setattr(cli, "format_clients_table", lambda: "id  org")

    class _Client:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def whoami(self):
            return "someone"

    monkeypatch.setattr(cli, "GitHubClient", _Client)
    assert cli.cmd_clients(None) == 0 and "NEXT" in capsys.readouterr().out
    assert cli.cmd_whoami(None) == 0 and "NEXT" in capsys.readouterr().out


@pytest.mark.parametrize("message, want", [
    ("teams not ready:\n    team o/t has no members — list them … run launchpad init-client --meta --apply",
     "init-client --meta --apply   then: launchpad apply-harness --repo svc --apply"),
    ("teams not ready:\n    team o/t cannot write to o/svc — run: gh api -X PUT orgs/o/teams/t/repos/o/svc -f permission=push",
     "gh api -X PUT orgs/o/teams/t/repos/o/svc -f permission=push   then: launchpad apply-harness --repo svc --apply"),
])
def test_a_harness_refusal_names_the_command_that_clears_it(monkeypatch, message, want) -> None:
    from launchpad.commands.apply_harness import _refusal_next

    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    assert want in _refusal_next(message, False, "svc")


def test_every_next_command_targets_the_programme_in_use(monkeypatch) -> None:
    """GR-02: a pasted NEXT must never act on the default client's programme."""
    import re

    from launchpad.ui import format_next_box

    monkeypatch.setenv("LAUNCHPAD_CLIENT", "acme")
    box = format_next_box(["launchpad init-client --meta --apply",
                           "launchpad apply-harness --repo svc --apply   then: launchpad status --repo svc",
                           "launchpad --client <id> doctor", "launchpad onboard interview",
                           "upgrade launchpad kit (see Kit section above)"])
    flat = " ".join(box.replace("║", " ").split())
    cmds = re.findall(r"launchpad (?:--client \S+ )?(?:init-client|apply-harness|status|doctor)", flat)
    assert len(cmds) == 4 and all("--client acme" in c for c in cmds), flat
    assert "launchpad onboard interview" in flat and "upgrade launchpad kit" in flat
    assert flat.count("--client acme") == 4


def test_a_missing_team_refusal_says_declare_it(monkeypatch) -> None:
    """GR-03: init-client alone cannot clear a decider mapped to a team nobody declared."""
    from launchpad.commands.apply_harness import _refusal_next

    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    msg = "not ready:\n    housekeeping-decider: team acme/nosuch does not exist — declare it …"
    out = _refusal_next(msg, True, "acme-meta", "acme")
    assert out.startswith("declare nosuch under teams: in governance-acme.yaml") and "harness-acme.yaml" in out


def test_landing_changes_is_a_pull_request_into_integration(tmp_path) -> None:
    """GR2-01/03: the rulesets take pull requests only — never 'commit and push', never a PR into main."""
    import re

    from launchpad.v3.contract import load_lock
    from launchpad.v3.policy_eval import classify
    from launchpad.v3.pr_hint import pr_command

    import sys
    sys.path.insert(0, str(ROOT / "tests"))
    from test_v3_policies import _config, _gov

    from launchpad.v3.policy_eval import branch_name_verdict

    lock = load_lock()
    gov = _gov()
    cmd = pr_command(tmp_path, ["prayog-skills", "AGENTS.md"], lock=lock, gov=gov, repo="shop-api",
                     integration="develop")
    branch = re.search(r"git switch -c (\S+)", cmd).group(1)
    cfg = _config(gov)
    assert (classify(branch, cfg) or {}).get("type") == "work", branch
    assert branch_name_verdict(branch, "develop", cfg)[0], branch  # the id matches the kind's id format
    assert "git add prayog-skills AGENTS.md" in cmd and "--base develop" in cmd and "<" not in cmd
    assert "git push -u origin " + branch in cmd
    # the contract's harness kind (launchpad#140), the id from its id format (item_ids '*')
    assert branch == "harness/HARNESS-SHOP-001"


def test_every_printed_command_names_the_client(monkeypatch, capsys) -> None:
    """GR2-04: errors, ✗ rows and tips carry --client too, not only the NEXT box."""
    import sys

    from launchpad.ui import client_output

    monkeypatch.setenv("LAUNCHPAD_CLIENT", "acme")
    with client_output():
        print("  [✗] team acme/t has no members — run launchpad init-client --meta --apply")
        print("ERROR: … then launchpad apply-harness --repo svc --apply", file=sys.stderr)
    out = capsys.readouterr()
    assert "launchpad --client acme init-client --meta --apply" in out.out
    assert "launchpad --client acme apply-harness --repo svc --apply" in out.err


def test_an_undeclared_team_refusal_says_declare_it_on_every_repo_role(monkeypatch) -> None:
    """GR2-02: meta and service repos give the same refusal and NEXT."""
    from launchpad.commands.apply_harness import _refusal_next

    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    msg = "decider teams are not declared:\n    housekeeping-decider → nosuch: team acme/nosuch is not declared …"
    assert _refusal_next(msg, False, "acme-api", "acme").startswith("declare nosuch under teams: in governance-acme.yaml")


def test_the_next_box_never_splits_a_word() -> None:
    """GR3-05: a long path stays whole, so the box pastes as printed."""
    from launchpad.ui import format_next_box

    path = "/Users/someone/workspace/org/a_long_programme_name/a-long-programme-name-api"
    box = format_next_box([f"cd {path} && git switch -c chore/SYNC-20261207 && git add notes.txt"])
    rows = [r.strip("║ ").strip() for r in box.splitlines() if r.startswith("║")]
    assert any(path in r for r in rows), rows
    words = " ".join(rows[1:]).split()
    for w in ("chore/SYNC-20261207", "notes.txt", "git", "switch"):
        assert w in words
    lines = box.splitlines()
    assert len({len(r) for r in lines}) == 1, "a long path widens the box; no row runs past its border"


def test_an_unsupported_pin_is_refused_before_anything_changes(monkeypatch) -> None:
    """GR3-01/03: the target commit's lock is read first; an old one is a refusal, a tag is peeled."""
    from launchpad.v3 import contract

    monkeypatch.setattr(contract, "resolve_commit", lambda url, ref: "a" * 40)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    commit, lock, problem = contract.target_lock("o", "prayog-skills", "v0", None)
    assert commit == "a" * 40 and lock is None and problem == ""  # nothing to read offline: not a refusal
    assert contract.missing_keys({"contract": 1}) and not contract.missing_keys({k: 1 for k in contract.REQUIRED_KEYS})


def test_a_pin_is_a_tag_or_a_branch(monkeypatch) -> None:
    """Option A: a bare commit or a floating 'latest' is refused, naming the supported ref (no hardcoded name)."""
    from launchpad.harness.skills_ref import pin_ref_problem
    from launchpad.v3 import pin

    monkeypatch.setattr(pin, "supported_pin", lambda: "v9.9.9")
    for channel in pin.CHANNELS:
        for bad in ("latest", "f6e912657b56c2e7da8d8581f0710ab5a52ebdc9", "f6e9126"):
            msg = pin_ref_problem("o", "prayog-skills", bad, channel=channel)
            assert msg and "v9.9.9" in msg and _has_fix(msg), bad
    for ok in ("v3.0.0-rc.7", "some-branch", "v3.0.0"):
        assert pin_ref_problem("o", "prayog-skills", ok, channel="pre-release") == ""


@pytest.mark.parametrize("carried", ["v9.9.9", "v9.9.9-rc.2"])
def test_a_stable_programme_refuses_an_rc_and_names_the_fix(monkeypatch, carried) -> None:
    """#131: ref v3.0.0-rc.8 with channel: stable is refused; the refusal says how to fix it."""
    from launchpad.harness.skills_ref import pin_ref_problem
    from launchpad.v3 import pin

    monkeypatch.setattr(pin, "supported_pin", lambda: carried)
    for rc in ("v3.0.0-rc.8", "some-branch"):
        msg = pin_ref_problem("o", "prayog-skills", rc, channel="stable")
        assert "channel is stable" in msg and "channel: pre-release" in msg and _has_fix(msg), msg
        assert (f"stable release {carried}" in msg) == (carried == "v9.9.9"), msg
    assert pin_ref_problem("o", "prayog-skills", "v3.0.0", channel="stable") == ""


def test_launchpad_code_names_no_prayog_branch() -> None:
    """Refs come from the pin decision, never from a name written into the code."""
    import re

    hits = [f"{p.relative_to(ROOT)}:{n}" for p in (ROOT / "launchpad").rglob("*.py")
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
            if re.search(r"\bcontract-v\d\b", line)]
    assert not hits, hits


def test_a_reviewers_removal_is_never_silent() -> None:
    """#139: a regeneration that drops REVIEWERS lines names each one and how to keep it."""
    from launchpad.v3.reviewers import removal_row, removed_lines

    old = "docs/prd/ @o/pm blocking\ndocs/prd/ @o-bot blocking\n"
    new = "docs/prd/ @o/pm blocking\n"
    for apply in (False, True):
        row = removal_row(removed_lines(old, new), apply=apply)
        assert "docs/prd/ @o-bot blocking" in row and _has_fix(row), row


def test_a_worktree_never_reaches_a_next(tmp_path) -> None:
    """#139: a nested git worktree is not a change to land — never in a ✗ row, a NEXT or a git add."""
    import subprocess

    from launchpad.v3.pr_hint import dirty_paths

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q", "-b", "develop")
    git("-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "init")
    git("worktree", "add", "-q", ".worktrees/w", "-b", "w")
    assert dirty_paths(tmp_path) == []


def test_a_stale_forge_template_names_force_everywhere(tmp_path, capsys, monkeypatch) -> None:
    """#139: the dry run and the apply say what status says — stale, and the --force that fixes it."""
    from launchpad.commands.apply_forge_templates import run_apply_forge_templates

    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    fixtures = ROOT / "tests" / "fixtures" / "forge_config"
    cdir = tmp_path / "config"
    cdir.mkdir()
    for name in ("programme.yaml", "governance-example-org.yaml"):
        (cdir / name).write_text((fixtures / name).read_text(encoding="utf-8"), encoding="utf-8")
    repo = tmp_path / "example-meta"
    (repo / ".git").mkdir(parents=True)
    run_apply_forge_templates(meta=True, apply=True, config_dir=cdir, workspace=tmp_path)
    (repo / ".github" / "pull_request_template.md").write_text("edited\n", encoding="utf-8")
    for apply in (False, True):
        capsys.readouterr()
        run_apply_forge_templates(meta=True, apply=apply, config_dir=cdir, workspace=tmp_path)
        out = capsys.readouterr().out
        assert "stale  .github/pull_request_template.md" in out
        assert "launchpad apply-forge-templates --meta --apply --force" in out.replace("║", " ").replace("\n", " ")


def test_a_governance_refusal_names_the_fix_and_status_stops_on_it(tmp_path, capsys, monkeypatch) -> None:
    """rc.8 governance: an invalid governance file is a refusal with its fix and a NEXT, never a silent ✗ row."""
    from launchpad.commands.status import run_status

    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "programme.yaml").write_text("programme: Shop\norg: acme\n", encoding="utf-8")
    (cfg / "governance-acme.yaml").write_text(
        "org: acme\nstack_profiles: {p: p}\nteams: [{name: t}]\n"
        "programme_code: SHOP\nrepos: {shop-api: {stack: p, teams: [t], code: API, task_gate: strict}}\n", encoding="utf-8")
    assert run_status(repo_name="shop-api", config_dir=cfg, workspace=tmp_path) == 1
    out = capsys.readouterr()
    assert "task_gate='strict' is invalid" in out.err and "Fix: use one of: open | verified | reviewed" in out.err
    assert "NEXT" in out.out and "governance-acme.yaml" in out.out


def test_the_interview_asks_autonomy_and_explains_verify(tmp_path, monkeypatch) -> None:
    """governance.autonomy.interview: ask — the default verify: human is explained, never applied silently."""
    from io import StringIO

    from launchpad.onboarding.interview import ask_governance
    from launchpad.v3.contract import load_lock

    lock = load_lock()
    prompts: list[str] = []
    out = StringIO()
    ask_governance(lock, teams=["t"], org="acme", input_fn=lambda p: prompts.append(p) or "", out=out)
    asked = " ".join(prompts)
    for act in lock["autonomy"]["acts"]:
        assert f"  {act}" in asked, f"autonomy act {act} not asked"
    text = out.getvalue()
    asked_keys = [k for k, spec in lock["governance"].items() if spec.get("preflight") != "launchpad"]
    for key in [*asked_keys, "decider_source", "reviewers_extra"]:  # preflight keys are checks, not answers
        assert f"({key})" in text, f"governance key {key} not asked"
    assert "EVERY task pull request waits for" in text and "verify: agent" in text
    assert "Recommended:" in text


def test_a_private_repo_on_a_free_org_is_refused_with_the_fix(tmp_path, capsys, monkeypatch) -> None:
    from launchpad.commands import apply_rulesets

    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "programme.yaml").write_text("programme: Shop\norg: acme\nmeta_repo: shop-meta\n", encoding="utf-8")
    (cfg / "governance-acme.yaml").write_text(
        "org: acme\nstack_profiles: {p: p}\nteams: [{name: t}]\n"
        "programme_code: SHOP\nrepos: {shop-api: {stack: p, teams: [t], code: API, visibility: private}}\n", encoding="utf-8")

    class _Client:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def rest(self, method, path, **kw):
            return {"plan": {"name": "free"}}

    monkeypatch.setenv("GITHUB_TOKEN", "x")
    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    monkeypatch.setattr(apply_rulesets, "resolve_programme_workspace", lambda **kw: tmp_path)
    monkeypatch.setattr("launchpad.github_client.GitHubClient", _Client)
    assert apply_rulesets.run_apply_rulesets(repo_name="shop-api", config_dir=cfg) == 1
    out = capsys.readouterr()
    assert "every gate there would be advisory — set visibility: public" in out.err
    assert "NEXT" in out.out and "launchpad apply-rulesets --repo shop-api" in out.out


def _rulesets_config(tmp_path, bypass: str) -> Path:
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "programme.yaml").write_text("programme: Shop\norg: acme\nmeta_repo: shop-meta\n", encoding="utf-8")
    (cfg / "governance-acme.yaml").write_text(
        "org: acme\nstack_profiles: {p: p}\nteams: [{name: t}]\n"
        f"programme_code: SHOP\nrepos: {{shop-api: {{stack: p, teams: [t], code: API, visibility: public}}}}\nbypass: {bypass}\n", encoding="utf-8")
    return cfg


def test_a_single_user_bypass_is_refused_with_the_fix(tmp_path, capsys, monkeypatch) -> None:
    """launchpad#140: GitHub repo rulesets cannot exempt one user; the refusal says to use a team."""
    from launchpad.commands import apply_rulesets

    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    cfg = _rulesets_config(tmp_path, "[{type: user, actor: alice}]")
    assert apply_rulesets.run_apply_rulesets(repo_name="shop-api", config_dir=cfg, apply=True) == 1
    out = capsys.readouterr()
    assert _has_fix(out.err.split("ERROR: ", 1)[1]), out.err
    assert "put alice in a team" in out.err
    box = " ".join(out.out.replace("║", " ").split())
    assert "NEXT" in box and "governance-acme.yaml" in box and "launchpad apply-rulesets" in box


def test_an_unresolvable_bypass_team_names_the_fix(tmp_path, capsys, monkeypatch) -> None:
    from launchpad.commands import apply_rulesets

    class _Client:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def rest(self, method, path, **kw):
            raise RuntimeError("404")

    monkeypatch.setenv("GITHUB_TOKEN", "x")
    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    monkeypatch.setattr("launchpad.github_client.GitHubClient", _Client)
    cfg = _rulesets_config(tmp_path, "[{type: team, actor: t}]")
    assert apply_rulesets.run_apply_rulesets(repo_name="shop-api", config_dir=cfg) == 1
    out = capsys.readouterr()
    assert "team acme/t not found" in out.err and _has_fix(out.err.split("ERROR: ", 1)[1])
    assert "NEXT" in out.out


def test_apply_rulesets_dry_run_shows_pins_bypass_and_event_policies(tmp_path, capsys, monkeypatch) -> None:
    from launchpad.commands import apply_rulesets

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    monkeypatch.setattr(apply_rulesets, "resolve_programme_workspace", lambda **kw: tmp_path)
    cfg = _rulesets_config(tmp_path, "[]")
    assert apply_rulesets.run_apply_rulesets(repo_name="shop-api", config_dir=cfg) == 0
    out = capsys.readouterr().out
    assert "policy-gate*" in out and "bypass: none" in out and "prayog-policy-check-events" in out
    assert "launchpad apply-rulesets --repo shop-api --apply" in out.replace("║", " ")


def test_every_policy_check_problem_names_its_fix() -> None:
    """Each problem the evaluator reports says who acts next (the status description and the job summary)."""
    from launchpad.v3 import policy_eval as pe
    from test_policy_eval import FEATURE, TASK, cfg_for, facts

    cfg = cfg_for(repo={"task_gate": "code-owner", "wave_signoff": "label"})
    cases = [facts(TASK, FEATURE, files=[{"filename": ".github/x.yml", "status": "added"}]),
             facts(FEATURE, "develop", open_findings=["policy-audit: ungated change on feature/x (abc1234)"]),
             facts("initiative/INIT-SHOP-012-W1", FEATURE), facts("bug/BUG-API-1-TSK-W1-01", "main")]
    for f in cases:
        for v in pe.evaluate(cfg, f):
            if not v.ok:
                assert v.needs, (v.context, v.why)


def test_a_community_pin_failure_exits_1_with_a_next(tmp_path, monkeypatch) -> None:
    """Honest exit codes: a community submodule that cannot be pinned is a failure, not a ✗ row and exit 0."""
    from launchpad.harness import community_skills as cs

    class _Spec:
        submodule_rel, submodule_dir, url, skill = "skills/community/x", "x", "https://example.invalid/x", "x"

    class _Profile:
        community_skills = [_Spec()]
        skill_runtimes: list = []

    monkeypatch.setattr(cs, "pin_submodule", lambda *a, **k: False)
    with pytest.raises(cs.CommunityPinError, match="could not be pinned"):
        cs.install_community_skills(tmp_path, _Profile(), ["abc"], apply=True)
    src = (ROOT / "launchpad" / "commands" / "apply_harness.py").read_text(encoding="utf-8")
    handler = src.split("except CommunityPinError as exc:", 1)[1].split("return 1", 1)[0]
    assert "print_next_box" in handler and "apply-harness" in handler


def test_a_launchpad_version_pin_may_be_the_tag_or_the_package_version() -> None:
    from launchpad.doctor import same_version

    assert same_version("v0.5.40-rc.8", "0.5.40rc8") and same_version("0.5.40rc8", "0.5.40rc8")
    assert not same_version("v0.5.40-rc.7", "0.5.40rc8")


class _Repo:
    """Canned GitHub REST: GET by path (missing → error), every write recorded (a write to a path in
    `refuse` fails)."""

    def __init__(self, data: dict, refuse: tuple[str, ...] = ()) -> None:
        self.data, self.refuse, self.calls = data, refuse, []

    def rest(self, method, path, **kw):
        self.calls.append((method, path, kw.get("json_body")))
        if method != "GET":
            if path in self.refuse:
                raise RuntimeError("403 Resource not accessible")
            return {}
        if path not in self.data:
            raise RuntimeError("404 Not Found")
        return self.data[path]


def test_the_integration_branch_becomes_the_default_branch_or_the_refusal_names_the_fix() -> None:
    """B1: GitHub loads the policy workflows from the default branch, so it must be the integration branch."""
    from launchpad.v3.policies import DefaultBranchError, ensure_integration_default

    repo = "/repos/acme/shop-api"
    ok = _Repo({repo: {"default_branch": "develop"}})
    assert ensure_integration_default(ok, "acme", "shop-api", "develop", apply=True).startswith("default branch develop")
    assert not [c for c in ok.calls if c[0] != "GET"]
    flip = _Repo({repo: {"default_branch": "main"}, f"{repo}/branches/develop": {}})
    assert "main → develop" in ensure_integration_default(flip, "acme", "shop-api", "develop", apply=True)
    assert ("PATCH", repo, {"default_branch": "develop"}) in flip.calls
    dry = _Repo({repo: {"default_branch": "main"}, f"{repo}/branches/develop": {}})
    assert ensure_integration_default(dry, "acme", "shop-api", "develop", apply=False).startswith("[dry-run]")
    assert not [c for c in dry.calls if c[0] != "GET"]
    for gh, want in ((_Repo({repo: {"default_branch": "main"}}), "launchpad init-client --repo shop-api --apply"),
                     (_Repo({repo: {"default_branch": "main"}, f"{repo}/branches/develop": {}}, refuse=(repo,)),
                      "gh api -X PATCH repos/acme/shop-api -f default_branch=develop")):
        with pytest.raises(DefaultBranchError) as exc:
            ensure_integration_default(gh, "acme", "shop-api", "develop", apply=True)
        assert _has_fix(str(exc.value)) and want in str(exc.value)


def test_status_flags_a_default_branch_without_the_policy_checks_and_open_audit_findings() -> None:
    from launchpad.v3.policies import default_branch_problems, open_audit_findings

    repo = "/repos/acme/shop-api"
    wf = ".github/workflows/policy.yml"
    fix = "launchpad apply-rulesets --repo shop-api --apply"
    rows = default_branch_problems(_Repo({repo: {"default_branch": "main"}}), "acme", "shop-api", "develop", wf, fix)
    assert rows and rows[0][1] == fix and _has_fix(rows[0][0])
    rows = default_branch_problems(_Repo({repo: {"default_branch": "develop"}}), "acme", "shop-api", "develop", wf, fix)
    assert rows and "policy.yml is not on the default branch develop" in rows[0][0] and "apply-harness" in rows[0][1]
    assert default_branch_problems(_Repo({repo: {"default_branch": "develop"}, f"{repo}/contents/{wf}": {}}),
                                   "acme", "shop-api", "develop", wf, fix) == []
    issues = [{"number": 2, "title": "policy-audit: ungated change on develop (333a92e)"},
              {"number": 3, "title": "something else"},
              {"number": 4, "title": "policy-audit: ungated change on develop (abc)", "pull_request": {}}]
    assert [i["number"] for i in open_audit_findings(_Repo({f"{repo}/issues": issues}), "acme", "shop-api")] == [2]


def test_init_client_leaves_the_clone_on_the_integration_branch(tmp_path) -> None:
    """F22: a fresh clone starts on the integration branch, where the next pull requests start."""
    import subprocess

    from launchpad.commands.init_client import _checkout

    def git(*args, cwd=tmp_path):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)

    git("init", "-q", "-b", "main", "origin")
    origin = tmp_path / "origin"
    git("-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "init", cwd=origin)
    git("branch", "develop", cwd=origin)
    git("clone", "-q", str(origin), "clone")
    clone = tmp_path / "clone"
    _checkout(clone, "develop")
    got = subprocess.run(["git", "branch", "--show-current"], cwd=clone, capture_output=True, text=True).stdout
    assert got.strip() == "develop"


def test_the_interview_next_points_at_doctor_and_the_one_sequence(tmp_path, monkeypatch) -> None:
    from io import StringIO

    from launchpad.onboarding.interview import run_interview

    answers = iter(["demo", "", "demo-org", str(tmp_path / "ws"), "pre-release", "a-branch",
                    "", "", "", "", "", "ana", "raj", "raj", "raj", *[""] * 20])
    out = StringIO()
    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    monkeypatch.setattr("launchpad.onboarding.interview.CLIENTS_FILE", tmp_path / "clients.yaml")
    monkeypatch.setattr("launchpad.onboarding.interview.CONFIG_DIR", tmp_path)
    monkeypatch.setattr("launchpad.onboarding.interview.ENV_D_DIR", tmp_path / "env.d")
    run_interview(input_fn=lambda prompt: next(answers), out=out)
    box = " ".join(out.getvalue().split("NEXT:", 1)[1].replace("║", " ").split())
    assert "launchpad --client demo doctor" in box and "docs/bootstrap.md §3" in box
    assert "apply-gates" not in box  # the commands after doctor come from each NEXT, not a partial list
    stub = (tmp_path / "env.d" / "demo.env").read_text(encoding="utf-8")
    assert "fine-grained" in stub and "docs/bootstrap.md §1" in stub and "repo, admin:org, workflow, project" in stub


def test_an_audit_finding_row_names_its_repair_or_a_second_human() -> None:
    """launchpad#154 L1/L5: the status row and NEXT carry the filled-in repair command; when every decider who
    may sign the repair authored the change, the fix is a second human in the decider team."""
    import sys
    sys.path.insert(0, str(ROOT / "tests"))
    from test_v3_policies import _config, _gov

    from launchpad.v3.policies import audit_finding_rows

    cfg = _config(_gov({"agents": [{"login": "shop-bot", "type": "machine-user", "model": "m1"}]}), "shop-meta", "meta")
    repo = "/repos/acme/shop-meta"
    issue = {"number": 2, "title": "policy-audit: ungated change on develop (333a92e)",
             "body": "PR #1 added the policy files without a decider approval on 7575c67: …"}

    def gh(opener: str) -> _Repo:
        return _Repo({f"{repo}/pulls/1": {"head": {"sha": "7" * 40, "ref": "harness/HARNESS-SHOP-002"},
                                          "base": {"ref": "develop"}, "user": {"login": opener}},
                      f"{repo}/pulls/1/commits": [{"sha": "7" * 40, "author": {"login": opener}, "parents": [{}]}],
                      f"{repo}/pulls/1/files": [{"filename": "prayog-skills", "status": "added"}]})

    (row, fix), = audit_finding_rows(gh("ops"), "acme", "shop-meta", cfg, [issue], "launchpad ", "--meta")
    assert "nobody may sign its repair" in row and fix.startswith("add a second human to shop-ops")
    assert "launchpad init-client --meta --apply" in fix and "/sign-gate harness HARNESS-SHOP-002 --repair" in fix
    (row, fix), = audit_finding_rows(gh("shop-bot"), "acme", "shop-meta", cfg, [issue], "launchpad ", "--meta")
    assert fix == "/sign-gate harness HARNESS-SHOP-002 --repair (signed by ops), then close issue #2" and fix in row


def test_a_clean_status_names_the_next_delivery_step() -> None:
    from launchpad.v3.contract import load_lock
    from launchpad.v3.policies import delivery_next

    meta = delivery_next(load_lock(), "meta")
    assert meta.startswith("file an item with the intake form") and "/triage-item <id> (initiative" in meta
    assert "/ground-prd <id> (initiative" in delivery_next(load_lock(), "service")


def test_board_bind_apply_ends_with_a_next_box(tmp_path, monkeypatch, capsys) -> None:
    """launchpad#154 L2."""
    import launchpad.commands.board_bind as bb

    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "governance-acme.yaml").write_text("x", encoding="utf-8")
    (cfg / "programme.yaml").write_text("x", encoding="utf-8")

    class _Gov:
        org, project_board, repos = "acme", {"enabled": True, "name": "Shop", "number": 3}, {}

    class _Prog:
        meta_repo = "shop-meta"

    class _Binding:
        configured, enabled, name, number, url = True, True, "Shop", None, ""

    class _Forge:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ensure_project_board(self, org, name):
            return "P1"

        def link_repo_to_project(self, org, repo, board):
            pass

    monkeypatch.setenv("LAUNCHPAD_CLIENT", "shop")
    monkeypatch.setattr(bb, "load_governance", lambda p: _Gov())
    monkeypatch.setattr(bb, "load_programme", lambda p: _Prog())
    monkeypatch.setattr(bb, "resolve_board_binding", lambda org, pb: _Binding())
    monkeypatch.setattr(bb, "enrich_board_binding", lambda b, c: b)
    monkeypatch.setattr(bb, "GitHubForgeProvider", _Forge)
    monkeypatch.setattr("launchpad.github_client.GitHubClient", _Forge)
    assert bb.run_board_bind(meta=True, apply=True, config_dir=cfg) == 0
    out = capsys.readouterr().out
    assert "NEXT" in out and "launchpad --client shop status --meta" in out and "/sync-board" in out
