"""Governance schema read from the contract's governance: block (8.17L #138, #126, #129, #130, #140, #141)."""

from __future__ import annotations

import copy

import pytest

from launchpad.schema.errors import SchemaError
from launchpad.schema.governance import GovernanceSchema, unknown_contract_keys
from launchpad.v3.contract import load_lock
from launchpad.v3.governance_check import github_problems, governance_rows

LOCK = load_lock()


def _gov(extra: dict | None = None, repo: dict | None = None, lock: dict | None = None) -> GovernanceSchema:
    raw = {
        "org": "acme",
        "stack_profiles": {"meta-pm": "m", "python-backend": "p"},
        "teams": [{"name": "acme-eng"}, {"name": "acme-qa"}],
        "repos": {
            "shop-meta": {"stack": "meta-pm", "role": "meta", "teams": ["acme-eng"], "code": "META"},
            "shop-api": {"stack": "python-backend", "role": "service", "teams": ["acme-eng"], "code": "API",
                         **(repo or {})},
        },
        "programme_code": "SHOP",
        **(extra or {}),
    }
    raw = {k: v for k, v in raw.items() if v is not None}  # None drops a key
    raw["repos"]["shop-api"] = {k: v for k, v in raw["repos"]["shop-api"].items() if v is not None}
    return GovernanceSchema(raw, lock=lock or LOCK)


def _refused(match: str, **kwargs) -> SchemaError:
    with pytest.raises(SchemaError, match=match) as exc:
        _gov(**kwargs)
    assert exc.value.hint, f"refusal without a fix: {exc.value}"
    return exc.value


def test_defaults_come_from_the_contract() -> None:
    gov = _gov()
    assert gov.task_gate("shop-api") == LOCK["governance"]["task_gate"]["default"] == LOCK["task_gates"]["default"]
    assert gov.task_gate_needs("shop-api") == LOCK["task_gates"]["levels"][gov.task_gate("shop-api")]["needs"]
    assert gov.wave_signoff("shop-api") == LOCK["wave_signoff"]["default"]
    assert gov.required_checks("shop-api") == {"integration": ["ci"], "feature": ["ci"], "release": ["ci"]}
    assert gov.verify_independent is True and gov.verifiers == "none" and gov.agents == []
    assert gov.autonomy_summary() == {"sign": "human", "review": "agent", "verify": "human", "accept": "human"}
    assert gov.kind_flow("bug") == LOCK["kind_flows"]["bug"]
    assert gov.bypass == [] and gov.decider_source == {"type": "generated"}


def test_values_are_read_from_the_lock_not_a_launchpad_list() -> None:
    lock = copy.deepcopy(LOCK)
    lock["task_gates"]["levels"]["paired"] = {"needs": ["verified", "approval", "approval"]}
    assert _gov(repo={"task_gate": "paired"}, lock=lock).task_gate("shop-api") == "paired"
    err = _refused("task_gate='paired' is invalid", repo={"task_gate": "paired"})
    assert "open | verified | reviewed | code-owner" in err.hint and "default: reviewed" in err.hint


def test_a_contract_key_launchpad_does_not_know_refuses_to_load() -> None:
    lock = copy.deepcopy(LOCK)
    lock["governance"]["escalation_sla"] = {"scope": "programme", "shape": "hours: int", "default": 24}
    lock["governance"]["repo_visibility"]["requirement"] = "paid-plan"
    assert unknown_contract_keys(lock) == ["repo_visibility", "escalation_sla"]
    with pytest.raises(SchemaError, match="escalation_sla") as exc:
        _gov({"escalation_sla": 4}, lock=lock)
    assert "launchpad release that pairs" in exc.value.hint
    assert unknown_contract_keys(LOCK) == []


def test_unknown_and_misplaced_keys_are_refused_with_the_fix() -> None:
    assert "remove them" in _refused("unknown keys: profile", extra={"profile": "github"}).hint
    assert "move it under repos.<name>" in _refused("unknown keys: task_gate", extra={"task_gate": "open"}).hint
    _refused("unknown keys: autonomy", repo={"autonomy": {}})


