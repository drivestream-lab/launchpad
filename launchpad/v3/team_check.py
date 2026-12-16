"""Code-owner and decider teams must exist on GitHub, have members (added there by hand) and write access.

A code-owner team that is missing, empty or cannot write to the repo can never
approve its paths at the code-owner task gate level, and GitHub ignores an
unknown owner silently. So launchpad refuses to write a CODEOWNERS it cannot
satisfy, and `status` re-checks it, naming the exact fix.
"""

from __future__ import annotations

from typing import Any, Iterable, Protocol

WRITE_ROLES = {"push", "maintain", "admin", "write"}


class Rest(Protocol):
    def rest(self, method: str, path: str, **kwargs: Any) -> Any: ...


def _get(client: Rest, path: str, **kwargs: Any) -> Any | None:
    try:
        return client.rest("GET", path, **kwargs)
    except Exception:  # noqa: BLE001 — any GitHub error means "not there / no access"
        return None


def team_problems(client: Rest, org: str, repo: str, team: str) -> list[str]:
    """What stops `@org/team` from reviewing `org/repo` (empty list: nothing)."""
    if _get(client, f"/orgs/{org}/teams/{team}") is None:
        return [f"team {org}/{team} does not exist — declare it under teams: in governance-{org}.yaml and run "
                f"launchpad init-client --meta --apply, or map the decider to an existing team in delivery_roles"]
    problems = []
    members = _get(client, f"/orgs/{org}/teams/{team}/members", params={"per_page": 1})
    if not members:
        problems.append(f"team {org}/{team} has no members — add at least one person to {org}/{team} in GitHub "
                        f"(Organization → Teams); people are added there by hand")
    access = None
    page = 1
    while access is None:
        repos = _get(client, f"/orgs/{org}/teams/{team}/repos", params={"per_page": 100, "page": page}) or []
        access = next((r for r in repos if r.get("name") == repo), None)
        if len(repos) < 100:
            break
        page += 1
    perms = (access or {}).get("permissions") or {}
    role = str((access or {}).get("role_name") or "")
    if not access or not (role in WRITE_ROLES or any(perms.get(k) for k in ("push", "maintain", "admin"))):
        problems.append(f"team {org}/{team} cannot write to {org}/{repo} — run: gh api -X PUT "
                        f"orgs/{org}/teams/{team}/repos/{org}/{repo} -f permission=push")
    return problems


def check_code_owner_teams(client: Rest, org: str, repo: str, entries: list[Any]) -> list[str]:
    """One line per problem with an owner team, naming the path it owns."""
    out: list[str] = []
    seen: dict[str, list[str]] = {}
    for e in entries:
        owner = str(getattr(e, "owner", "")).lstrip("@")
        if "/" not in owner:
            out.append(f"{e.path}: owner @{owner} is not an @org/team")
            continue
        o, team = owner.split("/", 1)
        if team not in seen:
            seen[team] = team_problems(client, o or org, repo, team)
        out += [f"{p} (it owns {e.path})" for p in seen[team]]
    return out


def agents_in_team(client: Rest, org: str, team: str, agents: Iterable[str]) -> list[str]:
    """The agent logins that are members of the team (agents never sign gates, so never sit in a decider team)."""
    listed = {a.lower() for a in agents}
    if not listed:
        return []
    found, page = [], 1
    while True:
        rows = _get(client, f"/orgs/{org}/teams/{team}/members", params={"per_page": 100, "page": page}) or []
        found += [r["login"] for r in rows if str(r.get("login") or "").lower() in listed]
        if len(rows) < 100:
            return found
        page += 1


def check_decider_teams(client: Rest, org: str, repo: str, delivery_roles: dict[str, str],
                        deciders: list[str], agents: Iterable[str] = ()) -> list[str]:
    """Every decider in the contract is bound to a team that can sign — not only the code owners
    (an empty closure team would surface only at closure). policy-gate
    counts an approval only from a member of the decider's team, so the team needs members and
    write access, and no agent among them."""
    out: list[str] = []
    seen: dict[str, list[str]] = {}
    for decider in deciders:
        team = str((delivery_roles or {}).get(decider) or "").strip()
        if not team:
            out.append(f"{decider}: no team in delivery_roles — add '{decider}: <team>' under delivery_roles "
                       f"in harness-{org}.yaml")
            continue
        if team not in seen:
            seen[team] = team_problems(client, org, repo, team) + [
                f"agent {login} is a member of {org}/{team} — remove it from the team in GitHub; agents never "
                f"sign gates" for login in agents_in_team(client, org, team, agents)]
        out += [f"{decider}: {p}" for p in seen[team]]
    return out


def codeowners_errors(client: Rest, org: str, repo: str, ref: str) -> list[str]:
    data = _get(client, f"/repos/{org}/{repo}/codeowners/errors", params={"ref": ref}) or {}
    return [f"CODEOWNERS line {x.get('line')}: {x.get('message') or x.get('kind')}"
            for x in data.get("errors") or []]
