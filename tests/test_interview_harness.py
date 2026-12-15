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
            "not a login!", "ana",  # intent team members (a bad answer first)
            "raj, @lee",  # design team
            "raj", "raj",  # release, housekeeping teams
            # governance
            "strict", "code-owner",  # task gate (a bad answer first)
            "label",  # wave sign-off
            "", "pytest, bandit", "",  # required checks into integration, feature, release
            "shop-agent[bot]:robot:m1", "shop-agent[bot]:app:model-x",  # agents (a bad type first)
            "", "", "", "agent", "",  # autonomy: same signer for every gate, sign, review, verify (agent), accept
            "",  # verifiers: none
            "",  # verify independent: true
            "",  # gate self-sign: false
            "",  # keep the contract's kind flows
            "no",  # item id formats: change them, one per contract format
            "", "",  # initiative, enhancement: keep
            "BUG-{repo}-{id}", "FIX-{repo}-{issue}",  # bug (an unknown placeholder first)
            "", "", "",  # chore, incident-fix, '*': keep
            "dp", "",  # programme code (a lowercase code first), then the recommendation from demo-prog
            "",  # the meta repo's code: the recommendation
            "team:nosuch", "org-admin",  # bypass (an undeclared team first)
            "",  # decider source: generated
            "docs/runbooks/ @demo-prog-release",  # an extra CODEOWNERS line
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
    members = {t["name"]: t["members"] for t in gov["teams"]}
    assert members["demo-prog-intent"] == ["ana"] and members["demo-prog-design"] == ["raj", "lee"]
    assert "Not GitHub logins" in out.getvalue()
    assert "profile" not in gov and gov["repos"]["demo-prog-meta"]["visibility"] == "public"
    text = out.getvalue()
    assert "EVERY task pull request waits for" in text and "verify: agent" in text
    assert gov["autonomy"] == {"sign": {"*": {"*": "human"}}, "review": {"*": "agent"},
                               "verify": {"*": "agent"}, "accept": {"*": "human"}}
    assert gov["agents"] == [{"login": "shop-agent[bot]", "type": "app", "model": "model-x"}]
    assert gov["verify_independent"] is True and gov["verifiers"] == "none"
    assert gov["decider_source"] == {"type": "generated"}  # written even when it is the default
    assert gov["bypass"] == [{"type": "org-admin"}]
    meta = gov["repos"]["demo-prog-meta"]
    assert meta["required_checks"] == {"feature": ["pytest", "bandit"]}
    assert meta["code_owners_extra"] == ["docs/runbooks/ @demo-prog-release"]
    assert "task_gate" not in meta  # a meta repo has no task PRs; the answer goes into the app repo example
    raw = (cfg / "governance-demo-org.yaml").read_text()
    assert "#   task_gate: code-owner" in raw and "#   wave_signoff: label" in raw
    assert gov["item_ids"]["bug"] == "FIX-{repo}-{issue}" and gov["item_ids"]["initiative"] == "INIT-{prog}-{nnn}"
    assert "names {id}, which is not a placeholder" in text and "write capitals and digits" in text
    assert gov["programme_code"] == "DP" and meta["code"] == "META"
    assert "#   code: API" in raw  # the Day-N example repo carries its code
    assert gov["project_board"]["name"] == "demo_prog"
    assert "require_pr_reviews" not in gov["policy"]
    loaded = load_governance(cfg / "governance-demo-org.yaml")
    assert loaded.autonomy_for("verify", "bug") == "agent" and loaded.autonomy_for("sign", "bug", "prd") == "human"
    assert loaded.code_owners_extra("demo-prog-meta") == ["docs/runbooks/ @demo-org/demo-prog-release"]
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
                    "", "", "", "", "", "ana", "raj", "raj", "raj", *[""] * 21])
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


def test_the_interview_asks_sign_per_gate(tmp_path, monkeypatch, prayog_releases) -> None:
    from launchpad.schema import load_governance
    from launchpad.schema.governance import signed_gates
    from launchpad.v3.contract import load_lock

    gates = signed_gates(load_lock())
    per_gate = ["agent" if g == "spec" else "human" for g in gates]
    answers = iter(["demo", "", "demo-org", str(tmp_path / "ws"), "pre-release", "a-branch",
                    "", "", "", "", "", "ana", "raj", "raj", "raj",
                    "", "", "", "", "", "",  # task gate, wave sign-off, required checks (3)
                    "bot:machine-user:m1",  # agents
                    "no", *per_gate, "", "", "",  # sign per gate, then review, verify, accept
                    *[""] * 10])
    out = StringIO()
    monkeypatch.setattr("launchpad.onboarding.interview.CLIENTS_FILE", tmp_path / "clients.yaml")
    monkeypatch.setattr("launchpad.onboarding.interview.CONFIG_DIR", tmp_path)
    monkeypatch.setattr("launchpad.onboarding.interview.ENV_D_DIR", tmp_path / "env.d")
    run_interview(input_fn=lambda prompt: next(answers), out=out)
    cfg = tmp_path / "ws" / "demo-meta" / "config"
    gov = load_governance(cfg / "governance-demo-org.yaml")
    assert gov.autonomy_for("sign", "initiative", "spec") == "agent"
    assert gov.autonomy_for("sign", "initiative", "prd") == "human"
    assert gov.autonomy_for("sign", "bug", "integrate") == "human"


def test_a_day_n_example_of_scalars_is_valid_yaml_once_uncommented() -> None:
    text = _render_governance("acme", "acme-meta", delivery_roles=ROLES, members=MEMBERS,
                              app_settings={"task_gate": "reviewed", "wave_signoff": "none"})
    assert "  #   task_gate: reviewed\n  #   wave_signoff: none" in text
