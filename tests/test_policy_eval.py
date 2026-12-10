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
    kw.setdefault("ancestors", {HEAD})
    return Facts(number=7, head_sha=HEAD, head_ref=head_ref, base_ref=base_ref, opener=kw.pop("opener", "dev"),
                 commits=kw.pop("commits", [{"author": "dev", "parents": ["x"]}]), **kw)


def approve(user: str, sha: str = HEAD) -> dict:
    return {"user": user, "state": "APPROVED", "commit_id": sha}


def attestation(gate: str, head: str = HEAD, item: str = "INIT-SHOP-012", digests: dict | None = None,
                facts_head: str = "") -> str:
    """An attestation as attest.py prints it; digests: path → digest (artifact-paths in that order)."""
    digests = digests or {}
    paths = "".join(f"\n    - {p}" for p in digests) or " []"
    sums = "".join(f"\n    {p}: {d}" for p, d in digests.items()) or " {}"
    return (f"signed\n```yaml\nattestation:\n  item: {item}\n  kind: initiative\n  gate: {gate}\n"
            f"  repo: acme/shop-api\n  pull-request: 7\n  head: {head}\n  facts-head: {facts_head or head}\n"
            f"  digest-algorithm: sha256\n"
            f"  artifact-paths:{paths}\n  digests:{sums}\n  upstream-heads: []\n  stamp:\n    act: sign\n```\n")


CLOSEOUT = "docs/spec/INIT-SHOP-012/closeout/W1.md"
PRD = "docs/prd/INIT-SHOP-012.md"
SPEC = "docs/spec/INIT-SHOP-012/spec.md"


def at_head(*paths: str) -> dict[str, dict[str, str]]:
    """Facts.contents: the files at HEAD, each with content `<path>`."""
    return {HEAD: {p: pe.content_digest(p.encode()) for p in paths}}


def signed(gate: str, by: str, *paths: str, item: str = "INIT-SHOP-012", **kw) -> dict:
    """A note: `by` attests the gate, its digests taken from the at_head() contents."""
    body = attestation(gate, item=item, digests={p: pe.content_digest(p.encode()) for p in paths}, **kw)
    return {"author": by, "body": body, "editor": None, "url": "u"}


def verdicts(cfg, f) -> dict[str, pe.Verdict]:
    return {v.context: v for v in pe.evaluate(cfg, f)}


TASK = "initiative/INIT-SHOP-012-TSK-W1-01"
FEATURE = "feature/INIT-SHOP-012"
INTEGRATE = "initiative/INIT-SHOP-012-integrate"


@pytest.mark.parametrize("ref, kind", [
    (TASK, "task"), ("initiative/INIT-SHOP-012-W1", "closeout"), ("initiative/INIT-SHOP-012", "work"),
    (FEATURE, "feature"), (INTEGRATE, "integrate"), ("harness/HARNESS-SHOP-001", "work"), ("develop", "integration"), ("main", "release"),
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
    ("incident-fix/INC-API-13-TSK-W1-01", "develop", True, True),  # shortcut kind flow
    (FEATURE, "develop", False, False),             # the feature branch never merges itself
    (INTEGRATE, "develop", True, True),             # contains the feature tip (tips below)
    (INTEGRATE, "main", False, False),
    (INTEGRATE, FEATURE, False, False),
    ("develop", "main", True, True),
    ("hotfix", "develop", False, False),
])
def test_branch_name_and_merge_source(head, base, name_ok, source_ok) -> None:
    cfg = cfg_for()
    ok, why = pe.branch_name_verdict(head, base, cfg)
    assert ok is name_ok, why
    ok, why = pe.merge_source_verdict(head, base, cfg, {FEATURE: (OLD, True)})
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
    merge = [{"author": "dev", "parents": ["x"]}, {"author": "ana", "committer": "ana", "parents": ["y", "z"]}]
    assert not verdicts(cfg, facts(TASK, FEATURE, **base, commits=merge, reviews=[approve("ana")]))["policy-review"].ok
    update = [{"author": "dev", "parents": ["x"]}, {"author": "ana", "committer": "web-flow", "github_signed": True,
                                                   "parents": ["y", "z"]}]
    assert verdicts(cfg, facts(TASK, FEATURE, **base, commits=update, reviews=[approve("ana")]))["policy-review"].ok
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
    v = verdicts(cfg, facts(INTEGRATE, "develop"))
    assert not v["policy-gate"].ok and "shop-rel" in v["policy-gate"].why and BOT in v["policy-gate"].why
    assert v["policy-review"].ok and v["policy-audit"].ok
    assert verdicts(cfg, facts(INTEGRATE, "develop", notes=[signed("integrate", "rel", CLOSEOUT)],
                               contents=at_head(CLOSEOUT)))["policy-gate"].ok
    assert not verdicts(cfg, facts(INTEGRATE, "develop", notes=[signed("integrate", "ana", CLOSEOUT)],
                                   contents=at_head(CLOSEOUT)))["policy-gate"].ok
    note = signed("integrate", BOT, CLOSEOUT)
    assert verdicts(cfg, facts(INTEGRATE, "develop", notes=[note], contents=at_head(CLOSEOUT)))["policy-gate"].ok
    for bad in ({**note, "body": attestation("integrate", OLD)}, {**note, "editor": "dev"},
                {**note, "body": attestation("spec")}, {**note, "author": "pat"}):
        v = verdicts(cfg, facts(INTEGRATE, "develop", notes=[bad], contents=at_head(CLOSEOUT)))["policy-gate"]
        assert not v.ok and "ignored" in v.why
    author = facts(INTEGRATE, "develop", notes=[note], commits=[{"author": BOT, "parents": ["x"]}],
                   contents=at_head(CLOSEOUT))
    assert not verdicts(cfg, author)["policy-gate"].ok


def test_people_sign_by_default() -> None:
    note = signed("integrate", BOT, CLOSEOUT)
    assert not verdicts(cfg_for(), facts(INTEGRATE, "develop", notes=[note], contents=at_head(CLOSEOUT)))["policy-gate"].ok


def test_an_open_audit_finding_holds_the_gate() -> None:
    f = facts(INTEGRATE, "develop", reviews=[approve("rel")], open_findings=["policy-audit: ungated change on x (abc)"])
    v = verdicts(cfg_for(), f)
    assert not v["policy-gate"].ok and not v["policy-audit"].ok and "close" in v["policy-audit"].why


def test_develop_accepts_a_task_branch_only_for_a_shortcut_kind() -> None:
    cfg = cfg_for()
    assert not verdicts(cfg, facts(TASK, "develop", notes=[signed("integrate", "rel", CLOSEOUT)],
                                   contents=at_head(CLOSEOUT)))["policy-gate"].ok
    closeout = "docs/spec/INC-API-13/closeout/W1.md"
    ok = verdicts(cfg, facts("incident-fix/INC-API-13-TSK-W1-01", "develop", contents=at_head(closeout),
                             notes=[signed("integrate", "rel", closeout, item="INC-API-13")]))
    assert ok["policy-gate"].ok and "integrate" in ok["policy-gate"].why


def test_harness_pin_pr_passes_through_the_housekeeping_decider() -> None:
    cfg = cfg_for()
    pin = "harness/HARNESS-SHOP-001"
    files = [{"filename": "prayog-skills", "status": "modified"}]
    v = verdicts(cfg, facts(pin, "develop", files=files))["policy-gate"]
    assert not v.ok and v.why.startswith("harness:") and "shop-ops" in v.why
    assert verdicts(cfg, facts(pin, "develop", files=files, reviews=[approve("ops")]))["policy-gate"].ok
    assert not verdicts(cfg, facts(pin, "develop", files=files, reviews=[approve("rel")]))["policy-gate"].ok
    agent = cfg_for({"autonomy": {"sign": {"harness": {"*": "agent"}}}})
    note = signed("harness", BOT, item="HARNESS-SHOP-001")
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
        assert not verdicts(cfg, facts(closeout, FEATURE, reviews=[approve("ana")]))["policy-gate"].ok
        assert verdicts(cfg, facts(closeout, FEATURE, notes=[signed("wave", "ana", CLOSEOUT)],
                                   contents=at_head(CLOSEOUT)))["policy-gate"].ok


def test_meta_work_branch_picks_the_gate_by_its_signed_files() -> None:
    cfg = cfg_for(name="shop-meta", role="meta")
    prd = [{"filename": "docs/prd/INIT-SHOP-012.md", "status": "added"}]
    v = verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=prd, reviews=[approve("ops")]))
    assert not v["policy-gate"].ok and v["policy-gate"].why.startswith("prd:")
    assert verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=prd, contents=at_head(PRD),
                               notes=[signed("prd", "pat", PRD)]))["policy-gate"].ok
    closure = [{"filename": "docs/prd/INIT-SHOP-012.md", "status": "removed"}]
    v = verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=closure, reviews=[approve("ops")]))
    assert v["policy-gate"].ok and v["policy-gate"].why.startswith("closure:")


WORK = "initiative/INIT-SHOP-012"
GROUNDING = "docs/grounding/INIT-SHOP-012/report.md"
READINESS = "docs/readiness/INIT-SHOP-012/report.md"


def _files(added: tuple = (), removed: tuple = ()) -> list[dict]:
    return [{"filename": p, "status": "added"} for p in added] + [{"filename": p, "status": "removed"} for p in removed]


