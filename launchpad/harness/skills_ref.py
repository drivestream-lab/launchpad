"""Harness skills[].ref: pinned as declared; a floating ``latest`` is refused."""

from __future__ import annotations

import re

import httpx

_API_TIMEOUT = 8.0
_PLATFORM_ORG = "drivestream-lab"


class SkillsRefResolveError(Exception):
    """Could not resolve a floating skills ref against GitHub."""


def pin_ref_problem(owner: str, name: str, declared: str) -> str:
    """Why a declared skills ref is not a valid pin ("" when it is).

    A programme pins a release tag (or, to try a pre-release, a branch). A floating ``latest`` moves
    under it; a bare commit SHA is untraceable to a release and is refused too."""
    ref = (declared or "").strip()
    from launchpad.v3.pin import supported_pin
    use = supported_pin()
    hint = f" — set skills[].ref to {use} (the version whose contract this launchpad carries)" if use else \
        " — set skills[].ref to a release tag"
    if ref.lower() == "latest":
        return f"skills ref 'latest' for {owner}/{name} is a floating pin{hint}"
    if re.fullmatch(r"[0-9a-fA-F]{7,40}", ref):
        return f"skills ref {ref!r} for {owner}/{name} is a commit, not a tag or branch{hint}"
    return ""


def resolve_skills_ref(owner: str, name: str, declared: str) -> str:
    """The declared ref, as pinned; refused when it is not a tag or a branch (pin_ref_problem)."""
    problem = pin_ref_problem(owner, name, declared)
    if problem:
        raise SkillsRefResolveError(problem)
    return declared
