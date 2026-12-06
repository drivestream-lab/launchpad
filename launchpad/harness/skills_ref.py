"""Harness skills[].ref: pinned as declared; a floating ``latest`` is refused."""

from __future__ import annotations

import httpx

_API_TIMEOUT = 8.0
_PLATFORM_ORG = "drivestream-lab"


class SkillsRefResolveError(Exception):
    """Could not resolve a floating skills ref against GitHub."""


def resolve_skills_ref(owner: str, name: str, declared: str) -> str:
    """The declared ref, as pinned. A floating ``latest`` is refused: a programme pins a tag
    (or, to try a pre-release, a branch) — what it runs must not move under it."""
    if (declared or "").strip().lower() == "latest":
        raise SkillsRefResolveError(
            f"skills ref 'latest' for {owner}/{name} is a floating pin — set skills[].ref to a tag "
            f"(e.g. the recorded pin) or a branch"
        )
    return declared
