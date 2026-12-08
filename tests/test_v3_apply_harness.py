"""v3 apply-harness seeds governed files; v2 seeding is unchanged."""

from __future__ import annotations

from pathlib import Path

import pytest

from launchpad.commands.apply_harness import (
    _resolve_v3_labels,
    _seed_delivery_workflows,
    _seed_v3_governed,
)
from launchpad.harness.paths import PM_HARNESS_PROFILE
from launchpad.harness.skills_resolve import HarnessResolveError, resolve_gate_resources
from launchpad.v3.pin import PIN_REF

V3 = Path(__file__).resolve().parent / "fixtures" / "prayog-skills-v3"


def _profile_labels(profile: str) -> list[dict[str, str]]:
    labels, _roles = resolve_gate_resources(V3, profile)
    return labels


def test_v2_workflow_seed_does_not_write_v3_files(tmp_path) -> None:
    _seed_delivery_workflows(
        tmp_path,
        delivery_contract="sdd-delivery/v2",
        profile_name="python-backend",
        apply=True,
    )
    workflows = tmp_path / ".github" / "workflows"
    assert (workflows / "ci.yml").is_file()
    assert not (workflows / "mandate-verify.yml").is_file()
    assert not (tmp_path / "REVIEWERS").is_file()


def test_v3_seed_keeps_applied_pin_ref(tmp_path) -> None:
    pin = tmp_path / ".harness-pin.yaml"
    pin.write_text(
        "profile: python-backend\n"
        "delivery_contract: sdd-delivery/v3\n"
        "agent_skills:\n"
        "  repo: drivestream-lab/prayog-skills\n"
        "  ref: contract-v3\n",
        encoding="utf-8",
    )
    _seed_v3_governed(
        tmp_path,
        delivery_contract="sdd-delivery/v3",
        profile_name="python-backend",
        role="service",
        labels=_profile_labels("python-backend"),
        apply=True,
        org="drivestream-lab",
        delivery_roles={
            "intent-decider": "v3live-owners",
            "design-decider": "v3live-owners",
            "release-decider": "v3live-owners",
            "housekeeping-decider": "v3live-owners",
        },
        known_teams={"v3live-owners"},
        pin_ref="contract-v3",
    )
    text = pin.read_text(encoding="utf-8")
    assert "ref: contract-v3" in text
    assert PIN_REF not in text


