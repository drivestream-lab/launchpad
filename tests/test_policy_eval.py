"""The generated policy checks' evaluator, offline (#125-#130, #140): every verdict from facts."""

from __future__ import annotations

import pytest

from launchpad.v3 import policy_eval as pe
from launchpad.v3.policy_eval import Facts
from test_v3_policies import LOCK as LOCK_FOR_FILES, _config, _gov

HEAD = "a" * 40
OLD = "b" * 40
BOT = "shop-bot"
AGENTS = {"agents": [{"login": BOT, "type": "machine-user", "model": "m1"}]}


def cfg_for(extra: dict | None = None, repo: dict | None = None, name: str = "shop-api", role: str = "service"):
    return _config(_gov({**AGENTS, **(extra or {})}, repo=repo), name, role)


def facts(head_ref: str, base_ref: str, **kw) -> Facts:
    return Facts(number=7, head_sha=HEAD, head_ref=head_ref, base_ref=base_ref, opener=kw.pop("opener", "dev"),
                 commits=kw.pop("commits", [{"author": "dev", "parents": ["x"]}]), **kw)


def approve(user: str, sha: str = HEAD) -> dict:
    return {"user": user, "state": "APPROVED", "commit_id": sha}


def attestation(gate: str, head: str = HEAD) -> str:
    return f"signed\n```yaml\nattestation:\n  item: INIT-SHOP-012\n  kind: initiative\n  gate: {gate}\n  head: {head}\n  stamp:\n    act: sign\n```\n"


def verdicts(cfg, f) -> dict[str, pe.Verdict]:
    return {v.context: v for v in pe.evaluate(cfg, f)}


TASK = "initiative/INIT-SHOP-012-TSK-W1-01"
FEATURE = "feature/INIT-SHOP-012"


@pytest.mark.parametrize("ref, kind", [
    (TASK, "task"), ("initiative/INIT-SHOP-012-W1", "closeout"), ("initiative/INIT-SHOP-012", "work"),
    (FEATURE, "feature"), ("harness/PIN-7fdf7d0", "work"), ("develop", "integration"), ("main", "release"),
    ("random", None), ("initiative/x", None),
])
def test_branches_classify_from_the_contract(ref, kind) -> None:
    got = pe.classify(ref, cfg_for())
    assert (got or {}).get("type") == kind
    if kind == "task":
        assert got["id"] == "INIT-SHOP-012" and got["task"] == "TSK-W1-01" and got["wave"] == "1"


@pytest.mark.parametrize("head, base, name_ok, source_ok", [
    (TASK, FEATURE, True, True),
    (TASK, "feature/INIT-SHOP-099", True, False),   # another item's feature branch
    (TASK, "develop", True, False),                 # initiative is not a shortcut kind
    ("incident-fix/INIT-SHOP-013-TSK-W1-01", "develop", True, True),  # shortcut kind flow
    (FEATURE, "develop", True, True),
    (FEATURE, "main", False, False),
    ("develop", "main", True, True),
    ("hotfix", "develop", False, False),
])
def test_branch_name_and_merge_source(head, base, name_ok, source_ok) -> None:
    cfg = cfg_for()
    ok, why = pe.branch_name_verdict(head, base, cfg)
    assert ok is name_ok, why
    ok, why = pe.merge_source_verdict(head, base, cfg)
    assert ok is source_ok, why
    if not ok:
        assert " — " in why  # every refusal names its fix


def test_task_gate_open_needs_nothing() -> None:
    v = verdicts(cfg_for(repo={"task_gate": "open"}), facts(TASK, FEATURE))
    assert v["policy-review"].ok and v["policy-gate"].ok and "n/a" in v["policy-gate"].why
    assert "policy-audit" not in v  # the feature ruleset does not require it


def _verified_by(actor: str) -> dict:
    return {"labels": ["task/verified"], "label_events": [{"event": "labeled", "label": "task/verified", "actor": actor}]}


