"""The kickoff: what a setup token may do in its org, and what the programmes of one org share. Run by the PM, or
an org owner on the programme's behalf, before any repo is set up (docs/kickoff.md)."""
from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from launchpad.github import get
from launchpad.github_client import GitHubError

# A classic token's scopes for every setup step: repos and rulesets, teams, workflows, the board.
CLASSIC_SCOPES = ("repo", "admin:org", "workflow", "project")
# A fine-grained token lists no permissions: each is read once to show it was granted (writes cannot be probed).
FINE_GRAINED_READS = (
    ("/orgs/{org}/teams", "Members (teams)"),
)
BOARD_QUERY = "query($o: String!) { organization(login: $o) { projectsV2(first: 1) { totalCount } } }"


def _refused(e: GitHubError, otherwise: str) -> str:
    """The org policy that refused the token (SSO, IP allow list, token rules), else `otherwise`."""
    return e.reason or otherwise


def check_token(gh: Any, org: str) -> tuple[str, list[str], list[str]]:
    """(the token's login, notes, problems). A problem means the token cannot set the org up."""
    notes: list[str] = []
    problems: list[str] = []
    try:
        login = gh.whoami()
    except GitHubError as e:
        return "", notes, [_refused(e, f"the token is not accepted by {gh.host} ({e.status}) — create a new one")]
    try:
        plan = ((gh.rest("GET", f"/orgs/{org}") or {}).get("plan") or {}).get("name")
    except GitHubError as e:
        return login, notes, [_refused(e, f"{org} is not an org on {gh.host} that {login} can see")]
    try:
        member = gh.rest("GET", f"/user/memberships/orgs/{org}")
    except GitHubError as e:
        return login, notes, [_refused(e, f"{login} is not a member of {org} — the org owner adds them, or sets the "
                                          f"org up")]
    if member.get("state") != "active":
        problems.append(f"{login}'s membership of {org} is {member.get('state')} — accept the invitation")
    if member.get("role") != "admin":
        notes.append(f"{login} is not an owner of {org}: the setup needs what the owner delegated (doctor checks "
                     f"each repo and team)")
    if plan == "free":
        notes.append(f"{org} is on GitHub Free: rulesets need public repos (or move the org to GitHub Team)")
    scopes = gh.token_scopes()
    if scopes is not None:
        missing = [s for s in CLASSIC_SCOPES if s not in scopes]
        if missing:
            problems.append(f"the classic token lacks {', '.join(missing)} — add {'it' if len(missing) == 1 else 'them'}"
                            f", or use a fine-grained token")
        return login, notes, problems
    notes.append("a fine-grained token: its write permissions show only when the setup uses them")
    for path, what in FINE_GRAINED_READS:
        try:
            gh.rest("GET", path.format(org=org), params={"per_page": 1})
        except GitHubError as e:
            problems.append(_refused(e, f"the token cannot read {what} in {org} — grant it on the token"))
    try:
        gh.graphql(BOARD_QUERY, {"o": org})
    except GitHubError as e:
        problems.append(_refused(e, f"the token cannot read Projects (the board) in {org} — grant it on the token"))
    return login, notes, problems


def actions_used(manifest: dict) -> set[str]:
    """The actions the manifest's workflows use (`owner/repo@ref`); local (`./`) and docker steps need no policy."""
    out: set[str] = set()
    for path, text in (manifest.get("files") or {}).items():
        if path.startswith(".github/workflows/") and isinstance(text, str):
            for m in re.finditer(r"^\s*(?:-\s*)?uses:\s*['\"]?([^\s'\"#]+)", text, re.M):
                if not m.group(1).startswith(("./", "docker://")):
                    out.add(m.group(1))
    return out


def _blocked(gh: Any, policy: dict, selected_path: str, used: set[str]) -> tuple[list[str], str]:
    """(the used actions an Actions policy blocks, a note when it cannot tell)."""
    allowed = policy.get("allowed_actions", "all")
    if allowed == "all":
        return [], ""
    if allowed == "local_only":
        return sorted(used), ""
    try:
        sel = gh.rest("GET", selected_path) or {}
    except GitHubError:
        return [], f"cannot read which actions it allows ({selected_path}) — check {', '.join(sorted(used))}"
    blocked = [a for a in sorted(used)
               if not (sel.get("github_owned_allowed") and a.split("/", 1)[0] in ("actions", "github"))
               and not any(fnmatch.fnmatchcase(a, pat) for pat in sel.get("patterns_allowed") or [])]
    if blocked and sel.get("verified_allowed"):
        return [], f"it allows verified creators' actions: check that {', '.join(blocked)} are, or allow them by name"
    return blocked, ""


