"""The channel option and the stable guard (#131).

`channel: stable | pre-release` in harness-<org>.yaml. A stable programme never moves to an rc by
accident: the interview, apply-harness and status refuse it and name the fix; doctor checks that the
launchpad build and the pinned prayog-skills build are a pair. Refs come from the pin decision.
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
        "profiles": {"meta-pm": {"skills": [{"repo": "prayog-skills", "ref": "v3.0.0-rc.8"}]}}}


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


def test_the_channel_pin_comes_from_the_pin_decision(monkeypatch) -> None:
    monkeypatch.setattr(pin, "supported_pin", lambda: "v3.0.0-rc.8")
    assert pin.channel_pin("pre-release") == "v3.0.0-rc.8" and pin.channel_pin("stable") == ""
    monkeypatch.setattr(pin, "supported_pin", lambda: "v3.0.0")
    assert pin.channel_pin("stable") == "v3.0.0" == pin.channel_pin("pre-release")


def test_apply_harness_refuses_an_rc_on_stable_before_anything_changes(tmp_path: Path, capsys) -> None:
    from launchpad.commands.apply_harness import _apply_harness_to_repo

    h = _harness()
    rc = _apply_harness_to_repo(tmp_path, h.profiles["meta-pm"], "meta-pm", "acme", "sdd-delivery/v3",
                                target="acme-meta", meta_repo="acme-meta", apply=True, channel=h.channel)
    out = capsys.readouterr()
    assert rc == 1 and list(tmp_path.iterdir()) == []
    assert "channel is stable" in out.err and "nothing was changed" in out.err
    box = " ".join(r.strip("║ ").strip() for r in out.out.splitlines())
    assert "config/harness-acme.yaml" in box and "launchpad apply-harness --meta" in box


def test_status_names_the_channel_fix(tmp_path: Path, capsys, monkeypatch) -> None:
    from launchpad.commands.status import _print_declared_ref_check

    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    h = _harness()
    fix = _print_declared_ref_check(h.profiles["meta-pm"], tmp_path, "acme", "--meta", h.channel)
    assert fix.startswith("in config/harness-acme.yaml:") and "channel: pre-release" in fix
    assert "launchpad apply-harness --meta" in fix
    assert "do not commit this ref" in capsys.readouterr().out


def _doctor(channel: str, ref: str) -> SimpleNamespace:
    skill = SimpleNamespace(org="drivestream-lab", repo="prayog-skills", ref=ref)
    return SimpleNamespace(org="acme", channel=channel, profiles={"meta-pm": SimpleNamespace(skills=[skill])})


@pytest.mark.parametrize("channel,ref,version,want", [
    ("pre-release", "v3.0.0-rc.8", "0.5.40rc8", []),                      # the pair, on pre-release
    ("pre-release", "some-branch", "0.5.40rc8", []),                      # a branch: work in progress
    ("pre-release", "v3.0.0-rc.7", "0.5.40rc8", ["not the build"]),       # an older prayog tag
    ("stable", "v3.0.0-rc.8", "0.5.40rc8", ["pre-release build", "channel is stable"]),
    ("stable", "v3.0.0", "0.5.40", ["not the build"]),
])
def test_doctor_checks_the_pair(monkeypatch, capsys, channel, ref, version, want) -> None:
    from launchpad.doctor import pair_problems

    monkeypatch.setattr(pin, "supported_pin", lambda: "v3.0.0-rc.8")
    problems = pair_problems(_doctor(channel, ref), version)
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
