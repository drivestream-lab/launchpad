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