# Every branch kind into every governed base, on a meta and a service repo: the gate(s) the pull request leads
# to, or None when it cannot be told (policy-gate then fails and names the fix; it never falls back to a gate
# that signs nothing).
ROUTES = [
    # role, head, base, files, title, attested gate, expected
    ("meta", WORK, "develop", _files((PRD,)), "", "", ["prd"]),
    ("meta", WORK, "develop", _files(removed=(READINESS,)), "", "", ["prd"]),        # the prd drop
    ("meta", WORK, "develop", _files(removed=(PRD,)), "", "", ["closure"]),          # the closure drop
    ("meta", WORK, "develop", [], "repair: prd INIT-SHOP-012", "", ["prd"]),         # a prd repair
    ("meta", WORK, "develop", [], "closure: INIT-SHOP-012", "", ["closure"]),
    ("meta", WORK, "develop", [], "", "prd", ["prd"]),                               # its attestation names it
    ("meta", WORK, "develop", [], "", "", None),                                     # was closure
    ("meta", WORK, "develop", [], "repair: prd INIT-SHOP-099", "", None),            # another item
    ("meta", WORK, "develop", [], "repair: spec INIT-SHOP-012", "", None),           # not a meta gate
    ("meta", WORK, "develop", [], "closure: INIT-SHOP-012", "prd", None),            # title and attestation differ
    ("meta", WORK, "develop", _files((PRD,)), "closure: INIT-SHOP-012", "", ["prd"]),  # signed files win
    ("meta", "harness/HARNESS-SHOP-001", "develop", [], "", "", ["harness"]),
    ("meta", "enhancement/ENH-SHOP-012", "develop", _files((SPEC,)), "", "", []),   # spec is not a meta gate
    ("meta", FEATURE, "develop", [], "", "", []),
    ("meta", "develop", "main", [], "", "", ["release"]),
    ("service", WORK, "develop", _files((SPEC,)), "", "", ["spec"]),
    ("service", WORK, "develop", _files(removed=(GROUNDING,)), "", "", ["spec"]),    # the spec drop
    ("service", WORK, "develop", [], "repair: spec INIT-SHOP-012", "", ["spec"]),    # the walk's repair PR
    ("service", WORK, "develop", [], "spec: INIT-SHOP-012", "", ["spec"]),
    ("service", WORK, "develop", [], "", "spec", ["spec"]),
    ("service", WORK, "develop", [], "closure: INIT-SHOP-012", "", ["closure"]),
    ("service", WORK, "develop", [], "", "", None),                                  # was closure
    ("service", WORK, "develop", [], "repair: prd INIT-SHOP-012", "", None),         # not a service gate
    ("service", "enhancement/ENH-SHOP-012", "develop", [], "", "", ["spec"]),       # one gate on its path
    ("service", "chore/CHR-API-12", "develop", [], "", "", []),                   # no work-branch gate
    ("service", "harness/HARNESS-SHOP-001", "develop", [], "", "", ["harness"]),
    ("service", TASK, FEATURE, [], "", "", []),                                      # policy-review applies
    ("service", "initiative/INIT-SHOP-012-W1", FEATURE, [], "", "", []),             # wave_signoff none
    ("service", FEATURE, "develop", [], "", "", []),                                 # never merges itself
    ("service", INTEGRATE, "develop", [], "", "", ["integrate"]),
    ("meta", INTEGRATE, "develop", [], "", "", []),                                  # no integrate on meta
    ("service", "incident-fix/INC-API-13-TSK-W1-01", "develop", [], "", "", ["integrate"]),
    ("service", "develop", "main", [], "", "", ["release", "rollout"]),
]


@pytest.mark.parametrize("role, head, base, files, title, attested, want", ROUTES)
def test_gate_routing_per_branch_kind_and_repo_role(role, head, base, files, title, attested, want) -> None:
    cfg = cfg_for(name="shop-meta" if role == "meta" else "shop-api", role=role)
    head_item = (pe.classify(head, cfg) or {}).get("id", "INIT-SHOP-012")
    notes = [signed(attested, "ana", item=head_item)] if attested else []
    f = facts(head, base, files=files, title=title, notes=notes)
    gates, why = pe.route(cfg, f, pe.base_role(base, cfg), pe.classify(head, cfg))
    assert gates == (want or [])
    if want is None:
        assert "title the pull request" in why or "name the one gate" in why
        gate = verdicts(cfg, f)["policy-gate"]
        assert not gate.ok and gate.needs and not gate.why.startswith("closure:")


def test_a_spec_repair_pr_needs_the_spec_attestation_not_a_plain_approval() -> None:
    """The empty repair PR sign-gate § Repair opens on a service repo: judged as spec, never closure."""
    cfg = cfg_for()
    facts_head = "c" * 40
    repair = {"title": "repair: spec INIT-SHOP-012", "ancestors": {HEAD, facts_head}}
    v = verdicts(cfg, facts(WORK, "develop", reviews=[approve("ops")], **repair))["policy-gate"]
    assert not v.ok and v.why.startswith("spec:")
    v = verdicts(cfg, facts(WORK, "develop", reviews=[approve("ana")], **repair))["policy-gate"]
    assert not v.ok and "approval without attestation" in v.why and "/sign-gate spec INIT-SHOP-012" in v.why
    note = signed("spec", "ana", SPEC, facts_head=facts_head)
    contents = {HEAD: at_head(SPEC)[HEAD], facts_head: at_head(SPEC)[HEAD]}
    v = verdicts(cfg, facts(WORK, "develop", notes=[note], contents=contents, **repair))["policy-gate"]
    assert v.ok and v.why.startswith("spec: signed by ana (human, attestation)")
    untitled = verdicts(cfg, facts(WORK, "develop", reviews=[approve("ops")], ancestors={HEAD}))["policy-gate"]
    assert not untitled.ok and "cannot tell which gate (spec or closure)" in untitled.why  # the contract gate has its own branch
    assert "repair: <gate> INIT-SHOP-012" in untitled.needs[0]


def test_a_repair_hint_names_the_gate_its_title_declares() -> None:
    f = facts(WORK, "develop", title="repair: spec INIT-SHOP-012")
    assert pe.repair_hint(cfg_for(), "develop", f) == "/sign-gate spec INIT-SHOP-012 --repair"
    f.title = ""
    assert pe.repair_hint(cfg_for(), "develop", f) == "/sign-gate {gate} INIT-SHOP-012 --repair"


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

    def trusted_config(self) -> dict:
        return self.cfg

    def req(self, method, path, body=None, params=None):
        import urllib.error
        self.calls.append((method, path, body))
        if path.endswith("/pulls/7"):
            return {"head": {"sha": HEAD, "ref": TASK}, "base": {"ref": FEATURE}, "user": {"login": "dev"},
                    "labels": [{"name": n} for n in self.labels]}
        if "/contents/" in path:
            raise urllib.error.HTTPError("u", 404, "Not Found", {}, None)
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


def test_an_integrate_pr_takes_its_kind_and_decider_from_its_branch() -> None:
    cfg = cfg_for({"kind_flows": {"chore": {"integrate_decider": "housekeeping-decider"}}})
    closeout = "docs/spec/CHR-API-20/closeout/W1.md"
    note = [signed("integrate", "ops", closeout, item="CHR-API-20")]
    f = facts("chore/CHR-API-20-integrate", "develop", notes=note, contents=at_head(closeout))
    assert verdicts(cfg, f)["policy-gate"].ok
    f.head_ref = "initiative/CHR-API-20-integrate"
    assert not verdicts(cfg, f)["policy-gate"].ok


def test_statuses_name_who_acted_and_whether_human_or_agent() -> None:
    cfg = cfg_for()
    review = verdicts(cfg, facts(TASK, FEATURE, **_verified_by("quinn"), reviews=[approve("ana")]))["policy-review"]
    assert review.ok and "verified by quinn (human)" in review.why and "approved by ana (human)" in review.why
    by_agent = verdicts(cfg, facts(TASK, FEATURE, **_verified_by("quinn"), reviews=[approve(BOT)]))["policy-review"]
    assert f"approved by {BOT} (agent)" in by_agent.why
    gate = verdicts(cfg, facts(INTEGRATE, "develop", notes=[signed("integrate", "rel", CLOSEOUT)],
                               contents=at_head(CLOSEOUT)))["policy-gate"]
    assert gate.why == "integrate: signed by rel (human, attestation)"
    pin = facts("harness/HARNESS-SHOP-001", "develop", files=[{"filename": "prayog-skills", "status": "modified"}],
                reviews=[approve("ops")])
    assert verdicts(cfg, pin)["policy-gate"].why == "harness: signed by ops (human, approval)"
    agent = cfg_for({"autonomy": {"sign": {"integrate": {"*": "agent"}}}})
    gate = verdicts(agent, facts(INTEGRATE, "develop", notes=[signed("integrate", BOT, CLOSEOUT)],
                                 contents=at_head(CLOSEOUT)))["policy-gate"]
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
    v = verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=prd, contents=at_head(PRD),
                            notes=[signed("prd", BOT, PRD)]))["policy-gate"]
    assert not v.ok and f"prd needs a human signer; {BOT} is an agent" in v.why
    assert verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=prd, contents=at_head(PRD),
                               notes=[signed("prd", BOT, PRD), signed("prd", "pat", PRD)]))["policy-gate"].ok


def test_an_agent_approval_signs_a_gate_autonomy_gives_agents() -> None:
    cfg = _with_agent_in_teams(cfg_for({"autonomy": {"sign": {"spec": {"*": "agent"}}}}))
    spec = [{"filename": "docs/spec/INIT-SHOP-012/spec.md", "status": "added"}]
    v = verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=spec, reviews=[approve(BOT)]))["policy-gate"]
    assert not v.ok and v.why == "spec: approval without attestation; sign with /sign-gate spec INIT-SHOP-012"
    v = verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=spec, contents=at_head(SPEC),
                            notes=[signed("spec", BOT, SPEC)]))["policy-gate"]
    assert v.ok and v.why == f"spec: signed by {BOT} (agent, attestation)"


def test_a_human_decider_always_signs() -> None:
    cfg = _with_agent_in_teams(cfg_for({"autonomy": {"sign": {"spec": {"*": "agent"}}}}))
    spec = [{"filename": "docs/spec/INIT-SHOP-012/spec.md", "status": "added"}]
    assert verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=spec, contents=at_head(SPEC),
                               notes=[signed("spec", "ana", SPEC)]))["policy-gate"].ok


def test_the_github_guard_refuses_an_agent_on_a_human_gate() -> None:
    cfg = _with_agent_in_teams(cfg_for())
    pin = "harness/HARNESS-SHOP-001"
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
    f = facts("harness/HARNESS-SHOP-001", "develop", files=files, reviews=[approve("ops"), approve("rel")])
    assert pe.bootstrap_finding(cfg, f) == ""
    f.reviews = [approve(BOT)]
    got = pe.bootstrap_finding(cfg, f)
    assert got.startswith("PR #7 added the policy files without a decider approval") and "shop-rel" in got


