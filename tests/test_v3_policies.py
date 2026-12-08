"""Generated policy checks come from the pinned contract and governance (#125-#130, #140)."""

from __future__ import annotations

import json

import pytest
import yaml

from launchpad.schema import SchemaError
from launchpad.schema.governance import GovernanceSchema
from launchpad.v3.contract import load_lock
from launchpad.v3.policies import (
    EVALUATOR, EVENT_POLICY_ALLOW, EVENT_POLICY_REST, GITHUB_ACTIONS_APP_ID, actions_event_policies, branch_names,
    decider_drift, drift, ensure_event_policies, event_policy_problems, generated_files, list_event_policies, harness_pr_approval,
    policy_config, pr_needs, standing_branches,
)
from launchpad.v3.reviewers import render_reviewers
from launchpad.v3.ruleset import BypassError, github_rulesets, resolve_bypass, ruleset_drift, ruleset_payload

LOCK = load_lock()
ROLES = {"intent-decider": "shop-pm", "design-decider": "shop-arch", "release-decider": "shop-rel",
         "housekeeping-decider": "shop-ops"}
MEMBERS = {"shop-pm": ["pat"], "shop-arch": ["ana", "raj"], "shop-rel": ["rel"], "shop-ops": ["ops"],
           "shop-qa": ["quinn"]}


def _gov(extra: dict | None = None, repo: dict | None = None) -> GovernanceSchema:
    raw = {
        "org": "acme",
        "stack_profiles": {"meta-pm": "m", "python-backend": "p"},
        "teams": [{"name": t, "members": m} for t, m in MEMBERS.items()],
        "repos": {
            "shop-meta": {"stack": "meta-pm", "role": "meta", "teams": ["shop-pm"], "code": "META"},
            "shop-api": {"stack": "python-backend", "role": "service", "teams": ["shop-arch"], "code": "API",
                         **(repo or {})},
        },
        "programme_code": "SHOP",
        **(extra or {}),
    }
    return GovernanceSchema(raw, lock=LOCK)


def _config(gov: GovernanceSchema, repo: str = "shop-api", role: str = "service") -> dict:
    text = render_reviewers(LOCK, role, org="acme", delivery_roles=ROLES)
    return policy_config(LOCK, gov, repo, repo_role=role, delivery_roles=ROLES, reviewers_text=text,
                         members=lambda t: MEMBERS.get(t, []))


def test_programme_names_its_branches() -> None:
    assert branch_names(LOCK, {}) == {"integration": "develop", "feature": "feature/{id}", "release": "main"}
    names = branch_names(LOCK, {"integration_branch": "integration", "release_branch": "trunk"})
    assert names == {"integration": "integration", "feature": "feature/{id}", "release": "trunk"}
    assert standing_branches(LOCK, {}) == {"integration": "develop", "release": "main"}


def test_policy_json_has_the_contract_shape() -> None:
    gov = _gov({"agents": [{"login": "shop-bot", "type": "machine-user", "model": "m1"}],
                "autonomy": {"sign": {"integrate": {"*": "agent"}}}, "verifiers": "shop-qa"},
               repo={"task_gate": "code-owner", "wave_signoff": "label"})
    cfg = _config(gov)
    for key in LOCK["policy_json"]["shape"]:
        assert key in cfg, key
    assert cfg["task_gate"] == "code-owner" and cfg["task_gate_needs"] == ["verified", "code-owner-approval"]
    assert cfg["wave_signoff"] == "label" and cfg["independent"] is True
    assert cfg["gates"]["integrate"]["decider_team"] == "shop-rel" and cfg["gates"]["integrate"]["deciders"] == ["rel"]
    assert cfg["gates"]["integrate"]["attesters"] == ["shop-bot"]
    assert cfg["gates"]["spec"]["attesters"] == []  # autonomy default: people sign
    assert "prd" not in cfg["gates"] and "harness" in cfg["gates"]  # meta gate not on a service repo
    assert cfg["guarded_paths"] == [{"path": ".github/", "decider_team": "shop-rel", "deciders": ["rel"]}]
    assert {"path": "docs/spec/", "decider_team": "shop-arch", "deciders": ["ana", "raj"]} in cfg["owners"]
    assert cfg["verifiers"] == ["quinn"] and cfg["agents"] == ["shop-bot"]
    assert cfg["role_checks"]["feature"] == ["policy-gate", "policy-review"]
    assert "policy-audit" in cfg["role_checks"]["integration"]
    assert cfg["kind_gates"]["harness"] == ["harness"]
    assert cfg["decider_source"] == {"type": "generated"}
    assert cfg["org"] == "acme"
    assert cfg["autonomy"]["sign"]["integrate"]["*"] == "agent" and cfg["autonomy"]["sign"]["spec"]["*"] == "human"
    assert set(cfg["autonomy"]) == set(LOCK["autonomy"]["acts"]) and cfg["autonomy"]["review"]["*"] == "agent"
    assert cfg["kind_flows"]["bug"] == {"flow": "shortcut-if-single-task", "integrate_decider": "release-decider"}
    assert cfg["kind_flows"]["spike"] == {"flow": "none"}
    assert "verifiers" not in _config(_gov())  # absent without a verifier team


def test_integrate_decider_per_kind_comes_from_governance() -> None:
    gov = _gov({"kind_flows": {"chore": {"integrate_decider": "housekeeping-decider"}}})
    cfg = _config(gov)
    assert cfg["gates"]["integrate"]["kinds"]["chore"] == {"decider_team": "shop-ops", "deciders": ["ops"]}


