"""The GitHub adapter: makes a repo's forge state what its manifest declares. Each `sync_*` compares desired with
live and returns one line per difference; with `apply` it also makes the change. `status` runs them without
`apply`, so drift and apply are one comparison. The only translation here is GitHub's ids for the manifest's
symbolic names (a team or App slug, a repository role); no rule is decided here."""
from __future__ import annotations

from typing import Any, Callable

from launchpad.github_client import GitHubError

REPOSITORY_ROLE_IDS = {"maintain": 2, "write": 4, "admin": 5}
ACTOR_TYPES = {"org-admin": "OrganizationAdmin", "team": "Team", "integration": "Integration",
               "repository-role": "RepositoryRole"}
# Without it GitHub answers a team's repo access with 204 and no permissions.
REPOSITORY_MEDIA_TYPE = {"Accept": "application/vnd.github.v3.repository+json"}
FREE_PLAN_HINT = "private repos on GitHub Free take no rulesets: make the repo public, or move the org to GitHub Team"


class ForgeError(RuntimeError):
    pass


def get(gh: Any, path: str, headers: dict[str, str] | None = None, **params: Any) -> Any:
    try:
        return gh.rest("GET", path, params=params or None, headers=headers)
    except GitHubError as e:
        if e.status == 404:
            return None
        raise


def pages(gh: Any, path: str, **params: Any) -> list[Any]:
    """Every item of a paged list (none when the path is not there)."""
    out: list[Any] = []
    for page in range(1, 1000):
        got = get(gh, path, per_page=100, page=page, **params) or []
        out += got
        if len(got) < 100:
            return out
    return out


def do(apply: bool, line: str, act: Callable[[], Any], out: list[str]) -> None:
    out.append(line)
    if apply:
        act()


# ── repo, teams, branches ────────────────────────────────────────────────────


def sync_repo(gh: Any, org: str, repo: str, visibility: str, template: str, apply: bool) -> list[str]:
    """The repo exists with its visibility and its issues on (the board's tickets live there); a new one starts
    from its stack's template, else empty (its content is its first commit, so every branch descends from it)."""
    out: list[str] = []
    got = get(gh, f"/repos/{org}/{repo}")
    if got is None:
        if template:
            owner, name = template.split("/", 1)
            body = {"owner": org, "name": repo, "private": visibility != "public"}
            do(apply, f"repo {org}/{repo}: missing (create from template {template})",
                lambda: gh.rest("POST", f"/repos/{owner}/{name}/generate", json_body=body), out)
        else:
            body = {"name": repo, "visibility": visibility, "auto_init": False}
            do(apply, f"repo {org}/{repo}: missing (create)", lambda: gh.rest("POST", f"/orgs/{org}/repos", json_body=body), out)
    elif got.get("visibility") != visibility:
        do(apply, f"repo {org}/{repo}: visibility {got.get('visibility')} → {visibility}",
            lambda: gh.rest("PATCH", f"/repos/{org}/{repo}", json_body={"visibility": visibility}), out)
    if got is not None and got.get("has_issues") is False:
        do(apply, f"repo {org}/{repo}: issues disabled → enabled (the board's tickets live there)",
            lambda: gh.rest("PATCH", f"/repos/{org}/{repo}", json_body={"has_issues": True}), out)
    return out


def sync_teams(gh: Any, org: str, repo: str, teams: list[str], access: dict[str, str], apply: bool) -> list[str]:
    """Each team exists (members are added by hand in GitHub) and has its permission on the repo."""
    out: list[str] = []
    for t in teams:
        if get(gh, f"/orgs/{org}/teams/{t}") is None:
            do(apply, f"team {t}: missing (create; add its members in GitHub)",
                lambda t=t: gh.rest("POST", f"/orgs/{org}/teams", json_body={"name": t, "privacy": "closed"}), out)
    for t, perm in access.items():
        have = _permission(get(gh, f"/orgs/{org}/teams/{t}/repos/{org}/{repo}", headers=REPOSITORY_MEDIA_TYPE))
        if have != perm:
            do(apply, f"team {t} on {repo}: {have or 'no access'} → {perm}",
                lambda t=t, perm=perm: gh.rest("PUT", f"/orgs/{org}/teams/{t}/repos/{org}/{repo}",
                                               json_body={"permission": perm}), out)
    return out


