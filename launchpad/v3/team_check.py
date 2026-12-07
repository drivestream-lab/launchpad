"""Reviewer teams must exist on GitHub, have members and write access (Mandate L1).

A blocking CODEOWNERS line whose team is missing, empty or cannot write to the
repo blocks every merge on that path, and GitHub ignores an unknown owner
silently. So launchpad refuses to write REVIEWERS / CODEOWNERS it cannot
satisfy, and `status` re-checks them, naming the exact fix.
"""

from __future__ import annotations

from typing import Any, Protocol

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
        return [f"team {org}/{team} does not exist — declare it under teams: in governance-<org>.yaml and run "
                f"launchpad init-client --meta --apply, or map the decider to an existing team in delivery_roles"]
    problems = []
    members = _get(client, f"/orgs/{org}/teams/{team}/members", params={"per_page": 1})
    if not members:
        problems.append(f"team {org}/{team} has no members — list them under teams.{team}.members in "
                        f"governance-<org>.yaml and run launchpad init-client --meta --apply")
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


def check_reviewer_teams(client: Rest, org: str, repo: str, entries: list[Any],
                         met_by: str = "code-owner-review") -> list[str]:
    """One line per problem with a blocking owner team, naming the path it blocks.

    `met_by` is the contract's github.reviewer_met_by for the programme's profile: under
    `decider-attestation` (mandate) a line is met by the decider's signed attestation, so
    the team must exist but need not have members or write access."""
    out: list[str] = []
    seen: dict[str, list[str]] = {}
    for e in entries:
        if getattr(e, "mode", "") != "blocking":
            continue
        owner = str(getattr(e, "owner", "")).lstrip("@")
        if "/" not in owner:
            out.append(f"{e.path}: owner @{owner} is not an @org/team")
            continue
        o, team = owner.split("/", 1)
        if team not in seen:
            probs = team_problems(client, o or org, repo, team)
            if met_by == "decider-attestation":
                probs = [p for p in probs if "does not exist" in p]
            seen[team] = probs
        out += [f"{p} (it reviews {e.path})" for p in seen[team]]
    return out


def check_decider_teams(client: Rest, org: str, repo: str, delivery_roles: dict[str, str],
                        deciders: list[str], met_by: str = "code-owner-review") -> list[str]:
    """Every decider in the contract is bound to a team that can sign — not only those with
    blocking REVIEWERS lines (an empty closure team would surface only at closure).

    Under `code-owner-review` (github) the signer's approval counts only from a member with write
    access; under `decider-attestation` (mandate) the team must exist."""
    out: list[str] = []
    seen: dict[str, list[str]] = {}
    for decider in deciders:
        team = str((delivery_roles or {}).get(decider) or "").strip()
        if not team:
            out.append(f"{decider}: no team in delivery_roles — add '{decider}: <team>' under delivery_roles "
                       f"in harness-<org>.yaml")
            continue
        if team not in seen:
            probs = team_problems(client, org, repo, team)
            if met_by == "decider-attestation":
                probs = [p for p in probs if "does not exist" in p]
            seen[team] = probs
        out += [f"{decider}: {p}" for p in seen[team]]
    return out


def codeowners_errors(client: Rest, org: str, repo: str, ref: str) -> list[str]:
    data = _get(client, f"/repos/{org}/{repo}/codeowners/errors", params={"ref": ref}) or {}
    return [f"CODEOWNERS line {x.get('line')}: {x.get('message') or x.get('kind')}"
            for x in data.get("errors") or []]
