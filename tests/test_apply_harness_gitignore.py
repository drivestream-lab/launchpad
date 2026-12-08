"""Tests for .gitignore harness seeding during apply-harness."""

from __future__ import annotations

from launchpad.commands.apply_harness import (
    _BUILD_GITIGNORE_MARKER,
    _HARNESS_GITIGNORE_MARKER,
    _resolve_kit_template,
    _seed_gitignore_harness,
)


def _harness_gitignore_block() -> str:
    return _resolve_kit_template("gitignore.harness").read_text(encoding="utf-8").rstrip() + "\n"


def test_harness_gitignore_block_has_marker() -> None:
    block = _harness_gitignore_block()
    assert block is not None
    assert _HARNESS_GITIGNORE_MARKER in block
    assert ".agents/skills/*" in block
    assert ".agents/skills/*/" not in block


def test_seed_gitignore_creates_file(tmp_path) -> None:
    _seed_gitignore_harness(tmp_path, apply=True)
    text = (tmp_path / ".gitignore").read_text(encoding="utf-8")
    assert _HARNESS_GITIGNORE_MARKER in text
    assert ".harness/skills/" in text


def test_seed_gitignore_appends_to_existing(tmp_path) -> None:
    dest = tmp_path / ".gitignore"
    dest.write_text("*.log\n", encoding="utf-8")
    _seed_gitignore_harness(tmp_path, apply=True)
    text = dest.read_text(encoding="utf-8")
    assert "*.log" in text
    assert _HARNESS_GITIGNORE_MARKER in text


def test_seed_gitignore_idempotent_with_marker(tmp_path) -> None:
    _seed_gitignore_harness(tmp_path, apply=True)
    seeded = (tmp_path / ".gitignore").read_text(encoding="utf-8")
    _seed_gitignore_harness(tmp_path, apply=True)
    assert (tmp_path / ".gitignore").read_text(encoding="utf-8") == seeded


def test_a_clone_with_the_skill_block_gets_the_build_output_block(tmp_path) -> None:
    """launchpad#164 LC3: a clone seeded before the build-output block gets it on the next apply-harness."""
    block = _harness_gitignore_block()
    (tmp_path / ".gitignore").write_text(block, encoding="utf-8")
    _seed_gitignore_harness(tmp_path, apply=True)
    text = (tmp_path / ".gitignore").read_text(encoding="utf-8")
    assert text.startswith(block) and text.count(_HARNESS_GITIGNORE_MARKER) == 1
    assert _BUILD_GITIGNORE_MARKER in text and "node_modules/" in text and ".next/" in text
