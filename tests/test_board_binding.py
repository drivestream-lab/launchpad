"""Tests for programme board binding resolution."""

from __future__ import annotations

from launchpad.harness.skills_resolve import _profile_matches
from launchpad.programme.board_binding import persist_project_board_fields, resolve_board_binding


def test_resolve_board_binding_from_number() -> None:
    binding = resolve_board_binding(
        "autrio10x",
        {"enabled": True, "name": "MOBBOT Engineering", "number": 3},
    )
    assert binding.name == "MOBBOT Engineering"
    assert binding.number == 3
    assert binding.url == "https://github.com/orgs/autrio10x/projects/3"


def test_resolve_board_binding_from_url() -> None:
    binding = resolve_board_binding(
        "autrio10x",
        {
            "enabled": True,
            "name": "MOBBOT Engineering",
            "url": "https://github.com/orgs/autrio10x/projects/5",
        },
    )
    assert binding.number == 5


def test_persist_project_board_fields_inserts_number_and_url(tmp_path) -> None:
    path = tmp_path / "governance.yaml"
    path.write_text(
        "org: example\n"
        "project_board:\n"
        "  enabled: true\n"
        "  name: V3 human\n"
        "teams: []\n",
        encoding="utf-8",
    )
    assert persist_project_board_fields(
        path, number=8, url="https://github.com/orgs/example/projects/8"
    )
    text = path.read_text(encoding="utf-8")
    assert "number: 8" in text
    assert "url: https://github.com/orgs/example/projects/8" in text
    assert text.endswith("teams: []\n")


def test_persist_project_board_fields_updates_existing(tmp_path) -> None:
    path = tmp_path / "governance.yaml"
    path.write_text(
        "project_board:\n"
        "  enabled: true\n"
        "  name: V3 human\n"
        "  number: 1\n"
        "  url: https://github.com/orgs/example/projects/1\n",
        encoding="utf-8",
    )
    assert persist_project_board_fields(
        path, number=9, url="https://github.com/orgs/example/projects/9"
    )
    text = path.read_text(encoding="utf-8")
    assert "number: 9" in text
    assert "number: 1" not in text


def test_profile_matches_app_token() -> None:
    assert _profile_matches("python-backend", ["app"])
    assert _profile_matches("frontend", ["app"])
    assert _profile_matches("terraform-iac", ["app"])
    assert not _profile_matches("meta-pm", ["app"])
    assert _profile_matches("meta-pm", ["meta-pm"])
