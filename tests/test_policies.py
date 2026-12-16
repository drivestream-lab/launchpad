"""Generated policy checks come from the pinned contract and governance."""

from __future__ import annotations

import json
import re

import pytest
import yaml

from launchpad.schema import SchemaError
from launchpad.schema.governance import GovernanceSchema
from launchpad.v3.contract import load_lock
from launchpad.v3.policies import (
    EVENT_POLICY_ALLOW, EVENT_POLICY_REST, GITHUB_ACTIONS_APP_ID, actions_event_policies, branch_names,
    drift, ensure_event_policies, event_policy_problems, generated_files, list_event_policies, harness_pr_approval,
    policy_config, standing_branches,
)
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
        "teams": [{"name": t} for t in MEMBERS],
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
    return policy_config(LOCK, gov, repo, repo_role=role, delivery_roles=ROLES)


def test_programme_names_its_branches() -> None:
    assert branch_names(LOCK, {}) == {"integration": "develop", "feature": "feature/{id}", "release": "main"}
    names = branch_names(LOCK, {"integration_branch": "integration", "release_branch": "trunk"})
    assert names == {"integration": "integration", "feature": "feature/{id}", "release": "trunk"}
    assert standing_branches(LOCK, {}) == {"integration": "develop", "release": "main"}


def test_policy_json_has_the_contract_shape() -> None:
    gov = _gov({"agents": [{"login": "shop-bot", "type": "machine-user", "model": "m1"}],
                "autonomy": {"sign": {"integrate": {"*": "agent"}}}, "verifiers": "shop-qa"},
               repo={"task_gate": "verified", "wave_signoff": "label"})
    cfg = _config(gov)
    for key in LOCK["policy_json"]["shape"]:
        assert key in cfg, key
    assert cfg["task_gate"] == "verified" and cfg["task_gate_needs"] == ["verified"]
    assert cfg["wave_signoff"] == "label" and cfg["independent"] is True
    assert cfg["gates"]["integrate"]["decider_team"] == "shop-rel"
    assert cfg["gates"]["integrate"]["attesters"] == ["shop-bot"]
    assert cfg["gates"]["spec"]["attesters"] == []  # autonomy default: people sign
    assert "prd" not in cfg["gates"] and "harness" in cfg["gates"]  # meta gate not on a service repo
    # teams only: the evaluator reads their people live; every guarded path holds in every repo
    assert cfg["guarded_paths"] == [{"path": ".github/", "decider_team": "shop-rel"},
                                    {"path": ".prayog/", "decider_team": "shop-rel"}]
    assert cfg["verifiers_team"] == "shop-qa" and cfg["agents"] == ["shop-bot"]
    assert not any("deciders" in r for r in [*cfg["gates"].values(), *cfg["guarded_paths"]])
    assert "verifiers" not in cfg and "owners" not in cfg
    assert cfg["role_checks"]["feature"] == ["policy-gate", "policy-review"]
    assert "policy-audit" in cfg["role_checks"]["integration"]
    assert cfg["kind_gates"]["harness"] == ["harness"]
    assert cfg["token_secret"] == LOCK["decider_source"]["token_secret"] and "decider_source" not in cfg
    assert cfg["org"] == "acme"
    assert cfg["autonomy"]["sign"]["integrate"]["*"] == "agent" and cfg["autonomy"]["sign"]["spec"]["*"] == "human"
    assert set(cfg["autonomy"]) == set(LOCK["autonomy"]["acts"]) | {"authorize"} and cfg["autonomy"]["review"]["*"] == "agent"
    assert cfg["autonomy"]["authorize"]["*"] == "human" and cfg["gate_lanes"] == LOCK["gate_lanes"]
    assert cfg["kind_flows"]["bug"] == {"flow": "shortcut-if-single-task", "integrate_decider": "release-decider"}
    assert cfg["kind_flows"]["spike"] == {"flow": "none"}
    assert "verifiers_team" not in _config(_gov())  # absent without a verifier team
    meta = _config(_gov(), "shop-meta", "meta")
    assert meta["guarded_paths"] == cfg["guarded_paths"]