def test_task_gate_verified() -> None:
    cfg = cfg_for(repo={"task_gate": "verified"})
    assert not verdicts(cfg, facts(TASK, FEATURE))["policy-review"].ok
    v = verdicts(cfg, facts(TASK, FEATURE, **_verified_by("dev")))["policy-review"]
    assert not v.ok and "set by an author" in v.why
    assert not verdicts(cfg, facts(TASK, FEATURE, **_verified_by(BOT)))["policy-review"].ok  # verify: human
    assert verdicts(cfg, facts(TASK, FEATURE, **_verified_by("quinn")))["policy-review"].ok
    agent_ok = cfg_for({"autonomy": {"verify": {"*": "agent"}}}, repo={"task_gate": "verified"})
    assert verdicts(agent_ok, facts(TASK, FEATURE, **_verified_by(BOT)))["policy-review"].ok


def test_task_gate_reviewed_needs_a_fresh_independent_approval() -> None:
    cfg = cfg_for()  # default: reviewed
    base = _verified_by("quinn")
    assert not verdicts(cfg, facts(TASK, FEATURE, **base, reviews=[approve("ana", OLD)]))["policy-review"].ok
    coauthor = [{"author": "dev", "parents": ["x"]}, {"author": "ana", "parents": ["y"]}]
    v = verdicts(cfg, facts(TASK, FEATURE, **base, commits=coauthor, reviews=[approve("ana")]))["policy-review"]
    assert not v.ok and "non-author" in v.why  # independence covers commit authors
    merge = [{"author": "dev", "parents": ["x"]}, {"author": "ana", "parents": ["y", "z"]}]
    assert verdicts(cfg, facts(TASK, FEATURE, **base, commits=merge, reviews=[approve("ana")]))["policy-review"].ok
    assert verdicts(cfg, facts(TASK, FEATURE, **base, reviews=[approve(BOT)]))["policy-review"].ok  # review: agent
    blocked = [approve("ana"), {"user": "raj", "state": "CHANGES_REQUESTED", "commit_id": HEAD}]
    assert not verdicts(cfg, facts(TASK, FEATURE, **base, reviews=blocked))["policy-review"].ok


def test_task_gate_code_owner_uses_the_owner_map() -> None:
    cfg = cfg_for(repo={"task_gate": "code-owner"})
    files = [{"filename": "docs/spec/INIT-SHOP-012/spec.md", "status": "modified"},
             {"filename": "src/api.py", "status": "modified"}]
    base = {**_verified_by("quinn"), "files": files}
    assert verdicts(cfg, facts(TASK, FEATURE, **base, reviews=[approve("ana")]))["policy-review"].ok
    v = verdicts(cfg, facts(TASK, FEATURE, **base, reviews=[approve("quinn")]))["policy-review"]
    assert not v.ok and "shop-arch" in v.why


@pytest.mark.parametrize("path, pattern, hit", [
    ("docs/spec/x.md", "docs/spec/", True), ("a/docs/spec/x.md", "docs/spec/", False),  # middle slash anchors
        ("a/apps/x.md", "apps/", True),
    ("docs/spec/x.md", "/docs/spec/", True), ("a/docs/spec/x.md", "/docs/spec/", False),
    ("src/app.py", "*.py", True), ("src/app.py", "/*.py", False), ("x/y/z.md", "x/**/z.md", True),
    ("x/z.md", "x/**/z.md", True), ("docs/specs/x.md", "docs/spec/", False), ("anything", "*", True),
    (".github/workflows/policy.yml", ".github/", True),
])
def test_code_owner_globbing(path, pattern, hit) -> None:
    assert pe.path_matches(path, pattern) is hit


def test_github_changes_need_the_guard_decider_at_every_level() -> None:
    cfg = cfg_for(repo={"task_gate": "open"})
    f = facts(TASK, FEATURE, files=[{"filename": ".github/workflows/ci.yml", "status": "modified"}])
    v = verdicts(cfg, f)["policy-review"]
    assert not v.ok and "shop-rel" in v.why
    f.reviews = [approve("rel")]
    assert verdicts(cfg, f)["policy-review"].ok


