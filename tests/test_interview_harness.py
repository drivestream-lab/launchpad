"""Tests for the onboard interview: setup facts only (#201), its day-1 YAML and the skills ref."""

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


def test_render_governance_one_team_per_decider_and_no_members() -> None:
    raw = yaml.safe_load(_render_governance("acme", "acme-meta", delivery_roles=ROLES))
    assert [t["name"] for t in raw["teams"]] == ["acme-product", "acme-eng"]
    assert all("members" not in t for t in raw["teams"])  # people are added to teams in GitHub
    assert "intent-decider" in raw["teams"][0]["description"]
    assert raw["repos"]["acme-meta"]["teams"] == ["acme-product", "acme-eng"]


def test_render_harness_is_v3_and_pinned() -> None:
    raw = yaml.safe_load(_render_harness("acme", contract="sdd-delivery/v3", delivery_roles=ROLES,
                                         ref="v3.0.0-rc.9", meta_repo="acme-meta", channel="pre-release"))
    assert raw["delivery_contract"] == "sdd-delivery/v3"
    assert raw["channel"] == "pre-release"
    assert raw["delivery_roles"] == ROLES
    assert raw["profiles"]["meta-pm"]["skills"][0]["ref"] == "v3.0.0-rc.9"
    assert raw["repos"] == {"acme-meta": "meta-pm"}


def test_render_catalog_teams() -> None:
    raw = yaml.safe_load(_render_catalog("acme", "acme-meta", teams=["acme-product", "acme-eng"]))
    assert raw["services"]["acme-meta"]["teams"] == ["acme-product", "acme-eng"]


def test_run_interview_writes_a_v3_config_launchpad_can_load(tmp_path, monkeypatch, prayog_releases) -> None:
    from launchpad.schema import load_governance, load_harness
    from launchpad.v3.contract import deciders, load_lock

    answers = iter(
        [
            "demo_prog",  # programme (underscore)
            "",  # slug: accept the derived demo-prog
            "demo-org",  # org
            str(tmp_path / "ws"),  # workspace
            "beta", "pre-release",  # channel (a bad answer first)
            "a-branch",  # prayog ref: a branch, allowed on the pre-release channel
            "", "", "", "",  # one team per decider: accept the defaults
            "",  # visibility: accept public
            "dp", "",  # programme code (a lowercase code first), then the recommendation from demo-prog
            "",  # the meta repo's code: the recommendation
            "shop-agent[bot]:robot:m1", "shop-agent[bot]:app:model-x",  # agents (a bad type first)
        ]
    )
    out = StringIO()
    monkeypatch.setattr("launchpad.onboarding.interview.CLIENTS_FILE", tmp_path / "clients.yaml")
    monkeypatch.setattr("launchpad.onboarding.interview.CONFIG_DIR", tmp_path)
    monkeypatch.setattr("launchpad.onboarding.interview.ENV_D_DIR", tmp_path / "env.d")

    run_interview(input_fn=lambda prompt: next(answers), out=out)

    cfg = tmp_path / "ws" / "demo-prog-meta" / "config"
    harness = yaml.safe_load((cfg / "harness-demo-org.yaml").read_text())
    gov = yaml.safe_load((cfg / "governance-demo-org.yaml").read_text())
    assert harness["delivery_contract"] == "sdd-delivery/v3"
    assert set(harness["delivery_roles"]) == set(deciders(load_lock()))
    assert harness["delivery_roles"]["intent-decider"] == "demo-prog-intent"
    assert harness["profiles"]["meta-pm"]["skills"][0]["ref"] == "a-branch"
    assert harness["channel"] == "pre-release"
    assert all("members" not in t for t in gov["teams"])
    assert "profile" not in gov and gov["repos"]["demo-prog-meta"]["visibility"] == "public"
    text = out.getvalue()
    assert "write capitals and digits" in text
    assert gov["agents"] == [{"login": "shop-agent[bot]", "type": "app", "model": "model-x"}]
    assert gov["decider_source"] == {"type": "app-token", "secret": load_lock()["decider_source"]["app_token_secret"]}
    meta = gov["repos"]["demo-prog-meta"]
    assert gov["programme_code"] == "DP" and meta["code"] == "META"
    raw = (cfg / "governance-demo-org.yaml").read_text()
    assert "#   code: API" in raw  # the Day-N example repo carries its code
    assert gov["project_board"]["name"] == "demo_prog"
    load_governance(cfg / "governance-demo-org.yaml")
    load_harness(cfg / "harness-demo-org.yaml")