def test_the_pinned_evaluator_takes_the_policy_json() -> None:
    """The policy.json launchpad renders is one the pinned prayog-skills' evaluator loads (its schema_version and
    shape), and judges once it has read the teams."""
    from launchpad.v3.rules import rules
    r = rules(LOCK)
    for gov, repo, role in ((_gov(), "shop-api", "service"), (_gov(), "shop-meta", "meta")):
        cfg = r.check_config(json.loads(json.dumps(_config(gov, repo, role))))
        r.fill_teams(cfg, lambda team: MEMBERS.get(team, []))
        assert cfg["gates"] and all(g["deciders"] == MEMBERS[g["decider_team"]] for g in cfg["gates"].values())


def test_an_old_policy_json_is_refused_by_the_pinned_evaluator() -> None:
    """Negative: a schema-1 policy.json (people listed, no token secret) is refused with the fix."""
    from launchpad.v3.rules import rules
    r = rules(LOCK)
    old = {**_config(_gov()), "schema_version": 1}
    with pytest.raises(r.ConfigError, match="schema"):
        r.check_config(old)


def test_integrate_decider_per_kind_comes_from_governance() -> None:
    gov = _gov({"kind_flows": {"chore": {"integrate_decider": "housekeeping-decider"}}})
    cfg = _config(gov)
    assert cfg["gates"]["integrate"]["kinds"]["chore"] == {"decider_team": "shop-ops"}


def test_generated_workflows_follow_the_contract() -> None:
    gov = _gov()
    files = generated_files(LOCK, gov, _config(gov))
    ev = LOCK["evaluator"]
    for f in ev["files"]:  # the pinned prayog-skills' code, as the lock carries it; no copy of launchpad's
        assert files[f"{ev['dir']}/{f}"] == ev["sources"][f]
    assert ".github/prayog/policy_eval.py" not in files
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
    assert steps[1]["run"] == "PYTHONPATH=.github/prayog python3 -m prayog.ci.github evaluate"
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
            assert step["if"] == "${{ hashFiles('.github/prayog/prayog/ci/github.py') == '' }}"
            if workspace:
                continue
        if "uses" in step:
            assert step["with"]["sparse-checkout"] == ".github/prayog" and not step["with"]["persist-credentials"]
            ref = refs[step["with"]["ref"]]
            workspace = ref if trees.get(ref) else ""
            continue
        assert 'if [ ! -f .github/prayog/prayog/ci/github.py ]' in step["run"]
        assert "PYTHONPATH=.github/prayog python3 -m prayog.ci.github" in step["run"]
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