def test_integrate_needs_the_decider_or_an_allowed_attestation() -> None:
    cfg = cfg_for({"autonomy": {"sign": {"integrate": {"*": "agent"}}}})
    v = verdicts(cfg, facts(FEATURE, "develop"))
    assert not v["policy-gate"].ok and "shop-rel" in v["policy-gate"].why and BOT in v["policy-gate"].why
    assert v["policy-review"].ok and v["policy-audit"].ok
    assert verdicts(cfg, facts(FEATURE, "develop", reviews=[approve("rel")]))["policy-gate"].ok
    assert not verdicts(cfg, facts(FEATURE, "develop", reviews=[approve("ana")]))["policy-gate"].ok
    note = {"author": BOT, "body": attestation("integrate"), "editor": None, "url": "u"}
    assert verdicts(cfg, facts(FEATURE, "develop", notes=[note]))["policy-gate"].ok
    for bad in ({**note, "body": attestation("integrate", OLD)}, {**note, "editor": "dev"},
                {**note, "body": attestation("spec")}, {**note, "author": "pat"}):
        v = verdicts(cfg, facts(FEATURE, "develop", notes=[bad]))["policy-gate"]
        assert not v.ok and "ignored" in v.why
    author = facts(FEATURE, "develop", notes=[note], commits=[{"author": BOT, "parents": ["x"]}])
    assert not verdicts(cfg, author)["policy-gate"].ok


def test_people_sign_by_default() -> None:
    note = {"author": BOT, "body": attestation("integrate"), "editor": None, "url": "u"}
    assert not verdicts(cfg_for(), facts(FEATURE, "develop", notes=[note]))["policy-gate"].ok


def test_an_open_audit_finding_holds_the_gate() -> None:
    f = facts(FEATURE, "develop", reviews=[approve("rel")], open_findings=["policy-audit: ungated change on x (abc)"])
    v = verdicts(cfg_for(), f)
    assert not v["policy-gate"].ok and not v["policy-audit"].ok and "close" in v["policy-audit"].why


def test_develop_accepts_a_task_branch_only_for_a_shortcut_kind() -> None:
    cfg = cfg_for()
    assert not verdicts(cfg, facts(TASK, "develop", reviews=[approve("rel")]))["policy-gate"].ok
    ok = verdicts(cfg, facts("incident-fix/INIT-SHOP-013-TSK-W1-01", "develop", reviews=[approve("rel")]))
    assert ok["policy-gate"].ok and "integrate" in ok["policy-gate"].why


def test_harness_pin_pr_passes_through_the_housekeeping_decider() -> None:
    cfg = cfg_for()
    pin = "harness/PIN-7fdf7d0"
    files = [{"filename": "prayog-skills", "status": "modified"}]
    v = verdicts(cfg, facts(pin, "develop", files=files))["policy-gate"]
    assert not v.ok and v.why.startswith("harness:") and "shop-ops" in v.why
    assert verdicts(cfg, facts(pin, "develop", files=files, reviews=[approve("ops")]))["policy-gate"].ok
    assert not verdicts(cfg, facts(pin, "develop", files=files, reviews=[approve("rel")]))["policy-gate"].ok
    agent = cfg_for({"autonomy": {"sign": {"harness": {"*": "agent"}}}})
    note = {"author": BOT, "body": attestation("harness"), "editor": None, "url": "u"}
    assert verdicts(agent, facts(pin, "develop", files=files, notes=[note]))["policy-gate"].ok
    wf = files + [{"filename": ".github/workflows/policy.yml", "status": "modified"}]
    assert not verdicts(cfg, facts(pin, "develop", files=wf, reviews=[approve("ops")]))["policy-gate"].ok
    assert verdicts(cfg, facts(pin, "develop", files=wf, reviews=[approve("ops"), approve("rel")]))["policy-gate"].ok


@pytest.mark.parametrize("setting", ["none", "label", "gate"])
def test_closeout_follows_wave_signoff(setting) -> None:
    cfg = cfg_for(repo={"wave_signoff": setting})
    closeout = "initiative/INIT-SHOP-012-W1"
    v = verdicts(cfg, facts(closeout, FEATURE))
    assert v["policy-review"].ok
    if setting == "none":
        assert v["policy-gate"].ok
        return
    assert not v["policy-gate"].ok
    if setting == "label":
        assert "wave/accepted" in v["policy-gate"].why
        assert verdicts(cfg, facts(closeout, FEATURE, wave_accepted=True))["policy-gate"].ok
    else:
        assert "shop-arch" in v["policy-gate"].why
        assert verdicts(cfg, facts(closeout, FEATURE, reviews=[approve("ana")]))["policy-gate"].ok