def test_the_repair_hint_names_the_gate_and_item() -> None:
    cfg = cfg_for(name="shop-meta", role="meta")
    f = facts("harness/HARNESS-SHOP-001", "develop", files=[{"filename": "prayog-skills", "status": "added"}])
    assert pe.repair_hint(cfg, "develop", f) == "/sign-gate harness HARNESS-SHOP-001 --repair"
    assert pe.repair_hint(cfg, "develop", None) == "/sign-gate {gate} {id} --repair"


def test_without_policy_json_next_to_the_evaluator_the_bootstrap_pr_passes(tmp_path, capsys) -> None:
    gh = pe.GitHub("t", "acme/shop-api", policy_path=str(tmp_path / "policy.json"))
    assert gh.trusted_config() is None
    event = {"pull_request": {"head": {"ref": "harness/HARNESS-SHOP-001"}, "base": {"ref": "main"}}, "repository": {}}
    assert pe.run_branch_check("branch-name", gh, event) == 0
    assert pe.BOOTSTRAP in capsys.readouterr().out


def test_the_branch_checks_pass_with_a_notice_until_the_evaluator_is_on_the_base() -> None:
    from launchpad.v3.policies import generated_files
    files = generated_files(LOCK_FOR_FILES, _gov(), cfg_for())
    wf = files[".github/workflows/policy-branch-name.yml"]
    assert "if [ ! -f .github/prayog/policy_eval.py ]" in wf and pe.BOOTSTRAP in wf and "exit 0" in wf


