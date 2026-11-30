"""Artifact folders by repo role (#44, #97, #101)."""

from __future__ import annotations

from pathlib import Path

from launchpad.harness.paths import PM_HARNESS_PROFILE

FOLDERS_BY_ROLE: dict[str, tuple[str, ...]] = {
    "meta": ("docs/outline", "docs/prd", "docs/readiness", "docs/spike"),
    "service": (
        "docs/spec",
        "docs/migration",
        "docs/incident",
        "tests/acceptance",
    ),
    "frontend": (
        "docs/spec",
        "docs/migration",
        "docs/incident",
        "tests/acceptance",
    ),
    "infra": (
        "docs/spec",
        "docs/migration",
        "docs/incident",
        "tests/acceptance",
    ),
}

FILES_BY_ROLE: dict[str, tuple[str, ...]] = {
    "service": ("tests/quarantine.yaml",),
    "frontend": ("tests/quarantine.yaml",),
    "infra": ("tests/quarantine.yaml",),
}

PROFILE_ROLE = {
    PM_HARNESS_PROFILE: "meta",
    "nextjs-frontend": "frontend",
    "terraform-iac": "infra",
}


def role_from_profile(profile_name: str) -> str:
    return PROFILE_ROLE.get(profile_name, "service")


def seed_artifact_folders(repo_path: Path, role: str, *, apply: bool) -> list[str]:
    folders = FOLDERS_BY_ROLE.get(role) or ()
    files = FILES_BY_ROLE.get(role) or ()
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