def test_meta_work_branch_picks_the_gate_by_its_signed_files() -> None:
    cfg = cfg_for(name="shop-meta", role="meta")
    prd = [{"filename": "docs/prd/INIT-SHOP-012.md", "status": "added"}]
    v = verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=prd, reviews=[approve("ops")]))
    assert not v["policy-gate"].ok and v["policy-gate"].why.startswith("prd:")
    assert verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=prd,
                               reviews=[approve("pat")]))["policy-gate"].ok
    closure = [{"filename": "docs/prd/INIT-SHOP-012.md", "status": "removed"}]
    v = verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=closure, reviews=[approve("ops")]))
    assert v["policy-gate"].ok and v["policy-gate"].why.startswith("closure:")


def test_release_pr_reports_the_integration_audit() -> None:
    cfg = cfg_for()
    v = verdicts(cfg, facts("develop", "main", reviews=[approve("rel")]))
    assert set(v) == {"policy-gate", "policy-audit"} and v["policy-gate"].ok and v["policy-audit"].ok


def test_not_governed_base_posts_nothing() -> None:
    assert pe.evaluate(cfg_for(), facts(TASK, "some-branch")) == []


def test_attestation_parsing() -> None:
    got = pe.parse_attestation(attestation("integrate"))
    assert got["gate"] == "integrate" and got["head"] == HEAD and "act" not in got
    assert pe.parse_attestation("```yaml\nother:\n  gate: x\n```") is None


PROV = {"creator": "github-actions[bot]", "run_id": "5"}
RUN = {"5": {"path": ".github/workflows/policy.yml", "event": "pull_request_target"}}


def test_audit_push() -> None:
    cfg = cfg_for()
    pr = {"number": 3, "head": OLD, "merged_by": "rel"}
    ok = {c: {"state": "success", **PROV} for c in ("policy-review", "policy-gate")}
    assert pe.audit_push(cfg, "develop", HEAD, "rel", pr, ok, RUN) == ""
    assert "without a merged pull request" in pe.audit_push(cfg, "develop", HEAD, "admin", None, {}, {})
    red = {**ok, "policy-gate": {"state": "failure", **PROV}}
    assert "policy-gate=failure" in pe.audit_push(cfg, "develop", HEAD, "rel", pr, red, RUN)
    forged = {**ok, "policy-gate": {"state": "success", "creator": "dev", "run_id": None}}
    assert "untrusted" in pe.audit_push(cfg, "develop", HEAD, "rel", pr, forged, RUN)
    other = {"5": {"path": ".github/workflows/evil.yml", "event": "pull_request"}}
    assert "untrusted" in pe.audit_push(cfg, "feature/INIT-SHOP-012", HEAD, "rel", pr, ok, other)


class FakeGitHub(pe.GitHub):
    """Canned GitHub API: enough for run_evaluate end to end."""

    def __init__(self, cfg: dict, labels: list[str]) -> None:
        super().__init__("t", "acme/shop-api")
        self.cfg, self.labels, self.calls = cfg, labels, []

    def config(self, ref: str) -> dict:
        return self.cfg

    def req(self, method, path, body=None, params=None):
        self.calls.append((method, path, body))
        if path.endswith("/pulls/7"):
            return {"head": {"sha": HEAD, "ref": TASK}, "base": {"ref": FEATURE}, "user": {"login": "dev"},
                    "labels": [{"name": n} for n in self.labels]}
        return {}

    def paginate(self, path, params=None):
        if path.endswith("/commits"):
            return [{"author": {"login": "dev"}, "parents": [{}]}]
        if path.endswith("/reviews"):
            return [{"user": {"login": "ana"}, "state": "APPROVED", "commit_id": HEAD}]
        return []

    def graphql(self, query, variables):
        return {}