class _AuditGitHub(pe.GitHub):
    """A push to develop that merged PR #7 (harness/HARNESS-SHOP-001), whose base had no policy files."""

    def __init__(self, cfg: dict, reviews: list[dict]) -> None:
        super().__init__("t", "acme/shop-meta")
        self.cfg, self.reviews, self.calls = cfg, reviews, []

    def trusted_config(self) -> dict:
        return self.cfg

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
            return {"head": {"sha": OLD, "ref": "harness/HARNESS-SHOP-001"}, "base": {"ref": "develop"},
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
    assert not [c for c in gh.calls if c[0] == "POST" and c[1].endswith("/issues")]
    assert [b for m, p, b in gh.calls if "/statuses/" in p][0]["state"] == "success"
    gh = _AuditGitHub(cfg, [])
    pe.run_audit(gh, {"ref": "refs/heads/develop", "after": HEAD}, "ops", "run")
    issue = [b for m, p, b in gh.calls if m == "POST" and p.endswith("/issues")][0]
    assert "/sign-gate harness HARNESS-SHOP-001 --repair" in issue["body"] and "{gate}" not in issue["body"]


# ── signing gates need an attestation whose digests match the head (launchpad#154 L4) ──

META_WORK = "initiative/INIT-SHOP-012"
PRD_FILES = [{"filename": PRD, "status": "added"}]


def _prd(**kw) -> pe.Verdict:
    return verdicts(cfg_for(name="shop-meta", role="meta"), facts(META_WORK, "develop", files=PRD_FILES, **kw))["policy-gate"]


def test_an_approval_alone_does_not_sign_a_gate_that_signs_artifacts() -> None:
    v = _prd(reviews=[approve("pat")], contents=at_head(PRD))
    assert not v.ok and v.why == "prd: approval without attestation; sign with /sign-gate prd INIT-SHOP-012"


def test_a_valid_attestation_signs_the_prd_gate() -> None:
    v = _prd(notes=[signed("prd", "pat", PRD)], contents=at_head(PRD))
    assert v.ok and v.why == "prd: signed by pat (human, attestation)"


def test_a_digest_mismatch_fails_the_gate() -> None:
    changed = {HEAD: {PRD: pe.content_digest(b"edited after signing")}}
    v = _prd(notes=[signed("prd", "pat", PRD)], contents=changed)
    assert not v.ok and "digest mismatch" in v.why and "sign again with /sign-gate prd INIT-SHOP-012" in v.why


def test_a_stale_head_fails_the_gate() -> None:
    v = _prd(notes=[signed("prd", "pat", PRD, head=OLD)], contents=at_head(PRD))
    assert not v.ok and f"head {OLD[:7]} is not {HEAD[:7]}" in v.why


def test_a_harness_approval_alone_signs_the_harness_gate() -> None:
    files = [{"filename": "prayog-skills", "status": "modified"}]
    v = verdicts(cfg_for(), facts("harness/HARNESS-SHOP-001", "develop", files=files, reviews=[approve("ops")]))["policy-gate"]
    assert v.ok and v.why == "harness: signed by ops (human, approval)"


def test_an_attestation_must_name_the_item_sign_every_changed_artifact_and_be_by_a_decider() -> None:
    other = _prd(notes=[signed("prd", "pat", PRD, item="INIT-SHOP-099")], contents=at_head(PRD))
    assert not other.ok and "item INIT-SHOP-099 is not INIT-SHOP-012" in other.why
    nothing = _prd(notes=[signed("prd", "pat")], contents=at_head(PRD))
    assert not nothing.ok and "no artifact-paths" in nothing.why
    stranger = _prd(notes=[signed("prd", "ops", PRD)], contents=at_head(PRD))
    assert not stranger.ok and "ops is not a shop-pm decider" in stranger.why
    unread = _prd(notes=[signed("prd", "pat", PRD)])
    assert not unread.ok and "could not be read" in unread.why
    md5 = signed("prd", "pat", PRD)
    md5["body"] = md5["body"].replace("digest-algorithm: sha256", "digest-algorithm: md5")
    assert "digest-algorithm md5 is not sha256" in _prd(notes=[md5], contents=at_head(PRD)).why
    extra = signed("prd", "pat", PRD)
    extra["body"] = extra["body"].replace(f"  artifact-paths:\n    - {PRD}", f"  artifact-paths:\n    - {PRD}\n    - docs/x.md")
    assert "not the paths of its digests" in _prd(notes=[extra], contents=at_head(PRD)).why
    cfg = cfg_for(name="shop-meta", role="meta")
    two = [*PRD_FILES, {"filename": "docs/prd/INIT-SHOP-012/1.md", "status": "added"}]
    cfg["gates"]["prd"]["signs"] = ["docs/prd/{id}.md", "docs/prd/{id}/"]
    v = verdicts(cfg, facts(META_WORK, "develop", files=two, notes=[signed("prd", "pat", PRD)],
                            contents=at_head(PRD, "docs/prd/INIT-SHOP-012/1.md")))["policy-gate"]
    assert not v.ok and "docs/prd/INIT-SHOP-012/1.md is changed but not in its artifact-paths" in v.why


def test_a_signed_file_the_pull_request_drops_is_checked_at_facts_head() -> None:
    facts_head = "c" * 40
    note = signed("integrate", "rel", CLOSEOUT, facts_head=facts_head)
    dropped = {HEAD: {}, facts_head: at_head(CLOSEOUT)[HEAD]}
    ok = facts(INTEGRATE, "develop", notes=[note], contents=dropped, ancestors={HEAD, facts_head})
    assert verdicts(cfg_for(), ok)["policy-gate"].ok
    foreign = verdicts(cfg_for(), facts(INTEGRATE, "develop", notes=[note], contents=dropped))["policy-gate"]
    assert not foreign.ok and f"facts-head {facts_head[:7]} is not {HEAD[:7]} or an ancestor of it" in foreign.why
    edited = {HEAD: {CLOSEOUT: pe.content_digest(b"edited")}, facts_head: at_head(CLOSEOUT)[HEAD]}
    v = verdicts(cfg_for(), facts(INTEGRATE, "develop", notes=[note], contents=edited, ancestors={HEAD, facts_head}))
    assert not v["policy-gate"].ok and "changed after signing" in v["policy-gate"].why
    at_facts_only = {HEAD: at_head(CLOSEOUT)[HEAD], facts_head: {CLOSEOUT: pe.content_digest(b"other")}}
    v = verdicts(cfg_for(), facts(INTEGRATE, "develop", notes=[note], contents=at_facts_only,
                                  ancestors={HEAD, facts_head}))
    assert not v["policy-gate"].ok and f"at {facts_head[:7]} is not the signed content" in v["policy-gate"].why


def test_the_digest_rule_matches_the_contract_example() -> None:
    root = "tests/fixtures/attestation-digest"
    files = {f"{root}/hello.txt": "5891b5b522d5df086d0ff0b110fbd9d21bb4fc7163af34d08286a2e846f6be03",
             f"{root}/nested/world.txt": "e258d248fda94c63753607f7c4494ee0fcbe92f1a76bfdac795c9d84101eb317"}
    assert pe.path_digest(files, root) == "53b59f4608081cf3c7ae486be0d76284b8f1a3a1a3f3d56a473cfb438e0753cb"
    assert pe.path_digest(files, f"{root}/hello.txt") == files[f"{root}/hello.txt"]
    assert pe.path_digest(files, "nowhere") is None
    assert pe.content_digest(b"hello\n") == "5891b5b522d5df086d0ff0b110fbd9d21bb4fc7163af34d08286a2e846f6be03"


def test_the_evaluator_reads_the_fields_the_lock_declares_for_an_attestation() -> None:
    from launchpad.v3.contract import load_lock
    lock = load_lock()
    assert {"item", "gate", "head", "facts-head", "digest-algorithm", "artifact-paths", "digests"} <= set(
        lock["records"]["attestation"])
    assert lock["attestation_digest"]["algorithm"] == "sha256" and lock["attestation_digest"]["trailing-newline"]
    assert cfg_for()["attestation_digest"]["algorithm"] == "sha256"


def test_attestation_parsing_reads_lists_and_maps() -> None:
    body = attestation("spec", digests={SPEC: "d1", "docs/spec/INIT-SHOP-012/manifest.yaml": "d2"}, facts_head=OLD)
    body = body.replace("upstream-heads: []", "upstream-heads:\n    - repo: acme/shop-meta\n      pull-request: 12\n"
                                              "      head: " + "e" * 40)
    got = pe.parse_attestation(body)
    assert got["artifact-paths"] == [SPEC, "docs/spec/INIT-SHOP-012/manifest.yaml"]
    assert got["digests"] == {SPEC: "d1", "docs/spec/INIT-SHOP-012/manifest.yaml": "d2"}
    assert got["facts-head"] == OLD and got["stamp"] == {"act": "sign"}
    assert got["upstream-heads"] == [{"repo": "acme/shop-meta", "pull-request": "12", "head": "e" * 40}]


class _TreeGitHub(FakeGitHub):
    """A prd pull request whose head carries the PRD; the files come from the git tree and blob API."""

    def __init__(self, cfg: dict, prd: bytes, present: tuple[str, ...] = ()) -> None:
        super().__init__(cfg, [])
        self.prd, self.present = prd, present

    def req(self, method, path, body=None, params=None):
        import base64
        import urllib.error
        self.calls.append((method, path, body))
        if "/contents/" in path:
            if any(path.endswith("/contents/" + p) for p in self.present):
                return {"type": "file"}
            raise urllib.error.HTTPError("u", 404, "Not Found", {}, None)
        if path.endswith("/pulls/7"):
            return {"head": {"sha": HEAD, "ref": META_WORK}, "base": {"ref": "develop"}, "user": {"login": "dev"}}
        if path.endswith(f"/git/trees/{HEAD}"):
            return {"tree": [{"path": PRD, "type": "blob", "sha": "b1"}, {"path": "README.md", "type": "blob", "sha": "b2"}]}
        if path.endswith("/git/blobs/b1"):
            return {"content": base64.b64encode(self.prd).decode()}
        return {}

    def paginate(self, path, params=None):
        if path.endswith("/commits"):
            return [{"sha": HEAD, "author": {"login": "dev"}, "parents": [{}]}]
        if path.endswith("/files"):
            return PRD_FILES
        return []

    def graphql(self, query, variables):
        note = {"author": {"login": "pat"}, "body": signed("prd", "pat", PRD)["body"], "editor": None, "url": "u",
                "state": "APPROVED"}
        return {"repository": {"pullRequest": {"comments": {"nodes": []}, "reviews": {"nodes": [note]}}}}


def test_the_evaluator_reads_the_signed_files_through_the_api_at_the_head() -> None:
    cfg = cfg_for(name="shop-meta", role="meta")
    gh = _TreeGitHub(cfg, PRD.encode())
    f = gh.facts(7, cfg)
    assert f.contents == at_head(PRD)
    assert not [p for _, p, _ in gh.calls if "/git/blobs/b2" in p]  # only the signed files are read
    assert verdicts(cfg, f)["policy-gate"].ok
    tampered = _TreeGitHub(cfg, b"changed after signing").facts(7, cfg)
    assert not verdicts(cfg, tampered)["policy-gate"].ok


def test_a_missing_approval_names_who_approves_on_which_head() -> None:
    files = [{"filename": "prayog-skills", "status": "modified"}]
    v = verdicts(cfg_for(), facts("harness/HARNESS-SHOP-001", "develop", files=files))["policy-gate"]
    assert v.why.startswith(f"harness: needs an approval by a member of shop-ops on {HEAD[:7]}")


# ── an audit finding nobody may repair (launchpad#154 L1) ──────────────────────


def test_the_audit_next_names_a_second_human_when_every_decider_is_an_author() -> None:
    cfg = cfg_for(name="shop-meta", role="meta")
    files = [{"filename": "prayog-skills", "status": "added"}]
    alone = facts("harness/HARNESS-SHOP-001", "develop", files=files, opener="ops", commits=[])
    assert pe.repair_pool(cfg, "develop", alone) == ([], ["shop-ops"])
    got = pe.audit_next(cfg, "develop", HEAD, alone)
    assert got.startswith("NEXT: add a second human to the shop-ops team") and "PR #7's authors (ops)" in got
    assert "/sign-gate harness HARNESS-SHOP-001 --repair" in got and "revert" not in got
    agent_opened = facts("harness/HARNESS-SHOP-001", "develop", files=files, opener=BOT, commits=[])
    assert pe.repair_pool(cfg, "develop", agent_opened)[0] == ["ops"]
    assert pe.audit_next(cfg, "develop", HEAD, agent_opened).startswith(
        "NEXT: repair it with `/sign-gate harness HARNESS-SHOP-001 --repair`")


def test_facts_head_ancestry_comes_from_the_compare_api() -> None:
    class _Compare(FakeGitHub):
        def req(self, method, path, body=None, params=None):
            self.calls.append((method, path, body))
            return {"status": {f"/compare/{OLD}...{HEAD}": "ahead"}.get(path.split("/shop-api")[1], "diverged")}

    gh = _Compare(cfg_for(), [])
    assert gh.is_ancestor(HEAD, HEAD) and gh.is_ancestor(OLD, HEAD) and not gh.is_ancestor("c" * 40, HEAD)


# ── the integrate branch (launchpad#160): {kind}/{id}-integrate carries the integrate gate ──────────────


CONTAINS = [
    # head, base, tips (branch → (tip, contained)), ok, text in the verdict
    (INTEGRATE, "develop", {FEATURE: (OLD, True)}, True, f"contains the tip of {FEATURE}"),
    (INTEGRATE, "develop", {FEATURE: (OLD, False)}, False,
     f"feature-not-contained: {INTEGRATE} does not contain the tip of {FEATURE} ({OLD[:7]}) — merge {FEATURE} into "
     f"{INTEGRATE}, push, and re-run"),
    (INTEGRATE, "develop", {}, True, f"{FEATURE} is gone: nothing to contain"),  # a repair after the merge
    ("chore/CHR-API-12-integrate", "develop", {"feature/CHR-API-12": (OLD, True)}, True, "contains the tip"),
    (FEATURE, "develop", {FEATURE: (OLD, True)}, False, "develop accepts: {kind}/{id}, {kind}/{id}-integrate"),
    ("incident-fix/INC-API-13-TSK-W1-01", "develop", {}, True, "→ develop"),  # a shortcut: no feature branch
    (TASK, FEATURE, {}, True, f"{TASK} → {FEATURE}"),                             # no containment into feature
]


@pytest.mark.parametrize("head, base, tips, ok, text", CONTAINS)
def test_merge_source_checks_the_integrate_branch_contains_the_feature_tip(head, base, tips, ok, text) -> None:
    got, why = pe.merge_source_verdict(head, base, cfg_for(), tips)
    assert got is ok and text in why, why
    if not ok:
        assert " — " in why  # names the fix


def test_the_branch_kinds_order_and_containment_come_from_the_lock() -> None:
    """Nothing about the integrate branch is hardcoded: rename it and move the rule in the lock, the checks follow."""
    import copy
    lock = copy.deepcopy(LOCK_FOR_FILES)
    lock["branches"]["integrate"] = "land/{kind}/{id}"
    lock["gates"]["integrate"]["contains"]["refuses"] = "{head} lacks {sha} — merge feature/{id}"
    gov = _gov(AGENTS)
    from test_v3_policies import ROLES, MEMBERS
    from launchpad.v3.policies import policy_config
    cfg = policy_config(lock, gov, "shop-api", repo_role="service", delivery_roles=ROLES, reviewers_text="",
                        members=lambda t: MEMBERS.get(t, []))
    assert cfg["branches"]["integrate"] == "land/{kind}/{id}" and cfg["branches"]["match_order"][-1] == "work"
    head = "land/initiative/INIT-SHOP-012"
    assert pe.classify(head, cfg)["type"] == "integrate"
    assert pe.classify(INTEGRATE, cfg)["type"] == "work"
    ok, why = pe.merge_source_verdict(head, "develop", cfg, {FEATURE: (OLD, False)})
    assert not ok and why == f"{head} lacks {OLD[:7]} — merge {FEATURE}"
    assert pe.route(cfg, facts(head, "develop"), "integration", pe.classify(head, cfg))[0] == ["integrate"]
    del lock["gates"]["integrate"]["contains"]
    cfg = policy_config(lock, gov, "shop-api", repo_role="service", delivery_roles=ROLES, reviewers_text="",
                        members=lambda t: MEMBERS.get(t, []))
    assert pe.merge_source_verdict(head, "develop", cfg, {FEATURE: (OLD, False)})[0]


class _BranchGitHub(pe.GitHub):
    """policy-merge-source's reads: the feature branch tip, then the compare API (tip...head)."""

    def __init__(self, cfg: dict, compare: str | None) -> None:
        super().__init__("t", "acme/shop-api")
        self.cfg, self.compare, self.calls = cfg, compare, []

    def trusted_config(self) -> dict:
        return self.cfg

    def req(self, method, path, body=None, params=None):
        import urllib.error
        self.calls.append((method, path))
        if path.endswith("/branches/feature%2FINIT-SHOP-012"):
            if self.compare is None:
                raise urllib.error.HTTPError("u", 404, "Not Found", {}, None)
            return {"commit": {"sha": OLD}}
        if path.endswith(f"/compare/{OLD}...{HEAD}"):
            return {"status": self.compare}
        return {}


@pytest.mark.parametrize("compare, code, text", [
    ("ahead", 0, "OK: "), ("identical", 0, "OK: "), ("diverged", 1, "feature-not-contained"),
    ("behind", 1, "feature-not-contained"), (None, 0, "is gone: nothing to contain"),
])
def test_merge_source_reads_the_feature_tip_through_the_compare_api(compare, code, text, capsys) -> None:
    event = {"pull_request": {"head": {"ref": INTEGRATE, "sha": HEAD}, "base": {"ref": "develop"}}, "repository": {}}
    gh = _BranchGitHub(cfg_for(), compare)
    assert pe.run_branch_check("merge-source", gh, event) == code
    assert text in capsys.readouterr().out


def test_an_integrate_pr_answers_for_the_feature_branchs_audit() -> None:
    cfg = cfg_for()
    assert pe.audited_branch(cfg, INTEGRATE) == FEATURE
    assert pe.audited_branch(cfg, FEATURE) == FEATURE
    assert pe.audited_branch(cfg, WORK) == ""
    clean = verdicts(cfg, facts(INTEGRATE, "develop"))["policy-audit"]
    assert clean.ok and clean.why == f"no open finding on {FEATURE}"
    held = verdicts(cfg, facts(INTEGRATE, "develop", notes=[signed("integrate", "rel", CLOSEOUT)],
                               contents=at_head(CLOSEOUT), open_findings=[pe.audit_title(FEATURE, OLD)]))
    assert not held["policy-audit"].ok and FEATURE in held["policy-audit"].why
    assert not held["policy-gate"].ok and f"finding on {FEATURE}" in held["policy-gate"].why


def test_facts_read_the_open_findings_of_the_feature_branch_an_integrate_head_contains() -> None:
    class _Findings(FakeGitHub):
        def req(self, method, path, body=None, params=None):
            self.calls.append((method, path, body))
            if path.endswith("/pulls/7"):
                return {"head": {"sha": HEAD, "ref": INTEGRATE}, "base": {"ref": "develop"}, "user": {"login": "dev"}}
            if path.endswith("/branches/feature%2FINIT-SHOP-012"):
                return {"commit": {"sha": OLD}}
            return {"status": "ahead"} if path.endswith(f"/compare/{OLD}...{HEAD}") else {}

        def paginate(self, path, params=None):
            if path.endswith("/issues"):
                return [{"title": pe.audit_title(FEATURE, OLD)}, {"title": pe.audit_title(INTEGRATE, OLD)}]
            return []

    f = _Findings(cfg_for(), []).facts(7, cfg_for())
    assert f.open_findings == [pe.audit_title(FEATURE, OLD)]
    assert f.tips == {FEATURE: (OLD, True)}


def test_a_shortcut_task_pr_carries_the_integrate_gate_of_its_kind() -> None:
    cfg = cfg_for()
    head = "incident-fix/INC-API-13-TSK-W1-01"
    assert pe.route(cfg, facts(head, "develop"), "integration", pe.classify(head, cfg))[0] == ["integrate"]


def test_the_integrate_refusal_lists_every_unmet_need_at_once() -> None:
    """The .github/ guard and the attestation in one refusal (launchpad#160 LB4), each naming who acts."""
    files = [{"filename": ".github/workflows/ci.yml", "status": "modified"},
             {"filename": "src/app.py", "status": "modified"}]
    v = verdicts(cfg_for(), facts(INTEGRATE, "develop", files=files))["policy-gate"]
    assert not v.ok and v.why.startswith("integrate: needs an attestation by a member of shop-rel")
    assert "/sign-gate integrate INIT-SHOP-012" in v.why and f"a shop-rel approval on {HEAD[:7]} (it changes .github/)" in v.why
    assert len(v.needs) == 2
    approved = verdicts(cfg_for(), facts(INTEGRATE, "develop", files=files, reviews=[approve("rel")]))["policy-gate"]
    assert approved.why == "integrate: approval without attestation; sign with /sign-gate integrate INIT-SHOP-012"
    signed_in_review = facts(INTEGRATE, "develop", files=files, reviews=[approve("rel")],
                             notes=[signed("integrate", "rel", CLOSEOUT)], contents=at_head(CLOSEOUT))
    assert verdicts(cfg_for(), signed_in_review)["policy-gate"].ok
    review = verdicts(cfg_for(repo={"task_gate": "open"}), facts(TASK, FEATURE, files=files))["policy-review"]
    assert not review.ok and review.why.startswith("open: needs a shop-rel approval")


# ── independence: openers and commit authors / committers, never Co-Authored-By (launchpad#160) ─────────


def test_independence_counts_openers_authors_and_committers_never_co_authors() -> None:
    trailer = "fix\n\nCo-Authored-By: rel <rel@example.com>\nCo-Authored-By: Claude <noreply@anthropic.com>"
    commits = [{"author": BOT, "committer": BOT, "message": trailer, "parents": ["x"]},
               {"author": "dev", "committer": "web-flow", "parents": ["x"]},
               {"author": "ana", "committer": "web-flow", "github_signed": True, "parents": ["x", "y"]}]  # "Update branch"
    f = facts(TASK, FEATURE, opener=BOT, commits=commits)
    assert pe.authors(cfg_for(), f) == {BOT, "dev"}
    assert pe.independent(cfg_for(), f, "rel") and pe.independent(cfg_for(), f, "ana")
    f.commits.append({"author": "dev", "committer": "rel", "parents": ["x"]})
    assert not pe.independent(cfg_for(), f, "rel")  # rel committed it (an amend, a rebase): an author
    f.commits.pop()
    signed_by_coauthor = facts(INTEGRATE, "develop", opener=BOT, commits=commits[:1], reviews=[approve("rel")],
                               notes=[signed("integrate", "rel", CLOSEOUT)], contents=at_head(CLOSEOUT))
    assert verdicts(cfg_for(), signed_by_coauthor)["policy-gate"].ok


def test_a_conflict_resolution_in_a_merge_commit_makes_its_author_an_author() -> None:
    """A person who merges by hand (and resolves a conflict) wrote code: their verify and approval are refused,
    and the description names who may still act, never an author (launchpad#170 LK-N1)."""
    cfg = cfg_for()
    commits = [{"author": BOT, "committer": BOT, "parents": ["x"]},
               {"author": "quinn", "committer": "quinn", "parents": ["x", "y"]}]  # quinn resolved a conflict
    f = facts(TASK, FEATURE, opener=BOT, commits=commits, reviews=[approve("quinn")], **_verified_by("quinn"))
    assert pe.authors(cfg_for(), f) == {BOT, "quinn"}
    v = verdicts(cfg, f)["policy-review"]
    assert not v.ok and "set by an author (quinn)" in v.why and "authors: quinn, shop-bot" in v.why
    lead = v.why.split(" — ")[0]
    assert " by " in lead and "quinn" not in lead and BOT not in lead  # who may act: non-authors only
    clicked = [commits[0], {"author": "quinn", "committer": "web-flow", "github_signed": True, "parents": ["x", "y"]}]
    assert verdicts(cfg, facts(TASK, FEATURE, opener=BOT, commits=clicked, reviews=[approve("quinn")],
                               **_verified_by("quinn")))["policy-review"].ok


def test_the_merge_exemption_is_read_from_the_contract_not_a_constant() -> None:
    cfg = cfg_for()
    assert cfg["merge_commits"] == "count"
    assert cfg["merge_exempt_committers"] == ["web-flow", "noreply@github.com"]  # from the lock
    merge = [{"author": "quinn", "committer": "merge-bot", "github_signed": True, "parents": ["x", "y"]}]
    f = facts(TASK, FEATURE, opener=BOT, commits=merge)
    assert pe.authors(cfg, f) == {BOT, "quinn", "merge-bot"}
    assert pe.authors({**cfg, "merge_exempt_committers": ["merge-bot"]}, f) == {BOT}


def test_policy_gate_never_names_an_author_as_able_to_sign() -> None:
    """LK-N3: the agent may attest integrate (autonomy), but it opened the pull request, so it is not named."""
    cfg = cfg_for({"autonomy": {"sign": {"integrate": {"*": "agent"}}}})
    v = verdicts(cfg, facts(INTEGRATE, "develop", opener=BOT, commits=[{"author": BOT, "parents": ["x"]}]))
    why = v["policy-gate"].why
    assert not v["policy-gate"].ok and BOT not in why and "(who may act: rel)" in why
    other = verdicts(cfg, facts(INTEGRATE, "develop"))["policy-gate"].why
    assert f"a member of shop-rel or {BOT}" in other and f"who may act: rel or {BOT})" in other


def test_commit_facts_read_the_api_users_not_the_message() -> None:
    api = {"sha": "s", "author": {"login": "dev"}, "committer": {"login": "web-flow"}, "parents": [{}],
           "commit": {"message": "x\n\nCo-Authored-By: rel <rel@example.com>"}}
    assert pe.commit_facts(api) == {"sha": "s", "author": "dev", "committer": "web-flow", "committer_email": None,
                                    "github_signed": False, "parents": [{}]}


def test_policy_gate_refuses_when_the_feature_branch_moved_after_the_pull_request_opened() -> None:
    ok = facts(INTEGRATE, "develop", notes=[signed("integrate", "rel", CLOSEOUT)], contents=at_head(CLOSEOUT),
               tips={FEATURE: (OLD, True)})
    assert verdicts(cfg_for(), ok)["policy-gate"].ok
    ok.tips = {FEATURE: (OLD, False)}
    v = verdicts(cfg_for(), ok)["policy-gate"]
    assert not v.ok and f"to contain the tip of {FEATURE} ({OLD[:7]}): merge {FEATURE} into {INTEGRATE}" in v.why


# ── item id formats (#162): the branch-name check reads policy.json item_ids ──


@pytest.mark.parametrize("head, base, ok", [
    ("initiative/INIT-SHOP-012", "develop", True),                     # work
    ("initiative/INIT-SHOP-1234", "develop", True),                    # the number outgrew its padding
    ("initiative/INIT-SHOP-12", "develop", False),                     # {nnn} is zero-padded to 3
    ("initiative/INIT-SHOP-0012", "develop", False),
    ("initiative/INIT-ACME-012", "develop", False),                    # another programme's code
    (TASK, FEATURE, True),                                             # task
    ("bug/BUG-API-31-TSK-W1-01", "develop", True),                     # shortcut task, the repo's code
    ("bug/BUG-META-31-TSK-W1-01", "develop", True),                    # any programme repo holds intake
    ("bug/BUG-WEB-31-TSK-W1-01", "develop", False),                    # not a programme repo's code
    ("bug/BUG-API-031-TSK-W1-01", "develop", False),                   # {issue} is not padded
    ("bug/INIT-SHOP-012-TSK-W1-01", "develop", False),                 # another kind's format
    ("initiative/INIT-SHOP-012-W1", FEATURE, True),                    # closeout
    ("chore/CHR-API-12-integrate", "develop", True),                   # integrate
    ("chore/CHR-12-integrate", "develop", False),
    ("data-migration/DATA-MIGRATION-SHOP-001", "develop", True),       # '*': {KIND} upper-cased
    ("spike/SPK-SHOP-001", "develop", False),
])
def test_branch_name_checks_the_id_against_its_kinds_format(head, base, ok) -> None:
    got, why = pe.branch_name_verdict(head, base, cfg_for())
    assert got is ok, why
    if not ok and pe.classify(head, cfg_for()):
        kind = pe.classify(head, cfg_for())["kind"]
        assert f"the format is {pe.item_id_format(cfg_for(), kind)}" in why and "git branch -m " in why
        assert " — " in why  # names the fix


def test_the_refusal_names_the_format_and_a_renamed_branch() -> None:
    ok, why = pe.branch_name_verdict("bug/BUG-API-031-TSK-W1-01", "develop", cfg_for())
    assert not ok and why == ("rename the branch: git branch -m bug/BUG-API-<issue>-TSK-W1-01, then open the pull "
                              "request again — BUG-API-031 is not a bug id: the format is BUG-{repo}-{issue}")
    shown = pe.description(f"#36 bug/BUG-API-031-TSK-W1-01: {why}")
    assert "git branch -m bug/BUG-API-<issue>-TSK-W1-01" in shown  # the cut keeps the command


def test_a_renamed_branch_never_suggests_an_id_another_change_took() -> None:
    """LP-4: the suggestion keeps the number a placeholder (the programme's first id, 001, is long taken)."""
    ok, why = pe.branch_name_verdict("harness/CONFIG-API", "develop", cfg_for())
    assert not ok and "git branch -m harness/HARNESS-SHOP-<nnn>," in why and "HARNESS-SHOP-001" not in why
    assert pe.example_item_id(cfg_for(), "harness") == "HARNESS-SHOP-001"  # a concrete example elsewhere


def test_a_programmes_own_format_is_the_one_checked() -> None:
    cfg = cfg_for({"item_ids": {"spike": "SPK-{repo}-{issue}"}})
    assert pe.branch_name_verdict("spike/SPK-API-7", "develop", cfg)[0]
    assert not pe.branch_name_verdict("spike/SPIKE-SHOP-001", "develop", cfg)[0]


def test_without_formats_in_policy_json_only_the_outer_rule_applies() -> None:
    cfg = {k: v for k, v in cfg_for().items() if k != "item_ids"}
    assert pe.branch_name_verdict("initiative/anything-goes", "develop", cfg)[0]


# ── launchpad#164: version skew, failure statuses, branch-check descriptions ─


def _write(tmp_path, cfg) -> str:
    import json
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return str(path)


class _LocalConfigGitHub(FakeGitHub):
    """FakeGitHub that reads policy.json from a file, the way the runner does (no trusted_config override)."""

    def __init__(self, path: str, labels: list[str] | None = None) -> None:
        super().__init__({}, labels or [])
        self.policy_path = path

    trusted_config = pe.GitHub.trusted_config


def test_policy_json_carries_the_schema_version_the_evaluator_reads() -> None:
    cfg = cfg_for()
    assert cfg["schema_version"] == pe.SCHEMA_VERSION
    assert pe.check_config(cfg) is cfg


def test_an_old_format_policy_json_posts_a_failure_naming_the_fix(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "s.md"))
    old = {k: v for k, v in cfg_for().items() if k != "schema_version"}
    del old["branches"]["match_order"]  # the shape before the harness bump (KeyError 'match_order' in the walk)
    gh = _LocalConfigGitHub(_write(tmp_path, old))
    assert pe.run_evaluate(gh, "pull_request_target", {"action": "opened", "pull_request": {"number": 7}}, "run") == 1
    posted = [b for m, p, b in gh.calls if m == "POST" and p.endswith(f"/statuses/{HEAD}")]
    assert [b["context"] for b in posted] == ["policy-gate"]
    assert posted[0]["state"] == "failure" and len(posted[0]["description"]) <= pe.STATUS_MAX
    assert "older schema" in posted[0]["description"] and "apply-harness" in posted[0]["description"]
    assert "NEXT: " + pe.HARNESS_FIX in (tmp_path / "s.md").read_text(encoding="utf-8")