def test_per_repo_settings() -> None:
    gov = _gov(repo={"task_gate": "code-owner", "wave_signoff": "label",
                     "required_checks": {"feature": ["pytest", "bandit", "pytest"]}})
    assert gov.task_gate("shop-api") == "code-owner" and gov.task_gate("shop-meta") == "reviewed"
    assert gov.wave_signoff("shop-api") == "label"
    assert gov.required_checks("shop-api") == {"feature": ["pytest", "bandit"]}
    _refused("wave_signoff='weekly' is invalid", repo={"wave_signoff": "weekly"})
    _refused("'staging' is not a branch role", repo={"required_checks": {"staging": ["pytest"]}})
    _refused("must be a list of check names", repo={"required_checks": {"feature": "pytest"}})


def test_kind_flow_overrides() -> None:
    gov = _gov({"kind_flows": {"chore": {"integrate_decider": "housekeeping-decider"}, "bug": {"flow": "feature"}}})
    assert gov.kind_flow("chore")["integrate_decider"] == "housekeeping-decider"
    assert gov.kind_flow("bug")["flow"] == "feature" and gov.kind_flow("bug")["done_at"] == "integrate"
    _refused("spike builds nothing", extra={"kind_flows": {"spike": {"flow": "feature"}}})
    _refused("not a building flow", extra={"kind_flows": {"bug": {"flow": "none"}}})
    _refused("not a decider", extra={"kind_flows": {"bug": {"integrate_decider": "cto"}}})
    _refused("may set only", extra={"kind_flows": {"bug": {"done_at": "closure"}}})
    _refused("not a kind", extra={"kind_flows": {"epic": {"flow": "feature"}}})


AGENT = {"login": "shop-agent[bot]", "type": "app", "model": "model-x"}


def test_agents() -> None:
    gov = _gov({"agents": [AGENT, {"login": "shop-bot", "type": "machine-user", "model": "model-y"}]})
    assert gov.agent_logins == ["shop-agent[bot]", "shop-bot"]
    _refused("type='robot' is invalid", extra={"agents": [{**AGENT, "type": "robot"}]})
    _refused("must have exactly", extra={"agents": [{"login": "x", "type": "app"}]})
    _refused("listed twice", extra={"agents": [AGENT, AGENT]})
    _refused("not a GitHub login", extra={"agents": [{**AGENT, "login": "not a login"}]})


def test_autonomy_resolution_and_refusals() -> None:
    gov = _gov({"agents": [AGENT], "autonomy": {
        "sign": {"prd": {"*": "human"}, "spec": {"*": "agent"}, "integrate": {"*": "human", "bug": "agent"}},
        "verify": {"*": "agent"}}})
    assert gov.autonomy_for("sign", "initiative", "spec") == "agent"
    assert gov.autonomy_for("sign", "bug", "integrate") == "agent"
    assert gov.autonomy_for("sign", "initiative", "integrate") == "human"
    assert gov.autonomy_for("sign", "bug", "release") == "human"  # contract default
    assert gov.autonomy_for("verify", "bug") == "agent" and gov.autonomy_for("review", "bug") == "agent"
    _refused("'deploy' is not an act", extra={"autonomy": {"deploy": {"*": "human"}}})
    _refused("'task' is not a gate a decider signs", extra={"autonomy": {"sign": {"task": {"*": "agent"}}}})
    _refused("'robot' is invalid", extra={"autonomy": {"verify": {"*": "robot"}}})
    _refused("'epic' is not a kind", extra={"autonomy": {"verify": {"epic": "agent"}}})


def test_verifiers_and_independence() -> None:
    gov = _gov({"verifiers": "acme-qa", "verify_independent": False})
    assert gov.verifiers == "acme-qa" and gov.verify_independent is False
    _refused("not a team declared", extra={"verifiers": "qa-guild"})
    _refused("verify_independent='yes' is invalid", extra={"verify_independent": "yes"})