def manual_steps(gh: Any, org: str, repo: str, steps: list[dict[str, Any]]) -> list[str]:
    """The manifest's manual steps a person has not done yet, read live where GitHub lets the token read them;
    launchpad never does them (a team's people)."""
    out: list[str] = []
    for step in steps:
        if step["kind"] == "team-members":
            empty = [t for t in step["teams"] if not get(gh, f"/orgs/{org}/teams/{t}/members", per_page=1)]
            if empty:
                out.append(f"manual: team{'s' if len(empty) > 1 else ''} {', '.join(empty)}: no members — {step['fix']}")
        else:
            out.append(f"manual: {step['fix']} (launchpad cannot check a {step['kind']} step)")
    return out


def _permission(got: Any) -> str:
    perms = (got or {}).get("permissions") or {}
    return next((p for p in ("admin", "maintain", "push", "triage", "pull") if perms.get(p)), "")


def sync_branches(gh: Any, org: str, repo: str, manifest: dict[str, Any], apply: bool) -> list[str]:
    """The default branch is the manifest's, and each protected branch with a fixed name exists (cut from it)."""
    out: list[str] = []
    info = get(gh, f"/repos/{org}/{repo}") or {}
    base = manifest["default_branch"]
    for b in manifest["protected_branches"]:
        name = b["branch"]
        if "{" in name or get(gh, f"/repos/{org}/{repo}/branches/{name}") is not None:
            continue

        def cut(name: str = name) -> None:
            sha = gh.rest("GET", f"/repos/{org}/{repo}/git/ref/heads/{base}")["object"]["sha"]
            gh.rest("POST", f"/repos/{org}/{repo}/git/refs", json_body={"ref": f"refs/heads/{name}", "sha": sha})
        do(apply, f"branch {name}: missing (cut from {base})", cut, out)
    if info and info.get("default_branch") != manifest["default_branch"]:
        do(apply, f"default branch: {info.get('default_branch')} → {manifest['default_branch']}",
            lambda: gh.rest("PATCH", f"/repos/{org}/{repo}", json_body={"default_branch": manifest["default_branch"]}), out)
    return out


# ── labels ───────────────────────────────────────────────────────────────────


def sync_labels(gh: Any, org: str, repo: str, labels: list[dict[str, str]], apply: bool) -> list[str]:
    out: list[str] = []
    have = {l["name"]: l for l in get(gh, f"/repos/{org}/{repo}/labels", per_page=100) or []}
    for l in labels:
        body = {"name": l["name"], "color": l["color"], "description": l.get("description", "")}
        got = have.get(l["name"])
        if got is None:
            do(apply, f"label {l['name']}: missing",
                lambda body=body: gh.rest("POST", f"/repos/{org}/{repo}/labels", json_body=body), out)
        elif (got.get("color", "").lower(), got.get("description") or "") != (l["color"].lower(), body["description"]):
            do(apply, f"label {l['name']}: differs",
                lambda body=body: gh.rest("PATCH", f"/repos/{org}/{repo}/labels/{body['name']}", json_body=body), out)
    return out


# ── rulesets and event policies ──────────────────────────────────────────────


def resolve_actor(gh: Any, org: str, entry: dict[str, str]) -> dict[str, Any]:
    """A manifest bypass actor ({type, actor, mode}) as GitHub's {actor_id, actor_type, bypass_mode}."""
    kind, actor = entry["type"], entry.get("actor") or ""
    if kind == "org-admin":
        actor_id: Any = 1
    elif kind == "team":
        actor_id = (get(gh, f"/orgs/{org}/teams/{actor}") or {}).get("id")
    elif kind == "integration":
        actor_id = (get(gh, f"/apps/{actor}") or {}).get("id")
    elif kind == "repository-role":
        actor_id = REPOSITORY_ROLE_IDS.get(actor) or next(
            (r["id"] for r in (get(gh, f"/orgs/{org}/custom-repository-roles") or {}).get("custom_roles") or []
             if r.get("name") == actor), None)
    else:
        raise ForgeError(f"bypass actor type {kind!r} is unknown to this launchpad — upgrade launchpad")
    if actor_id is None:
        raise ForgeError(f"bypass {kind} {actor!r} does not exist on {org} — create it, or fix the delivery file's bypass")
    return {"actor_id": actor_id, "actor_type": ACTOR_TYPES[kind], "bypass_mode": entry.get("mode") or "always"}


def app_id(gh: Any, slug: str) -> int:
    got = get(gh, f"/apps/{slug}")
    if not got:
        raise ForgeError(f"GitHub App {slug} does not exist — install it on the org, or fix the check's app in the setup file")
    return int(got["id"])


