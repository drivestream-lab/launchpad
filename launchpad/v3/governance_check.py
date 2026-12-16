"""Whether GitHub matches the setup the governance file declares (mixed teams).

`github_problems` checks GitHub against it, each problem with the command
that fixes it: private repos on a free-plan org (rulesets would not be
enforced, so every gate would be advisory), secret teams (the contract wants
visible teams), and agent identities that do not exist, hold admin, or can
bypass the rulesets (the contract forbids both), and app agents that are not
installed or lack the permissions their autonomy needs.
"""

from __future__ import annotations

from typing import Any, Protocol
from urllib.parse import quote


class Rest(Protocol):
    def rest(self, method: str, path: str, **kwargs: Any) -> Any: ...


def _get(client: Rest, path: str, **kwargs: Any) -> Any | None:
    try:
        return client.rest("GET", path, **kwargs)
    except Exception:  # noqa: BLE001 — any GitHub error means "not there / no access"
        return None


# GitHub App permissions an agent needs to review, attest (comments, reviews) and set labels (verify, accept)
APP_PERMISSIONS = ("pull_requests", "issues")


def gate_applies(gate_role: str, repo_role: str) -> bool:
    """A gate's repo_role (meta / service = any app repo / any) against a repo's role."""
    return gate_role == "any" or gate_role == repo_role or (gate_role == "service" and repo_role != "meta")



def _all_values(gov: Any, lock: dict[str, Any]) -> set[str]:
    acts = (lock.get("autonomy") or {}).get("acts") or []
    kinds = ["*", *(lock.get("kinds") or [])]
    gates = ["*", *(lock.get("gates") or {})]
    return {gov.autonomy_for(a, k, g) for a in acts for k in kinds for g in gates}


def merge_settings_problems(info: dict[str, Any], lock: dict[str, Any], fix: str) -> list[tuple[str, str]]:
    """(problem, fix) for the repo's merge settings (GET /repos/{org}/{repo}) against what apply-rulesets sets:
    merge commits only, and the head branch deleted on merge when the contract says so (branches.delete_on_merge;
    GitHub's setting is repo-wide). A head branch left behind collides with the next pull request from the same
    branch name, e.g. a `/sign-gate --repair` pull request, which reuses the gate's branch."""
    out: list[tuple[str, str]] = []
    others = [m for m in ("squash", "rebase") if info.get(f"allow_{m}_merge")]
    if not info.get("allow_merge_commit", True) or others:
        out.append((f"merge methods allow {', '.join(others) or 'no merge commit'}; the contract merges with merge "
                    f"commits only — {fix}", fix))
    kinds = list((lock.get("branches") or {}).get("delete_on_merge") or [])
    if kinds and info.get("delete_branch_on_merge") is False:
        out.append((f"head branches are not deleted on merge (the contract deletes {', '.join(kinds)} branches; a "
                    f"leftover branch collides with the next pull request from it) — {fix}", fix))
    return out


def github_problems(client: Rest, gov: Any, repo: str, lock: dict[str, Any]) -> list[tuple[str, str]]:
    """(problem, fix) for what GitHub does not match in the governance file."""
    from launchpad.preflight import visibility_problems
    org = gov.org
    out: list[tuple[str, str]] = []
    for prob in visibility_problems(client, org, {r: e.visibility for r, e in gov.repos.items()}):
        out.append((prob, prob.split(" — ", 1)[1]))
    from launchpad.schema.governance import team_privacy
    privacy = team_privacy(lock)
    for team in gov.team_names:
        info = _get(client, f"/orgs/{org}/teams/{team}")
        if info and str(info.get("privacy") or privacy) != privacy:
            fix = f"gh api -X PATCH orgs/{org}/teams/{team} -f privacy={privacy}"
            out.append((f"team {org}/{team} is {info.get('privacy')}; the contract wants every team visible "
                        f"(stops mention its handle) — run: {fix}", fix))
    forbidden = set((lock.get("agents") or {}).get("forbidden_rights") or [])
    rulesets = _get(client, f"/repos/{org}/{repo}/rulesets") or []
    bypass_apps: set[int] = set()
    for rs in rulesets if isinstance(rulesets, list) else []:
        full = _get(client, f"/repos/{org}/{repo}/rulesets/{rs.get('id')}") or {}
        bypass_apps |= {int(a.get("actor_id") or 0) for a in full.get("bypass_actors") or []
                        if a.get("actor_type") == "Integration"}
    bypass_teams = [b["actor"] for b in gov.bypass if b["type"] == "team"]
    agents_act = "agent" in _all_values(gov, lock)
    installs = None
    for agent in gov.agents:
        login = agent["login"]
        user = _get(client, f"/users/{quote(login)}")
        if not user:
            fix = (f"install the GitHub App {login.removesuffix('[bot]')} on {org}" if agent["type"] == "app"
                   else f"create the machine user {login} and invite it to {org}")
            out.append((f"agent {login} does not exist on GitHub — {fix}, or fix its login under agents: in "
                        f"governance-{org}.yaml", fix))
            continue
        if agent["type"] == "app" and agents_act:
            if installs is None:
                listed = _get(client, f"/orgs/{org}/installations", params={"per_page": 100}) or {}
                installs = {i.get("app_slug"): i for i in listed.get("installations") or []}
            slug = login.removesuffix("[bot]")
            inst = installs.get(slug)
            if inst is None:
                fix = f"install the GitHub App {slug} on {org} (Settings → GitHub Apps)"
                out.append((f"agent {login} is not installed on {org} — {fix}", fix))
            else:
                lacking = [p for p in APP_PERMISSIONS if (inst.get("permissions") or {}).get(p) != "write"]
                if lacking:
                    fix = f"grant the App {slug} {', '.join(p + ': write' for p in lacking)} and accept it on {org}"
                    out.append((f"agent {login} cannot act as autonomy allows (it lacks "
                                f"{', '.join(lacking)} write) — {fix}", fix))
        if "admin" in forbidden:
            member = _get(client, f"/orgs/{org}/memberships/{quote(login)}") or {}
            if member.get("role") == "admin":
                fix = f"gh api -X PUT orgs/{org}/memberships/{login} -f role=member"
                out.append((f"agent {login} is an owner of {org}; agents never hold admin — run: {fix}", fix))
            perm = _get(client, f"/repos/{org}/{repo}/collaborators/{quote(login)}/permission") or {}
            if perm.get("permission") == "admin" and member.get("role") != "admin":
                fix = f"gh api -X PUT repos/{org}/{repo}/collaborators/{login} -f permission=push"
                out.append((f"agent {login} has admin on {org}/{repo}; agents never hold admin — run: {fix}", fix))
        if "bypass" in forbidden:
            if agent["type"] == "app":
                app = _get(client, f"/apps/{login.removesuffix('[bot]')}") or {}
                if app.get("id") and int(app["id"]) in bypass_apps:
                    fix = f"launchpad apply-rulesets --repo {repo} --apply"
                    out.append((f"agent {login} is a bypass actor on {org}/{repo}; agents never bypass the "
                                f"rulesets — remove it from bypass: in governance-{org}.yaml, then: {fix}", fix))
            for team in bypass_teams:
                if (_get(client, f"/orgs/{org}/teams/{team}/memberships/{quote(login)}") or {}).get("state") == "active":
                    fix = f"gh api -X DELETE orgs/{org}/teams/{team}/memberships/{login}"
                    out.append((f"agent {login} is in {team}, a bypass team; agents never bypass the rulesets "
                                f"— run: {fix}", fix))
    return out
