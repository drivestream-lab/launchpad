"""Pin generator, CODEOWNERS families, legacy shim, and pressure fixtures."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from launchpad.commands.apply_harness import _seed_harness_pin
from launchpad.harness.pin_render import harness_pin_template_warn, render_harness_pin
from launchpad.schema.errors import SchemaError
from launchpad.schema.harness import HarnessProfile

_ROOT = Path(__file__).resolve().parents[1]


def _profile(name: str, raw: dict | None = None) -> HarnessProfile:
    return HarnessProfile(name, raw or {})


def test_no_per_stack_kit_templates() -> None:
    templates = _ROOT / "launchpad" / "templates"
    for stack in (
        "python-backend",
        "nextjs-frontend",
        "terraform-iac",
        "flink",
        "edge-agent",
        "meta-pm",
    ):
        assert not (templates / f"CODEOWNERS.{stack}").exists()
        pin = (
            templates / "harness-pin.meta.yaml"
            if stack == "meta-pm"
            else templates / f"harness-pin.{stack}.yaml"
        )
        assert not pin.exists()


def test_harness_pin_template_warn_on_seed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    profile = HarnessProfile(
        "python-backend",
        {
            "harness_pin_template": "harness-pin.python-backend.yaml",
            "constitution": {"repo": "python-services-rules", "ref": "v0.5.12"},
            "skills": [{"repo": "prayog-skills", "ref": "v0.5.1"}],
        },
    )
    _seed_harness_pin(
        tmp_path,
        profile,
        "python-backend",
        ["ground-spec"],
        "sdd-delivery/v2",
        apply=True,
        agent_skills_ref="v0.5.1",
    )
    err = capsys.readouterr().err
    assert "harness_pin_template" in err
    assert "ignored" in err or "always generated" in err
    assert harness_pin_template_warn("python-backend", profile.harness_pin_template) in err
    pin = (tmp_path / ".harness-pin.yaml").read_text(encoding="utf-8")
    assert "profile: python-backend" in pin
    assert "repo: drivestream-lab/python-services-rules" in pin


def test_constitution_rewrite_is_generalized(tmp_path: Path) -> None:
    profile = HarnessProfile(
        "edge-agent",
        {
            "constitution": {
                "repo": "edge-agent-rules",
                "org": "acme-org",
                "ref": "v0.1.0",
            },
            "skills": [{"repo": "prayog-skills", "ref": "d3bd94e"}],
        },
    )
    _seed_harness_pin(
        tmp_path,
        profile,
        "edge-agent",
        ["ground-spec"],
        "sdd-delivery/v2",
        apply=True,
        agent_skills_ref="d3bd94e",
    )
    pin = (tmp_path / ".harness-pin.yaml").read_text(encoding="utf-8")
    assert "repo: acme-org/edge-agent-rules" in pin
    assert "profile: edge-agent" in pin
    assert "- ground-spec" in pin
    assert "- verify" not in pin


def test_pin_identity_nextjs() -> None:
    profile = HarnessProfile(
        "nextjs-frontend",
        {
            "constitution": {"repo": "nextjs-bff-rules", "ref": "v1.0.0"},
            "skills": [{"repo": "prayog-skills", "ref": "v0.5.1"}],
        },
    )
    text = render_harness_pin(
        profile,
        "nextjs-frontend",
        skill_names=["spec-draft"],
        delivery_contract="sdd-delivery/v2",
        agent_skills_ref="v0.5.1",
    )
    assert "profile: nextjs-frontend" in text
    assert "profile: frontend" not in text