def test_the_contract_token_secret_reaches_the_workflows() -> None:
    gov = _gov()
    files = generated_files(LOCK, gov, _config(gov))
    secret = LOCK["decider_source"]["token_secret"]
    for wf in (".github/workflows/policy.yml", ".github/workflows/policy-audit.yml"):
        assert f"secrets.{secret}" in files[wf]
    assert json.loads(files[".github/prayog/policy.json"])["token_secret"] == secret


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
                c["integration_id"] = None  # a ruleset: ci unpinned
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
    assert "task PR (" not in out and "integrate PR (" not in out and "not checked on GitHub" in out
    assert "decider lists" not in out  # no file lists people: the evaluator reads the teams live
    cfg = json.loads((repo / ".github/prayog/policy.json").read_text(encoding="utf-8"))
    cfg["gates"]["integrate"]["needs"] = ["something else"]
    (repo / ".github/prayog/policy.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    fix = _print_policy_checks(repo, "acme", "shop-api", gov, h, "--repo shop-api")
    assert fix == "launchpad apply-harness --repo shop-api --apply"
    out = capsys.readouterr().out
    assert ".github/prayog/policy.json (differs)" in out


class _Forge:
    """A fake forge: canned GET responses by path (anything else is empty); records each path read."""

    def __init__(self, data: dict) -> None:
        self.data = data
        self.read: list[str] = []

    def rest(self, method, path, **kwargs):
        self.read.append(path)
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


def test_status_never_reads_delivery(tmp_path, capsys, monkeypatch) -> None:
    """Negative test (#202): status reports setup only — it never reads pull requests, issues (policy-audit
    findings) or bypassed pushes, even with a token and open pull requests by unlisted bots on the forge."""
    from types import SimpleNamespace

    import launchpad.github_client as ghc
    from launchpad.commands.status import _print_policy_checks

    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    forge = _Forge(FORGE)
    monkeypatch.setattr(ghc, "GitHubClient", lambda dry_run=False: forge)
    gov = _gov({"agents": [{"login": "shop-bot", "type": "machine-user", "model": "m1"}]})
    repo = tmp_path / "shop-api"
    repo.mkdir()
    _print_policy_checks(repo, "acme", "shop-api", gov, SimpleNamespace(delivery_roles=ROLES), "--repo shop-api")
    out = capsys.readouterr().out
    delivery = [p for p in forge.read if re.search(r"/(pulls|issues)\b|rule-suites", p)]
    assert not delivery, f"status read delivery: {delivery}"
    assert "octo-agent[bot]" not in out and "#12" not in out and "finding" not in out and "bypassed" not in out


def test_policy_json_carries_every_branch_kind_and_the_containment_rule_from_the_lock() -> None:
    cfg = _config(_gov())
    b = cfg["branches"]
    assert b["integrate"] == LOCK["branches"]["integrate"] and b["accepts"]["integration"] == ["work", "integrate", "lane", "contract_lane"]
    assert b["match_order"][-1] == "work" and set(b["match_order"]) == {"work", "task", "closeout", "integrate", "feature", "lane", "contract_lane"}
    assert cfg["routes"]["integrate"] == {"from": "integrate", "into": "integration"}
    rule = LOCK["gates"]["integrate"]["contains"]
    assert cfg["gates"]["integrate"]["contains"] == {k: rule[k] for k in ("branch", "applies_to", "refuses")}


def test_policy_json_carries_the_item_id_formats_and_codes() -> None:
    cfg = _config(_gov({"item_ids": {"spike": "SPK-{repo}-{issue}"}}))
    for key in ("item_ids", "programme_code", "repo_codes"):
        assert key in LOCK["policy_json"]["shape"] and key in cfg, key
    assert cfg["item_ids"] == {**LOCK["item_id"]["formats"], "spike": "SPK-{repo}-{issue}"}
    assert cfg["programme_code"] == "SHOP" and cfg["repo_codes"] == {"shop-meta": "META", "shop-api": "API"}
    assert cfg["board_marker"] == LOCK["board"]["marker"]  # read from the lock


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


def test_a_launchpad_change_never_numbers_across_repos_or_reserves_a_branch(tmp_path, monkeypatch) -> None:
    """Negative test (#204): launchpad numbers its own change from this repo only — never the programme's other
    clones or GitHub — and printing the command creates no branch and writes no git config."""
    import subprocess

    import launchpad.github_client as ghc
    from launchpad.v3.pr_hint import next_item_id, pr_command

    def git(cwd, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout

    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(ghc, "GitHubClient", lambda *a, **k: (_ for _ in ()).throw(AssertionError("read GitHub")))
    for name in ("shop-meta", "shop-api"):
        (tmp_path / name).mkdir()
        git(tmp_path / name, "init", "-q", "-b", "develop")
        git(tmp_path / name, "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "i")
    git(tmp_path / "shop-meta", "branch", "harness/HARNESS-SHOP-007")  # another repo's id: not counted
    api = tmp_path / "shop-api"
    assert next_item_id(api, LOCK, _gov(), "shop-api") == "HARNESS-SHOP-001"
    before = (git(api, "branch", "--list"), git(api, "config", "--list", "--local"))
    cmd = pr_command(api, ["prayog-skills"], lock=LOCK, gov=_gov(), repo="shop-api", integration="develop")
    assert "git switch -c harness/HARNESS-SHOP-001" in cmd and "gh pr create --base develop" in cmd
    assert (git(api, "branch", "--list"), git(api, "config", "--list", "--local")) == before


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
    """on a stale work branch (its prayog-skills checkout behind the integration branch's pin),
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
    cfg = policy_config(new, gov, "shop-api", repo_role="service", delivery_roles=ROLES)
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
