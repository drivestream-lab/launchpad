"""status compares the prayog pin with the pin this launchpad records."""

from __future__ import annotations

from types import SimpleNamespace

from launchpad.commands.status import _print_prayog_freshness
from launchpad.v3.pin import load_pin_decision


def _h(ref: str):
    skill = SimpleNamespace(repo="prayog-skills", org="drivestream-lab", ref=ref)
    return SimpleNamespace(profiles={"meta-pm": SimpleNamespace(skills=[skill])})


def test_recorded_pin_branch_and_old_tag(capsys) -> None:
    recorded = load_pin_decision()["ref"]
    _print_prayog_freshness(_h(recorded))
    assert "the version this launchpad release pins" in capsys.readouterr().out
    _print_prayog_freshness(_h("contract-v3"))
    out = capsys.readouterr().out
    assert "a branch, for pre-release use" in out and "available on GitHub" not in out
    _print_prayog_freshness(_h("v3.0.0-rc.1"))
    assert f"release pins {recorded}" in capsys.readouterr().out