def test_bypass_is_declared_from_the_contract_shape_and_never_an_agent() -> None:
    gov = _gov({"bypass": [{"type": "org-admin"}, {"type": "team", "actor": "acme-eng", "mode": "pull-request"}]})
    assert [(b["type"], b["actor"], b["mode"], b["actor_type"], b["bypass_mode"]) for b in gov.bypass] == [
        ("org-admin", "", "always", "OrganizationAdmin", "always"),
        ("team", "acme-eng", "pull-request", "Team", "pull_request")]
    _refused("not declared under teams", extra={"bypass": [{"type": "team", "actor": "ops"}]})
    _refused("agents never hold bypass",
             extra={"agents": [AGENT], "bypass": [{"type": "integration", "actor": "shop-agent"}]})
    _refused("org-admin takes no actor", extra={"bypass": [{"type": "org-admin", "actor": "x"}]})
    err = _refused("must be", extra={"bypass": [{"type": "repo-role", "actor": "admin"}]})
    assert "team | repository-role | integration | org-admin" in err.hint


def test_repo_visibility_is_a_preflight_check_not_a_setting() -> None:
    _refused("checks public-repo-or-paid-plan at preflight", extra={"repo_visibility": "optional"})


def test_decider_source() -> None:
    gov = _gov({"decider_source": {"type": "app-token", "secret": "POLICY_APP_TOKEN"}})
    assert gov.decider_source == {"type": "app-token", "secret": "POLICY_APP_TOKEN"}
    _refused("not a secret name", extra={"decider_source": {"type": "app-token"}})
    _refused("decider_source must be", extra={"decider_source": "generated"})


def test_reviewers_extra() -> None:
    gov = _gov(repo={"reviewers_extra": ["src/payments/  @acme-qa blocking", "docs/runbooks/ @someone advisory"]})
    assert gov.reviewers_extra("shop-api") == ["src/payments/ @acme/acme-qa blocking",
                                               "docs/runbooks/ @someone advisory"]
    _refused("not a REVIEWERS line", repo={"reviewers_extra": ["src/ acme-qa blocking"]})
    _refused("catch-all blocking", repo={"reviewers_extra": ["* @acme-qa blocking"]})
    _refused("already has a contract reviewer line", repo={"reviewers_extra": ["docs/spec/ @acme-qa blocking"]})


def test_teams_are_visible() -> None:
    _refused("wants every team visible", extra={"teams": [{"name": "acme-eng", "privacy": "secret"}]})


def test_status_rows_show_the_task_gate_and_flow_per_repo() -> None:
    gov = _gov(repo={"task_gate": "code-owner", "wave_signoff": "label"})
    api = dict((t.split(":")[0], (m, t)) for m, t in governance_rows(gov, "shop-api", LOCK))
    assert "code-owner" in api["task gate"][1] and "code-owner-approval" in api["task gate"][1]
    assert "label" in api["wave sign-off"][1]
    assert "shortcut-if-single-task (bug, chore)" in api["flow"][1]
    meta = dict((t.split(":")[0], (m, t)) for m, t in governance_rows(gov, "shop-meta", LOCK))
    assert meta["task gate"][0] == "–" and "wave sign-off" not in meta
    warn = [t for m, t in governance_rows(_gov({"autonomy": {"verify": {"*": "agent"}}}), "shop-api", LOCK) if m == "!"]
    assert warn and " — add the agent identities" in warn[0]


def test_status_autonomy_row_shows_per_gate_overrides() -> None:
    gov = _gov({"autonomy": {"sign": {"*": {"*": "human"}, "spec": {"*": "agent"}, "integrate": {"bug": "agent"}}}})
    row = next(t for _, t in governance_rows(gov, "shop-api", LOCK) if t.startswith("autonomy:"))
    assert row.startswith("autonomy: sign human (spec agent; integrate bug agent), review agent")


def test_policy_names_integration_and_release_branches_only() -> None:
    assert _gov(extra={"policy": {"integration_branch": "develop", "release_branch": "main"}}).policy["release_branch"] == "main"
    _refused("policy.default_branch is not a policy key", extra={"policy": {"default_branch": "main"}})