def test_generated_workflows_follow_the_contract() -> None:
    gov = _gov()
    files = generated_files(LOCK, gov, _config(gov))
    assert files[".github/prayog/policy_eval.py"] == EVALUATOR.read_text(encoding="utf-8")
    assert json.loads(files[".github/prayog/policy.json"])["repo"] == "shop-api"
    policy = yaml.safe_load(files[".github/workflows/policy.yml"])
    on = policy[True]  # YAML 1.1 reads `on` as true
    gen = LOCK["generated_workflows"]["policy"]
    assert set(on) == set(gen["triggers"]) and "pull_request" not in on and "pull_request_review" not in on
    assert on["pull_request_target"]["types"] == gen["triggers"]["pull_request_target"]
    assert on["workflow_run"]["workflows"] == ["policy-trigger"]
    assert policy["permissions"] == gen["permissions"]
    steps = policy["jobs"]["evaluate"]["steps"]
    assert steps[0]["with"]["ref"] == "${{ github.sha }}"  # the evaluator, never the PR head
    assert steps[0]["with"]["sparse-checkout"] == ".github/prayog"
    assert "evaluate" in steps[1]["run"]
    trigger = yaml.safe_load(files[".github/workflows/policy-trigger.yml"])
    assert trigger["permissions"] == {} and list(trigger[True]) == ["pull_request_review"]
    audit = yaml.safe_load(files[".github/workflows/policy-audit.yml"])
    assert audit[True]["push"]["branches"] == ["develop", "feature/**"]
    for check, roles in (("policy-branch-name", ["develop", "feature/**"]),
                         ("policy-merge-source", ["develop", "feature/**", "main"])):
        wf = yaml.safe_load(files[f".github/workflows/{check}.yml"])
        assert wf[True]["pull_request"]["branches"] == roles
        assert list(wf["jobs"]) == [check]
        assert wf["jobs"][check]["steps"][0]["with"]["ref"] == "${{ github.event.pull_request.base.sha }}"


def _run_branch_check(wf: dict, check: str, trees: dict[str, bool], base: str, default: str) -> str:
    """The branch check's steps as the runner takes them: each checkout replaces the workspace with that ref's
    .github/prayog (trees: ref → whether it has the evaluator), a step's `if: hashFiles(...) == ''` reads the
    workspace, and the run step either runs the evaluator (naming the ref it came from) or posts the notice."""
    refs = {"${{ github.event.pull_request.base.sha }}": base, "${{ github.event.repository.default_branch }}": default}
    workspace = ""
    for step in wf["jobs"][check]["steps"]:
        if "if" in step:
            assert step["if"] == "${{ hashFiles('.github/prayog/policy_eval.py') == '' }}"
            if workspace:
                continue
        if "uses" in step:
            assert step["with"]["sparse-checkout"] == ".github/prayog" and not step["with"]["persist-credentials"]
            ref = refs[step["with"]["ref"]]
            workspace = ref if trees.get(ref) else ""
            continue
        assert 'if [ ! -f .github/prayog/policy_eval.py ]' in step["run"]
        return f"evaluator from {workspace}" if workspace else "bootstrap notice"
    raise AssertionError("no run step")


@pytest.mark.parametrize("trees, outcome", [
    ({"main": False, "develop": True}, "evaluator from develop"),  # main before its first release: develop judges
    ({"main": True, "develop": True}, "evaluator from main"),      # the base's own files once it has them
    ({"main": False, "develop": False}, "bootstrap notice"),       # the pull request that adds the policy files
])
def test_branch_checks_into_a_base_without_policy_files_use_the_default_branchs(trees, outcome) -> None:
    """LP-1: a pull request into main before its first release is never passed as the bootstrap pull request
    while develop (the default branch) has the policy files."""
    gov = _gov()
    files = generated_files(LOCK, gov, _config(gov))
    for check in ("policy-branch-name", "policy-merge-source"):
        wf = yaml.safe_load(files[f".github/workflows/{check}.yml"])
        assert _run_branch_check(wf, check, trees, base="main", default="develop") == outcome


def test_app_token_secret_reaches_the_workflow() -> None:
    gov = _gov({"decider_source": {"type": "app-token", "secret": "POLICY_APP_TOKEN"}})
    files = generated_files(LOCK, gov, _config(gov))
    assert "secrets.POLICY_APP_TOKEN" in files[".github/workflows/policy.yml"]
    assert json.loads(files[".github/prayog/policy.json"])["decider_source"]["secret"] == "POLICY_APP_TOKEN"


def test_drift_names_each_file(tmp_path) -> None:
    gov = _gov()
    files = generated_files(LOCK, gov, _config(gov))
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    assert drift(tmp_path, files) == []
    (tmp_path / ".github/workflows/policy.yml").write_text("name: policy\n", encoding="utf-8")
    (tmp_path / ".github/workflows/policy-trigger.yml").unlink()
    assert drift(tmp_path, files) == [".github/workflows/policy.yml (differs)",
                                      ".github/workflows/policy-trigger.yml (missing)"]


def test_decider_drift_against_the_team() -> None:
    cfg = _config(_gov())
    live = json.loads(json.dumps(cfg))
    live["gates"]["integrate"]["deciders"] = ["rel", "sam"]
    assert decider_drift(cfg, cfg) == []
    assert decider_drift(cfg, live) == ["gates.integrate: +sam"]