def test_a_push_removes_task_verified_in_the_same_job(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    gh = FakeGitHub(cfg_for(), ["task/verified"])
    pe.run_evaluate(gh, "pull_request_target", {"action": "synchronize", "pull_request": {"number": 7}}, "run")
    assert ("DELETE", "/repos/acme/shop-api/issues/7/labels/task/verified", None) in gh.calls
    posted = {b["context"]: b for m, p, b in gh.calls if m == "POST" and "/statuses/" in p}
    assert posted["policy-review"]["state"] == "failure"  # the label went with the push
    assert "NEXT:" in (tmp_path / "summary.md").read_text(encoding="utf-8")
    gh = FakeGitHub(cfg_for(), ["task/verified"])
    pe.run_evaluate(gh, "pull_request_target", {"action": "labeled", "pull_request": {"number": 7}}, "run")
    assert not any(m == "DELETE" for m, _, _ in gh.calls)


def test_a_feature_pr_takes_its_kind_from_the_kind_label() -> None:
    cfg = cfg_for({"kind_flows": {"chore": {"integrate_decider": "housekeeping-decider"}}})
    f = facts("feature/INIT-SHOP-020", "develop", reviews=[approve("ops")], labels=["kind/chore"])
    assert verdicts(cfg, f)["policy-gate"].ok
    f.labels = []
    assert not verdicts(cfg, f)["policy-gate"].ok


def test_statuses_name_who_acted_and_whether_human_or_agent() -> None:
    cfg = cfg_for()
    review = verdicts(cfg, facts(TASK, FEATURE, **_verified_by("quinn"), reviews=[approve("ana")]))["policy-review"]
    assert review.ok and "verified by quinn (human)" in review.why and "approved by ana (human)" in review.why
    by_agent = verdicts(cfg, facts(TASK, FEATURE, **_verified_by("quinn"), reviews=[approve(BOT)]))["policy-review"]
    assert f"approved by {BOT} (agent)" in by_agent.why
    gate = verdicts(cfg, facts(FEATURE, "develop", reviews=[approve("rel")]))["policy-gate"]
    assert gate.why == "integrate: signed by rel (human, approval)"
    agent = cfg_for({"autonomy": {"sign": {"integrate": {"*": "agent"}}}})
    note = {"author": BOT, "body": attestation("integrate"), "editor": None, "url": "u"}
    gate = verdicts(agent, facts(FEATURE, "develop", notes=[note]))["policy-gate"]
    assert gate.why == f"integrate: signed by {BOT} (agent, attestation)"


def test_an_unlisted_bot_counts_as_a_person() -> None:
    cfg = cfg_for(repo={"task_gate": "verified"})  # verify is human: an unlisted bot passes as a person
    v = verdicts(cfg, facts(TASK, FEATURE, **_verified_by("octo-agent[bot]")))["policy-review"]
    assert v.ok and "verified by octo-agent[bot] (human, unlisted bot)" in v.why
    listed = cfg_for({"agents": [{"login": "octo-agent[bot]", "type": "app", "model": "m1"}]},
                     repo={"task_gate": "verified"})
    assert not verdicts(listed, facts(TASK, FEATURE, **_verified_by("octo-agent[bot]")))["policy-review"].ok


def test_status_descriptions_fit_githubs_140_characters() -> None:
    assert pe.description("short") == "short"
    many = [f"reviewer-{i:02d}" for i in range(20)]
    why = "reviewed: approved by " + pe.named(cfg_for(), many)
    got = pe.description(why)
    assert len(got) <= pe.STATUS_MAX and got.endswith("…") and got[:-1] in why
    assert not got[:-1].endswith((" ", ",")) and "(human)" in got
    gh = FakeGitHub(cfg_for(), [])
    gh.status(HEAD, pe.Verdict("policy-review", True, why), "run")
    assert len(gh.calls[-1][2]["description"]) <= pe.STATUS_MAX


# ── autonomy.sign per gate (an agent approval never signs a human gate) ────────

AGENT_DECIDER = {"shop-pm": ["pat", BOT], "shop-arch": ["ana", BOT], "shop-rel": ["rel", BOT], "shop-ops": ["ops", BOT]}


def _with_agent_in_teams(cfg: dict) -> dict:
    """The agent identity is a member of every decider team (a small mixed team)."""
    for rule in cfg["gates"].values():
        if rule.get("decider_team") in AGENT_DECIDER:
            rule["deciders"] = AGENT_DECIDER[rule["decider_team"]]
        for over in (rule.get("kinds") or {}).values():
            if over.get("decider_team") in AGENT_DECIDER:
                over["deciders"] = AGENT_DECIDER[over["decider_team"]]
    for guard in cfg["guarded_paths"]:
        guard["deciders"] = AGENT_DECIDER.get(guard["decider_team"], guard["deciders"])
    return cfg


def test_allowed_reads_sign_by_gate_then_kind() -> None:
    cfg = cfg_for({"autonomy": {"sign": {"*": {"*": "human"}, "spec": {"*": "agent"}, "integrate": {"bug": "agent"}}}})
    assert pe.allowed(cfg, "sign", "initiative", BOT, "spec")
    assert not pe.allowed(cfg, "sign", "initiative", BOT, "prd")
    assert not pe.allowed(cfg, "sign", "initiative", BOT, "integrate") and pe.allowed(cfg, "sign", "bug", BOT, "integrate")
    assert pe.allowed(cfg, "sign", "initiative", "pat", "prd")  # people always may


def test_an_agent_approval_does_not_sign_a_human_gate() -> None:
    cfg = _with_agent_in_teams(cfg_for(name="shop-meta", role="meta"))
    prd = [{"filename": "docs/prd/INIT-SHOP-012.md", "status": "added"}]
    v = verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=prd, reviews=[approve(BOT)]))["policy-gate"]
    assert not v.ok and v.why.startswith(f"prd: needs a human signer; {BOT} is an agent")
    assert verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=prd,
                               reviews=[approve(BOT), approve("pat")]))["policy-gate"].ok


