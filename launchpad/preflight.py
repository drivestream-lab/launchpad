"""Preflight: what a programme's GitHub needs before launchpad touches it (gate F27, F28).

- The token's scopes: launchpad creates teams (admin:org), repos and branches
  (repo), workflow files (workflow) and the board (project).
- The org's plan vs repo visibility: GitHub Free cannot enforce branch rulesets
  on private repos, so the contract's rulesets would silently not exist.
"""

from __future__ import annotations

from typing import Any

REQUIRED_SCOPES = ("repo", "admin:org", "workflow", "project")
_IMPLIED = {"admin:org": {"admin:org"}, "project": {"project"}, "repo": {"repo"}, "workflow": {"workflow"}}


def token_scope_problems(client: Any, env_file: str = "") -> list[str]:
    """Missing classic-token scopes, with the fix; [] for a fine-grained token (no scope header). launchpad reads
    GITHUB_TOKEN from the client's env file (env.d/<client>.env), never from gh auth, so the fix is a PAT there."""
    scopes = client.token_scopes()
    if scopes is None:
        return []
    missing = [s for s in REQUIRED_SCOPES if not (_IMPLIED[s] & scopes)]
    if not missing:
        return []
    where = env_file or "~/.config/launchpad/env.d/<client>.env"
    return [f"the GitHub token lacks scope(s) {', '.join(missing)} — put a PAT with {', '.join(REQUIRED_SCOPES)} "
            f"(or a fine-grained token with the permissions in docs/bootstrap.md §1) as GITHUB_TOKEN in {where}: "
            f"launchpad reads that file, not gh auth"]


def visibility_problems(client: Any, org: str, repos: dict[str, str]) -> list[str]:
    """Private repos in an org whose plan cannot enforce rulesets on them."""
    plan = str(((client.rest("GET", f"/orgs/{org}") or {}).get("plan") or {}).get("name") or "").lower()
    if plan not in ("free", ""):
        return []
    private = sorted(r for r, v in repos.items() if v != "public")
    if not private:
        return []
    return [f"{org} is on GitHub Free, which does not enforce rulesets on private repos ({', '.join(private)}), "
            f"so every gate there would be advisory — set visibility: public for them in governance-{org}.yaml "
            f"(an existing repo: gh repo edit {org}/{private[0]} --visibility public "
            f"--accept-visibility-change-consequences), or upgrade {org} to GitHub Team"]
