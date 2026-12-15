"""Harness skills[].ref: pinned as declared, checked against the programme's channel."""

from __future__ import annotations

import re


class SkillsRefResolveError(Exception):
    """Could not resolve a floating skills ref against GitHub."""


def pin_ref_problem(owner: str, name: str, declared: str, *, channel: str) -> str:
    """Why a declared skills ref is not a valid pin on the programme's channel ("" when it is).

    A programme pins a release tag; on the pre-release channel it may pin an rc tag or a branch to
    try work in progress. A floating ``latest`` moves under it and a bare commit SHA is untraceable
    to a release, so both are refused on every channel. A stable programme never takes an rc.
    Whether launchpad can set up the contract at that ref is contract.target_lock's question."""
    ref = (declared or "").strip()
    from launchpad.v3.pin import is_commit, is_release
    hint = " — set skills[].ref to a prayog-skills release tag (launchpad onboard interview offers the newest)"
    if ref.lower() == "latest":
        return f"skills ref 'latest' for {owner}/{name} is a floating pin{hint}"
    if is_commit(ref):
        return f"skills ref {ref!r} for {owner}/{name} is a commit, not a tag or branch{hint}"
    if channel == "stable" and not is_release(ref):
        return (f"skills ref {ref!r} for {owner}/{name} is pre-release work (an rc tag or a branch) and the "
                f"programme's channel is stable — set skills[].ref to a stable release tag, or set "
                f"channel: pre-release in the harness config (harness-<org>.yaml) to opt into pre-release work")
    return ""


def resolve_skills_ref(owner: str, name: str, declared: str, *, channel: str) -> str:
    """The declared ref, as pinned; refused when it is not a valid pin on the channel (pin_ref_problem)."""
    problem = pin_ref_problem(owner, name, declared, channel=channel)
    if problem:
        raise SkillsRefResolveError(problem)
    return declared