def test_an_agent_approval_signs_a_gate_autonomy_gives_agents() -> None:
    cfg = _with_agent_in_teams(cfg_for({"autonomy": {"sign": {"spec": {"*": "agent"}}}}))
    spec = [{"filename": "docs/spec/INIT-SHOP-012/spec.md", "status": "added"}]
    v = verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=spec, reviews=[approve(BOT)]))["policy-gate"]
    assert v.ok and v.why == f"spec: signed by {BOT} (agent, approval)"


def test_a_human_decider_always_signs() -> None:
    cfg = _with_agent_in_teams(cfg_for({"autonomy": {"sign": {"spec": {"*": "agent"}}}}))
    spec = [{"filename": "docs/spec/INIT-SHOP-012/spec.md", "status": "added"}]
    assert verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=spec,
                               reviews=[approve("ana")]))["policy-gate"].ok


def test_the_github_guard_refuses_an_agent_on_a_human_gate() -> None:
    cfg = _with_agent_in_teams(cfg_for())
    pin = "harness/PIN-7fdf7d0"
    files = [{"filename": ".github/workflows/policy.yml", "status": "modified"}]
    v = verdicts(cfg, facts(pin, "develop", files=files, reviews=[approve(BOT)]))["policy-gate"]
    assert not v.ok and f"{BOT} is an agent" in v.why
    assert not verdicts(cfg, facts(pin, "develop", files=files, reviews=[approve("ops"), approve(BOT)]))["policy-gate"].ok
    assert verdicts(cfg, facts(pin, "develop", files=files, reviews=[approve("ops"), approve("rel")]))["policy-gate"].ok


# ── the bootstrap PR (adds the policy files) ──────────────────────────────────


def test_the_bootstrap_merge_passes_when_a_decider_approved_it() -> None:
    cfg = cfg_for(name="shop-meta", role="meta")
    files = [{"filename": ".github/prayog/policy.json", "status": "added"},
             {"filename": "prayog-skills", "status": "added"}]
    f = facts("harness/PIN-7fdf7d0", "develop", files=files, reviews=[approve("ops"), approve("rel")])
    assert pe.bootstrap_finding(cfg, f) == ""
    f.reviews = [approve(BOT)]
    got = pe.bootstrap_finding(cfg, f)
    assert got.startswith("PR #7 added the policy files without a decider approval") and "shop-rel" in got


