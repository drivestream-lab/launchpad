"""Write a manifest's repo content into a local clone: its files, folders and empty files, the prayog-skills pin as a
submodule, and the skills it names linked where each runtime looks for them. Nothing here reads what a file says."""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from launchpad.setup_file import Pin

PRAYOG_DIR = "prayog-skills"
HUB = ".harness/skills"
RUNTIMES = (".agents/skills", ".claude/skills")
GITIGNORE_MARKER = "# launchpad: skill links (re-created by launchpad apply)"
GITIGNORE_BLOCK = f"{GITIGNORE_MARKER}\n{HUB}/\n" + "".join(f"{r}/\n" for r in RUNTIMES)


@dataclass
class Changes:
    """What differs from the manifest, by path: missing, or (a file) with other text."""
    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)

    @property
    def any(self) -> bool:
        return bool(self.added or self.changed)


def git(repo: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} in {repo.name}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


def plan_ref(repo: Path, ref: str, manifest: dict[str, Any]) -> Changes:
    """Compare the manifest's files, folders and empty files with a commit (no checkout)."""
    out = Changes()
    tree = set(git(repo, "ls-tree", "-r", "--name-only", ref).splitlines())
    for path, text in manifest["files"].items():
        if path not in tree:
            out.added.append(path)
        else:
            got = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=repo, capture_output=True, text=True).stdout
            if got != text:
                out.changed.append(path)
    for folder in manifest.get("folders") or []:
        prefix = folder.rstrip("/") + "/"
        if not any(t.startswith(prefix) for t in tree):
            out.added.append(prefix)
    for path in manifest.get("empty_files") or []:
        if path not in tree:
            out.added.append(path)
    return out


def write_files(repo: Path, manifest: dict[str, Any]) -> None:
    """The manifest's files (its text, as given), folders (kept with .gitkeep) and empty files (created if missing)."""
    for path, text in manifest["files"].items():
        f = repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    for folder in manifest.get("folders") or []:
        d = repo / folder
        d.mkdir(parents=True, exist_ok=True)
        if not any(d.iterdir()):
            (d / ".gitkeep").write_text("", encoding="utf-8")
    for path in manifest.get("empty_files") or []:
        f = repo / path
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("", encoding="utf-8")


def pin_submodule(repo: Path, pin: Pin, sha: str, rel: str = PRAYOG_DIR) -> None:
    """The pin as a submodule at its commit (a tag or commit), staged. Registered by `.gitmodules`, not by the
    working tree: a submodule left behind by another branch (a pending setup pull request) is added again."""
    registered = (repo / ".gitmodules").is_file() and \
        git(repo, "config", "-f", ".gitmodules", "--get", f"submodule.{rel}.path", check=False) == rel
    if not registered:
        if (repo / rel).exists():
            shutil.rmtree(repo / rel)
        git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "--force", "-q", pin.source, rel)
    git(repo / rel, "-c", "protocol.file.allow=always", "fetch", "-q", "--tags", "origin", check=False)
    git(repo / rel, "checkout", "-q", "--detach", sha)
    git(repo, "add", ".gitmodules", rel)


def _source(prayog: Path, name: str) -> Path | None:
    for d in (prayog / "skills" / name, prayog / "skills" / "forge" / name, prayog / "skills" / "community" / name):
        if (d / "SKILL.md").is_file():
            return d
    return None


def link_skills(repo: Path, manifest: dict[str, Any], rel: str = PRAYOG_DIR) -> None:
    """Link each skill the manifest names (its profile's plus the stack's extra) into the hub and every runtime root,
    removing links it no longer names; the links are git-ignored and re-created by each apply."""
    names = [*manifest["skills"]["skills"], *manifest["skills"].get("extra", [])]
    for root in (HUB, *RUNTIMES):
        d = repo / root
        if d.is_dir():
            for old in d.iterdir():
                if old.is_symlink() and old.name not in names:
                    old.unlink()
    for name in names:
        src = _source(repo / rel, name)
        if src is None:  # the renderer refuses a skill its pin lacks, so the submodule is not at the pin
            raise RuntimeError(f"{repo.name}/{rel} carries no skill {name} — run git submodule update --init {rel}")
        hub = repo / HUB / name
        targets = [(hub, src)] + [(repo / r / name, hub) for r in RUNTIMES]
        for link, target in targets:
            link.parent.mkdir(parents=True, exist_ok=True)
            if link.is_symlink() or link.exists():
                link.unlink()
            link.symlink_to(os.path.relpath(target, link.parent), target_is_directory=True)
    gi = repo / ".gitignore"
    text = gi.read_text(encoding="utf-8") if gi.is_file() else ""
    if GITIGNORE_MARKER not in text:
        gi.write_text(text + ("\n" if text and not text.endswith("\n") else "") + GITIGNORE_BLOCK, encoding="utf-8")