def test_rulesets_pin_contract_checks_and_add_governance_checks() -> None:
    bodies = github_rulesets(branch_names(LOCK, {}), lock=LOCK, extra_checks={"integration": ["pytest"]})
    by_name = {b["name"]: b for b in bodies}
    integration = by_name["sdd-governed-integration"]
    checks = {c["context"]: c.get("integration_id") for r in integration["rules"]
              if r["type"] == "required_status_checks" for c in r["parameters"]["required_status_checks"]}
    assert checks["policy-review"] == checks["policy-gate"] == GITHUB_ACTIONS_APP_ID
    assert checks["pytest"] == GITHUB_ACTIONS_APP_ID  # a GitHub Actions workflow posts it
    assert integration["bypass_actors"] == []
    feature = by_name["sdd-governed-feature"]
    assert feature["conditions"]["ref_name"]["include"] == ["refs/heads/feature/*"]
    assert not any(r["type"] == "deletion" for r in feature["rules"])  # feature branches are deleted on merge
    for role, spec in LOCK["rulesets"]["roles"].items():
        payload = ruleset_payload(role)
        assert payload["required_status_checks"] == spec["checks"]
        assert "mandate/gate-decision" not in payload["required_status_checks"]
    with pytest.raises(ValueError, match="unknown branch role"):
        ruleset_payload("gitlab")


class _Rest:
    def __init__(self, data: dict) -> None:
        self.data, self.calls = data, []

    def rest(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs.get("json_body")))
        if method != "GET":
            return {}
        if path not in self.data:
            raise RuntimeError(404)
        return self.data[path]


def test_bypass_resolves_actor_ids_and_refuses_a_user() -> None:
    gov = _gov({"bypass": [{"type": "team", "actor": "shop-ops"}, {"type": "org-admin", "mode": "pull-request"},
                           {"type": "integration", "actor": "release-app"}]})
    rest = _Rest({"/orgs/acme/teams/shop-ops": {"id": 77}, "/apps/release-app": {"id": 9}})
    assert resolve_bypass(rest, "acme", gov.bypass) == [
        {"actor_id": 77, "actor_type": "Team", "bypass_mode": "always"},
        {"actor_id": 1, "actor_type": "OrganizationAdmin", "bypass_mode": "pull_request"},
        {"actor_id": 9, "actor_type": "Integration", "bypass_mode": "always"}]
    with pytest.raises(SchemaError, match="cannot exempt a single user"):
        _gov({"bypass": [{"type": "user", "actor": "alice"}]})
    assert resolve_bypass(rest, "acme", _gov({"bypass": [{"type": "repository-role", "actor": "maintain"}]}).bypass) \
        == [{"actor_id": 2, "actor_type": "RepositoryRole", "bypass_mode": "always"}]
    with pytest.raises(BypassError, match="not found .* — install the App"):
        resolve_bypass(rest, "acme", _gov({"bypass": [{"type": "integration", "actor": "nope"}]}).bypass)


def test_the_seeded_ci_check_is_pinned_to_github_actions() -> None:
    """LP-3: the seeded `ci` required check (every programme check a GitHub Actions workflow posts) is pinned to
    integration_id 15368; a check governance check_apps gives another App is pinned to that App."""
    gov = _gov()
    assert gov.required_checks("shop-api")["integration"] == ["ci"]
    for body in github_rulesets(branch_names(LOCK, {}), lock=LOCK, extra_checks=gov.required_checks("shop-api")):
        rule = next(r for r in body["rules"] if r["type"] == "required_status_checks")
        checks = rule["parameters"]["required_status_checks"]
        assert {"context": "ci", "integration_id": 15368} in checks
        assert all(c["integration_id"] == 15368 for c in checks), body["name"]
    other = _gov(repo={"required_checks": {"integration": ["ci", "sonarcloud"]}, "check_apps": {"sonarcloud": "sonarcloud"}})
    assert other.check_apps("shop-api") == {"sonarcloud": "sonarcloud"}
    from launchpad.v3.ruleset import resolve_check_apps
    apps = resolve_check_apps(_Rest({"/apps/sonarcloud": {"id": 4242}}), "acme", other.check_apps("shop-api"))
    body = github_rulesets({"integration": "develop"}, lock=LOCK, extra_checks=other.required_checks("shop-api"),
                           check_apps=apps)[0]
    pins = {c["context"]: c["integration_id"] for r in body["rules"] if r["type"] == "required_status_checks"
            for c in r["parameters"]["required_status_checks"]}
    assert pins["sonarcloud"] == 4242 and pins["ci"] == pins["policy-gate"] == 15368
    with pytest.raises(BypassError, match="install the App nope .* check_apps"):
        resolve_check_apps(_Rest({}), "acme", {"x": "nope"})
    with pytest.raises(SchemaError, match="is not a GitHub App slug"):
        _gov(repo={"check_apps": {"sonarcloud": "Sonar Cloud"}})
    live = json.loads(json.dumps(github_rulesets({"integration": "develop"}, lock=LOCK,
                                                 extra_checks={"integration": ["ci"]})[0]))
    for r in live["rules"]:
        for c in (r.get("parameters") or {}).get("required_status_checks") or []:
            if c["context"] == "ci":
                c["integration_id"] = None  # the rc.7 ruleset: ci unpinned
    want = github_rulesets({"integration": "develop"}, lock=LOCK, extra_checks={"integration": ["ci"]})[0]
    assert "does not pin ci to GitHub Actions" in ruleset_drift(live, want)


def test_ruleset_drift_flags_undeclared_bypass_and_unpinned_checks() -> None:
    want = github_rulesets({"integration": "develop"}, lock=LOCK)[0]
    live = json.loads(json.dumps(want))
    assert ruleset_drift(live, want) == []
    live["bypass_actors"] = [{"actor_type": "Integration", "actor_id": 5, "bypass_mode": "always"}]
    rule = next(r for r in live["rules"] if r["type"] == "required_status_checks")
    for c in rule["parameters"]["required_status_checks"]:
        c.pop("integration_id", None)
    gaps = ruleset_drift(live, want)
    assert any("undeclared bypass actors: Integration 5" in g for g in gaps)
    assert any("does not pin" in g and "policy-gate" in g for g in gaps)


