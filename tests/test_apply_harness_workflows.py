"""Tests for delivery workflow seeding during apply-harness."""

from __future__ import annotations

from launchpad.commands.apply_harness import (
    _DELIVERY_WORKFLOW_TEMPLATES,
    _seed_delivery_workflows,
)
from launchpad.harness.paths import PM_HARNESS_PROFILE


def test_seed_delivery_workflows_creates_files(tmp_path) -> None:
    _seed_delivery_workflows(
        tmp_path,
        delivery_contract="sdd-delivery/v2",
        profile_name="python-backend",
        apply=True,
    )
    workflows = tmp_path / ".github" / "workflows"
    for kit_rel in _DELIVERY_WORKFLOW_TEMPLATES:
        assert (workflows / kit_rel.split("/")[-1]).is_file()


def test_seed_delivery_workflows_skips_meta_pm(tmp_path) -> None:
    _seed_delivery_workflows(
        tmp_path,
        delivery_contract="sdd-delivery/v2",
        profile_name=PM_HARNESS_PROFILE,
        apply=True,
    )
    assert not (tmp_path / ".github").exists()


def test_seed_delivery_workflows_skips_without_contract(tmp_path) -> None:
    _seed_delivery_workflows(
        tmp_path,
        delivery_contract="",
        profile_name="python-backend",
        apply=True,
    )
    assert not (tmp_path / ".github").exists()


def test_seed_delivery_workflows_idempotent(tmp_path) -> None:
    _seed_delivery_workflows(
        tmp_path,
        delivery_contract="sdd-delivery/v2",
        profile_name="python-backend",
        apply=True,
    )
    workflows = tmp_path / ".github" / "workflows"
    first_ci = (workflows / "ci.yml").read_text(encoding="utf-8")
    _seed_delivery_workflows(
        tmp_path,
        delivery_contract="sdd-delivery/v2",
        profile_name="python-backend",
        apply=True,
    )
    assert (workflows / "ci.yml").read_text(encoding="utf-8") == first_ci


def test_seeded_ci_yml_runs_on_every_governed_pull_request_and_no_push(tmp_path) -> None:
    """PRs into develop, main and feature/** (task PRs), so `ci` can be a required check on every role;
    no push trigger (minutes-safe)."""
    _seed_delivery_workflows(
        tmp_path,
        delivery_contract="sdd-delivery/v2",
        profile_name="python-backend",
        apply=True,
    )
    ci = (tmp_path / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "pull_request:" in ci
    assert "\n  ci:\n" in ci or "\n  ci:\r\n" in ci
    assert "branches: [develop, main, 'feature/**']" in ci
    assert "gitflow" not in ci and "require_ci" not in ci  # retired concepts
    # Tip push may appear only as a commented example, not as an active trigger.
    active_push = [
        line
        for line in ci.splitlines()
        if line.strip().startswith("push:") and not line.lstrip().startswith("#")
    ]
    assert active_push == []


def test_an_existing_ci_yml_that_differs_from_the_template_is_reported_not_overwritten(tmp_path, capsys) -> None:
    """launchpad#154 L3: a template fix must not vanish silently on an existing repo."""
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text("name: ci\non: push\n", encoding="utf-8")
    for apply in (False, True):
        _seed_delivery_workflows(tmp_path, delivery_contract="sdd-delivery/v3", profile_name="python-backend",
                                 apply=apply)
        out = capsys.readouterr().out
        assert "WARN: .github/workflows/ci.yml differs from launchpad's template" in out and "(template)" in out
    assert (workflows / "ci.yml").read_text(encoding="utf-8") == "name: ci\non: push\n"
    _seed_delivery_workflows(tmp_path / "fresh", delivery_contract="sdd-delivery/v3", profile_name="python-backend",
                             apply=True)
    _seed_delivery_workflows(tmp_path / "fresh", delivery_contract="sdd-delivery/v3", profile_name="python-backend",
                             apply=True)
    assert "WARN" not in capsys.readouterr().out