def check_repos(gh: Any, org: str, login: str, repos: dict[str, dict], teams: list[str]) -> tuple[list[str], list[str]]:
    """(notes, problems) of what the setup needs of the token's user in each repo and team, and of the Actions
    policy (an enterprise's or the org's) against the actions each repo's workflows use. `repos`: name → manifest.
    A repo's own answers count, not the org role: a custom role or a team can grant what an owner has."""
    owner = (get(gh, f"/user/memberships/orgs/{org}") or {}).get("role") == "admin"
    notes: list[str] = []
    problems: list[str] = []
    org_policy: dict | None = None
    for name, manifest in repos.items():
        used = actions_used(manifest)
        got = get(gh, f"/repos/{org}/{name}")
        if got is None:
            if not owner:
                notes.append(f"{name} is not created yet: creating it needs the right to create repos in {org}, "
                             f"which the owner gives or delegates")
            if org_policy is None:
                try:
                    org_policy = gh.rest("GET", f"/orgs/{org}/actions/permissions") or {}
                except GitHubError as e:
                    org_policy = {"unreadable": _refused(e, f"cannot read {org}'s Actions policy")}
            if "unreadable" in org_policy:
                notes.append(f"{name}: {org_policy['unreadable']} — the owner allows {', '.join(sorted(used))} "
                             f"for it")
            elif org_policy.get("enabled_repositories") == "none":
                problems.append(f"{org} has Actions turned off — the policy checks of {name} cannot run: the owner "
                                f"turns them on")
            else:
                blocked, unsure = _blocked(gh, org_policy, f"/orgs/{org}/actions/permissions/selected-actions", used)
                problems += [f"{org}'s Actions policy blocks {a}, which {name}'s workflows use — the owner allows "
                             f"it" for a in blocked]
                if org_policy.get("enabled_repositories") == "selected":
                    notes.append(f"{org} runs Actions in selected repos only — the owner adds {name} once created")
                notes += [f"{name}: {unsure}"] if unsure else []
            continue
        if not (got.get("permissions") or {}).get("admin"):
            problems.append(f"{login} is not an admin of {name}: the setup sets its rulesets, labels and team access "
                            f"— the owner grants admin (a team, or a custom role)")
            continue
        try:
            policy = gh.rest("GET", f"/repos/{org}/{name}/actions/permissions") or {}
        except GitHubError as e:
            notes.append(f"{name}: {_refused(e, 'cannot read its Actions policy')}")
            continue
        if not policy.get("enabled", True):
            problems.append(f"Actions are off in {name} — its policy checks cannot run: turn them on (or the owner "
                            f"allows it)")
            continue
        blocked, unsure = _blocked(gh, policy, f"/repos/{org}/{name}/actions/permissions/selected-actions", used)
        problems += [f"the Actions policy of {name} blocks {a}, which its workflows use — the owner allows it"
                     for a in blocked]
        notes += [f"{name}: {unsure}"] if unsure else []
    if not owner:
        for team in teams:
            if get(gh, f"/orgs/{org}/teams/{team}") is None:
                notes.append(f"team {team} is not created yet: creating it needs that members may create teams in "
                             f"{org}, or the owner creates it")
                continue
            role = (get(gh, f"/orgs/{org}/teams/{team}/memberships/{login}") or {}).get("role")
            if role != "maintainer":
                notes.append(f"{login} is not a maintainer of team {team}: giving it repo access needs that, or a "
                             f"role that manages teams")
    return notes, problems


def org_workflow_permissions(gh: Any, org: str, repos: dict[str, dict]) -> list[str]:
    """Notes where the org's Actions workflow permissions differ from what the pins declare: apply sets each repo's
    own; the org's default for its other repos is the owner's. `repos`: name → manifest."""
    want = {k: v for m in repos.values() for k, v in m["github"]["workflow_permissions"].items()}
    if not want:
        return []
    try:
        have = gh.rest("GET", f"/orgs/{org}/actions/permissions/workflow") or {}
    except GitHubError as e:
        return [f"{_refused(e, f'cannot read the workflow permissions of {org}')} — apply sets each repo's own"]
    return [f"{org} sets {k} to {have.get(k)} for its repos; the pins declare {v}: apply sets it in each programme "
            f"repo, and the owner may set it for the org (Settings → Actions → General)"
            for k, v in want.items() if have.get(k) != v]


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