def test_an_unknown_schema_version_is_refused_too(tmp_path) -> None:
    with pytest.raises(pe.ConfigError, match="unknown schema .*apply-harness"):
        pe.check_config({**cfg_for(), "schema_version": pe.SCHEMA_VERSION + 1})
    bad = tmp_path / "policy.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(pe.ConfigError, match="unreadable"):
        pe.load_config(str(bad))


def test_an_evaluator_exception_still_posts_every_required_status(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "s.md"))

    def boom(*_a, **_k):
        raise RuntimeError("compare API down")

    monkeypatch.setattr(pe, "evaluate", boom)
    gh = FakeGitHub(cfg_for(), [])
    assert pe.run_evaluate(gh, "pull_request_target", {"action": "opened", "pull_request": {"number": 7}}, "run") == 1
    posted = {b["context"]: b for m, p, b in gh.calls if m == "POST" and "/statuses/" in p}
    assert set(posted) == set(cfg_for()["role_checks"]["feature"]) & {"policy-review", "policy-gate"}
    why = posted["policy-gate"]["description"]
    assert posted["policy-gate"]["state"] == "failure"
    assert why.startswith("policy evaluator failed — re-run launchpad apply-harness") and len(why) <= pe.STATUS_MAX


def test_the_audit_posts_a_failure_on_an_old_policy_json(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "s.md"))
    gh = _LocalConfigGitHub(_write(tmp_path, {"generated_by": "launchpad"}))
    assert pe.run_audit(gh, {"ref": "refs/heads/develop", "after": HEAD}, "ops", "run") == 1
    posted = [b for m, p, b in gh.calls if m == "POST" and "/statuses/" in p]
    assert [(b["context"], b["state"]) for b in posted] == [("policy-audit", "failure")]
    assert "apply-harness" in posted[0]["description"]


