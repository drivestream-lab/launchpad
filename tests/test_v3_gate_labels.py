"""apply-gates and status read labels and gate deciders from the contract lock (no github.review_roles)."""

from __future__ import annotations

from pathlib import Path

from launchpad.harness.skills_resolve import resolve_delivery_contract, resolve_gate_resources
from launchpad.v3.contract import load_lock

V3 = Path(__file__).resolve().parent / "fixtures" / "prayog-skills-v3"
V2_LABELS = {"impact-map-lgtm", "spec-lgtm", "wave-accepted"}


def test_v3_fixture_contract_id():
    assert resolve_delivery_contract(V3) == "sdd-delivery/v3"


def test_v3_meta_labels_are_profile_scoped():
    labels, deciders = resolve_gate_resources(V3, "meta-pm")
    names = {item["name"] for item in labels}
    assert "prd/approved" in names
    assert "prd/revised" in names
    assert "hold" in names
    assert "spec/approved" not in names
    assert names.isdisjoint(V2_LABELS)
    assert deciders["prd"] == ["intent-decider"]
    assert deciders["closure"] == ["housekeeping-decider"]
    assert "spec" not in deciders


def test_v3_app_labels_exclude_prd_gate():
    labels, deciders = resolve_gate_resources(V3, "python-backend")
    names = {item["name"] for item in labels}
    assert {"spec/approved", "wave/approved", "release/approved", "task/verified"} <= names
    assert "prd/approved" not in names
    assert names.isdisjoint(V2_LABELS)
    lock = load_lock(V3)
    assert deciders["spec"] == [lock["gates"]["spec"]["decider"]]
    assert deciders["wave"] == [lock["gates"]["wave"]["decider"]]
    assert "task" not in deciders  # decider none: the task-gate level rules, not a team


def test_labels_and_colors_come_from_the_lock():
    labels, _ = resolve_gate_resources(V3, "python-backend")
    lock_labels = {item["name"]: item for item in load_lock(V3)["labels"]}
    for label in labels:
        assert label["color"] == lock_labels[label["name"]]["color"].lstrip("#")


class _Gov:
    def __init__(self, overrides: dict[str, dict]):
        self._lock = load_lock(V3)
        self._overrides = overrides

    def kind_flow(self, kind: str) -> dict:
        return {**self._lock["kind_flows"][kind], **self._overrides.get(kind, {})}


def test_integrate_deciders_follow_kind_flows_and_governance_overrides():
    lock = load_lock(V3)
    expected = sorted({f["integrate_decider"] for f in lock["kind_flows"].values() if f.get("integrate_decider")})
    _, deciders = resolve_gate_resources(V3, "python-backend")
    assert deciders["integrate"] == expected
    _, deciders = resolve_gate_resources(V3, "python-backend", _Gov({"bug": {"integrate_decider": "design-decider"}}))
    assert deciders["integrate"] == sorted(set(expected) | {"design-decider"})


# ── apply-gates: labels from the lock, one row per gate decider ──────────────

SCHEMA = Path(__file__).resolve().parent / "fixtures" / "schema"


class _Forge:
    def __init__(self, dry_run: bool, access: dict[str, str]):
        self.labels: list[str] = []
        self.access = access

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def ensure_label(self, org, repo, name, *, color, description):
        self.labels.append(name)

    def team_repo_permission(self, org, repo, team):
        return self.access.get(team)

    def list_labels(self, org, repo):
        return list(self.labels)


def _apply_gates(tmp_path: Path, monkeypatch, access: dict[str, str], harness_roles: str | None = None,
                 apply: bool = False):
    import shutil

    from launchpad.commands import apply_gates

    cfg = tmp_path / "config"
    cfg.mkdir()
    for name in ("programme-day1.yaml", "governance-day1.yaml", "harness-day1.yaml"):
        shutil.copy(SCHEMA / name, cfg / name.replace("-day1", "" if name.startswith("programme") else "-apex-common"))
    if harness_roles is not None:
        h = cfg / "harness-apex-common.yaml"
        h.write_text(h.read_text(encoding="utf-8").replace("  housekeeping-decider: pe-team\n", harness_roles),
                     encoding="utf-8")
    ws = tmp_path / "ws"
    shutil.copytree(V3, ws / "kola-meta" / "prayog-skills")
    forges: list[_Forge] = []

    def make(dry_run: bool):
        forges.append(_Forge(dry_run, access))
        return forges[-1]

    monkeypatch.setattr(apply_gates, "GitHubForgeProvider", make)
    rc = apply_gates.run_apply_gates(meta=True, apply=apply, config_dir=cfg, workspace=ws)
    return rc, forges[0]


def test_apply_gates_creates_lock_labels_and_checks_each_decider(tmp_path, monkeypatch, capsys):
    rc, forge = _apply_gates(tmp_path, monkeypatch, {"pe-team": "push"})
    out = capsys.readouterr().out
    assert rc == 0
    assert "prd/approved" in forge.labels and "spec/approved" not in forge.labels
    assert "prd: intent-decider → pe-team  (permission: push)" in out
    assert "closure: housekeeping-decider → pe-team" in out
    assert "apply-gates --meta --apply" in out


def test_apply_gates_refuses_an_unmapped_decider_and_names_the_fix(tmp_path, monkeypatch, capsys):
    rc, _ = _apply_gates(tmp_path, monkeypatch, {"pe-team": "push"}, harness_roles="")
    cap = capsys.readouterr()
    assert rc == 1
    assert "closure: decider 'housekeeping-decider' has no team — map it under delivery_roles" in cap.err
    assert "fix the decider teams named above" in cap.out and "NEXT" in cap.out


def test_apply_gates_names_the_access_fix(tmp_path, monkeypatch, capsys):
    rc, _ = _apply_gates(tmp_path, monkeypatch, {})
    assert rc == 1
    assert "-f permission=push" in capsys.readouterr().err


def test_gate_deciders_by_repo_role_match_policy_json() -> None:
    _, by_profile = resolve_gate_resources(V3, "meta-pm")
    _, by_role = resolve_gate_resources(V3, "meta-pm", None, "meta")
    assert "release" in by_role and "release" not in by_profile  # meta's policy.json has a release gate
    assert "spec" not in by_role


def test_apply_gates_next_is_apply_rulesets_while_the_repo_has_none(tmp_path, monkeypatch, capsys):
    """F13: the bootstrap goes gates → rulesets → forge templates; NEXT never skips the rulesets."""
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    rc, _ = _apply_gates(tmp_path, monkeypatch, {"pe-team": "push"}, apply=True)
    box = " ".join(capsys.readouterr().out.split("NEXT:", 1)[1].replace("║", " ").split())
    assert rc == 0 and "apply-rulesets --meta --apply" in box