class _GH:
    def __init__(self, data: dict[str, object]) -> None:
        self.data = data

    def rest(self, method: str, path: str, **kwargs):
        if path not in self.data:
            raise RuntimeError(404)
        return self.data[path]


def test_github_problems_name_the_fix() -> None:
    gov = GovernanceSchema({
        "org": "acme", "stack_profiles": {"p": "p"},
        "teams": [{"name": "acme-eng"}, {"name": "acme-rel"}],
        "programme_code": "SHOP",
        "repos": {"shop-api": {"stack": "p", "teams": ["acme-eng"], "visibility": "private", "code": "API"}},
        "agents": [AGENT, {"login": "shop-bot", "type": "machine-user", "model": "m"},
                   {"login": "ghost-bot", "type": "machine-user", "model": "m"}],
        "bypass": [{"type": "team", "actor": "acme-rel"}],
    }, lock=LOCK)
    gh = _GH({
        "/orgs/acme": {"plan": {"name": "free"}},
        "/orgs/acme/teams/acme-eng": {"privacy": "secret"},
        "/orgs/acme/teams/acme-rel": {"privacy": "closed"},
        "/repos/acme/shop-api/rulesets": [{"id": 1}],
        "/repos/acme/shop-api/rulesets/1": {"bypass_actors": [{"actor_type": "Integration", "actor_id": 77}]},
        "/users/shop-agent%5Bbot%5D": {"login": "shop-agent[bot]"},
        "/apps/shop-agent": {"id": 77},
        "/users/shop-bot": {"login": "shop-bot"},
        "/orgs/acme/memberships/shop-bot": {"role": "admin"},
        "/orgs/acme/teams/acme-rel/memberships/shop-bot": {"state": "active"},
        "/orgs/acme/installations": {"installations": [
            {"app_slug": "shop-agent", "permissions": {"pull_requests": "write", "issues": "read"}}]},
    })
    probs = github_problems(gh, gov, "shop-api", LOCK)
    text = "\n".join(p for p, _ in probs)
    assert "GitHub Free" in text and "advisory" in text
    assert "acme-eng is secret" in text
    assert "ghost-bot does not exist" in text
    assert "shop-bot is an owner" in text and "shop-bot is in acme-rel, a bypass team" in text
    assert "shop-agent[bot] is a bypass actor" in text
    assert "shop-agent[bot] cannot act as autonomy allows (it lacks issues write)" in text
    assert all(fix for _, fix in probs) and all(" — " in p for p, _ in probs), probs


def test_status_flags_merge_settings_apply_rulesets_did_not_set() -> None:
    from launchpad.v3.governance_check import merge_settings_problems
    fix = "launchpad apply-rulesets --repo shop-api --apply"
    good = {"allow_merge_commit": True, "allow_squash_merge": False, "allow_rebase_merge": False,
            "delete_branch_on_merge": True}
    assert merge_settings_problems(good, LOCK, fix) == []
    probs = merge_settings_problems({**good, "delete_branch_on_merge": False}, LOCK, fix)
    assert len(probs) == 1 and "not deleted on merge" in probs[0][0] and probs[0][1] == fix
    kinds = ", ".join(LOCK["branches"]["delete_on_merge"])
    assert f"deletes {kinds} branches" in probs[0][0] and "feature" not in kinds  # the lock's list, integrate in it
    probs = merge_settings_problems({**good, "allow_squash_merge": True}, LOCK, fix)
    assert len(probs) == 1 and "squash" in probs[0][0]
    assert all(" — " in p for p, _ in probs)


def test_apply_rulesets_deletes_head_branches_on_merge(monkeypatch) -> None:
    from launchpad import github_ops
    sent = []

    class _Client:
        def rest(self, method, path, json_body=None, **_):
            sent.append((method, path, json_body))

    github_ops.ensure_merge_commit_only(_Client(), "acme", "shop-meta", delete_branch_on_merge=True)
    assert sent == [("PATCH", "/repos/acme/shop-meta", {"allow_merge_commit": True, "allow_squash_merge": False,
                                                         "allow_rebase_merge": False, "delete_branch_on_merge": True})]
    assert LOCK["branches"]["delete_on_merge"]  # apply-rulesets passes it from the contract, for every repo