def test_a_branch_check_on_an_old_policy_json_refuses_with_the_fix(tmp_path, capsys) -> None:
    gh = _LocalConfigGitHub(_write(tmp_path, {"generated_by": "launchpad"}))
    event = {"pull_request": {"number": 7, "head": {"ref": INTEGRATE, "sha": HEAD}, "base": {"ref": "develop"}}}
    assert pe.run_branch_check("merge-source", gh, event) == 1
    out = capsys.readouterr().out
    assert "::error title=policy-merge-source::" in out and "apply-harness" in out


def test_a_branch_check_refusal_is_the_checks_description_and_names_the_pr(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "s.md"))
    event = {"pull_request": {"number": 24, "head": {"ref": FEATURE, "sha": HEAD}, "base": {"ref": "develop"}}}
    gh = _BranchGitHub(cfg_for(), "ahead")
    assert pe.run_branch_check("merge-source", gh, event) == 1
    out = capsys.readouterr().out
    line = next(ln for ln in out.splitlines() if ln.startswith("::error title=policy-merge-source::"))
    desc = line.split("::", 2)[2]
    assert desc.startswith(f"#24 {FEATURE} cannot merge into develop — open the pull request from a branch")
    assert len(desc) <= pe.STATUS_MAX
    assert f"REFUSED: #24 {FEATURE} cannot merge" in out
    assert "policy-merge-source: failure" in (tmp_path / "s.md").read_text(encoding="utf-8")
    assert pe.run_branch_check("branch-name", gh, event) == 1
    assert f"::error title=policy-branch-name::#24 {FEATURE} is not a branch develop accepts" in capsys.readouterr().out


def test_a_branch_check_pass_names_the_pr_too(capsys) -> None:
    event = {"pull_request": {"number": 25, "head": {"ref": INTEGRATE, "sha": HEAD}, "base": {"ref": "develop"}}}
    assert pe.run_branch_check("merge-source", _BranchGitHub(cfg_for(), "ahead"), event) == 0
    assert f"::notice title=policy-merge-source::#25 {INTEGRATE} → develop" in capsys.readouterr().out


# ── a shortcut task PR carries the task gate too (launchpad#167 LK1) ───────────

SHORTCUT = "incident-fix/INC-API-13-TSK-W1-01"
SHORTCUT_CLOSEOUT = "docs/spec/INC-API-13/closeout/W1.md"


def _shortcut(**kw) -> Facts:
    return facts(SHORTCUT, "develop", contents=at_head(SHORTCUT_CLOSEOUT),
                 notes=[signed("integrate", "rel", SHORTCUT_CLOSEOUT, item="INC-API-13")], **kw)


def test_a_shortcut_task_pr_needs_the_task_gate_and_the_integrate_gate() -> None:
    cfg = cfg_for()
    v = verdicts(cfg, _shortcut())
    assert v["policy-gate"].ok  # the integrate attestation alone ...
    assert not v["policy-review"].ok and "n/a" not in v["policy-review"].why  # ... no longer merges it
    assert v["policy-review"].why.startswith("reviewed: needs task/verified")
    v = verdicts(cfg, _shortcut(**_verified_by("quinn"), reviews=[approve("ana")]))
    assert v["policy-review"].ok and v["policy-gate"].ok and v["policy-audit"].ok
    unsigned = verdicts(cfg, facts(SHORTCUT, "develop", **_verified_by("quinn"), reviews=[approve("ana")]))
    assert unsigned["policy-review"].ok and not unsigned["policy-gate"].ok


def test_a_single_task_bug_shortcut_needs_the_task_gate_too() -> None:
    cfg = cfg_for()
    head, closeout = "bug/BUG-API-31-TSK-W1-01", "docs/spec/BUG-API-31/closeout/W1.md"
    assert cfg["kind_flows"]["bug"]["flow"] == "shortcut-if-single-task"
    note = signed("integrate", "rel", closeout, item="BUG-API-31")
    v = verdicts(cfg, facts(head, "develop", contents=at_head(closeout), notes=[note]))
    assert v["policy-gate"].ok and not v["policy-review"].ok
    v = verdicts(cfg, facts(head, "develop", contents=at_head(closeout), notes=[note], **_verified_by("quinn"),
                            reviews=[approve("ana")]))
    assert v["policy-review"].ok and v["policy-gate"].ok


