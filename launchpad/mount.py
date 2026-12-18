"""Write a manifest's repo content into a local clone: its files, folders and empty files, the prayog-skills pin as a
submodule, and the skills it names linked where each runtime looks for them. The links are committed (relative
symlinks into the submodule), so a clone with its submodule has them. Nothing here reads what a file says."""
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
LINK_ROOTS = (HUB, *RUNTIMES)
# The block an earlier launchpad wrote to git-ignore the links: removed, the links are committed now.
OLD_GITIGNORE_MARKER = "# launchpad: skill links (re-created by launchpad apply)"


@dataclass
class Changes:
    """What differs from the manifest, by path: missing, other text (a link: another target), or not declared."""
    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)

    @property
    def any(self) -> bool:
        return bool(self.added or self.changed or self.removed)


def git(repo: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} in {repo.name}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


def plan_ref(repo: Path, ref: str, manifest: dict[str, Any], links: dict[str, str]) -> Changes:
    """Compare the manifest's files, folders and empty files, and the skill links, with a commit (no checkout)."""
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
    have = {}
    for line in git(repo, "ls-tree", "-r", ref, "--", *LINK_ROOTS).splitlines():
        meta, path = line.split("\t", 1)
        mode, _, sha = meta.split()
        have[path] = git(repo, "cat-file", "-p", sha) if mode == "120000" else ""
    for path, target in links.items():
        if path not in have:
            out.added.append(path)
        elif have[path] != target:
            out.changed.append(path)
    out.removed += sorted(set(have) - set(links))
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


def skill_links(manifest: dict[str, Any], prayog: Path, rel: str = PRAYOG_DIR) -> dict[str, str]:
    """Each skill link the manifest names (its profile's plus the stack's extra) and its relative target: the hub
    links into the submodule `rel` (laid out as the pin `prayog`), each runtime root links to the hub."""
    out: dict[str, str] = {}
    for name in [*manifest["skills"]["skills"], *manifest["skills"].get("extra", [])]:
        src = _source(prayog, name)
        if src is None:  # the renderer refuses a skill its pin lacks
            raise RuntimeError(f"prayog-skills at {prayog} carries no skill {name}")
        out[f"{HUB}/{name}"] = os.path.relpath(Path(rel) / src.relative_to(prayog), HUB)
        for root in RUNTIMES:
            out[f"{root}/{name}"] = os.path.relpath(Path(HUB) / name, root)
    return out


def link_skills(repo: Path, links: dict[str, str]) -> None:
    """The links as symlinks in the clone, any other link under the link roots removed, and the block an earlier
    launchpad wrote to git-ignore them taken out of .gitignore."""
    for root in LINK_ROOTS:
        d = repo / root
        if d.is_dir():
            for old in d.iterdir():
                if old.is_symlink() and f"{root}/{old.name}" not in links:
                    old.unlink()
    for path, target in links.items():
        link = repo / path
        link.parent.mkdir(parents=True, exist_ok=True)
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(target, target_is_directory=True)
    gi = repo / ".gitignore"
    if gi.is_file() and OLD_GITIGNORE_MARKER in gi.read_text(encoding="utf-8"):
        lines, skip = [], False
        for line in gi.read_text(encoding="utf-8").splitlines():
            if line == OLD_GITIGNORE_MARKER:
                skip = True
                continue
            if skip and line.rstrip("/") in LINK_ROOTS:
                continue
            skip = False
            lines.append(line)
        text = "\n".join(lines).rstrip("\n")
        gi.write_text(text + "\n" if text else "", encoding="utf-8")
