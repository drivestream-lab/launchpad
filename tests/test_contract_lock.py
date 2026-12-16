"""Launchpad reads the delivery model from the harness version the programme pins — never from a copy of its own —
and sets up only the contracts it supports."""

from __future__ import annotations

import base64
import copy
import json
from pathlib import Path

import pytest

from launchpad.v3 import contract
from launchpad.v3.contract import (KEYS, ContractError, compatibility_problem, contract_id, deciders, load_lock,
                                   use_config_dir, use_ref)

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "prayog-skills-v3" / "delivery-contract.lock.json")
                     .read_text(encoding="utf-8"))


def test_the_lock_carries_what_launchpad_reads() -> None:
    lock = load_lock()
    assert contract_id(lock) == "sdd-delivery/v3"
    assert deciders(lock) == ["intent-decider", "design-decider", "release-decider", "housekeeping-decider"]
    assert set(lock["repo_layout"]) == set(lock["repo_roles"])
    assert "sync_board" in lock["forge_actions"]


def test_launchpad_ships_no_lock_and_no_prayog_version() -> None:
    root = Path(contract.__file__).resolve().parents[1]
    assert not list(root.rglob("*.lock.json"))
    assert not list(root.rglob("pin-prayog-skills*.yaml"))


def test_a_mounted_submodule_lock_wins(tmp_path: Path) -> None:
    data = copy.deepcopy(FIXTURE)
    data["deciders"] = ["intent-decider"]
    (tmp_path / "delivery-contract.lock.json").write_text(json.dumps(data), encoding="utf-8")
    assert deciders(load_lock(tmp_path)) == ["intent-decider"]


@pytest.mark.parametrize("change, says", [
    ({"contract": "sdd-delivery/v4"}, "this launchpad sets up sdd-delivery/v3 — install a launchpad release"),
    ({"lock_schema": 2}, "lock schema is 2; this launchpad reads schemas 1–1 — install a newer launchpad"),
    ({"lock_schema": 0}, "pin a newer prayog-skills release"),
])
def test_a_contract_or_lock_schema_outside_the_supported_range_is_refused_with_the_fix(tmp_path, change, says):
    data = {**copy.deepcopy(FIXTURE), **change}
    assert says in compatibility_problem(data)
    (tmp_path / "delivery-contract.lock.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ContractError, match=says.split(" — ")[0][:30]):
        load_lock(tmp_path)


def test_a_lock_without_lock_schema_is_schema_one_and_one_lacking_keys_is_refused_by_name() -> None:
    assert "lock_schema" not in FIXTURE and compatibility_problem(FIXTURE) == ""
    older = {k: v for k, v in FIXTURE.items() if k != "gates"}
    assert "lacks gates — pin a newer prayog-skills release" in compatibility_problem(older)


def _serve(monkeypatch, lock: dict, calls: list) -> None:
    """GitHub serving prayog-skills: a tag resolves to a commit, the contents API returns that commit's lock."""
    monkeypatch.setattr(contract, "resolve_commit", lambda url, ref: "c" * 40 if ref.startswith("v") else "")

    def get(path, params=None):
        calls.append(path)
        return {"content": base64.b64encode(json.dumps(lock).encode()).decode()}
    monkeypatch.setattr(contract, "github_get", get)


def test_with_no_submodule_the_lock_is_the_programmes_pinned_ref_read_once(tmp_path, monkeypatch) -> None:
    cfg = tmp_path / "shop-meta" / ".prayog"
    cfg.mkdir(parents=True)
    (cfg / "harness-acme.yaml").write_text(
        "org: acme\nprofiles:\n  meta-pm:\n    skills:\n      - repo: prayog-skills\n        ref: v3.0.0-rc.9\n",
        encoding="utf-8")
    pinned = {**copy.deepcopy(FIXTURE), "deciders": ["intent-decider"]}
    calls: list = []
    _serve(monkeypatch, pinned, calls)
    use_config_dir(cfg)
    assert deciders(load_lock()) == ["intent-decider"]
    use_config_dir(cfg)  # a new command: read again, from the per-commit cache
    assert deciders(load_lock()) == ["intent-decider"] and len(calls) == 1


def test_a_programme_without_a_prayog_ref_or_no_programme_at_all_is_refused_with_the_fix(tmp_path) -> None:
    (tmp_path / "harness-acme.yaml").write_text("org: acme\nprofiles: {}\n", encoding="utf-8")
    use_config_dir(tmp_path)
    with pytest.raises(ContractError, match="set skills\\[\\].ref"):
        load_lock()
    use_config_dir(None)
    with pytest.raises(ContractError, match="no programme chosen"):
        load_lock()


def test_the_interview_reads_the_ref_it_chose_and_refuses_an_unsupported_one(monkeypatch) -> None:
    calls: list = []
    _serve(monkeypatch, {**copy.deepcopy(FIXTURE), "contract": "sdd-delivery/v2"}, calls)
    with pytest.raises(ContractError, match="its contract is sdd-delivery/v2"):
        use_ref("drivestream-lab", "prayog-skills", "v0.5.5")
    with pytest.raises(ContractError, match="not a branch, tag or commit"):
        use_ref("drivestream-lab", "prayog-skills", "no-such-ref")
    monkeypatch.setattr(contract, "CACHE_DIR", contract.CACHE_DIR / "fresh")
    _serve(monkeypatch, copy.deepcopy(FIXTURE), calls)
    use_ref("drivestream-lab", "prayog-skills", "v3.0.0-rc.9")
    assert contract_id(load_lock()) == "sdd-delivery/v3"


def test_keys_are_what_launchpad_reads() -> None:
    assert set(KEYS) <= set(FIXTURE)


@pytest.mark.parametrize("token, fix", [("", "set GITHUB_TOKEN"), ("t", "wait and retry")])
def test_a_rate_limited_or_offline_read_is_a_refusal_naming_the_fix(monkeypatch, real_github_get, token, fix) -> None:
    import httpx

    monkeypatch.setenv("GITHUB_TOKEN", token) if token else monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(403, request=httpx.Request("GET", "u")))
    with pytest.raises(ContractError, match=fix):
        real_github_get("/repos/o/r/releases")

    def offline(*a, **k):
        raise httpx.ConnectError("no route")
    monkeypatch.setattr(httpx, "get", offline)
    with pytest.raises(ContractError, match="check the network"):
        real_github_get("/repos/o/r/releases")


def test_a_release_without_a_lock_is_named_as_older_not_as_unreachable(monkeypatch) -> None:
    """v0.5.5 predates the v3 contract: GitHub says the lock is not there, which is a refusal with its fix."""
    monkeypatch.setattr(contract, "resolve_commit", lambda url, ref: "d" * 40)
    monkeypatch.setattr(contract, "github_get", lambda path, params=None: None)
    with pytest.raises(ContractError, match="v0.5.5 \\(ddddddd\\) has no contract lock: it predates sdd-delivery/v3"):
        use_ref("drivestream-lab", "prayog-skills", "v0.5.5")