def test_actions_event_policies_are_idempotent_by_name() -> None:
    want = actions_event_policies(LOCK)
    assert [p["name"] for p in want] == [EVENT_POLICY_ALLOW, EVENT_POLICY_REST]
    allow = want[0]["rules"][0]["parameters"]["allowed_events"]
    assert allow == ["pull_request_target", "issue_comment", "workflow_run"]
    rest_events = want[1]["rules"][0]["parameters"]["allowed_events"]
    assert "pull_request_target" not in rest_events and "workflow_call" in rest_events
    assert want[1]["conditions"]["workflow_path"]["exclude"] == [".github/workflows/policy.yml"]
    rest = _Rest({"/repos/acme/shop-api/actions/policies": {"total_count": 0, "policies": []}})
    assert ensure_event_policies(rest, "acme", "shop-api", LOCK)[0].startswith("created")
    assert [c[0] for c in rest.calls].count("POST") == 2
    live = [{**want[0], "id": 1}, {**want[1], "id": 2, "enforcement": "evaluate"}]
    # the real list payload carries no conditions or rules: each policy is read by id before comparing
    listed = [{"id": p["id"], "name": p["name"], "enforcement": p["enforcement"]} for p in live]
    rest = _Rest({"/repos/acme/shop-api/actions/policies": {"total_count": 2, "policies": listed},
                  "/repos/acme/shop-api/actions/policies/1": live[0], "/repos/acme/shop-api/actions/policies/2": live[1]})
    assert ensure_event_policies(rest, "acme", "shop-api", LOCK) == [
        f"Actions event policy {EVENT_POLICY_ALLOW} unchanged", f"updated Actions event policy {EVENT_POLICY_REST}"]
    assert ("PUT", "/repos/acme/shop-api/actions/policies/2", want[1]) in rest.calls
    same = [{**want[0], "id": 1}, {**want[1], "id": 2}]
    rest = _Rest({"/repos/acme/shop-api/actions/policies": {"total_count": 2, "policies": listed},
                  "/repos/acme/shop-api/actions/policies/1": same[0], "/repos/acme/shop-api/actions/policies/2": same[1]})
    assert event_policy_problems(list_event_policies(rest, "acme", "shop-api"), want) == []
    assert event_policy_problems(live[:1], want) == [f"Actions event policy {EVENT_POLICY_REST} is missing"]


def test_status_says_what_each_pull_request_needs() -> None:
    gov = _gov({"agents": [{"login": "shop-bot", "type": "machine-user", "model": "m1"}],
                "autonomy": {"sign": {"integrate": {"*": "agent"}}}},
               repo={"task_gate": "reviewed", "wave_signoff": "label", "required_checks": {"integration": ["pytest"]}})
    rows = pr_needs(LOCK, gov, "shop-api", "service", ROLES)
    task = next(r for r in rows if r.startswith("task PR"))
    assert "task/verified" in task and "approval on the head by a non-author" in task
    assert any(r.startswith("closeout PR") and "wave/accepted" in r for r in rows)
    integrate = next(r for r in rows if r.startswith("integrate PR"))
    assert "({kind}/{id}-integrate → develop)" in integrate and "shop-rel" in integrate and "shop-bot" in integrate
    assert "it contains the tip of feature/{id}" in integrate and "policy-audit finding on feature/{id}" in integrate
    assert integrate.endswith("after the merge delete feature/{id}")
    assert "up to date with develop" in integrate and "pytest" in integrate and "policy-audit" in integrate
    assert any(r.startswith("harness PR") and "shop-ops" in r for r in rows)
    assert rows[-1].startswith("every PR") and "shop-rel" in rows[-1]
    meta = pr_needs(LOCK, gov, "shop-meta", "meta", ROLES)
    assert not any(r.startswith("task PR") for r in meta) and any(r.startswith("prd PR") for r in meta)
    prd = next(r for r in meta if r.startswith("prd PR"))
    assert "an attestation on the head by a shop-pm (intent-decider) member (/sign-gate prd <id>" in prd
    assert "attestation on the head" in integrate and "approval" not in integrate.split("policy-gate: ", 1)[1].split(";")[0]
    harness = next(r for r in rows if r.startswith("harness PR"))
    assert "shop-ops (housekeeping-decider) approval on the head" in harness


def test_harness_pin_pr_names_who_approves() -> None:
    gov = _gov()
    note = harness_pr_approval(LOCK, _gov({"verify_independent": False}), ROLES, ["prayog-skills", "AGENTS.md"])
    assert note == "then policy-gate (harness) needs a shop-ops (housekeeping-decider) approval on the head"
    note = harness_pr_approval(LOCK, gov, ROLES, ["prayog-skills", ".github/workflows/policy.yml"])
    assert "and a shop-rel approval (it changes .github/)" in note
    assert note.endswith("so an agent or a second person opens it")  # independence: the signer never opens it


def test_status_policy_section_reports_drift_with_the_fix(tmp_path, capsys, monkeypatch) -> None:
    from types import SimpleNamespace

    from launchpad.commands.status import _print_policy_checks

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    gov = _gov()
    repo = tmp_path / "shop-api"
    for rel, text in generated_files(LOCK, gov, _config(gov)).items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    h = SimpleNamespace(delivery_roles=ROLES)
    assert _print_policy_checks(repo, "acme", "shop-api", gov, h, "--repo shop-api") == ""
    out = capsys.readouterr().out
    assert "task PR (" in out and "integrate PR (" in out and "not checked on GitHub" in out
    cfg = json.loads((repo / ".github/prayog/policy.json").read_text(encoding="utf-8"))
    cfg["gates"]["integrate"]["deciders"] = ["rel", "gone"]
    (repo / ".github/prayog/policy.json").write_text(json.dumps(cfg), encoding="utf-8")
    fix = _print_policy_checks(repo, "acme", "shop-api", gov, h, "--repo shop-api")
    assert fix == "launchpad apply-harness --repo shop-api --apply"
    out = capsys.readouterr().out
    assert "policy.json deciders differ" in out and "gates.integrate: -gone" in out


