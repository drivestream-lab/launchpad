"""The kickoff: what a setup token may do in its org, and what the programmes of one org share. Run by the PM, or
an org owner on the programme's behalf, before any repo is set up (docs/kickoff.md)."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from launchpad.github_client import GitHubError

# A classic token's scopes for every setup step: repos and rulesets, teams and org secrets, workflows, the board.
CLASSIC_SCOPES = ("repo", "admin:org", "workflow", "project")
# A fine-grained token lists no permissions: each is read once to show it was granted (writes cannot be probed).
FINE_GRAINED_READS = (
    ("/orgs/{org}/teams", "Members (teams)"),
    ("/orgs/{org}/actions/secrets", "Secrets (the policy token)"),
)
BOARD_QUERY = "query($o: String!) { organization(login: $o) { projectsV2(first: 1) { totalCount } } }"


def check_token(gh: Any, org: str) -> tuple[str, list[str], list[str]]:
    """(the token's login, notes, problems). A problem means the token cannot set the org up."""
    notes: list[str] = []
    problems: list[str] = []
    try:
        login = gh.whoami()
    except GitHubError as e:
        return "", notes, [f"the token is not accepted by GitHub ({e.status}) — create a new one"]
    try:
        member = gh.rest("GET", f"/user/memberships/orgs/{org}")
    except GitHubError:
        return login, notes, [f"{login} is not a member of {org} — the org owner adds them, or sets the org up"]
    if member.get("state") != "active":
        problems.append(f"{login}'s membership of {org} is {member.get('state')} — accept the invitation")
    if member.get("role") != "admin":
        notes.append(f"{login} is not an owner of {org}: creating repos and teams, rulesets and the org secret need "
                     f"what the owner delegated")
    plan = ((gh.rest("GET", f"/orgs/{org}") or {}).get("plan") or {}).get("name")
    if plan == "free":
        notes.append(f"{org} is on GitHub Free: rulesets need public repos (or move the org to GitHub Team)")
    scopes = gh.token_scopes()
    if scopes is not None:
        missing = [s for s in CLASSIC_SCOPES if s not in scopes]
        if missing:
            problems.append(f"the classic token lacks {', '.join(missing)} — add them, or use a fine-grained token")
        return login, notes, problems
    notes.append("a fine-grained token: its write permissions show only when the setup uses them")
    for path, what in FINE_GRAINED_READS:
        try:
            gh.rest("GET", path.format(org=org), params={"per_page": 1})
        except GitHubError:
            problems.append(f"the token cannot read {what} in {org} — grant it on the token")
    try:
        gh.graphql(BOARD_QUERY, {"o": org})
    except GitHubError:
        problems.append(f"the token cannot read Projects (the board) in {org} — grant it on the token")
    return login, notes, problems


def shared_with(setup: Any, others: list[tuple[str, Path, Any]]) -> list[str]:
    """The org's other registered programmes, and the teams this programme shares with them."""
    out: list[str] = []
    for name, path, other in others:
        if other.org != setup.org or path.expanduser().resolve() == setup.meta_dir.resolve():
            continue
        shared = sorted(set(setup.teams) & set(other.teams))
        out.append(f"programme {name} is in {setup.org} too" +
                   (f": shares the teams {', '.join(shared)} — a team's people decide for both" if shared else ""))
    return out


def windows_note() -> str:
    """On Windows, whether git checks the committed skill links out as symlinks."""
    if os.name != "nt":
        return ""
    got = subprocess.run(["git", "config", "--get", "core.symlinks"], capture_output=True, text=True).stdout.strip()
    if got == "true":
        return "Windows: git core.symlinks is on — the skill links work in your clones"
    return ("Windows: git core.symlinks is off — the skill links check out as text files: turn on Developer Mode, "
            "git config --global core.symlinks true, then clone again (docs/kickoff.md)")
