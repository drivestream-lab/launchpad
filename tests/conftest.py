"""Every test reads the fixture lock as the programme's pinned prayog-skills, and never the network."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

FIXTURE_LOCK = Path(__file__).parent / "fixtures" / "prayog-skills-v3" / "delivery-contract.lock.json"
_LOCK = json.loads(FIXTURE_LOCK.read_text(encoding="utf-8"))


def pytest_configure(config):
    """Test modules that read the lock at import see the fixture too."""
    global _REAL_GITHUB_GET
    from launchpad.v3 import contract
    contract._PROGRAMME_LOCK = copy.deepcopy(_LOCK)
    _REAL_GITHUB_GET = contract.github_get


@pytest.fixture(autouse=True)
def _programme_lock(monkeypatch, tmp_path_factory):
    from launchpad.v3 import contract

    def offline(path, params=None):  # as GitHub unreachable: tests never touch the network
        raise contract.ContractError(f"could not reach GitHub to read prayog-skills ({path}, offline in tests)")

    monkeypatch.setattr(contract, "_PROGRAMME_LOCK", copy.deepcopy(_LOCK))
    monkeypatch.setattr(contract, "_PROGRAMME", {"config_dir": None, "ref": None})
    monkeypatch.setattr(contract, "_OVERRIDE", None)
    monkeypatch.setattr(contract, "CACHE_DIR", tmp_path_factory.mktemp("locks"))
    monkeypatch.setattr(contract, "github_get", offline)
    # commands run through the CLI keep the fixture as the programme's lock (test_contract_lock tests the real one)
    monkeypatch.setattr(contract, "use_config_dir", lambda config_dir: contract._PROGRAMME.update(config_dir=config_dir))


@pytest.fixture
def real_github_get():
    """contract.github_get itself (every test otherwise sees an offline stand-in)."""
    return _REAL_GITHUB_GET


@pytest.fixture
def prayog_releases(monkeypatch):
    """prayog-skills on GitHub for the interview: releases newest first, each carrying the fixture lock
    (v0.5.5 a v2 contract). Returns the list, which a test may change."""
    from launchpad.v3 import contract, pin

    releases = [{"tag_name": "v3.0.0-rc.9"}, {"tag_name": "v0.5.5"}]
    monkeypatch.setattr(pin, "_releases", lambda org, repo: releases)

    def lock_at_ref(org, repo, ref, submodule=None):
        if ref == "v0.5.5":
            raise contract.ContractError(f"prayog-skills {ref}: its contract is sdd-delivery/v2; this launchpad sets "
                                         "up sdd-delivery/v3 — install a launchpad release that supports it")
        if pin.is_commit(ref) or ref.lower() == "latest":
            raise contract.ContractError(f"{ref!r} is not a branch, tag or commit of {org}/{repo}")
        return copy.deepcopy(_LOCK)
    monkeypatch.setattr(contract, "lock_at_ref", lock_at_ref)
    return releases