class _Forge:
    """A fake forge: canned GET responses by path (anything else is empty)."""

    def __init__(self, data: dict) -> None:
        self.data = data

    def rest(self, method, path, **kwargs):
        return self.data.get(path, [])

    def close(self) -> None:
        pass


BOT_USER = {"login": "octo-agent[bot]", "type": "Bot"}
ATTEST = "```yaml\nattestation:\n  gate: integrate\n  head: abc\n```"
FORGE = {
    "/repos/acme/shop-api/pulls": [
        {"number": 12, "head": {"sha": "a" * 40, "ref": "feature/INIT-SHOP-012"}, "base": {"ref": "develop"}},
        {"number": 9, "head": {"sha": "b" * 40, "ref": "initiative/INIT-SHOP-012-TSK-W1-01"},
         "base": {"ref": "feature/INIT-SHOP-012"}}],
    "/repos/acme/shop-api/pulls/12/reviews": [{"user": BOT_USER, "state": "APPROVED", "body": ""},
                                              {"user": {"login": "shop-bot", "type": "User"}, "state": "APPROVED"}],
    "/repos/acme/shop-api/issues/12/comments": [{"user": {"login": "helper-app[bot]"}, "body": ATTEST},
                                                {"user": {"login": "ci-bot[bot]"}, "body": "build passed"}],
    "/repos/acme/shop-api/issues/9/events": [
        {"event": "labeled", "label": {"name": "task/verified"}, "actor": BOT_USER},
        {"event": "labeled", "label": {"name": "kind/bug"}, "actor": {"login": "ci-bot[bot]"}},
        {"event": "merged", "actor": {"login": "octo-agent[bot]"}},
        {"event": "merged", "actor": {"login": "rel", "type": "User"}}],
    f"/repos/acme/shop-api/commits/{'a' * 40}/status": {"statuses": [
        {"context": "policy-gate", "state": "success", "description": "integrate: signed by rel (human, approval)"},
        {"context": "policy-review", "state": "success", "description": "n/a: not a task pull request"},
        {"context": "pytest", "state": "success", "description": "ok"}]},
}


def test_unlisted_bots_are_found_by_what_they_did() -> None:
    from launchpad.v3.policies import unlisted_bots
    got = unlisted_bots(_Forge(FORGE), "acme", "shop-api", ["shop-bot"], "task/verified")
    assert got == {"octo-agent[bot]": ["reviewed #12", "set task/verified on #9", "merged #9"],
                   "helper-app[bot]": ["attested #12"]}
    assert unlisted_bots(_Forge(FORGE), "acme", "shop-api", ["shop-bot", "octo-agent[bot]", "helper-app[bot]"],
                         "task/verified") == {}


def test_open_pull_requests_show_who_satisfied_each_check() -> None:
    from launchpad.v3.policies import open_pr_policy_rows
    rows = open_pr_policy_rows(_Forge(FORGE), "acme", "shop-api", ["policy-review", "policy-gate", "policy-audit"])
    assert rows[0] == ("#12 feature/INIT-SHOP-012 → develop: policy-review ✔ n/a: not a task pull request; "
                       "policy-gate ✔ integrate: signed by rel (human, approval)")
    assert rows[1].startswith("#9 ") and "no policy status" in rows[1] and " — comment on the pull request" in rows[1]


def test_status_policy_section_with_a_token_shows_pull_requests_and_unlisted_bots(tmp_path, capsys,
                                                                                  monkeypatch) -> None:
    from types import SimpleNamespace

    import launchpad.github_client as ghc
    from launchpad.commands.status import _print_policy_checks

    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    monkeypatch.setattr(ghc, "GitHubClient", lambda dry_run=False: _Forge(FORGE))
    gov = _gov({"agents": [{"login": "shop-bot", "type": "machine-user", "model": "m1"}]})
    repo = tmp_path / "shop-api"
    repo.mkdir()
    _print_policy_checks(repo, "acme", "shop-api", gov, SimpleNamespace(delivery_roles=ROLES), "--repo shop-api")
    out = capsys.readouterr().out
    assert "[→] #12 feature/INIT-SHOP-012 → develop:" in out and "signed by rel (human, approval)" in out
    warn = next(ln for ln in out.splitlines() if "octo-agent[bot]" in ln)
    assert warn.strip().startswith("[!]") and "not listed under agents: in governance-acme.yaml" in warn
    assert "list it under agents:" in warn and "remove its access" in warn and "shop-bot is a bot" not in out


def test_policy_json_carries_every_branch_kind_and_the_containment_rule_from_the_lock() -> None:
    cfg = _config(_gov())
    b = cfg["branches"]
    assert b["integrate"] == LOCK["branches"]["integrate"] and b["accepts"]["integration"] == ["work", "integrate"]
    assert b["match_order"][-1] == "work" and set(b["match_order"]) == {"work", "task", "closeout", "integrate", "feature"}
    assert cfg["routes"]["integrate"] == {"from": "integrate", "into": "integration"}
    rule = LOCK["gates"]["integrate"]["contains"]
    assert cfg["gates"]["integrate"]["contains"] == {k: rule[k] for k in ("branch", "applies_to", "refuses")}


# ── the next delivery step per item (launchpad#160 LB3: never the first skill again while in build) ──────

NAMES = {"integration": "develop", "feature": "feature/{id}", "release": "main"}


