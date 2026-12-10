"""GitHub REST + GraphQL helpers for init-client / forge operations.

Idempotent helpers used by GitHubForgeProvider.  Safe to re-run after partial failure.
"""

from __future__ import annotations

import sys
from typing import Any
from urllib.parse import quote

from launchpad.github_client import GitHubClient, GitHubError

def github_issue_state(derived: str) -> str:
    """A board ticket's derived state → GitHub `open` or `closed` (contract board.closed)."""
    from launchpad.v3.contract import load_lock
    closed = {s.lower() for s in load_lock()["board"]["closed"]}
    return "closed" if (derived or "").strip().lower() in closed else "open"


_STATUS_FIELD = """query($org:String!,$n:Int!){organization(login:$org){projectV2(number:$n){id
  fields(first:50){nodes{... on ProjectV2SingleSelectField{id name options{name}}}}}}}"""
_SET_OPTIONS = """mutation($f:ID!,$o:[ProjectV2SingleSelectFieldOptionInput!]!){
  updateProjectV2Field(input:{fieldId:$f,singleSelectOptions:$o}){projectV2Field{... on ProjectV2SingleSelectField{id}}}}"""


def _status_field(client: GitHubClient, org: str, number: int) -> dict[str, Any]:
    data = client.graphql(_STATUS_FIELD, {"org": org, "n": number}) or {}
    nodes = (((data.get("organization") or {}).get("projectV2") or {}).get("fields") or {}).get("nodes") or []
    status = next((f for f in nodes if f and f.get("name") == "Status"), None)
    if status is None:
        raise GitHubError(f"project {org}#{number} has no Status field")
    return status


def board_columns(client: GitHubClient, org: str, number: int) -> list[str]:
    """The Project's Status options, in order."""
    return [o["name"] for o in _status_field(client, org, number).get("options") or []]


def ensure_board_columns(client: GitHubClient, org: str, number: int, states: list[str], *, apply: bool = True) -> bool:
    """Make the Project's Status options the contract's board states, in order. True when changed (or, in a dry
    run, when it would change: the plan names the rename and writes nothing)."""
    status = _status_field(client, org, number)
    have = [o["name"] for o in status.get("options") or []]
    if have == list(states):
        print(f"  Board columns already match the contract: {', '.join(states)}")
        return False
    if not apply:
        print(f"  [dry-run] Board columns {have} → {list(states)} (contract board.states)")
        return True
    print(f"  Board columns {have} → {list(states)} (contract board.states)")
    client.graphql(_SET_OPTIONS, {"f": status["id"], "o": [
        {"name": s, "color": "GRAY", "description": ""} for s in states]})
    return True


_FIELDS = """query($org:String!,$n:Int!){organization(login:$org){projectV2(number:$n){id
  fields(first:50){nodes{... on ProjectV2FieldCommon{id name}}}}}}"""
_CREATE_FIELD = """mutation($p:ID!,$name:String!,$type:ProjectV2CustomFieldType!,$o:[ProjectV2SingleSelectFieldOptionInput!]){
  createProjectV2Field(input:{projectId:$p,dataType:$type,name:$name,singleSelectOptions:$o}){projectV2Field{
  ... on ProjectV2FieldCommon{id}}}}"""