def team_id(gh: Any, org: str, slug: str) -> int:
    got = (get(gh, f"/orgs/{org}/teams/{slug}") or {}).get("id")
    if got is None:
        raise ForgeError(f"team {slug!r} does not exist on {org} — create it, or fix the delivery file's deciders")
    return int(got)


def github_ruleset(gh: Any, org: str, rs: dict[str, Any]) -> dict[str, Any]:
    """The manifest ruleset with its symbolic names resolved to GitHub ids: each check's App, each required
    reviewer's team."""
    rules = []
    for r in rs["rules"]:
        r = {**r, "parameters": dict(r["parameters"])} if "parameters" in r else dict(r)
        if r["type"] == "pull_request" and r["parameters"].get("required_reviewers"):
            r["parameters"]["required_reviewers"] = [
                {"reviewer": {"id": team_id(gh, org, x["team"]), "type": "Team"}, "file_patterns": x["file_patterns"],
                 "minimum_approvals": x["minimum_approvals"]} for x in r["parameters"]["required_reviewers"]]
        if r["type"] == "required_status_checks":
            r["parameters"]["required_status_checks"] = [
                {"context": c["context"], "integration_id": app_id(gh, c["app"])}
                for c in r["parameters"]["required_status_checks"]]
        rules.append(r)
    return {"name": rs["name"], "target": rs["target"], "enforcement": rs["enforcement"],
            "bypass_actors": [resolve_actor(gh, org, b) for b in rs.get("bypass") or []],
            "conditions": rs["conditions"], "rules": rules}


def _covers(got: Any, want: Any) -> bool:
    """`got` holds every value `want` names (GitHub adds defaults of its own)."""
    if isinstance(want, dict):
        return isinstance(got, dict) and all(_covers(got.get(k), v) for k, v in want.items())
    if isinstance(want, list):
        return isinstance(got, list) and len(got) == len(want) and all(_covers(g, w) for g, w in zip(got, want))
    return got == want


def _ruleset_matches(got: dict[str, Any], want: dict[str, Any]) -> bool:
    by_type = {r["type"]: r for r in got.get("rules") or []}
    bypass = lambda b: sorted((x["actor_type"], x.get("actor_id"), x["bypass_mode"]) for x in b or [])
    return (got.get("target") == want["target"] and got.get("enforcement") == want["enforcement"]
            and _covers(got.get("conditions"), want["conditions"])
            and set(by_type) == {r["type"] for r in want["rules"]}
            and all(_covers(by_type[r["type"]], r) for r in want["rules"])
            and bypass(got.get("bypass_actors")) == bypass(want["bypass_actors"]))


def sync_rulesets(gh: Any, org: str, repo: str, rulesets: list[dict[str, Any]], apply: bool) -> list[str]:
    out: list[str] = []
    try:
        listed = get(gh, f"/repos/{org}/{repo}/rulesets") or []
    except GitHubError as e:
        raise ForgeError(f"{org}/{repo}: rulesets refused ({e.status}) — {FREE_PLAN_HINT}") from e
    have = {r["name"]: r["id"] for r in listed}
    for rs in rulesets:
        want = github_ruleset(gh, org, rs)
        if rs["name"] not in have:
            do(apply, f"ruleset {rs['name']}: missing",
                lambda want=want: gh.rest("POST", f"/repos/{org}/{repo}/rulesets", json_body=want), out)
            continue
        rid = have[rs["name"]]
        if not _ruleset_matches(get(gh, f"/repos/{org}/{repo}/rulesets/{rid}") or {}, want):
            do(apply, f"ruleset {rs['name']}: differs",
                lambda want=want, rid=rid: gh.rest("PUT", f"/repos/{org}/{repo}/rulesets/{rid}", json_body=want), out)
    return out


def _policy_shape(p: dict[str, Any]) -> tuple:
    wp = (p.get("conditions") or {}).get("workflow_path") or {}
    rules = tuple(sorted((str(r.get("type")), tuple(sorted((r.get("parameters") or {}).get("allowed_events") or [])))
                         for r in p.get("rules") or []))
    return p.get("enforcement"), tuple(sorted(wp.get("include") or [])), tuple(sorted(wp.get("exclude") or [])), rules