def test_init_client_creates_teams_visible_to_the_org() -> None:
    from launchpad import github_ops

    gov = _gov()
    assert {t.privacy for t in gov.teams} == {"closed"}  # GitHub's value for a team visible to the org

    class _Client:
        def __init__(self) -> None:
            self.posts: list[tuple[str, dict]] = []

        def rest(self, method, path, json_body=None, **kwargs):
            if method == "GET":
                raise github_ops.GitHubError("not found", 404)
            self.posts.append((path, json_body))
            return {}

    client = _Client()
    for team in gov.teams:  # what init-client calls for each repo team (forge.ensure_team → github_ops)
        github_ops.ensure_team(client, "acme", team.name, description=team.description, privacy=team.privacy)
    assert client.posts and all(body["privacy"] == "closed" for _, body in client.posts)


def test_the_seeded_ci_job_is_required_by_default(tmp_path) -> None:
    """launchpad#160: the programme's `ci` (the seeded workflow's job) is required on every branch role its pull
    requests run on, unless the repo sets required_checks (`{}` requires none)."""
    from launchpad.schema.governance import seeded_ci_checks
    assert seeded_ci_checks(LOCK) == {"integration": ["ci"], "feature": ["ci"], "release": ["ci"]}
    wf = tmp_path / "ci.yml"
    wf.write_text("on:\n  pull_request:\n    branches: [develop]\njobs:\n  test:\n    name: unit\n", encoding="utf-8")
    assert seeded_ci_checks(LOCK, wf) == {"integration": ["unit"]}
    assert seeded_ci_checks(LOCK, tmp_path / "none.yml") == {}
    assert _gov(repo={"required_checks": {}}).required_checks("shop-api") == {}
    assert _gov(repo={"required_checks": {"feature": ["pytest"]}}).required_checks("shop-api") == {"feature": ["pytest"]}


def test_a_meta_repo_gets_no_seeded_ci_so_ci_is_not_required_there() -> None:
    """launchpad#164 LC1: apply-harness seeds the CI workflow into code repos only; requiring its `ci` on meta
    would block every meta pull request."""
    from launchpad.schema.governance import seeds_ci
    gov = _gov()
    assert gov.required_checks("shop-meta") == {}
    assert gov.required_checks("shop-api") == {"integration": ["ci"], "feature": ["ci"], "release": ["ci"]}
    assert not seeds_ci("meta") and seeds_ci("service") and seeds_ci("frontend")


# ── item ids (#162): formats per kind and the codes they name, from the lock ────


def test_item_id_formats_come_from_the_contract_with_the_programmes_overrides() -> None:
    gov = _gov()
    assert gov.item_ids == LOCK["item_id"]["formats"]
    assert gov.programme_code == "SHOP" and gov.repo_codes == {"shop-meta": "META", "shop-api": "API"}
    gov = _gov({"item_ids": {"spike": "SPK-{repo}-{issue}"}})
    assert gov.item_ids["spike"] == "SPK-{repo}-{issue}" and gov.item_ids["bug"] == LOCK["item_id"]["formats"]["bug"]
    lock = copy.deepcopy(LOCK)
    lock["item_id"]["formats"]["bug"] = "DEF-{repo}-{issue}"
    assert _gov(lock=lock).item_ids["bug"] == "DEF-{repo}-{issue}"  # read from the lock, not launchpad


@pytest.mark.parametrize("formats, match", [
    ({"story": "S-{prog}-{nnn}"}, "'story' is not a kind of the contract"),
    ({"bug": "BUG-{repo}-{id}"}, r"names \{id\}, which is not a placeholder"),
    ({"bug": "BUG-{repo}-{nn}"}, r"names \{nn\}, which is not a placeholder"),
    ({"bug": "BUG_{repo}_{issue}"}, "renders BUG_API_31, which is not an item id"),
    ({"bug": "B" * 60 + "-{repo}-{issue}"}, "longer than 64 characters"),
    ({"bug": ""}, "must be an id format"),
])
def test_item_id_formats_are_refused_with_the_fix(formats, match) -> None:
    _refused(match, extra={"item_ids": formats})


