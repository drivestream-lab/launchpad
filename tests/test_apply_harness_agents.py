"""Tests for AGENTS.md harness-block ownership (Option A)."""

from __future__ import annotations

from launchpad.commands.apply_harness import (
    _HARNESS_BLOCK_END,
    _HARNESS_BLOCK_START,
    _seed_agents_md,
    _seed_claude_md,
)
from launchpad.schema.harness import HarnessProfile


def _profile(name: str, *, rules_ref: str = "v0.5.10") -> HarnessProfile:
    raw: dict = {"skills": [{"repo": "prayog-skills", "ref": "contract-v3"}]}
    if name != "meta-pm":
        raw["constitution"] = {"repo": "python-services-rules", "ref": rules_ref}
    return HarnessProfile(name, raw)


def _seed(tmp_path, *, profile: str = "python-backend", skills=None):
    _seed_agents_md(
        tmp_path,
        profile,
        _profile(profile),
        skills or ["spec-draft", "create-board-tickets", "ground-spec"],
        "sdd-delivery/v3",
        target="example-api" if profile != "meta-pm" else "example-meta",
        org="example-org",
        meta_repo="example-meta",
        board_name="Eng Board",
        board_url="https://example.test/board",
        apply=True,
    )


def test_seed_agents_creates_initial_guide_with_markers(tmp_path) -> None:
    _seed(tmp_path, profile="meta-pm", skills=["validate-requirements", "prd-impact-map"])

    text = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert _HARNESS_BLOCK_START in text
    assert _HARNESS_BLOCK_END in text
    assert "sdd-delivery/v3" in text
    assert "prayog-skills/workflow.yaml" in text
    assert ".agents/skills/prayog-skills/" not in text
    assert "## Repository truth" in text


def test_seed_agents_inserts_block_into_unmarked_team_file(tmp_path) -> None:
    agents = tmp_path / "AGENTS.md"
    agents.write_text(
        "# Team guide\n\n## Run and verify\n\nmake test\n",
        encoding="utf-8",
    )

    _seed(tmp_path)

    text = agents.read_text(encoding="utf-8")
    assert _HARNESS_BLOCK_START in text
    assert _HARNESS_BLOCK_END in text
    assert "## Run and verify" in text
    assert "make test" in text
    assert "pinned at **contract-v3**" in text


def test_seed_agents_refreshes_only_harness_block(tmp_path) -> None:
    agents = tmp_path / "AGENTS.md"
    agents.write_text(
        "# Agent guide (example-api)\n\n"
        f"{_HARNESS_BLOCK_START}\n"
        "## Harness (managed by launchpad — do not edit)\n\n"
        "Agent skills: **`prayog-skills/`** (git submodule at root, pinned at **old**) — `/ground-spec`.\n"
        f"{_HARNESS_BLOCK_END}\n\n"
        "## Run and verify\n\n"
        "conda activate example-api\n"
        "make verify-all\n",
        encoding="utf-8",
    )

    _seed(tmp_path, skills=["spec-draft", "create-board-tickets", "ground-spec"])

    text = agents.read_text(encoding="utf-8")
    assert "conda activate example-api" in text
    assert "make verify-all" in text
    assert "pinned at **contract-v3**" in text
    assert "/create-board-tickets" in text
    assert "Eng Board" in text
    assert "`/verify`" not in text
    assert "prayog-skills/docs/guide.md" in text  # the walk comes from prayog, not launchpad


def test_claude_md_imports_the_agent_guide(tmp_path) -> None:
    """Claude Code reads CLAUDE.md, not AGENTS.md: the import is how it sees the harness rules."""
    _seed_claude_md(tmp_path, apply=True)
    text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert "@AGENTS.md" in text.splitlines()
    assert "/write-outline" in text and ".claude/skills/" in text


def test_an_existing_claude_md_keeps_its_text_and_gains_the_import(tmp_path) -> None:
    (tmp_path / "CLAUDE.md").write_text("# team\n\nOur notes.\n", encoding="utf-8")
    _seed_claude_md(tmp_path, apply=True)
    _seed_claude_md(tmp_path, apply=True)  # idempotent
    text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert text == "# team\n\n@AGENTS.md\n\nOur notes.\n"


def test_every_agents_guide_says_the_harness_is_read_only() -> None:
    """An agent once patched prayog-skills/ in a programme repo because nothing said not to."""
    from pathlib import Path
    tpl = Path(__file__).resolve().parent.parent / "launchpad" / "templates"
    for name in ("AGENTS.md", "AGENTS.meta.md"):
        text = tpl.joinpath(name).read_text(encoding="utf-8")
        block = text.split("<!-- launchpad:harness-start -->", 1)[1].split("<!-- launchpad:harness-end -->", 1)[0]
        assert "**Do not edit** `prayog-skills/`, `.harness/` or `.cursor/rules/`" in block, name
        assert "harness-modified" in block, name
