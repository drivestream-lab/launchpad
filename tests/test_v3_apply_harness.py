"""v3 apply-harness seeds governed files; v2 seeding is unchanged."""

from __future__ import annotations

from launchpad.commands.apply_harness import _seed_delivery_workflows, _seed_v3_governed
from launchpad.harness.paths import PM_HARNESS_PROFILE
from launchpad.v3.labels import labels_from_contract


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
        labels=[{"name": name} for name in labels_from_contract()],
        enforcement_profile="github",
        apply=True,
        pin_ref="contract-v3",
    )
    text = pin.read_text(encoding="utf-8")
    assert "ref: contract-v3" in text
    assert "v3.0.0-rc.1" not in text


def test_v3_seed_binds_reviewers_to_org_teams(tmp_path) -> None:
    _seed_v3_governed(
        tmp_path,
        delivery_contract="sdd-delivery/v3",
        profile_name="python-backend",
        role="service",
        labels=[{"name": name} for name in labels_from_contract()],
        enforcement_profile="github",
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
    assert "@product-manager" not in reviewers
    assert "@drivestream-lab/v3live-owners" in codeowners


def test_v3_seed_writes_governed_files(tmp_path) -> None:
    _seed_v3_governed(
        tmp_path,
        delivery_contract="sdd-delivery/v3",
        profile_name="python-backend",
        role="service",
        labels=[{"name": name} for name in labels_from_contract()],
        enforcement_profile="mandate",
        apply=True,
    )
    assert (tmp_path / "REVIEWERS").is_file()
    assert (tmp_path / ".github" / "CODEOWNERS").is_file()
    assert (tmp_path / ".github" / "workflows" / "mandate-verify.yml").is_file()
    assert (tmp_path / ".github" / "workflows" / "deploy-stub.yml").is_file()
    assert (tmp_path / ".harness-pin.yaml").is_file()


def test_v3_seed_skipped_for_v2_contract(tmp_path) -> None:
    _seed_v3_governed(
        tmp_path,
        delivery_contract="sdd-delivery/v2",
        profile_name="python-backend",
        role="service",
        labels=[],
        enforcement_profile="mandate",
        apply=True,
    )
    assert not (tmp_path / "REVIEWERS").is_file()


def test_v3_seed_skips_nothing_on_meta_pm(tmp_path) -> None:
    _seed_v3_governed(
        tmp_path,
        delivery_contract="sdd-delivery/v3",
        profile_name=PM_HARNESS_PROFILE,
        role="meta",
        labels=[{"name": name} for name in labels_from_contract()],
        enforcement_profile="mandate",
        apply=True,
    )
    assert (tmp_path / "docs" / "prd").is_dir()
    assert (tmp_path / ".github" / "workflows" / "mandate-verify.yml").is_file()