def test_a_task_branch_of_a_feature_kind_into_develop_still_has_no_gate() -> None:
    v = verdicts(cfg_for(), facts(TASK, "develop", **_verified_by("quinn"), reviews=[approve("ana")]))
    assert not v["policy-gate"].ok and "n/a" in v["policy-review"].why


# ── hold, enforced by the forge (launchpad#167) ───────────────────────────────


def _held_pr() -> dict:
    return {"labels": ["hold"], "label_events": [{"event": "labeled", "label": "hold", "actor": "pat"}]}


def test_the_hold_label_on_the_pull_request_fails_review_and_gate() -> None:
    cfg = cfg_for()
    assert cfg["hold_label"] == LOCK_FOR_FILES["hold"]["label"]
    f = _shortcut(**_verified_by("quinn"), reviews=[approve("ana")])
    f.labels += ["hold"]
    f.label_events.append({"event": "labeled", "label": "hold", "actor": "pat"})
    v = verdicts(cfg, f)
    for c in ("policy-review", "policy-gate"):
        assert not v[c].ok
        assert v[c].why == "held: pat added hold to this pull request — remove the hold label to resume"
    assert v["policy-audit"].ok
    f.labels.remove("hold")
    assert all(x.ok for x in verdicts(cfg, f).values())


def test_a_hold_on_the_item_ticket_fails_review_and_gate() -> None:
    cfg = cfg_for()
    f = facts(TASK, FEATURE, held={"where": "acme/shop-meta#11", "by": "pat"})
    v = verdicts(cfg, f)
    assert pe.description(v["policy-review"].why).startswith(
        "held: pat added hold to acme/shop-meta#11 — remove the hold label to resume")
    assert v["policy-review"].needs[0].endswith("then comment on this pull request to run the checks again")
    assert "reviewed: needs" in v["policy-review"].why  # what it would need after the hold, for the run summary
    assert not v["policy-gate"].ok and v["policy-gate"].why.startswith("held: pat")


class _TicketGitHub(FakeGitHub):
    """The item ticket reads: the intake issue named by a bug id, the board marker search for any other id."""

    def __init__(self, cfg: dict, issue: dict, search: list[dict]) -> None:
        super().__init__(cfg, [])
        self.issue, self.search = issue, search

    def req(self, method, path, body=None, params=None):
        self.calls.append((method, path, params))
        if path == "/search/issues":
            return {"items": self.search}
        if "/issues/" in path:
            return self.issue
        return {}

    def paginate(self, path, params=None):
        self.calls.append(("GET", path, params))
        return [{"event": "labeled", "label": {"name": "hold"}, "actor": {"login": "ana"}},
                {"event": "labeled", "label": {"name": "hold"}, "actor": {"login": "pat"}}]


def test_the_item_ticket_is_found_by_the_id_or_the_board_marker() -> None:
    cfg = cfg_for()
    assert pe.item_id_fields(cfg, "bug", "BUG-API-32") == {"repo": "API", "issue": "32"}
    assert pe.item_id_fields(cfg, "initiative", "INIT-SHOP-012") == {}
    held = {"number": 32, "labels": [{"name": "hold"}]}
    gh = _TicketGitHub(cfg, held, [])
    got = gh.ticket_hold(cfg, pe.classify("bug/BUG-API-32-TSK-W1-01", cfg), "bug")
    assert got == {"where": "acme/shop-api#32", "by": "pat"}  # the last one who added it
    assert ("GET", "/repos/acme/shop-api/issues/32", None) in gh.calls
    assert not any(p == "/search/issues" for _, p, _ in gh.calls)
    marker = "<!-- prayog-board: INIT-SHOP-012 -->"
    hits = [{"repository_url": "https://api.github.com/repos/acme/other", "number": 3, "body": marker,
             "labels": [{"name": "hold"}]},                                  # not a programme repo
            {"repository_url": "https://api.github.com/repos/acme/shop-meta", "number": 4,
             "body": "<!-- prayog-board: INIT-SHOP-012/shop-api/W1 -->", "labels": [{"name": "hold"}]},  # a wave
            {"repository_url": "https://api.github.com/repos/acme/shop-meta", "number": 11, "body": f"x\n{marker}",
             "labels": [{"name": "hold"}]}]
    gh = _TicketGitHub(cfg, {}, hits)
    assert gh.ticket_hold(cfg, pe.classify(TASK, cfg), "initiative") == {"where": "acme/shop-meta#11", "by": "pat"}
    q = next(p for m, path, p in gh.calls if path == "/search/issues")["q"]
    assert q == '"prayog-board: INIT-SHOP-012 -->" in:body org:acme is:issue'
    hits[-1]["labels"] = []
    assert _TicketGitHub(cfg, {}, hits).ticket_hold(cfg, pe.classify(TASK, cfg), "initiative") is None


def test_an_unreadable_item_ticket_does_not_crash_the_evaluator(capsys) -> None:
    import urllib.error

    class _Down(_TicketGitHub):
        def req(self, method, path, body=None, params=None):
            raise urllib.error.HTTPError(path, 403, "forbidden", {}, None)

    cfg = cfg_for()
    assert _Down(cfg, {}, []).ticket_hold(cfg, pe.classify(TASK, cfg), "initiative") is None
    assert "its hold is not checked" in capsys.readouterr().out


def test_policy_yml_reruns_when_a_label_is_added_or_removed() -> None:
    text = pe_files()[".github/workflows/policy.yml"]
    prt = text.split("pull_request_target:", 1)[1].split("\n", 2)[1]
    assert "labeled" in prt and "unlabeled" in prt


def pe_files() -> dict[str, str]:
    from launchpad.v3.policies import generated_files
    gov = _gov(AGENTS)
    return generated_files(LOCK_FOR_FILES, gov, cfg_for())


# ── who may act, and the way out when nobody independent is left (launchpad#167 LK2, LK3) ───


def test_the_description_leads_with_what_is_missing_and_who_may_act() -> None:
    v = verdicts(cfg_for(), facts(TASK, FEATURE, opener=BOT, commits=[{"author": "ana", "parents": ["x"]}]))
    desc = pe.description(v["policy-review"].why)
    assert desc.startswith(f"reviewed: needs task/verified and an approval on {HEAD[:7]} by ops, raj or rel — ")
    assert "ana" not in desc.split(" — ")[0]  # an author never shows up as who may act
    assert len(desc) <= pe.STATUS_MAX and not desc[:-1].endswith(" ")
    assert "someone who verified the change (not an author)" in v["policy-review"].why  # the detail, in full


def _two_identities(extra: dict | None = None) -> dict:
    """A programme of one person (nik: every decider) and one agent identity."""
    cfg = cfg_for(extra)
    for rule in cfg["gates"].values():
        for r in [rule, *(rule.get("kinds") or {}).values()]:
            if "deciders" in r:
                r["deciders"] = ["nik"]
    for entry in [*cfg["guarded_paths"], *cfg["owners"]]:
        entry["deciders"] = ["nik"]
    if "verifiers" in cfg:
        cfg["verifiers"] = ["nik"]
    return cfg


def test_when_every_verifier_is_an_author_the_description_names_the_fix() -> None:
    hand_fixed = [{"author": BOT, "parents": ["x"]}, {"author": "nik", "parents": ["y"]}]  # nik resolved a conflict
    cfg = _two_identities()
    v = verdicts(cfg, facts(TASK, FEATURE, opener=BOT, commits=hand_fixed, **_verified_by("nik"),
                            reviews=[approve("nik")]))["policy-review"]
    desc = pe.description(v.why)
    assert desc.startswith("reviewed: no independent verifier left (authors: nik, shop-bot) — add a verifier to "
                           "the verifiers team")
    assert v.needs[0].endswith("or the agent redoes the change in a new PR (close this one and delete its branch first)")
    team = _two_identities({"verifiers": "shop-qa"})
    v = verdicts(team, facts(TASK, FEATURE, opener=BOT, commits=hand_fixed))["policy-review"]
    assert "add a verifier to shop-qa, or the agent redoes the change in a new PR" in pe.description(v.why)
    fine = verdicts(cfg, facts(TASK, FEATURE, opener=BOT, commits=hand_fixed[:1]))["policy-review"]
    assert not fine.ok and "no independent" not in fine.why and "by nik" in fine.why


def test_when_every_signer_is_an_author_policy_gate_names_the_fix() -> None:
    cfg = _two_identities()
    v = verdicts(cfg, facts(INTEGRATE, "develop", opener=BOT, commits=[{"author": "nik", "parents": ["x"]}]))
    assert pe.description(v["policy-gate"].why).startswith(
        "integrate: no independent signer left (authors: nik, shop-bot) — add a signer to shop-rel, or the agent "
        "redoes the change in a new PR")


# ── attestations under stamp.since; upstream-heads naming an intake issue (prayog#176) ─────────


def _without_algorithm(version: str) -> dict:
    note = signed("prd", "pat", PRD)
    body = note["body"].replace("  digest-algorithm: sha256\n", "").replace(
        "    act: sign\n", f"    act: sign\n    skill-version: {version}\n")
    return {**note, "body": body}


def test_an_attestation_stamped_before_digest_algorithm_was_required_uses_the_contracts() -> None:
    cfg = cfg_for(name="shop-meta", role="meta")
    since = cfg["attestation_since"]["digest-algorithm"]
    prd = [{"filename": PRD, "status": "added"}]
    old = facts("initiative/INIT-SHOP-012", "develop", files=prd, contents=at_head(PRD),
                notes=[_without_algorithm("3.0.0-rc.7")])
    assert pe.version_key("3.0.0-rc.7") < pe.version_key(since)
    assert verdicts(cfg, old)["policy-gate"].ok
    new = facts("initiative/INIT-SHOP-012", "develop", files=prd, contents=at_head(PRD),
                notes=[_without_algorithm(since)])
    v = verdicts(cfg, new)["policy-gate"]
    assert not v.ok and "lacks digest-algorithm" in v.why


