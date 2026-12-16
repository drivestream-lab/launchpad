"""The channel option and the stable guard.

`channel: stable | pre-release` in harness-<org>.yaml. A stable programme never moves to an rc by
accident: the interview, apply-harness and status refuse it and name the fix. The ref the interview offers
is prayog's newest release on the channel whose contract this launchpad sets up; doctor checks that each pinned
ref carries such a contract. Launchpad itself records no prayog version.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from launchpad.schema import SchemaError
from launchpad.schema.harness import HarnessSchema
from launchpad.v3 import pin

BASE = {"apiVersion": "launchpad/v1", "kind": "HarnessConfig", "org": "acme",
        "delivery_contract": "sdd-delivery/v3",
        "profiles": {"meta-pm": {"skills": [{"repo": "prayog-skills", "ref": "v3.0.0-rc.9"}]}}}


def _harness(**over) -> HarnessSchema:
    return HarnessSchema({**BASE, **over})


def test_the_channel_defaults_to_stable_and_takes_pre_release() -> None:
    assert _harness().channel == "stable"
    assert _harness(channel="pre-release").channel == "pre-release"


def test_an_unknown_channel_is_refused_with_the_fix() -> None:
    with pytest.raises(SchemaError) as exc:
        _harness(channel="beta")
    assert "stable, pre-release" in str(exc.value)


def test_a_release_tag_is_stable_an_rc_or_a_branch_is_not() -> None:
    assert pin.is_release("v3.0.0")
    for ref in ("v3.0.0-rc.8", "some-branch", ""):
        assert not pin.is_release(ref)


RELEASES = [{"tag_name": t} for t in ("v0.5.5", "v3.0.0-rc.9", "v3.0.0-rc.9.1", "v3.0.0-rc.8", "nightly")] + \
    [{"tag_name": "v3.0.0-rc.10", "draft": True}]


def _supported(*tags):
    from launchpad.v3.contract import ContractError

    def lock_at_ref(org, repo, ref):
        if ref not in tags:
            raise ContractError(f"its contract is sdd-delivery/v2; this launchpad sets up sdd-delivery/v3")
        return {}
    return lock_at_ref


def test_rc_n_m_sorts_between_rc_n_and_the_next_rc() -> None:
    order = sorted(["v3.0.0", "v3.0.0-rc.10", "v3.0.0-rc.9.1", "v3.0.0-rc.9", "v3.0.0-rc.9.2"], key=pin.tag_order)
    assert order == ["v3.0.0-rc.9", "v3.0.0-rc.9.1", "v3.0.0-rc.9.2", "v3.0.0-rc.10", "v3.0.0"]
    assert pin.tag_order("nightly") is None


def test_the_channel_offers_prayogs_newest_release_whose_contract_launchpad_sets_up(monkeypatch) -> None:
    from launchpad.v3 import contract
    monkeypatch.setattr(pin, "_releases", lambda org, repo: [r for r in RELEASES if not r.get("draft")])
    monkeypatch.setattr(contract, "lock_at_ref", _supported("v3.0.0-rc.9", "v3.0.0-rc.9.1", "v3.0.0-rc.8"))
    assert pin.channel_tags("pre-release")[:2] == ["v3.0.0-rc.9.1", "v3.0.0-rc.9"]
    assert pin.channel_pin("pre-release") == ("v3.0.0-rc.9.1", "")
    tag, why = pin.channel_pin("stable")  # Latest is v0.5.5, a v2 release: no stable v3 release yet
    assert tag == "" and "no stable prayog-skills release has a contract this launchpad sets up" in why
    assert "v0.5.5: its contract is sdd-delivery/v2" in why


def test_apply_harness_refuses_an_rc_on_stable_before_anything_changes(tmp_path: Path, capsys) -> None:
    from launchpad.commands.apply_harness import _apply_harness_to_repo

    h = _harness()
    rc = _apply_harness_to_repo(tmp_path, h.profiles["meta-pm"], "meta-pm", "acme", "sdd-delivery/v3",
                                target="acme-meta", meta_repo="acme-meta", apply=True, channel=h.channel)
    out = capsys.readouterr()
    assert rc == 1 and list(tmp_path.iterdir()) == []
    assert "channel is stable" in out.err and "nothing was changed" in out.err
    box = " ".join(r.strip("║ ").strip() for r in out.out.splitlines())
    assert ".prayog/harness-acme.yaml" in box and "launchpad apply-harness --meta" in box


def test_status_names_the_channel_fix(tmp_path: Path, capsys, monkeypatch) -> None:
    from launchpad.commands.status import _print_declared_ref_check

    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    h = _harness()
    fix = _print_declared_ref_check(h.profiles["meta-pm"], tmp_path, "acme", "--meta", h.channel)
    assert fix.startswith("in .prayog/harness-acme.yaml:") and "channel: pre-release" in fix
    assert "launchpad apply-harness --meta" in fix
    assert "do not commit this ref" in capsys.readouterr().out


def _doctor(channel: str, ref: str) -> SimpleNamespace:
    skill = SimpleNamespace(org="drivestream-lab", repo="prayog-skills", ref=ref)
    return SimpleNamespace(org="acme", channel=channel, profiles={"meta-pm": SimpleNamespace(skills=[skill])})


@pytest.mark.parametrize("channel,ref,version,want", [
    ("pre-release", "v3.0.0-rc.9", "0.5.41rc1", []),                       # a supported contract, on pre-release
    ("pre-release", "some-branch", "0.5.41rc1", []),                       # a branch: work in progress
    ("pre-release", "v0.5.5", "0.5.41rc1", ["its contract is sdd-delivery/v2"]),  # a contract launchpad can't set up
    ("stable", "v3.0.0-rc.9", "0.5.41rc1", ["pre-release build", "channel is stable"]),
    ("stable", "v3.0.0", "0.5.41", []),
])
def test_doctor_checks_each_pin_carries_a_contract_launchpad_sets_up(monkeypatch, capsys, channel, ref, version,
                                                                      want) -> None:
    from launchpad.doctor import pin_problems
    from launchpad.v3 import contract

    def target_lock(org, repo, r, submodule=None):
        bad = r == "v0.5.5"
        return "c" * 40, {}, (f"prayog-skills {r} (ccccccc): its contract is sdd-delivery/v2; this launchpad sets up "
                              "sdd-delivery/v3 — install a launchpad release that supports sdd-delivery/v2" if bad else "")
    monkeypatch.setattr(contract, "target_lock", target_lock)
    problems = pin_problems(_doctor(channel, ref), version)
    assert f"channel: {channel}" in capsys.readouterr().out
    joined = "\n".join(problems)
    assert len(problems) == len(want), joined
    for w in want:
        assert w in joined
    for p in problems:  # every problem names its fix
        assert "\n  " in p and ("set " in p.lower() or "install" in p.lower()), p


def test_the_interview_writes_the_channel(tmp_path: Path) -> None:
    from launchpad.onboarding.interview import _render_harness

    raw = yaml.safe_load(_render_harness("acme", contract="sdd-delivery/v3", delivery_roles={"intent-decider": "t"},
                                         ref="v3.0.0", meta_repo="acme-meta", channel="stable"))
    assert HarnessSchema(raw).channel == "stable"