def sync_event_policies(gh: Any, org: str, repo: str, policies: list[dict[str, Any]], apply: bool) -> list[str]:
    """The repo's own Actions event policies, by name (the list endpoint carries no rules, so each is read in full)."""
    out: list[str] = []
    listed = (get(gh, f"/repos/{org}/{repo}/actions/policies", per_page=100) or {}).get("policies") or []
    have = {p["name"]: p["id"] for p in listed if p.get("source_type", "Repository") == "Repository"}
    for p in policies:
        if p["name"] not in have:
            do(apply, f"event policy {p['name']}: missing",
                lambda p=p: gh.rest("POST", f"/repos/{org}/{repo}/actions/policies", json_body=p), out)
        elif _policy_shape(get(gh, f"/repos/{org}/{repo}/actions/policies/{have[p['name']]}") or {}) != _policy_shape(p):
            pid = have[p["name"]]
            do(apply, f"event policy {p['name']}: differs",
                lambda p=p, pid=pid: gh.rest("PUT", f"/repos/{org}/{repo}/actions/policies/{pid}", json_body=p), out)
    return out


def sync_workflow_permissions(gh: Any, org: str, repo: str, want: dict[str, Any], apply: bool) -> list[str]:
    """The repo's Actions workflow permissions the manifest declares, by GitHub's names (e.g. whether a workflow's
    own token may approve pull requests); a setting it does not name is left as it is."""
    out: list[str] = []
    path = f"/repos/{org}/{repo}/actions/permissions/workflow"
    have = get(gh, path) or {}
    differs = [f"{k} {have.get(k)} → {v}" for k, v in want.items() if have.get(k) != v]
    if differs:
        do(apply, f"workflow permissions: {', '.join(differs)}",
           lambda: gh.rest("PUT", path, json_body=dict(want)), out)
    return out


# ── the board ────────────────────────────────────────────────────────────────

_PROJECTS = """query($org:String!){organization(login:$org){id projectsV2(first:100){nodes{id number title}}}}"""
_PROJECT = """query($org:String!,$n:Int!){organization(login:$org){projectV2(number:$n){id
  fields(first:50){nodes{... on ProjectV2FieldCommon{id name dataType} ... on ProjectV2SingleSelectField{options{name}}}}
  repositories(first:100){nodes{name}}}}}"""
_CREATE_PROJECT = """mutation($o:ID!,$t:String!){createProjectV2(input:{ownerId:$o,title:$t}){projectV2{id number}}}"""
_SET_OPTIONS = """mutation($f:ID!,$o:[ProjectV2SingleSelectFieldOptionInput!]!){
  updateProjectV2Field(input:{fieldId:$f,singleSelectOptions:$o}){projectV2Field{... on ProjectV2SingleSelectField{id}}}}"""
_CREATE_FIELD = """mutation($p:ID!,$name:String!,$type:ProjectV2CustomFieldType!,$o:[ProjectV2SingleSelectFieldOptionInput!]){
  createProjectV2Field(input:{projectId:$p,dataType:$type,name:$name,singleSelectOptions:$o}){projectV2Field{
  ... on ProjectV2FieldCommon{id}}}}"""
_LINK = """mutation($p:ID!,$r:ID!){linkProjectV2ToRepository(input:{projectId:$p,repositoryId:$r}){repository{id}}}"""


def board_union(boards: list[dict[str, Any]]) -> dict[str, Any]:
    """The board every repo's pin declares, merged: a state one pin adds goes after its predecessor in that pin's
    order; fields with their options joined."""
    out: dict[str, Any] = {"name": "", "states": [], "fields": {}}
    for b in boards:
        out["name"] = out["name"] or b.get("name", "")
        states = list(b.get("states") or [])
        for i, s in enumerate(states):
            if s not in out["states"]:
                out["states"].insert(out["states"].index(states[i - 1]) + 1 if i else 0, s)
        for name, spec in (b.get("fields") or {}).items():
            f = out["fields"].setdefault(name, {"type": spec["type"], "options": []})
            f["options"] += [o for o in spec.get("options") or [] if o not in f["options"]]
    return out


# a pin's board field type → the Project's field data type
FIELD_TYPES = {"single_select": "SINGLE_SELECT", "text": "TEXT", "number": "NUMBER"}


def _opts(names: list[str]) -> list[dict[str, str]]:
    return [{"name": n, "color": "GRAY", "description": ""} for n in names]


