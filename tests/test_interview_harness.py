"""Tests for onboard interview day-1 YAML defaults and skills ref latest."""

from __future__ import annotations

from io import StringIO
from unittest.mock import MagicMock

import httpx
import pytest
import yaml

from launchpad.harness.skills_ref import SkillsRefResolveError, resolve_skills_ref
from launchpad.onboarding.interview import (
    _render_catalog,
    _render_governance,
    _render_harness,
    run_interview,
)


ROLES = {"intent-decider": "acme-product", "design-decider": "acme-eng",
         "release-decider": "acme-eng", "housekeeping-decider": "acme-eng"}
MEMBERS = {"acme-product": ["ana"], "acme-eng": ["raj", "lee"]}


def test_render_governance_one_team_per_decider_with_members() -> None:
    raw = yaml.safe_load(_render_governance("acme", "acme-meta", delivery_roles=ROLES, members=MEMBERS))
    assert [(t["name"], t["members"]) for t in raw["teams"]] == [("acme-product", ["ana"]), ("acme-eng", ["raj", "lee"])]
    assert "intent-decider" in raw["teams"][0]["description"]
    assert raw["repos"]["acme-meta"]["teams"] == ["acme-product", "acme-eng"]


def test_hex_like_logins_stay_strings() -> None:
    raw = yaml.safe_load(_render_governance("acme", "acme-meta", delivery_roles={"intent-decider": "t"},
                                            members={"t": ["0xbeefdead", "nikd10x"]}))
    assert raw["teams"][0]["members"] == ["0xbeefdead", "nikd10x"]


def test_render_harness_is_v3_and_pinned() -> None:
    raw = yaml.safe_load(_render_harness("acme", contract="sdd-delivery/v3", delivery_roles=ROLES,
                                         ref="v3.0.0-rc.7", meta_repo="acme-meta"))
    assert raw["delivery_contract"] == "sdd-delivery/v3"
    assert raw["delivery_roles"] == ROLES
    assert raw["profiles"]["meta-pm"]["skills"][0]["ref"] == "v3.0.0-rc.7"
    assert raw["repos"] == {"acme-meta": "meta-pm"}


def test_render_catalog_teams() -> None:
    raw = yaml.safe_load(_render_catalog("acme", "acme-meta", teams=["acme-product", "acme-eng"]))
    assert raw["services"]["acme-meta"]["teams"] == ["acme-product", "acme-eng"]


def test_run_interview_writes_a_v3_config_launchpad_can_load(tmp_path, monkeypatch) -> None:
    from launchpad.schema import load_governance, load_harness
    from launchpad.v3.contract import deciders, load_lock

    answers = iter(
        [
            "hello_kallu",  # programme (underscore)
            "",  # slug: accept the derived hello-kallu
            "demo-org",  # org
            str(tmp_path / "ws"),  # workspace
            "contract-v3",  # prayog ref
            "", "", "", "",  # one team per decider: accept the defaults
            "gitlab", "github",  # enforcement profile (a bad answer first)
            "",  # visibility: accept public
            "not a login!", "ana",  # intent team members (a bad answer first)
            "raj, @lee",  # design team
            "raj", "raj",  # release, housekeeping teams
        ]
    )
    out = StringIO()
    monkeypatch.setattr("launchpad.onboarding.interview.CLIENTS_FILE", tmp_path / "clients.yaml")
    monkeypatch.setattr("launchpad.onboarding.interview.CONFIG_DIR", tmp_path)
    monkeypatch.setattr("launchpad.onboarding.interview.ENV_D_DIR", tmp_path / "env.d")

    run_interview(input_fn=lambda prompt: next(answers), out=out)

    cfg = tmp_path / "ws" / "hello-kallu-meta" / "config"
    harness = yaml.safe_load((cfg / "harness-demo-org.yaml").read_text())
    gov = yaml.safe_load((cfg / "governance-demo-org.yaml").read_text())
    assert harness["delivery_contract"] == "sdd-delivery/v3"
    assert set(harness["delivery_roles"]) == set(deciders(load_lock()))
    assert harness["delivery_roles"]["intent-decider"] == "hello-kallu-intent"
    assert harness["profiles"]["meta-pm"]["skills"][0]["ref"] == "contract-v3"
    members = {t["name"]: t["members"] for t in gov["teams"]}
    assert members["hello-kallu-intent"] == ["ana"] and members["hello-kallu-design"] == ["raj", "lee"]
    assert "Not GitHub logins" in out.getvalue()
    assert gov["profile"] == "github" and gov["repos"]["hello-kallu-meta"]["visibility"] == "public"
    assert gov["project_board"]["name"] == "hello_kallu"
    assert "require_pr_reviews" not in gov["policy"]
    load_governance(cfg / "governance-demo-org.yaml")
    load_harness(cfg / "harness-demo-org.yaml")


def test_resolve_skills_ref_passthrough() -> None:
    assert resolve_skills_ref("drivestream-lab", "prayog-skills", "v0.4.3") == "v0.4.3"


def test_resolve_skills_ref_latest(monkeypatch) -> None:
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"tag_name": "v9.9.9"}

    def fake_get(url, headers=None, timeout=None):
        assert "releases/latest" in url
        return mock_response

    monkeypatch.setattr(httpx, "get", fake_get)
    assert resolve_skills_ref("drivestream-lab", "prayog-skills", "latest") == "v9.9.9"
    assert resolve_skills_ref("drivestream-lab", "prayog-skills", "LATEST") == "v9.9.9"


def test_resolve_skills_ref_latest_http_error(monkeypatch) -> None:
    mock_response = MagicMock()
    mock_response.status_code = 404

    monkeypatch.setattr(httpx, "get", lambda *a, **k: mock_response)
    with pytest.raises(SkillsRefResolveError, match="HTTP 404"):
        resolve_skills_ref("drivestream-lab", "prayog-skills", "latest")
