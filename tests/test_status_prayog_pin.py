"""status compares the prayog pin with the pin this launchpad records."""

from __future__ import annotations

from types import SimpleNamespace

from launchpad.commands.status import _print_prayog_freshness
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
    assert "the version whose contract this launchpad carries" in capsys.readouterr().out
    _print_prayog_freshness(_h("v3.0.0-rc.1"))
    out = capsys.readouterr().out
    assert f"carries the contract of {supported}" in out and "available on GitHub" not in out