def test_a_longer_number_run_counts_as_nnn() -> None:
    assert _gov({"item_ids": {"spike": "SPK-{prog}-{nnnn}"}}).item_ids["spike"] == "SPK-{prog}-{nnnn}"


def test_codes_are_required_when_a_format_names_them() -> None:
    raw_extra = {"programme_code": None}
    err = _refused("programme_code is required: the item id format of initiative, enhancement, \\* names "
                   "\\{prog\\}", extra=raw_extra)
    assert "set programme_code: SHOP" in err.hint and "drop {prog}" in err.hint  # the programme, not the org acme
    err = _refused("repos.shop-api.code is required", repo={"code": None})
    assert "set repos.shop-api.code: API" in err.hint  # recommended from the name, programme prefix dropped
    no_prog = {k: "X-{repo}-{issue}" for k in ("initiative", "enhancement", "*")}
    assert _gov({"programme_code": None, "item_ids": no_prog}).programme_code == ""


@pytest.mark.parametrize("extra, repo, match", [
    ({"programme_code": "shop"}, None, "programme_code='shop' is not a code"),
    ({"programme_code": "S"}, None, "programme_code='S' is not a code"),
    ({}, {"code": "api"}, "repos.shop-api.code='api' is not a code"),
    ({}, {"code": "META"}, "repos.shop-api.code='META' is also the code of shop-meta"),
])
def test_codes_are_refused_with_the_fix(extra, repo, match) -> None:
    _refused(match, extra=extra, repo=repo)


def test_a_placeholder_launchpad_cannot_check_refuses_to_load() -> None:
    lock = copy.deepcopy(LOCK)
    lock["item_id"]["placeholders"].append("team")
    assert unknown_contract_keys(lock) == ["item_ids"]


def test_the_programme_code_is_recommended_from_the_programme_slug(tmp_path) -> None:
    """launchpad#167: from programme.yaml beside governance (the programme), never from the org's initials."""
    raw = {"org": "drive-lab", "stack_profiles": {"meta-pm": "m"}, "teams": [{"name": "eng"}],
           "repos": {"meta": {"stack": "meta-pm", "role": "meta", "teams": ["eng"], "code": "META"}}}
    gov_path = tmp_path / "governance-drive-lab.yaml"
    with pytest.raises(SchemaError) as exc:
        GovernanceSchema(raw, path=str(gov_path), lock=LOCK)
    assert "set programme_code: DL" in exc.value.hint  # no programme.yaml, one repo: the org is all there is
    (tmp_path / "programme.yaml").write_text("programme: Tea Stall\nprogramme_slug: tea-stall\n", encoding="utf-8")
    with pytest.raises(SchemaError) as exc:
        GovernanceSchema(raw, path=str(gov_path), lock=LOCK)
    assert "set programme_code: TS" in exc.value.hint


def test_code_recommendations() -> None:
    from launchpad.schema.governance import suggest_code
    assert suggest_code("shop-search") == "SS" and suggest_code("shop-search-api", "shop-search") == "API"
    assert suggest_code("shop-meta", "shop") == "META" and suggest_code("order-service") == "OS"
    assert suggest_code("kola") == "KOLA" and suggest_code("x") == ""
    assert suggest_code("a-very-long-name-with-many-words-in-it-x") == "AVLNWMWIIX"  # at most 10 characters


def test_status_shows_the_item_id_formats_and_codes() -> None:
    rows = dict((text.split(":", 1)[0], text) for _, text in governance_rows(_gov(), "shop-api", LOCK))
    assert "initiative INIT-{prog}-{nnn}" in rows["item ids"] and "* {KIND}-{prog}-{nnn}" in rows["item ids"]
    assert "programme code SHOP, repo code API" in rows["item ids"]