@pytest.mark.parametrize("role, trees, want", [
    ("service", {"develop": ["README.md"]}, []),
    ("service", {"develop": ["docs/spec/INIT-SHOP-012/spec.md"]}, ["INIT-SHOP-012 (spec passed): /build-task INIT-SHOP-012"]),
    ("service", {"develop": ["docs/spec/INIT-SHOP-012/spec.md"],
                 "feature/INIT-SHOP-012": ["docs/spec/INIT-SHOP-012/closeout/W1.md"]},
     ["INIT-SHOP-012 (spec, wave passed): /build-task INIT-SHOP-012 (next wave), or /sign-gate integrate INIT-SHOP-012 "
      "(after the last wave)"]),
    ("service", {"develop": [], "feature/INIT-SHOP-012": ["docs/spec/INIT-SHOP-099/closeout/W1.md"]}, []),  # not its own
    ("meta", {"develop": ["docs/prd/INIT-SHOP-012.md"]},
     ["INIT-SHOP-012 (prd passed): /ground-prd INIT-SHOP-012 (in each service repo)"]),
])
def test_status_names_each_items_next_step_from_the_gates_it_passed(role, trees, want) -> None:
    from launchpad.v3.policies import item_steps
    got = item_steps(LOCK, role, NAMES, trees)
    assert got == want
    assert not any("/ground-prd" in line for line in got if role == "service")


def test_status_reads_the_items_from_the_remote_branches(tmp_path) -> None:
    import subprocess
    from launchpad.commands.status import _item_trees
    from launchpad.v3.policies import item_steps

    def git(cwd, *args):
        subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)

    origin, clone = tmp_path / "origin.git", tmp_path / "shop-api"
    git(tmp_path, "init", "--bare", "-b", "develop", str(origin))
    git(tmp_path, "clone", str(origin), str(clone))
    git(clone, "config", "user.email", "t@example.com")
    git(clone, "config", "user.name", "t")
    (clone / "docs/spec/INIT-SHOP-012").mkdir(parents=True)
    (clone / "docs/spec/INIT-SHOP-012/spec.md").write_text("spec\n", encoding="utf-8")
    git(clone, "add", ".")
    git(clone, "commit", "-m", "spec")
    git(clone, "push", "origin", "HEAD:develop", "HEAD:feature/INIT-SHOP-012")
    names, trees = _item_trees(clone, LOCK, _gov())
    assert set(trees) == {"develop", "feature/INIT-SHOP-012"}
    assert item_steps(LOCK, "service", names, trees) == ["INIT-SHOP-012 (spec passed): /build-task INIT-SHOP-012"]


def test_policy_json_carries_the_item_id_formats_and_codes() -> None:
    cfg = _config(_gov({"item_ids": {"spike": "SPK-{repo}-{issue}"}}))
    for key in ("item_ids", "programme_code", "repo_codes"):
        assert key in LOCK["policy_json"]["shape"] and key in cfg, key
    assert cfg["item_ids"] == {**LOCK["item_id"]["formats"], "spike": "SPK-{repo}-{issue}"}
    assert cfg["programme_code"] == "SHOP" and cfg["repo_codes"] == {"shop-meta": "META", "shop-api": "API"}
    assert cfg["board_marker"] == LOCK["board"]["marker"]  # read from the lock
    assert cfg["attestation_since"]["digest-algorithm"] == LOCK["stamp_since"]["attestation.digest-algorithm"]