def test_v3_seed_binds_reviewers_to_org_teams(tmp_path) -> None:
    _seed_v3_governed(
        tmp_path,
        delivery_contract="sdd-delivery/v3",
        profile_name="python-backend",
        role="service",
        labels=_profile_labels("python-backend"),
        apply=True,
        org="drivestream-lab",
        delivery_roles={
            "intent-decider": "v3live-owners",
            "design-decider": "v3live-owners",
            "release-decider": "v3live-owners",
            "housekeeping-decider": "v3live-owners",
        },
        known_teams={"v3live-owners"},
    )
    reviewers = (tmp_path / "REVIEWERS").read_text(encoding="utf-8")
    codeowners = (tmp_path / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
    assert "@drivestream-lab/v3live-owners" in reviewers
    assert "# programme" not in reviewers
    assert "@product-manager" not in reviewers
    assert "@drivestream-lab/v3live-owners" in codeowners


def test_v3_seed_writes_governed_files(tmp_path) -> None:
    _seed_v3_governed(
        tmp_path,
        delivery_contract="sdd-delivery/v3",
        profile_name="python-backend",
        role="service",
        labels=_profile_labels("python-backend"),
        apply=True,
        org="drivestream-lab",
        delivery_roles={
            "intent-decider": "v3live-owners",
            "design-decider": "v3live-owners",
            "release-decider": "v3live-owners",
            "housekeeping-decider": "v3live-owners",
        },
        known_teams={"v3live-owners"},
    )
    assert (tmp_path / "REVIEWERS").is_file()
    assert (tmp_path / ".github" / "CODEOWNERS").is_file()
    assert not (tmp_path / ".github" / "workflows" / "mandate-verify.yml").exists()
    assert not (tmp_path / ".github" / "workflows" / "deploy-stub.yml").exists()
    assert (tmp_path / ".harness-pin.yaml").is_file()


def test_v3_seed_writes_the_generated_policy_checks(tmp_path, monkeypatch) -> None:
    import json

    from launchpad.schema.governance import GovernanceSchema
    from launchpad.v3.contract import load_lock
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    gov = GovernanceSchema({"org": "drivestream-lab", "programme_code": "DL", "stack_profiles": {"python-backend": "p"},
                            "teams": [{"name": "v3live-owners", "members": ["owner"]}]}, lock=load_lock())
    roles = {d: "v3live-owners" for d in ("intent-decider", "design-decider", "release-decider", "housekeeping-decider")}
    kwargs = dict(delivery_contract="sdd-delivery/v3", profile_name="python-backend", role="service",
                  labels=_profile_labels("python-backend"), org="drivestream-lab", delivery_roles=roles,
                  known_teams={"v3live-owners"}, governance=gov)
    _seed_v3_governed(tmp_path, apply=False, **kwargs)
    assert not (tmp_path / ".github" / "workflows" / "policy.yml").exists()  # the dry run writes nothing
    _seed_v3_governed(tmp_path, apply=True, **kwargs)
    for rel in (".github/workflows/policy.yml", ".github/workflows/policy-trigger.yml",
                ".github/workflows/policy-audit.yml", ".github/workflows/policy-branch-name.yml",
                ".github/workflows/policy-merge-source.yml", ".github/prayog/policy_eval.py"):
        assert (tmp_path / rel).is_file(), rel
    cfg = json.loads((tmp_path / ".github" / "prayog" / "policy.json").read_text(encoding="utf-8"))
    assert cfg["gates"]["integrate"]["deciders"] == ["owner"]  # declared members without a token


def test_v3_seed_skipped_for_v2_contract(tmp_path) -> None:
    _seed_v3_governed(
        tmp_path,
        delivery_contract="sdd-delivery/v2",
        profile_name="python-backend",
        role="service",
        labels=[],
        apply=True,
    )
    assert not (tmp_path / "REVIEWERS").is_file()


def test_v3_seed_skips_nothing_on_meta_pm(tmp_path) -> None:
    _seed_v3_governed(
        tmp_path,
        delivery_contract="sdd-delivery/v3",
        profile_name=PM_HARNESS_PROFILE,
        role="meta",
        labels=_profile_labels("meta-pm"),
        apply=True,
        org="drivestream-lab",
        delivery_roles={
            "intent-decider": "v3live-owners",
            "design-decider": "v3live-owners",
            "release-decider": "v3live-owners",
            "housekeeping-decider": "v3live-owners",
        },
        known_teams={"v3live-owners"},
    )
    assert (tmp_path / "docs" / "prd").is_dir()
    seeded = (tmp_path / ".launchpad" / "labels.yaml").read_text(encoding="utf-8")
    assert "prd/approved" in seeded
    assert "spec/approved" not in seeded


def test_v3_labels_refuse_missing_pin_contract(tmp_path: Path):
    with pytest.raises(HarnessResolveError, match="delivery-contract.yaml"):
        _resolve_v3_labels(tmp_path, "python-backend", apply=True)
    assert _resolve_v3_labels(tmp_path, "python-backend", apply=False) is None


def test_v3_labels_are_profile_scoped():
    names = {item["name"] for item in _resolve_v3_labels(V3, "meta-pm", apply=True) or []}
    assert "prd/approved" in names
    assert "spec/approved" not in names
    assert len(names) != 32


def test_v3_seed_renders_programme_reviewers_after_the_contract(tmp_path) -> None:
    roles = {d: "v3live-owners" for d in ("intent-decider", "design-decider", "release-decider",
                                          "housekeeping-decider")}
    _seed_v3_governed(
        tmp_path, delivery_contract="sdd-delivery/v3", profile_name="python-backend", role="service",
        labels=_profile_labels("python-backend"), apply=True, org="drivestream-lab", delivery_roles=roles,
        known_teams={"v3live-owners"},
        reviewers_extra=["src/payments/ @drivestream-lab/payments blocking", "docs/spec/ @someone blocking"],
    )
    reviewers = (tmp_path / "REVIEWERS").read_text(encoding="utf-8")
    contract, programme = reviewers.split("# programme", 1)
    assert "src/payments/ @drivestream-lab/payments blocking" in programme
    assert "docs/spec/ @someone" not in reviewers  # the contract's line wins on the same path
    assert "docs/spec/ @drivestream-lab/v3live-owners blocking" in contract
    assert "src/payments/ @drivestream-lab/payments" in (tmp_path / ".github" / "CODEOWNERS").read_text()
