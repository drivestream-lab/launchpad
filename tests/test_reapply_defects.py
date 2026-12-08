"""Re-applying launchpad to a live programme: no wrong or silent guidance (rc.8, #139).

1. Registered git worktrees are never uncommitted changes, never in a NEXT or a `git add`.
2. Every REVIEWERS line a regeneration drops is named, in the dry run and the apply.
3. The apply-forge-templates dry run, its apply and `status` agree on staleness.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from launchpad.commands.apply_forge_templates import run_apply_forge_templates
from launchpad.v3.pr_hint import dirty_paths, pr_command
from launchpad.v3.reviewers import removal_row, removed_lines

_CONFIG_DIR = Path(__file__).resolve().parent / "fixtures" / "forge_config"


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    repo = tmp_path / "shop-api"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "develop")
    _git(repo, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "init")
    return repo


# 1. worktrees ---------------------------------------------------------------------------------

def test_a_registered_worktree_is_not_an_uncommitted_change(clone: Path) -> None:
    _git(clone, "worktree", "add", "-q", ".worktrees/task-1", "-b", "task-1")
    (clone / "AGENTS.md").write_text("x\n", encoding="utf-8")
    assert dirty_paths(clone) == ["AGENTS.md"]


def test_a_folder_holding_a_worktree_lists_only_its_other_files(clone: Path) -> None:
    _git(clone, "worktree", "add", "-q", ".worktrees/task-1", "-b", "task-1")
    (clone / ".worktrees" / "notes.txt").write_text("x\n", encoding="utf-8")
    assert dirty_paths(clone) == [".worktrees/notes.txt"]


def test_an_unregistered_nested_folder_is_still_listed(clone: Path) -> None:
    (clone / "docs").mkdir()
    (clone / "docs" / "a.md").write_text("x\n", encoding="utf-8")
    assert dirty_paths(clone) == ["docs/"]


def test_untracked_build_output_is_never_a_change_to_land(clone: Path) -> None:
    """launchpad#164 LC3: `.next/`, `node_modules/`, `next-env.d.ts`, `__pycache__/` are build output (the managed
    gitignore.build block), even before the clone's .gitignore carries it; the clone's own .gitignore counts too."""
    for d in ("node_modules/react", ".next/cache", "app/__pycache__"):
        (clone / d).mkdir(parents=True)
        (clone / d / "x").write_text("x\n", encoding="utf-8")
    (clone / "next-env.d.ts").write_text("x\n", encoding="utf-8")
    (clone / "app" / "page.tsx").write_text("x\n", encoding="utf-8")
    (clone / "coverage").mkdir()
    (clone / "coverage" / "lcov.info").write_text("x\n", encoding="utf-8")
    (clone / ".gitignore").write_text("coverage/\n", encoding="utf-8")
    assert dirty_paths(clone) == [".gitignore", "app/page.tsx"]  # never app/: git add app/ would take __pycache__


def test_a_tracked_change_is_still_listed(clone: Path) -> None:
    (clone / "README.md").write_text("x\n", encoding="utf-8")
    _git(clone, "add", "README.md")
    _git(clone, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "-m", "readme")
    (clone / "README.md").write_text("y\n", encoding="utf-8")
    assert dirty_paths(clone) == ["README.md"]


def test_the_pr_command_never_adds_a_worktree(clone: Path) -> None:
    from launchpad.v3.contract import load_lock

    _git(clone, "worktree", "add", "-q", ".worktrees/task-1", "-b", "task-1")
    (clone / "AGENTS.md").write_text("x\n", encoding="utf-8")
    from test_v3_policies import _gov
    cmd = pr_command(clone, dirty_paths(clone), lock=load_lock(), gov=_gov(), repo="shop-api", integration="develop")
    assert "git add AGENTS.md &&" in cmd and ".worktrees" not in cmd


# 2. REVIEWERS removals ------------------------------------------------------------------------

OLD = """# header
docs/prd/ @acme/pm blocking
docs/prd/ @acme-bot blocking
docs/outline/ @acme-bot   blocking
"""
NEW = """# regenerated
docs/prd/ @acme/pm blocking
"""


def test_every_dropped_reviewers_line_is_named() -> None:
    assert removed_lines(OLD, NEW) == ["docs/prd/ @acme-bot blocking", "docs/outline/ @acme-bot blocking"]
    assert removed_lines(NEW, NEW) == []


@pytest.mark.parametrize("apply", [False, True])
def test_the_removal_row_names_each_line_and_the_fix(apply: bool) -> None:
    row = removal_row(removed_lines(OLD, NEW), apply=apply)
    assert ("removed 2 lines" if apply else "removes 2 lines") in row
    assert "docs/prd/ @acme-bot blocking" in row and "docs/outline/ @acme-bot blocking" in row
    assert " — to keep one, add it under repos." in row


@pytest.mark.parametrize("apply", [False, True])
def test_apply_harness_prints_the_removals(tmp_path: Path, capsys, apply: bool) -> None:
    from launchpad.commands.apply_harness import _V3_CONTRACT, _seed_v3_governed
    from launchpad.v3.contract import load_lock

    lock = load_lock()
    role = "meta" if "meta" in lock["reviewers"] else sorted(lock["reviewers"])[0]
    roles = {d: "team" for d in lock["deciders"]}
    (tmp_path / "REVIEWERS").write_text("docs/custom/ @acme-bot blocking\n", encoding="utf-8")
    _seed_v3_governed(tmp_path, delivery_contract=_V3_CONTRACT, profile_name="meta-pm", role=role,
                      labels=[{"name": "kind/feature"}], apply=apply,
                      org="acme", delivery_roles=roles)
    out = capsys.readouterr().out
    assert "not in the contract or governance: docs/custom/ @acme-bot blocking" in out


# 3. forge-template staleness ------------------------------------------------------------------

@pytest.fixture
def meta(tmp_path: Path) -> tuple[Path, Path]:
    cdir = tmp_path / "config"
    cdir.mkdir()
    for name in ("programme.yaml", "governance-example-org.yaml"):
        (cdir / name).write_text((_CONFIG_DIR / name).read_text(encoding="utf-8"), encoding="utf-8")
    repo = tmp_path / "example-meta"
    repo.mkdir()
    (repo / ".git").mkdir()
    return cdir, repo


def _status_state(cdir: Path, repo: Path) -> tuple[list[str], list[str]]:
    from launchpad.commands.status import _forge_state
    from launchpad.schema.governance import load_governance
    from launchpad.schema.programme import load_programme

    return _forge_state(repo, is_meta=True, gov=load_governance(cdir / "governance-example-org.yaml"),
                        prog=load_programme(cdir / "programme.yaml"), provider="github")


def test_dry_run_apply_and_status_agree_on_a_stale_template(meta, capsys) -> None:
    cdir, repo = meta
    run = dict(meta=True, config_dir=cdir, workspace=repo.parent)
    assert run_apply_forge_templates(apply=True, **run) == 0
    assert _status_state(cdir, repo) == ([], [])
    pr = repo / ".github" / "pull_request_template.md"
    pr.write_text(pr.read_text(encoding="utf-8") + "\nlocal edit\n", encoding="utf-8")
    capsys.readouterr()

    assert run_apply_forge_templates(apply=False, **run) == 0
    dry = capsys.readouterr().out
    assert "stale  .github/pull_request_template.md" in dry and "--apply --force" in dry

    assert run_apply_forge_templates(apply=True, **run) == 0
    applied = capsys.readouterr().out
    assert "stale  .github/pull_request_template.md" in applied and "--apply --force" in applied
    assert "local edit" in pr.read_text(encoding="utf-8")

    assert _status_state(cdir, repo) == ([], [".github/pull_request_template.md"])

    assert run_apply_forge_templates(apply=True, force=True, **run) == 0
    assert _status_state(cdir, repo) == ([], [])


def test_a_current_template_is_not_stale_anywhere(meta, capsys) -> None:
    cdir, repo = meta
    run = dict(meta=True, config_dir=cdir, workspace=repo.parent)
    run_apply_forge_templates(apply=True, **run)
    capsys.readouterr()
    run_apply_forge_templates(apply=False, **run)
    dry = capsys.readouterr().out
    assert "stale" not in dry and "unchanged  .github/pull_request_template.md" in dry
    assert _status_state(cdir, repo) == ([], [])
