"""Artifact folders by repo role, from the pinned contract's repo_layout (#44, #97, #101)."""

from __future__ import annotations

from pathlib import Path

from launchpad.harness.paths import PM_HARNESS_PROFILE

PROFILE_ROLE = {
    PM_HARNESS_PROFILE: "meta",
    "nextjs-frontend": "frontend",
    "terraform-iac": "infra",
}


def role_from_profile(profile_name: str) -> str:
    return PROFILE_ROLE.get(profile_name, "service")


def artifact_layout(lock: dict, role: str) -> tuple[list[str], list[str]]:
    """(folders, files) for a repo role from the contract's repo_layout."""
    lay = (lock.get("repo_layout") or {}).get(role) or {}
    return list(lay.get("folders") or []), list(lay.get("files") or [])


def seed_artifact_folders(repo_path: Path, role: str, *, apply: bool, lock: dict | None = None) -> list[str]:
    if lock is None:
        from launchpad.harness.paths import PRAYOG_SKILLS_SUBMODULE_REL
        from launchpad.v3.contract import load_lock
        lock = load_lock(repo_path / PRAYOG_SKILLS_SUBMODULE_REL)
    folders, files = artifact_layout(lock, role)
    planned = list(folders) + list(files)
    if not apply:
        return planned
    for rel in folders:
        dest = repo_path / rel
        dest.mkdir(parents=True, exist_ok=True)
        keep = dest / ".gitkeep"
        if not keep.is_file() and not any(dest.iterdir()):
            keep.write_text("", encoding="utf-8")
    for rel in files:
        dest = repo_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.is_file():
            dest.write_text("", encoding="utf-8")
    return planned