def test_upstream_heads_may_name_an_intake_issue() -> None:
    body = attestation("spec").replace("  upstream-heads: []\n",
                                       "  upstream-heads:\n    - repo: acme/shop-api\n      issue: 32\n")
    got = pe.parse_attestation(body)
    assert got["upstream-heads"] == [{"repo": "acme/shop-api", "issue": "32"}] and got["gate"] == "spec"
    cfg = cfg_for()
    spec = [{"filename": SPEC, "status": "added"}]
    note = {"author": "ana", "body": attestation("spec", digests={SPEC: pe.content_digest(SPEC.encode())}).replace(
        "  upstream-heads: []\n", "  upstream-heads:\n    - repo: acme/shop-api\n      issue: 32\n"),
        "editor": None, "url": "u"}
    assert verdicts(cfg, facts("initiative/INIT-SHOP-012", "develop", files=spec, contents=at_head(SPEC),
                               notes=[note]))["policy-gate"].ok


# ── rc.8 forge gate (launchpad#172) ─────────────────────────────────────────


def test_policy_gate_refuses_while_the_gates_papers_are_not_dropped() -> None:
    """LP-2: a signed prd pull request whose readiness papers (drop-at: prd) are still at the head is refused."""
    cfg = cfg_for(name="shop-meta", role="meta")
    assert READINESS in pe.drop_paths(cfg, "prd", "INIT-SHOP-012")
    kw = {"files": PRD_FILES, "notes": [signed("prd", "pat", PRD)], "contents": at_head(PRD)}
    assert verdicts(cfg, facts(META_WORK, "develop", present=set(), **kw))["policy-gate"].ok
    v = verdicts(cfg, facts(META_WORK, "develop", present={READINESS}, **kw))["policy-gate"]
    assert not v.ok and v.why == (f"prd: papers not dropped: {READINESS} — commit the drop (the PR's opener or agent), "
                                  f"then sign")
    assert v.needs[0].startswith("papers not dropped: ")


def test_the_evaluator_reads_whether_the_papers_are_still_at_the_head() -> None:
    """LP-2 end to end: the contents API at the head says which drop paths are still there."""
    cfg = cfg_for(name="shop-meta", role="meta")
    f = _TreeGitHub(cfg, PRD.encode(), present=(READINESS,)).facts(7, cfg)
    assert f.present == {READINESS}
    assert "papers not dropped" in verdicts(cfg, f)["policy-gate"].why
    assert verdicts(cfg, _TreeGitHub(cfg, PRD.encode()).facts(7, cfg))["policy-gate"].ok


def test_an_agent_signing_a_human_gate_leads_with_the_autonomy_reason() -> None:
    """LP-11: the agent attests prd (sign: human) and the only human decider opened the pull request: the status
    leads with "needs a human signer", then names the way out."""
    cfg = cfg_for(name="shop-meta", role="meta")
    f = facts(META_WORK, "develop", opener="pat", files=PRD_FILES, notes=[signed("prd", BOT, PRD)],
              contents=at_head(PRD))
    v = verdicts(cfg, f)["policy-gate"]
    assert not v.ok and v.why.startswith(f"prd needs a human signer; {BOT} is an agent — no independent human signer "
                                         f"left (authors: dev, pat)")
    approved = facts(META_WORK, "develop", opener="pat", files=PRD_FILES, reviews=[approve(BOT)])
    v = verdicts(cfg, approved)["policy-gate"]
    assert v.why.startswith(f"prd: needs a human signer; {BOT} is an agent — no independent human signer left")


def test_both_branch_checks_name_the_same_accepted_heads() -> None:
    """LP-12: policy-branch-name and policy-merge-source list one set of heads for a base."""
    cfg = cfg_for()
    heads = pe.accepted_heads(cfg, "integration")
    assert heads == ("{kind}/{id}, {kind}/{id}-integrate, {kind}/{id}-{lane}, {kind}/{id}-contract-{contract}; "
                     "{kind}/{id}-{task} for a shortcut kind: bug, incident-fix, "
                     "chore")
    _, name = pe.branch_name_verdict("hotfix", "develop", cfg)
    _, source = pe.merge_source_verdict("hotfix", "develop", cfg)
    assert f"({heads})" in name and source.endswith(f"accepts: {heads}")


def test_a_merge_github_made_is_exempt_by_its_noreply_email_too() -> None:
    """PK-1: GitHub's merge commit names no committer login through some APIs; its git committer email (GitHub's
    noreply identity) is in the exempt list, so the person who clicked merge is not counted."""
    cfg = cfg_for()
    assert "noreply@github.com" in cfg["merge_exempt_committers"]  # from the lock (prayog#179)
    assert cfg["merge_exempt_requires"] == "github-signature"
    merge = [{"author": "quinn", "committer": None, "committer_email": "NoReply@GitHub.com", "github_signed": True,
              "parents": ["x", "y"]}]
    assert pe.authors(cfg, facts(TASK, FEATURE, opener=BOT, commits=merge)) == {BOT}  # any case
    local = [{"author": "quinn", "committer": "quinn", "committer_email": "noreply@github.com", "github_signed": False,
              "parents": ["x", "y"]}]  # a local merge naming GitHub's identity, without GitHub's signature
    assert pe.authors(cfg, facts(TASK, FEATURE, opener=BOT, commits=local)) == {BOT, "quinn"}
    unsigned_flow = [{"author": "quinn", "committer": "web-flow", "parents": ["x", "y"]}]  # fail closed
    assert pe.authors(cfg, facts(TASK, FEATURE, opener=BOT, commits=unsigned_flow)) == {BOT, "quinn"}
    old = {k: v for k, v in cfg.items() if k != "merge_exempt_requires"}  # a policy.json before the key: closed
    assert pe.authors(old, facts(TASK, FEATURE, opener=BOT, commits=unsigned_flow)) == {BOT, "quinn"}
    by_hand = [{"author": "quinn", "committer": "quinn", "committer_email": "quinn@example.com", "parents": ["x", "y"]}]
    assert pe.authors(cfg, facts(TASK, FEATURE, opener=BOT, commits=by_hand)) == {BOT, "quinn"}
    api = {"sha": "m", "author": {"login": "quinn"}, "committer": {"login": "web-flow"}, "parents": [{}, {}],
           "commit": {"committer": {"email": "noreply@github.com"}, "verification": {"verified": True, "reason": "valid"}}}
    got = pe.commit_facts(api)
    assert got["committer_email"] == "noreply@github.com" and got["github_signed"] is True
    api["commit"]["verification"] = {"verified": False, "reason": "unsigned"}
    assert pe.commit_facts(api)["github_signed"] is False


def test_a_commit_with_no_github_author_fails_closed() -> None:
    """#178: an unlinked git author could be anyone, the signer included — the checks refuse, naming the fix."""
    cfg = cfg_for()
    lost = [{"sha": "d" * 40, "author": None, "parents": ["x"]}]
    repair = {"title": "repair: spec INIT-SHOP-012", "ancestors": {HEAD, "c" * 40}}
    v = verdicts(cfg, facts(WORK, "develop", reviews=[approve("ana")], commits=lost, **repair))["policy-gate"]
    assert not v.ok and "unattributed commits ddddddd:" in v.why and "user.email" in v.why
    ok = verdicts(cfg, facts(WORK, "develop", reviews=[approve("ana")], **repair))["policy-gate"]
    assert "unattributed" not in ok.why


def test_lane_and_contract_branches_are_classified() -> None:
    """rc.9: the solution / plan papers and each contract have branches of their own."""
    cfg = cfg_for()
    assert pe.classify("initiative/INIT-SHOP-012-solution", cfg) == {"type": "lane", "kind": "initiative",
                                                                    "id": "INIT-SHOP-012", "lane": "solution"}
    got = pe.classify("initiative/INIT-SHOP-012-contract-CTR-01", cfg)
    assert got["type"] == "contract_lane" and got["contract"] == "CTR-01"
    assert pe.classify("initiative/INIT-SHOP-012-billing", cfg) is None or \
        pe.classify("initiative/INIT-SHOP-012-billing", cfg)["type"] != "lane"


def test_a_contract_gate_needs_the_provider_and_every_consumer(monkeypatch) -> None:
    """#184: one attestation per consumer repo's owner, plus the provider's design decider."""
    cfg = cfg_for()
    rule = cfg["gates"]["contract"]
    rule["consumer_signers"] = {"shop-web": ["web-lead"], "shop-mobile": ["mob-lead"]}
    provider = rule["deciders"][0]
    repair = {"title": "contract: INIT-SHOP-012", "ancestors": {HEAD, "c" * 40}}
    CTR = "initiative/INIT-SHOP-012-contract-CTR-01"
    for signed, want in (([provider], ["shop-web", "shop-mobile"]), ([provider, "web-lead"], ["shop-mobile"]),
                         (["web-lead", "mob-lead"], ["provider's"])):
        monkeypatch.setattr(pe, "accepted_attestations", lambda c, f, g, k, s=signed: (list(s), []))
        v = verdicts(cfg, facts(CTR, "develop", **repair))["policy-gate"]
        assert not v.ok and all(w in v.why for w in want), (signed, v.why)
    monkeypatch.setattr(pe, "accepted_attestations", lambda c, f, g, k: ([provider, "web-lead", "mob-lead"], []))
    v = verdicts(cfg, facts(CTR, "develop", **repair))["policy-gate"]
    assert "consumer" not in v.why and "provider's" not in v.why


def test_a_lane_pull_request_routes_to_its_gate() -> None:
    """rc.9: the solution papers' branch leads to the solution gate, a contract's branch to the contract gate."""
    meta, service = cfg_for(name="shop-meta", role="meta"), cfg_for()
    for cfg, head, gate in ((meta, "initiative/INIT-SHOP-012-solution", "solution"),
                            (meta, "initiative/INIT-SHOP-012-plan", "plan"),
                            (service, "initiative/INIT-SHOP-012-contract-CTR-01", "contract")):
        f = facts(head, "develop")
        assert pe.route(cfg, f, "integration", pe.classify(head, cfg))[0] == [gate], head