def board_field_plan(lock: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The board fields the contract declares (board.fields), with single-select options resolved:
    {name: {type: TEXT | SINGLE_SELECT, options: [...]}} — never a lane name written into launchpad."""
    out: dict[str, dict[str, Any]] = {}
    for name, spec in ((lock.get("board") or {}).get("fields") or {}).items():
        kind = str(spec.get("type") or "text").lower()
        opts = list((lock.get(spec["options_from"]) or {}).keys()) if spec.get("options_from") else []
        out[name] = {"type": "SINGLE_SELECT" if kind == "single_select" else "TEXT", "options": opts}
    return out


def ensure_board_fields(client: GitHubClient, org: str, number: int, lock: dict[str, Any], *,
                        apply: bool = True) -> list[str]:
    """Create the board fields the contract declares that the Project lacks. Returns the names created (or, in a
    dry run, that would be). Existing fields are left alone; /sync-board fills them."""
    data = client.graphql(_FIELDS, {"org": org, "n": number}) or {}
    project = ((data.get("organization") or {}).get("projectV2") or {})
    have = {f.get("name") for f in (project.get("fields") or {}).get("nodes") or [] if f}
    todo = {n: s for n, s in board_field_plan(lock).items() if n not in have}
    for name, spec in todo.items():
        print(f"  {'[dry-run] ' if not apply else ''}Board field {name} ({spec['type'].lower()}) "
              f"{'would be ' if not apply else ''}created (contract board.fields)")
        if apply:
            client.graphql(_CREATE_FIELD, {"p": project.get("id"), "name": name, "type": spec["type"],
                                           "o": [{"name": o, "color": "GRAY", "description": ""}
                                                 for o in spec["options"]] or None})
    return list(todo)


# ── Existence probes ──────────────────────────────────────────────────────────


def team_exists(client: GitHubClient, org: str, slug: str) -> bool:
    try:
        client.rest("GET", f"/orgs/{org}/teams/{slug}")
        return True
    except GitHubError:
        return False


def repo_access_state(client: GitHubClient, org: str, repo: str) -> str:
    """Return exists | missing | forbidden."""
    try:
        client.rest("GET", f"/repos/{org}/{repo}")
        return "exists"
    except GitHubError as exc:
        if exc.status == 404:
            return "missing"
        if exc.status == 403:
            return "forbidden"
        raise


def repo_exists(client: GitHubClient, org: str, repo: str) -> bool:
    return repo_access_state(client, org, repo) == "exists"


# ── Teams ─────────────────────────────────────────────────────────────────────


def ensure_team(
    client: GitHubClient,
    org: str,
    name: str,
    *,
    description: str = "",
    privacy: str = "closed",
) -> None:
    if team_exists(client, org, name):
        print(f"  Team exists: {org}/{name}")
        return
    print(f"  Creating team: {org}/{name}")
    client.rest(
        "POST",
        f"/orgs/{org}/teams",
        json_body={
            "name": name,
            "description": description,
            "privacy": privacy,
        },
    )
    print(f"  ✔  team created: {org}/{name}")


# ── Repos ─────────────────────────────────────────────────────────────────────


def ensure_repo(
    client: GitHubClient,
    org: str,
    name: str,
    *,
    description: str = "",
    private: bool = True,
) -> None:
    state = repo_access_state(client, org, name)
    if state == "exists":
        print(f"  Repo exists: {org}/{name}")
        return
    if state == "forbidden":
        raise RuntimeError(
            f"PAT cannot access {org}/{name} (403). "
            "Ensure your fine-grained PAT has access to this org's repositories."
        )
    print(f"  Creating repo: {org}/{name}")
    client.rest(
        "POST",
        f"/orgs/{org}/repos",
        json_body={
            "name": name,
            "private": private,
            "description": description or name,
            "auto_init": True,
        },
    )
    print(f"  ✔  repo created: {org}/{name}")


def ensure_team_member(client: GitHubClient, org: str, team_slug: str, login: str) -> None:
    """Add a person to a team (idempotent: an existing membership is kept)."""
    print(f"  Team member {login} → {org}/{team_slug}")
    client.rest("PUT", f"/orgs/{org}/teams/{team_slug}/memberships/{login}", json_body={"role": "member"})


def add_team_to_repo(
    client: GitHubClient,
    org: str,
    repo: str,
    team_slug: str,
    *,
    permission: str = "push",
) -> None:
    print(f"  Grant team {team_slug} ({permission}) → {org}/{repo}")
    client.rest(
        "PUT",
        f"/orgs/{org}/teams/{team_slug}/repos/{org}/{repo}",
        json_body={"permission": permission},
    )


def team_repo_permission(
    client: GitHubClient,
    org: str,
    repo: str,
    team_slug: str,
) -> str | None:
    """The team's role on the repo (`read`, `triage`, `write`, `maintain`, `admin`), or None without access.

    Read from the team's repository listing: the single-repo endpoint answers 204 with no body."""
    page = 1
    while True:
        try:
            repos = client.rest("GET", f"/orgs/{org}/teams/{team_slug}/repos",
                                params={"per_page": 100, "page": page}) or []
        except GitHubError as exc:
            if exc.status == 404:
                return None
            raise
        hit = next((r for r in repos if r.get("name") == repo), None)
        if hit is not None:
            if hit.get("role_name"):
                return str(hit["role_name"])
            perms = hit.get("permissions") or {}
            names = {"admin": "admin", "maintain": "maintain", "push": "write", "triage": "triage", "pull": "read"}
            return next((names[k] for k in names if perms.get(k)), "read")
        if len(repos) < 100:
            return None
        page += 1


# ── Delivery labels ───────────────────────────────────────────────────────────


def get_label(
    client: GitHubClient,
    org: str,
    repo: str,
    name: str,
) -> dict[str, Any] | None:
    """Return one label or None when it does not exist."""
    try:
        return client.rest(
            "GET",
            f"/repos/{org}/{repo}/labels/{quote(name, safe='')}",
        )
    except GitHubError as exc:
        if exc.status == 404:
            return None
        raise


def ensure_label(
    client: GitHubClient,
    org: str,
    repo: str,
    name: str,
    *,
    color: str,
    description: str = "",
) -> None:
    """Create or reconcile one repository label."""
    path = f"/repos/{org}/{repo}/labels/{quote(name, safe='')}"
    desired_color = color.lstrip("#").upper()
    current = get_label(client, org, repo, name)
    if current is None:
        print(f"  Creating label: {org}/{repo}#{name}")
        client.rest(
            "POST",
            f"/repos/{org}/{repo}/labels",
            json_body={
                "name": name,
                "color": desired_color,
                "description": description,
            },
        )
        print(f"  ✔  label created: {name}")
        return

    current_color = str(current.get("color") or "").upper()
    current_description = str(current.get("description") or "")
    if current_color == desired_color and current_description == description:
        print(f"  Label OK: {name}")
        return
    print(f"  Updating label: {org}/{repo}#{name}")
    client.rest(
        "PATCH",
        path,
        json_body={
            "new_name": name,
            "color": desired_color,
            "description": description,
        },
    )
    print(f"  ✔  label updated: {name}")


# ── Branch protection ─────────────────────────────────────────────────────────


def branch_exists(client: GitHubClient, org: str, repo: str, branch: str) -> bool:
    try:
        client.rest("GET", f"/repos/{org}/{repo}/branches/{branch}")
        return True
    except GitHubError as exc:
        if exc.status == 404:
            return False
        raise


def ensure_branch(
    client: GitHubClient,
    org: str,
    repo: str,
    branch: str,
    *,
    from_branch: str,
) -> None:
    """Create branch from from_branch if absent. Idempotent."""
    if not repo_exists(client, org, repo):
        print(f"  WARN: cannot create branch — repo missing: {org}/{repo}")
        return
    if branch_exists(client, org, repo, branch):
        print(f"  Branch exists: {org}/{repo}@{branch}")
        return
    if not branch_exists(client, org, repo, from_branch):
        print(
            f"  WARN: cannot create {branch!r} — source branch {from_branch!r} "
            f"not found on {org}/{repo}",
            file=sys.stderr,
        )
        return
    ref = client.rest("GET", f"/repos/{org}/{repo}/git/ref/heads/{from_branch}")
    sha = str((ref.get("object") or {}).get("sha") or "")
    if not sha:
        print(f"  WARN: cannot resolve SHA for {org}/{repo}@{from_branch}", file=sys.stderr)
        return
    print(f"  Creating branch: {org}/{repo}@{branch} from {from_branch}")
    client.rest(
        "POST",
        f"/repos/{org}/{repo}/git/refs",
        json_body={"ref": f"refs/heads/{branch}", "sha": sha},
    )
    print(f"  ✔  branch created: {org}/{repo}@{branch}")


def set_default_branch(client: GitHubClient, org: str, repo: str, branch: str) -> None:
    """Set the default branch, creating it from the current default (or ``main``/``master``) when needed.

    Org repos created with ``auto_init: true`` start on ``main``; launchpad makes the
    integration branch the default, so seed it from an existing tip first, then flip.
    """
    if not repo_exists(client, org, repo):
        print(f"  WARN: cannot set default branch — repo missing: {org}/{repo}")
        return
    data = client.rest("GET", f"/repos/{org}/{repo}")
    current = str(data.get("default_branch") or "")
    if current == branch and branch_exists(client, org, repo, branch):
        print(f"  Default branch OK: {org}/{repo}@{branch}")
        return

    if not branch_exists(client, org, repo, branch):
        source = None
        for candidate in (current, "main", "master"):
            if candidate and candidate != branch and branch_exists(client, org, repo, candidate):
                source = candidate
                break
        if source is None:
            print(
                f"  ERROR: cannot set default branch {branch!r} on {org}/{repo} — "
                f"no seed branch (main/master/{current or '∅'}) exists yet",
                file=sys.stderr,
            )
            raise GitHubError(
                f"PATCH /repos/{org}/{repo} aborted: branch {branch!r} missing "
                "and no auto_init tip to fork from",
                status=422,
            )
        ensure_branch(client, org, repo, branch, from_branch=source)

    if current == branch:
        print(f"  Default branch OK: {org}/{repo}@{branch}")
        return
    print(f"  Setting default branch: {org}/{repo} → {branch}")
    client.rest(
        "PATCH",
        f"/repos/{org}/{repo}",
        json_body={"default_branch": branch},
    )
    print(f"  ✔  default branch set: {org}/{repo}@{branch}")


def update_branch_protection(
    client: GitHubClient,
    org: str,
    repo: str,
    branch: str,
    *,
    required_approvals: int = 1,
    dismiss_stale: bool = True,
) -> None:
    if not repo_exists(client, org, repo):
        print(f"  WARN: cannot protect branch — repo missing: {org}/{repo}")
        return
    print(f"  Branch protection: {org}/{repo}@{branch} (reviews={required_approvals})")
    payload: dict[str, Any] = {
        # GitHub requires this key even when no status checks are enforced.
        "required_status_checks": None,
        "required_pull_request_reviews": {
            "dismiss_stale_reviews": dismiss_stale,
            "required_approving_review_count": max(0, required_approvals),
        },
        "enforce_admins": False,
        "required_linear_history": False,
        "allow_force_pushes": False,
        "allow_deletions": False,
        "restrictions": None,
    }
    try:
        client.rest(
            "PUT",
            f"/repos/{org}/{repo}/branches/{branch}/protection",
            json_body=payload,
        )
        print(f"  ✔  branch protection enabled: {org}/{repo}@{branch}")
    except GitHubError as exc:
        if exc.status == 404:
            print(f"  WARN: branch protection skipped (404): branch {branch!r} not found")
            return
        detail = (exc.body or str(exc))[:300]
        print(f"  WARN: branch protection failed ({exc.status}): {detail}")
        if exc.status == 403:
            print(f"  WARN: {GITHUB_FREE_RULES_HINT}")
        return


# ── GitHub Projects v2 ───────────────────────────────────────────────────────


def _org_node_id(client: GitHubClient, org: str) -> str:
    data = client.graphql(
        """
        query($login: String!) {
          organization(login: $login) { id }
        }
        """,
        {"login": org},
    )
    node_id = data.get("organization", {}).get("id")
    if not node_id:
        raise GitHubError(f"organization not found: {org}")
    return str(node_id)


def _project_number_by_title(client: GitHubClient, org: str, title: str) -> int | None:
    data = client.graphql(
        """
        query($login: String!, $title: String!) {
          organization(login: $login) {
            projectsV2(first: 50, query: $title) {
              nodes { number title }
            }
          }
        }
        """,
        {"login": org, "title": title},
    )
    for node in data.get("organization", {}).get("projectsV2", {}).get("nodes") or []:
        if node.get("title") == title:
            return int(node["number"])
    return None


def _project_meta(client: GitHubClient, org: str, number: int) -> dict[str, Any]:
    data = client.graphql(
        """
        query($login: String!, $number: Int!) {
          organization(login: $login) {
            projectV2(number: $number) { id title url }
          }
        }
        """,
        {"login": org, "number": number},
    )
    proj = data.get("organization", {}).get("projectV2")
    if not proj:
        raise GitHubError(f"project #{number} not found in {org}")
    return proj


def _repo_node_id(client: GitHubClient, org: str, repo: str) -> str:
    data = client.graphql(
        """
        query($owner: String!, $name: String!) {
          repository(owner: $owner, name: $name) { id }
        }
        """,
        {"owner": org, "name": repo},
    )
    node_id = (data.get("repository") or {}).get("id")
    if not node_id:
        raise GitHubError(f"repository not found: {org}/{repo}")
    return str(node_id)


def ensure_org_project(client: GitHubClient, org: str, name: str) -> str:
    """Ensure an org-level Projects v2 board exists.  Returns the project node ID."""
    number = _project_number_by_title(client, org, name)
    if number is None:
        print(f"  Creating project board: {org} / {name!r}")
        org_id = _org_node_id(client, org)
        data = client.graphql(
            """
            mutation($ownerId: ID!, $title: String!) {
              createProjectV2(input: {ownerId: $ownerId, title: $title}) {
                projectV2 { number }
              }
            }
            """,
            {"ownerId": org_id, "title": name},
        )
        number = int(data["createProjectV2"]["projectV2"]["number"])
        print(f"  ✔  project board created: {org} / {name!r} (#{number})")
    else:
        print(f"  Project board exists: {org} / {name!r} (#{number})")

    meta = _project_meta(client, org, number)
    return str(meta["id"])


def link_repo_to_project(
    client: GitHubClient,
    org: str,
    repo: str,
    project_id: str,
) -> None:
    if not repo_exists(client, org, repo):
        print(f"  WARN: cannot link project — repo missing: {org}/{repo}")
        return
    print(f"  Linking {org}/{repo} → project")
    repo_id = _repo_node_id(client, org, repo)
    try:
        client.graphql(
            """
            mutation($projectId: ID!, $repositoryId: ID!) {
              linkProjectV2ToRepository(input: {
                projectId: $projectId
                repositoryId: $repositoryId
              }) {
                repository { name }
              }
            }
            """,
            {"projectId": project_id, "repositoryId": repo_id},
        )
        print(f"  ✔  linked {org}/{repo} → project")
    except GitHubError as exc:
        if "already" in str(exc.body).lower():
            print("  (already linked)")
        else:
            raise


GITHUB_FREE_RULES_HINT = (
    "Private repos on GitHub Free cannot use classic branch protection or "
    "repository rulesets. Make the repo public, or upgrade the org to GitHub Team."
)

GITHUB_DEFAULT_LABELS = frozenset(
    {
        "bug",
        "documentation",
        "duplicate",
        "enhancement",
        "good first issue",
        "help wanted",
        "invalid",
        "question",
        "wontfix",
    }
)


def list_labels(client: GitHubClient, org: str, repo: str) -> list[str]:
    return list(repo_labels(client, org, repo))


def repo_labels(client: GitHubClient, org: str, repo: str) -> dict[str, dict[str, Any]]:
    """Every label on the repo by name, read in pages of 100 (one read instead of one per label)."""
    names: dict[str, dict[str, Any]] = {}
    page = 1
    while True:
        payload = client.rest(
            "GET",
            f"/repos/{org}/{repo}/labels",
            params={"per_page": 100, "page": page},
        )
        if not isinstance(payload, list) or not payload:
            break
        for item in payload:
            if isinstance(item, dict) and item.get("name"):
                names[str(item["name"])] = item
        if len(payload) < 100:
            break
        page += 1
    return names


def ensure_merge_commit_only(client: GitHubClient, org: str, repo: str, *,
                             delete_branch_on_merge: bool = False) -> None:
    """Merge commits only; delete the head branch on merge when the contract says so (branches.delete_on_merge)."""
    print(f"  Merge method: {org}/{repo} merge-commit-only")
    body = {"allow_merge_commit": True, "allow_squash_merge": False, "allow_rebase_merge": False}
    if delete_branch_on_merge:
        body["delete_branch_on_merge"] = True
    client.rest("PATCH", f"/repos/{org}/{repo}", json_body=body)
    print(f"  ✔  merge-commit-only{' + delete branch on merge' if delete_branch_on_merge else ''}: {org}/{repo}")


def ensure_ruleset(
    client: GitHubClient,
    org: str,
    repo: str,
    body: dict[str, Any],
) -> None:
    name = str(body.get("name") or "").strip()
    if not name:
        raise GitHubError("ruleset body missing name")
    existing_id = None
    try:
        listed = client.rest("GET", f"/repos/{org}/{repo}/rulesets")
    except GitHubError as exc:
        if exc.status == 403:
            print(f"  ✗  ruleset 403 for {org}/{repo}: {GITHUB_FREE_RULES_HINT}")
            raise
        raise
    if isinstance(listed, list):
        for item in listed:
            if isinstance(item, dict) and str(item.get("name") or "") == name:
                existing_id = item.get("id")
                break
    try:
        if existing_id is None:
            print(f"  Creating ruleset: {org}/{repo} {name!r}")
            created = client.rest(
                "POST",
                f"/repos/{org}/{repo}/rulesets",
                json_body=body,
            )
            print(f"  ✔  ruleset created: {name} (id={created.get('id') if isinstance(created, dict) else ''})")
        else:
            print(f"  Updating ruleset: {org}/{repo} {name!r} (id={existing_id})")
            client.rest(
                "PUT",
                f"/repos/{org}/{repo}/rulesets/{existing_id}",
                json_body=body,
            )
            print(f"  ✔  ruleset updated: {name}")
    except GitHubError as exc:
        if exc.status == 403:
            print(f"  ✗  ruleset 403 for {org}/{repo}: {GITHUB_FREE_RULES_HINT}")
        raise