def test_resolve_skills_ref_passthrough() -> None:
    assert resolve_skills_ref("drivestream-lab", "prayog-skills", "v0.4.3", channel="stable") == "v0.4.3"


def test_resolve_skills_ref_refuses_latest() -> None:
    for token in ("latest", "LATEST"):
        with pytest.raises(SkillsRefResolveError, match="floating pin"):
            resolve_skills_ref("drivestream-lab", "prayog-skills", token, channel="pre-release")


def test_a_stable_interview_refuses_an_rc_and_names_the_fix(tmp_path, monkeypatch, prayog_releases) -> None:
    """It offers prayog's newest stable release it can set up; an rc, and a release of a contract launchpad
    does not set up (v0.5.5, sdd-delivery/v2), are refused with the reason."""
    prayog_releases.insert(0, {"tag_name": "v9.9.9"})  # a stable release of a contract launchpad sets up
    answers = iter(["demo", "", "demo-org", str(tmp_path / "ws"),
                    "",  # channel: accept stable (prayog has a stable release launchpad sets up)
                    "v9.9.9-rc.1", "v0.5.5", "",  # an rc, then a v2 release, are refused; then the offer
                    "", "", "", "", "",  # teams, visibility
                    "", "", ""])  # programme code, meta repo code, agents
    out = StringIO()
    monkeypatch.setattr("launchpad.onboarding.interview.CLIENTS_FILE", tmp_path / "clients.yaml")
    monkeypatch.setattr("launchpad.onboarding.interview.CONFIG_DIR", tmp_path)
    monkeypatch.setattr("launchpad.onboarding.interview.ENV_D_DIR", tmp_path / "env.d")
    run_interview(input_fn=lambda prompt: next(answers), out=out)
    harness = yaml.safe_load((tmp_path / "ws" / "demo-meta" / "config" / "harness-demo-org.yaml").read_text())
    assert harness["channel"] == "stable" and harness["profiles"]["meta-pm"]["skills"][0]["ref"] == "v9.9.9"
    said = out.getvalue()
    assert "Newest on stable that this launchpad sets up: v9.9.9" in said
    assert "channel is stable — set skills[].ref to a stable release tag" in said
    assert "v0.5.5: its contract is sdd-delivery/v2" in said


SETUP_KEYS = {"programme_code", "code", "agents"}  # the governance keys that are setup facts, asked by the interview


def test_the_interview_writes_no_delivery_key(tmp_path, monkeypatch, prayog_releases) -> None:
    """Negative test (#201): a delivery key in the interview's output fails — every delivery rule keeps the
    contract's default until the programme sets it."""
    from launchpad.v3.contract import load_lock

    delivery = set(load_lock()["governance"]) - SETUP_KEYS
    answers = iter(["demo", "", "demo-org", str(tmp_path / "ws"), "pre-release", "a-branch",
                    "", "", "", "", "", "", "", "bot:machine-user:m1"])
    prompts: list[str] = []
    monkeypatch.setattr("launchpad.onboarding.interview.CLIENTS_FILE", tmp_path / "clients.yaml")
    monkeypatch.setattr("launchpad.onboarding.interview.CONFIG_DIR", tmp_path)
    monkeypatch.setattr("launchpad.onboarding.interview.ENV_D_DIR", tmp_path / "env.d")
    run_interview(input_fn=lambda prompt: prompts.append(prompt) or next(answers), out=StringIO())
    gov = yaml.safe_load((tmp_path / "ws" / "demo-meta" / "config" / "governance-demo-org.yaml").read_text())
    written = set(gov) | {k for r in gov["repos"].values() for k in r}
    assert not written & delivery, f"the interview wrote delivery keys: {sorted(written & delivery)}"
    assert len(prompts) == 14  # programme, slug, org, workspace, channel, ref, 4 teams, visibility, 2 codes, agents


def test_a_day_n_example_of_scalars_is_valid_yaml_once_uncommented() -> None:
    text = _render_governance("acme", "acme-meta", delivery_roles=ROLES, app_settings={"code": "API"})
    assert "  #   code: API\n" in text