def test_a_launchpad_change_takes_the_next_free_id_of_its_kind(tmp_path) -> None:
    import subprocess

    from launchpad.v3.pr_hint import next_item_id

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q", "-b", "develop")
    git("-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "init")
    assert next_item_id(tmp_path, LOCK, _gov(), "shop-api") == "HARNESS-SHOP-001"
    git("branch", "harness/HARNESS-SHOP-003")
    git("branch", "harness/HARNESS-ACME-009")  # another programme's code: not ours
    git("-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "x")
    git("checkout", "-q", "-b", "side")
    git("-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "y")
    git("checkout", "-q", "develop")
    git("-c", "user.email=a@b", "-c", "user.name=a", "merge", "-q", "--no-ff", "side",
        "-m", "Merge pull request #9 from acme/harness/HARNESS-SHOP-005")
    assert next_item_id(tmp_path, LOCK, _gov(), "shop-api") == "HARNESS-SHOP-006"
    own = _gov({"item_ids": {"harness": "HAR-{repo}-{issue}"}})
    assert next_item_id(tmp_path, LOCK, own, "shop-api") == "HAR-API-1"  # no intake issue: numbered like {nnn}


def test_a_launchpad_id_is_counted_across_the_programmes_repos(tmp_path, monkeypatch) -> None:
    """launchpad#167: {nnn} is programme-wide, so meta and api never both take HARNESS-SHOP-001."""
    import subprocess

    from launchpad.github_client import GitHubError
    from launchpad.v3.pr_hint import next_item_id

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)

    def clone(name: str, *branches: str) -> object:
        path = tmp_path / name
        path.mkdir()
        for args in (["init", "-q", "-b", "develop"],
                     ["-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "init"],
                     *[["branch", b] for b in branches]):
            subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)
        return path

    api = clone("shop-api")
    clone("shop-meta", "harness/HARNESS-SHOP-002")  # the meta clone beside it took 002
    assert next_item_id(api, LOCK, _gov(), "shop-api") == "HARNESS-SHOP-003"

    class _Forge:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def rest(self, method, path, params=None, **kw):
            self.calls.append(path)
            if path.startswith("/repos/acme/shop-meta/"):
                raise GitHubError("GET failed", 404, "")  # unreadable: adds nothing
            if path == "/search/issues":
                assert params["q"] == '"prayog-board:" in:body org:acme'
                return {"items": [
                    {"repository_url": "https://api.github.com/repos/acme/shop-api",
                     "body": "x\n<!-- prayog-board: HARNESS-SHOP-011 -->"},
                    {"repository_url": "https://api.github.com/repos/acme/elsewhere",
                     "body": "<!-- prayog-board: HARNESS-SHOP-050 -->"}]}  # not a programme repo
            if path.endswith("/git/matching-refs/heads/harness/"):
                return [{"ref": "refs/heads/harness/HARNESS-SHOP-004"}]
            if path.endswith("/pulls"):
                assert params["state"] == "all"  # closed, unmerged pull requests too
                return [{"head": {"ref": "harness/HARNESS-SHOP-013-integrate"}}]  # an id with a suffix counts
            return [{"commit": {"message": "Merge pull request #9 from acme/harness/HARNESS-SHOP-007\n\nx"},
                     "parents": [{}, {}]},
                    {"commit": {"message": "HARNESS-SHOP-099 in a plain commit"}, "parents": [{}]}]

    forge = _Forge()
    assert LOCK["item_id"]["nnn_scope"] == "programme"
    assert LOCK["item_id"]["nnn_sources"] == ["intake-markers", "branches", "pr-heads", "merge-subjects"]
    assert next_item_id(api, LOCK, _gov(), "shop-api", forge) == "HARNESS-SHOP-014"  # a closed PR head took 013
    no_heads = {**LOCK, "item_id": {**LOCK["item_id"], "nnn_sources": ["intake-markers", "branches", "merge-subjects"]}}
    assert next_item_id(api, no_heads, _gov(), "shop-api", _Forge()) == "HARNESS-SHOP-012"  # a marker took 011
    no_markers = {**LOCK, "item_id": {**LOCK["item_id"], "nnn_sources": ["branches", "merge-subjects"]}}
    assert next_item_id(api, no_markers, _gov(), "shop-api", _Forge()) == "HARNESS-SHOP-008"  # merge subjects only
    assert "/repos/acme/shop-api/commits" in forge.calls


def test_apply_reserves_its_harness_id_before_anything_is_pushed(tmp_path, monkeypatch) -> None:
    """launchpad#170: api's printed command is not run yet when web applies, so the id is taken at apply time
    (a local, unpushed branch the clones beside it count), and a re-run in the same clone reuses it."""
    import subprocess

    from launchpad.v3.pr_hint import pr_command

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)

    def clone(name: str) -> object:
        path = tmp_path / name
        path.mkdir()
        for args in (["init", "-q", "-b", "develop"],
                     ["-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)
        return path

    api, meta = clone("shop-api"), clone("shop-meta")
    kw = {"lock": LOCK, "gov": _gov(), "integration": "develop"}
    first = pr_command(api, ["AGENTS.md"], repo="shop-api", reserve=True, **kw)
    assert "git switch -C harness/HARNESS-SHOP-001 " in first  # reserved: the branch exists locally, unpushed
    assert "git switch -C harness/HARNESS-SHOP-001 " in pr_command(api, ["AGENTS.md"], repo="shop-api",
                                                                    reserve=True, **kw)  # a re-run reuses it
    assert "git switch -c harness/HARNESS-SHOP-002 " in pr_command(meta, ["AGENTS.md"], repo="shop-meta", **kw)
    subprocess.run(["git", "config", "branch.harness/HARNESS-SHOP-001.remote", "origin"], cwd=api, check=True)
    assert "HARNESS-SHOP-002" in pr_command(api, ["AGENTS.md"], repo="shop-api", **kw)  # pushed: used, not reused


def test_status_flags_a_feature_branch_that_runs_older_policy_files() -> None:
    """LK-N2 / LP-6: the branch checks run the base branch's files, so a feature branch cut before a harness update
    keeps the old branch checks (policy-review and policy-gate run the integration branch's); status names it and
    the fix."""
    from launchpad.v3.policies import stale_feature_rows

    paths = [".github/prayog/policy.json", ".github/prayog/policy_eval.py", ".github/workflows/policy.yml"]

    class _Forge:
        def rest(self, method, path, params=None, **kw):
            if path.endswith("/git/matching-refs/heads/feature/"):
                return [{"ref": "refs/heads/feature/INIT-SHOP-012"}, {"ref": "refs/heads/feature/INIT-SHOP-013"}]
            ref, folder = params["ref"], path.split("/contents/", 1)[1]
            new = {".github/prayog": {"policy.json": "j2", "policy_eval.py": "e2"}, ".github/workflows": {"policy.yml": "w"}}
            old = {".github/prayog": {"policy.json": "j2", "policy_eval.py": "e1"}, ".github/workflows": {"policy.yml": "w"}}
            got = old if ref == "feature/INIT-SHOP-012" else new
            return [{"path": f"{folder}/{n}", "sha": sha} for n, sha in got[folder].items()]

    rows = stale_feature_rows(_Forge(), "acme", "shop-api", "develop", "feature/{id}", paths)
    assert len(rows) == 1 and rows[0].startswith("feature/INIT-SHOP-012 runs older policy files than develop "
                                                 "(.github/prayog/policy_eval.py)")
    assert "merge origin/develop into the next task branch" in rows[0]
    assert "keep the old policy-branch-name and policy-merge-source (policy-review and policy-gate run develop's)" \
        in rows[0]


def test_status_lists_what_is_held_and_who_added_hold() -> None:
    from launchpad.v3.policies import held_rows

    class _Client:
        def rest(self, method, path, params=None, **kw):
            if path.endswith("/issues"):
                assert params["labels"] == "hold" and params["state"] == "open"
                return [{"number": 11, "title": "INIT-SHOP-012: Search suggestions"},
                        {"number": 45, "title": "TSK-W1-02", "pull_request": {}}]
            return [{"event": "labeled", "label": {"name": "hold"}, "actor": {"login": "pat"}}]

    rows = held_rows(_Client(), "acme", "shop-meta", _config(_gov())["hold_label"])
    assert rows[0].startswith("held: #11 INIT-SHOP-012: Search suggestions (item; hold added by pat) — ")
    assert "removes the hold label" in rows[0] and "(pull request;" in rows[1]
    assert held_rows(_Client(), "acme", "shop-meta", "") == []


def test_status_warns_when_one_identity_is_the_only_verifier() -> None:
    from launchpad.v3.policies import independence_warning
    cfg = _config(_gov({"verifiers": "shop-qa"}, repo={"task_gate": "verified"}))
    got = independence_warning(cfg, "--repo shop-api")
    assert got.startswith("only quinn may verify task pull requests") and "add a verifier to shop-qa" in got
    assert "launchpad apply-harness --repo shop-api --apply" in got and "new PR" in got
    assert independence_warning(_config(_gov(repo={"task_gate": "verified"})), "--repo shop-api") == ""  # many people
    assert independence_warning(_config(_gov({"verifiers": "shop-qa"}, repo={"task_gate": "open"})), "--repo x") == ""


def test_meta_has_no_task_pull_requests_so_no_single_verifier_warning() -> None:
    """LP-10: the warning is for repos that take task pull requests; meta builds nothing."""
    from launchpad.v3.policies import has_task_prs, independence_warning
    assert has_task_prs(LOCK, "service") and not has_task_prs(LOCK, "meta")
    cfg = _config(_gov({"verifiers": "shop-qa"}), "shop-meta", "meta")
    assert independence_warning(cfg, "--meta", has_task_prs(LOCK, "meta")) == ""
    assert not any(r.startswith("task PR") for r in pr_needs(LOCK, _gov(), "shop-meta", "meta", ROLES))


def test_drift_reads_the_integration_branch_not_the_checked_out_one(tmp_path) -> None:
    """LP-6: a clone on an integrate branch (older generated files) shows no false drift: status reads the
    integration branch's files."""
    import subprocess
    from launchpad.v3.policies import integration_ref, read_file
    gov = _gov()
    files = generated_files(LOCK, gov, _config(gov))

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q", "-b", "develop")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "policy files")
    git("switch", "-qc", "initiative/INIT-SHOP-012-integrate")
    (tmp_path / ".github/workflows/policy.yml").write_text("name: policy\n", encoding="utf-8")
    git("commit", "-qam", "an older harness")
    assert integration_ref(tmp_path, "develop") == "develop"
    assert drift(tmp_path, files, "develop") == []
    assert drift(tmp_path, files) == [".github/workflows/policy.yml (differs)"]  # the checked-out branch
    assert read_file(tmp_path, ".github/prayog/policy.json", "develop") == files[".github/prayog/policy.json"]
    assert integration_ref(tmp_path, "trunk") == ""


def test_status_builds_the_expected_policy_files_from_the_integration_branch_pin(tmp_path, capsys,
                                                                                monkeypatch) -> None:
    """launchpad#175 LP-6: on a stale work branch (its prayog-skills checkout behind the integration branch's pin),
    the expected files come from the lock at the integration branch's gitlink — no false drift."""
    import copy
    import subprocess
    from types import SimpleNamespace

    from launchpad.commands.status import _print_policy_checks

    def git(cwd, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                               "-c", "protocol.file.allow=always", *args],
                              cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    for var in ("GITHUB_TOKEN", "GH_TOKEN", "LAUNCHPAD_CLIENT"):
        monkeypatch.delenv(var, raising=False)
    gov = _gov()
    new = copy.deepcopy(LOCK)
    new["policy_json"]["path"] = ".github/prayog/policy-next.json"  # a contract change that moves a generated file
    up = tmp_path / "prayog-skills"
    up.mkdir()
    git(up, "init", "-q", "-b", "contract-v3")
    for lock, msg in ((LOCK, "old"), (new, "new")):
        (up / "delivery-contract.lock.json").write_text(json.dumps(lock), encoding="utf-8")
        git(up, "add", ".")
        git(up, "commit", "-qm", msg)
    old_sha = git(up, "rev-parse", "HEAD~1")
    repo = tmp_path / "shop-api"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "develop")
    git(repo, "submodule", "-q", "add", str(up), "prayog-skills")  # develop pins the new contract
    text = render_reviewers(new, "service", org="acme", delivery_roles=ROLES)
    cfg = policy_config(new, gov, "shop-api", repo_role="service", delivery_roles=ROLES, reviewers_text=text,
                        members=lambda t: MEMBERS.get(t, []))
    for rel, body in generated_files(new, gov, cfg).items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(body, encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "harness")
    git(repo, "switch", "-qc", "feature/INIT-SHOP-012")  # a work branch whose checkout is the old contract
    git(repo / "prayog-skills", "checkout", "-q", old_sha)
    git(repo, "commit", "-qam", "stale pin")
    skill = SimpleNamespace(org="acme", repo="prayog-skills", ref="contract-v3")
    h = SimpleNamespace(delivery_roles=ROLES, profiles={"python-backend": SimpleNamespace(skills=[skill])})
    assert _print_policy_checks(repo, "acme", "shop-api", gov, h, "--repo shop-api") == ""
    assert "differ from the contract" not in capsys.readouterr().out
    # a real difference on the integration branch is still drift, and names the pin it was built from
    git(repo, "switch", "-q", "develop")
    git(repo, "rm", "-q", ".github/prayog/policy-next.json")
    git(repo, "commit", "-qm", "lose a file")
    git(repo, "switch", "-q", "feature/INIT-SHOP-012")
    assert _print_policy_checks(repo, "acme", "shop-api", gov, h, "--repo shop-api")
    out = capsys.readouterr().out
    pinned = git(repo, "ls-tree", "develop", "prayog-skills").split()[2][:7]
    assert f"pinned on develop ({pinned})" in out and "policy-next.json (missing)" in out