def sync_board(gh: Any, org: str, number: int | None, board: dict[str, Any], repos: list[str], apply: bool) -> list[str]:
    """The org's board (by number, else by name) with the states as its Status options, the fields, and each repo
    linked. A field that exists is left alone apart from options it lacks; one of another type is reported (a
    Project field's type never changes in place, and deleting it loses its values)."""
    out: list[str] = []
    data = (gh.graphql(_PROJECTS, {"org": org}) or {}).get("organization") or {}
    nodes = (data.get("projectsV2") or {}).get("nodes") or []
    found = next((p for p in nodes if (p["number"] == number if number else p["title"] == board["name"])), None)
    if found is None:
        out.append(f"board {board['name']!r}: missing (create)")
        if not apply:
            return out
        found = gh.graphql(_CREATE_PROJECT, {"o": data["id"], "t": board["name"]})["createProjectV2"]["projectV2"]
    project = (gh.graphql(_PROJECT, {"org": org, "n": found["number"]}) or {}).get("organization", {}).get("projectV2") or {}
    fields = {f["name"]: f for f in (project.get("fields") or {}).get("nodes") or [] if f}
    status = fields.get("Status") or {}
    have = [o["name"] for o in status.get("options") or []]
    if have != board["states"]:
        do(apply, f"board Status: {have} → {board['states']}",
            lambda: gh.graphql(_SET_OPTIONS, {"f": status["id"], "o": _opts(board["states"])}), out)
    for name, spec in board["fields"].items():
        kind = FIELD_TYPES[spec["type"]]
        got = fields.get(name)
        if got is None:
            do(apply, f"board field {name}: missing", lambda name=name, kind=kind, spec=spec: gh.graphql(
                _CREATE_FIELD, {"p": project["id"], "name": name, "type": kind, "o": _opts(spec["options"]) or None}), out)
            continue
        if got.get("dataType", kind) != kind:
            out.append(f"board field {name}: is {got['dataType']}, the pins declare {kind} — delete it on GitHub, "
                       f"then apply")
            continue
        names = [o["name"] for o in got.get("options") or []]
        lacking = [o for o in spec["options"] if o not in names]
        if lacking:
            do(apply, f"board field {name}: lacks {', '.join(lacking)}", lambda got=got, names=names, lacking=lacking:
                gh.graphql(_SET_OPTIONS, {"f": got["id"], "o": _opts(names + lacking)}), out)
    linked = {r["name"] for r in (project.get("repositories") or {}).get("nodes") or []}
    for repo in repos:
        if repo not in linked:
            do(apply, f"board: {repo} not linked", lambda repo=repo: gh.graphql(
                _LINK, {"p": project["id"], "r": gh.rest("GET", f"/repos/{org}/{repo}")["node_id"]}), out)
    return out


def ids_in_use(gh: Any, org: str, repos: list[str], integration: str) -> str:
    """The programme's text that holds item ids, for the pin's id count (the contract's nnn sources): every repo's
    branches, the head of every pull request in any state, the issues' bodies (their board markers) and the subjects
    of the merges on its integration branch."""
    lines: list[str] = []
    for repo in repos:
        lines += [b["name"] for b in pages(gh, f"/repos/{org}/{repo}/branches")]
        lines += [p["head"]["ref"] for p in pages(gh, f"/repos/{org}/{repo}/pulls", state="all")]
        lines += [i.get("body") or "" for i in pages(gh, f"/repos/{org}/{repo}/issues", state="all")]
        lines += [c["commit"]["message"].split("\n", 1)[0] for c in pages(gh, f"/repos/{org}/{repo}/commits", sha=integration)
                  if len(c.get("parents") or []) > 1]
    return "\n".join(lines)


def open_pr_head(gh: Any, org: str, repo: str, base: str, title: str, branch: str) -> str:
    """The head of the open pull request with this title into base whose head has the branch's shape (`{id}` any
    id), else ""."""
    before, _, after = branch.partition("{id}")
    for pr in get(gh, f"/repos/{org}/{repo}/pulls", state="open", base=base) or []:
        head = pr["head"]["ref"]
        if pr["title"] == title and head.startswith(before) and head.endswith(after) and len(head) > len(before + after):
            return head
    return ""


def open_pr(gh: Any, org: str, repo: str, head: str, base: str, title: str, body: str) -> str:
    """The pull request for head → base (an open one is reused); its URL."""
    got = get(gh, f"/repos/{org}/{repo}/pulls", head=f"{org}:{head}", base=base, state="open") or []
    if got:
        return got[0]["html_url"]
    return gh.rest("POST", f"/repos/{org}/{repo}/pulls",
                   json_body={"head": head, "base": base, "title": title, "body": body}).get("html_url", "")
