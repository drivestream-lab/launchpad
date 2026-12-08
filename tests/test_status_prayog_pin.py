"""status compares the prayog pin with the pin this launchpad records, and checks the pin's freshness with one rule
for the meta repo and every service repo (launchpad#175 LP-13)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from launchpad.commands import status as status_mod
from launchpad.commands.status import _print_prayog_freshness, _print_skills_drift, run_status
from launchpad.v3.pin import supported_pin
from launchpad.v3.contract import SHIPPED_LOCK, missing_keys


def _h(ref: str):
    skill = SimpleNamespace(repo="prayog-skills", org="drivestream-lab", ref=ref)
    return SimpleNamespace(profiles={"meta-pm": SimpleNamespace(skills=[skill])})


def test_status_recommends_only_the_pin_whose_contract_it_carries(capsys) -> None:
    """GR3-04: never recommend a pin this launchpad cannot read."""
    import json

    supported = supported_pin()
    assert supported and not missing_keys(json.loads(SHIPPED_LOCK.read_text(encoding="utf-8")))
    _print_prayog_freshness(_h(supported))
    assert "whose contract this launchpad carries" in capsys.readouterr().out
    _print_prayog_freshness(_h("v3.0.0-rc.1"))
    out = capsys.readouterr().out
    assert f"carries the contract of {supported}" in out and "available on GitHub" not in out


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "protocol.file.allow=always", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, name: str) -> str:
    (repo / name).write_text(name, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-qm", name)
    return _git(repo, "rev-parse", "HEAD")


def _upstream(tmp_path: Path) -> Path:
    up = tmp_path / "upstream"
    up.mkdir()
    _git(up, "init", "-q", "-b", "work")
    _commit(up, "one")
    _git(up, "tag", "v9.9.9")
    return up


def _pinned_clone(ws: Path, name: str, up: Path) -> Path:
    repo = ws / name
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "develop")
    _git(repo, "submodule", "-q", "add", "-b", "work", str(up), "prayog-skills")
    _git(repo, "commit", "-qm", "pin")
    return repo


def _profile(ref: str):
    return SimpleNamespace(skills=[SimpleNamespace(org="acme", repo="prayog-skills", ref=ref)], constitution=None)


FIX = "launchpad apply-harness --repo svc --apply"


def test_a_pin_at_the_tip_is_checked_on_origin(tmp_path, capsys) -> None:
    repo = _pinned_clone(tmp_path, "svc", _upstream(tmp_path))
    assert _print_skills_drift(_profile("work"), repo, FIX) == (False, "")
    out = capsys.readouterr().out
    assert "[✔] pin:" in out and "is the origin tip of work (checked)" in out


def test_a_moved_branch_tip_is_a_warning_naming_apply_harness(tmp_path, capsys) -> None:
    up = _upstream(tmp_path)
    repo = _pinned_clone(tmp_path, "svc", up)
    tip = _commit(up, "two")
    assert _print_skills_drift(_profile("work"), repo, FIX) == (False, FIX)
    out = capsys.readouterr().out
    assert "[!] pin:" in out and f"moved on to {tip[:7]}" in out and FIX in out
    assert "✔" not in out and "✗" not in out


def test_a_pin_off_its_tag_fails_and_an_unreachable_origin_claims_nothing(tmp_path, capsys) -> None:
    up = _upstream(tmp_path)
    _commit(up, "two")
    repo = _pinned_clone(tmp_path, "svc", up)  # pinned at the branch tip, not at v9.9.9
    assert _print_skills_drift(_profile("v9.9.9"), repo, FIX) == (True, "")
    assert "[✗] pin:" in capsys.readouterr().out
    _git(repo / "prayog-skills", "remote", "set-url", "origin", str(tmp_path / "gone"))
    assert _print_skills_drift(_profile("work"), repo, FIX) == (False, "")
    out = capsys.readouterr().out
    assert "[?] pin:" in out and "not checked" in out and "✔" not in out


def _programme(tmp_path: Path, ref: str) -> Path:
    cfg = tmp_path / "shop-meta" / "config"
    cfg.mkdir(parents=True)
    (cfg / "programme.yaml").write_text("programme: Shop\norg: acme\nmeta_repo: shop-meta\n", encoding="utf-8")
    (cfg / "governance-acme.yaml").write_text(
        "org: acme\nstack_profiles: {meta-pm: m, python-backend: p}\nteams: [{name: t}]\nprogramme_code: SHOP\n"
        "repos:\n  shop-meta: {stack: meta-pm, role: meta, teams: [t], code: META}\n"
        "  shop-api: {stack: python-backend, role: service, teams: [t], code: API}\n", encoding="utf-8")
    skills = f"    skills:\n      - repo: prayog-skills\n        org: acme\n        ref: {ref}\n"
    (cfg / "harness-acme.yaml").write_text(
        "apiVersion: launchpad/v1\nkind: HarnessConfig\norg: acme\ndelivery_contract: sdd-delivery/v3\n"
        "channel: pre-release\nprofiles:\n"
        f"  meta-pm:\n{skills}  python-backend:\n{skills}", encoding="utf-8")
    return cfg


@pytest.mark.parametrize("moved", [False, True])
def test_meta_and_service_give_the_same_verdict_on_a_moving_pre_release_tip(tmp_path, capsys, monkeypatch,
                                                                          moved) -> None:
    """LP-13: one rule — a moved branch tip is a [!] warning (exit 0) whose NEXT names apply-harness, for both."""
    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setattr(status_mod, "_print_kit_section", lambda: False)
    monkeypatch.setattr(status_mod, "_harness_materialized_ok", lambda *a: True)
    monkeypatch.setattr(status_mod, "_print_materialized_skills_check", lambda *a: False)
    monkeypatch.setattr(status_mod, "_forge_state", lambda *a, **k: ([], []))
    for name, value in (("_print_declared_ref_check", ""), ("_print_delivery_contract_check", False),
                        ("_print_delivery_gates_check", False), ("_print_github_governance_check", ""),
                        ("_print_policy_checks", "")):  # the GitHub side, covered elsewhere
        monkeypatch.setattr(status_mod, name, lambda *a, _v=value, **k: _v)
    up = _upstream(tmp_path)
    cfg = _programme(tmp_path, "work")
    meta, svc = (tmp_path / "shop-meta"), _pinned_clone(tmp_path, "shop-api", up)
    _git(meta, "init", "-q", "-b", "develop")
    _git(meta, "submodule", "-q", "add", "-b", "work", str(up), "prayog-skills")
    _git(meta, "commit", "-qm", "pin")
    for repo in (meta, svc):
        (repo / ".harness-pin.yaml").write_text("profile: p\n", encoding="utf-8")
    if moved:
        _commit(up, "two")
    verdicts = []
    for kwargs, flag in (({"meta": True}, "--meta"), ({"repo_name": "shop-api"}, "--repo shop-api")):
        rc = run_status(config_dir=cfg, workspace=tmp_path, **kwargs)
        out = capsys.readouterr().out
        pin = next(ln.strip()[:3] for ln in out.splitlines() if ln.strip().startswith("[") and " pin: " in ln)
        nxt = out[out.index("NEXT"):].replace("║", " ")
        assert ("✗" in out) == (rc == 1), out  # never exit 1 without a ✗ row
        verdicts.append((rc, pin, f"apply-harness {flag} --apply" in " ".join(nxt.split())))
    expected = (0, "[!]", True) if moved else (0, "[✔]", False)
    assert verdicts == [expected, expected]