def test_the_repair_hint_names_the_gate_and_item() -> None:
    cfg = cfg_for(name="shop-meta", role="meta")
    f = facts("harness/PIN-7fdf7d0", "develop", files=[{"filename": "prayog-skills", "status": "added"}])
    assert pe.repair_hint(cfg, "develop", f) == "/sign-gate harness PIN-7fdf7d0 --repair"
    assert pe.repair_hint(cfg, "develop", None) == "/sign-gate {gate} {id} --repair"


class _NoConfig(FakeGitHub):
    def config(self, ref: str) -> dict:
        import urllib.error
        if ref == "develop":
            return self.cfg
        raise urllib.error.HTTPError("u", 404, "Not Found", {}, None)


def test_a_base_without_policy_files_reads_the_default_branch_or_passes_the_bootstrap_pr(capsys) -> None:
    gh = _NoConfig(cfg_for(), [])
    assert gh.config_for("main", "develop") == gh.cfg
    assert gh.config_for("main", "") is None
    event = {"pull_request": {"head": {"ref": "harness/PIN-7fdf7d0"}, "base": {"ref": "main"}}, "repository": {}}
    assert pe.run_branch_check("branch-name", gh, event) == 0
    assert pe.BOOTSTRAP in capsys.readouterr().out


def test_the_branch_checks_pass_with_a_notice_until_the_evaluator_is_on_the_base() -> None:
    from launchpad.v3.policies import generated_files
    files = generated_files(LOCK_FOR_FILES, _gov(), cfg_for())
    wf = files[".github/workflows/policy-branch-name.yml"]
    assert "if [ ! -f .github/prayog/policy_eval.py ]" in wf and pe.BOOTSTRAP in wf and "exit 0" in wf


class _AuditGitHub(pe.GitHub):
    """A push to develop that merged PR #7 (harness/PIN-7fdf7d0), whose base had no policy files."""

    def __init__(self, cfg: dict, reviews: list[dict]) -> None:
        super().__init__("t", "acme/shop-meta")
        self.cfg, self.reviews, self.calls = cfg, reviews, []

    def config(self, ref: str) -> dict:
        import urllib.error
        if ref == "base0":
            raise urllib.error.HTTPError("u", 404, "Not Found", {}, None)
        return self.cfg

    def req(self, method, path, body=None, params=None):
        self.calls.append((method, path, body))
        if path.endswith(f"/commits/{HEAD}/pulls"):
            return [{"number": 7, "merged_at": "now", "base": {"ref": "develop", "sha": "base0"},
                     "merge_commit_sha": HEAD, "head": {"sha": OLD}, "merged_by": {"login": "ops"}}]
        if path.endswith("/pulls/7"):
            return {"head": {"sha": OLD, "ref": "harness/PIN-7fdf7d0"}, "base": {"ref": "develop"},
                    "user": {"login": "shop-bot"}}
        return {}

    def paginate(self, path, params=None):
        if path.endswith("/reviews"):
            return self.reviews
        if path.endswith("/files"):
            return [{"filename": ".github/prayog/policy.json", "status": "added"}]
        return []

    def graphql(self, query, variables):
        return {}


def test_the_audit_accepts_the_bootstrap_merge_a_decider_approved(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "s.md"))
    monkeypatch.delenv("POLICY_TOKEN", raising=False)
    cfg = cfg_for(name="shop-meta", role="meta")
    signed = [{"user": {"login": u}, "state": "APPROVED", "commit_id": OLD} for u in ("ops", "rel")]
    gh = _AuditGitHub(cfg, signed)
    pe.run_audit(gh, {"ref": "refs/heads/develop", "after": HEAD}, "ops", "run")
    assert not [c for c in gh.calls if c[1].endswith("/issues")]
    assert [b for m, p, b in gh.calls if "/statuses/" in p][0]["state"] == "success"
    gh = _AuditGitHub(cfg, [])
    pe.run_audit(gh, {"ref": "refs/heads/develop", "after": HEAD}, "ops", "run")
    issue = [b for m, p, b in gh.calls if p.endswith("/issues")][0]
    assert "/sign-gate harness PIN-7fdf7d0 --repair" in issue["body"] and "{gate}" not in issue["body"]
