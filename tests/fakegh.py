"""An in-memory GitHub for the adapter: the endpoints launchpad calls, with each repo's branches kept in a real bare
repository under the test's remotes directory (where `git push` lands too)."""
from __future__ import annotations

import itertools
import re
import subprocess
from pathlib import Path
from typing import Any

from launchpad.github_client import GitHubError

APP_IDS = {"github-actions": 15368, "example-prayog": 900001}
# The evaluator App's permissions as installed on the org (a test narrows them).
EVALUATOR_PERMISSIONS = {"contents": "read", "pull_requests": "write", "members": "read", "issues": "write",
                         "statuses": "write", "metadata": "read"}


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


class FakeGitHub:
    def __init__(self, remotes: Path, org: str) -> None:
        self.remotes, self.org, self.host = remotes, org, "github.com"
        self.repos: dict[str, dict[str, Any]] = {}
        self.teams: dict[str, int] = {}
        self.access: dict[tuple[str, str], str] = {}
        self.labels: dict[str, dict[str, dict]] = {}
        self.rulesets: dict[str, dict[int, dict]] = {}
        self.policies: dict[str, dict[int, dict]] = {}
        self.pulls: list[dict] = []
        self.project: dict[str, Any] | None = None
        self.calls: list[tuple[str, str]] = []
        self.branches_at_ruleset: dict[str, set[str]] = {}
        self._ids = itertools.count(100)
        self.templates: set[str] = set()
        # the org's App installations (slug → installation), each repo's Environments, their branch policies,
        # variables and the secrets a person stored (repo, environment, name)
        self.installations: dict[str, dict] = {"example-prayog": {
            "id": 7001, "app_id": APP_IDS["example-prayog"], "app_slug": "example-prayog",
            "repository_selection": "all", "permissions": dict(EVALUATOR_PERMISSIONS)}}
        self.installed_on: dict[int, set[str]] = {}
        self.environments: dict[tuple[str, str], dict] = {}
        self.env_secrets: set[tuple[str, str, str]] = set()
        self.members: dict[str, list[str]] = {}
        self.issues: dict[str, list[dict]] = {}
        # the token: its login, its org membership, the org's plan, a classic token's scopes (None: fine-grained)
        self.login, self.role, self.plan = "operator", "admin", "team"
        self.scopes: set[str] | None = {"repo", "admin:org", "workflow", "project"}
        self.forbidden: dict[str, str] = {}  # paths this token may not read → the org policy that refuses it
        # each repo's answers for the token's user: admin (else not), its Actions policy and allowed actions
        self.not_admin: set[str] = set()
        self.actions: dict[str, dict] = {}
        self.selected: dict[str, dict] = {}
        self.org_actions: dict = {"enabled_repositories": "all", "allowed_actions": "all"}
        self.maintainers: dict[str, list[str]] = {}

    # ── git-backed repos ──
    def bare(self, repo: str) -> Path:
        return self.remotes / self.org / f"{repo}.git"

    def add_repo(self, repo: str, visibility: str = "public", files: dict[str, str] | None = None,
                 branch: str = "main") -> None:
        """A repo with one commit on `branch` (its default)."""
        bare = self.bare(repo)
        bare.mkdir(parents=True)
        _git(bare, "init", "-q", "--bare", "-b", branch)
        work = bare.parent / f"{repo}.seed"
        _git(bare.parent, "clone", "-q", str(bare), str(work))
        for path, text in (files or {"README.md": f"# {repo}\n"}).items():
            (work / path).parent.mkdir(parents=True, exist_ok=True)
            (work / path).write_text(text)
        _git(work, "checkout", "-q", "-b", branch)
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "-m", "init")
        _git(work, "push", "-q", "origin", branch)
        self.repos[repo] = {"visibility": visibility, "archived": False}

    def branches(self, repo: str) -> set[str]:
        out = _git(self.bare(repo), "for-each-ref", "--format=%(refname:short)", "refs/heads")
        return set(out.split())

    def default_branch(self, repo: str) -> str:
        return _git(self.bare(repo), "symbolic-ref", "--short", "HEAD")

    # ── REST ──
    def rest(self, method: str, path: str, *, json_body: dict | None = None, params: dict | None = None,
             headers: dict | None = None) -> Any:
        self.calls.append((method, path))
        if path in self.forbidden:
            raise GitHubError(f"{method} {path} failed", 403, "forbidden", self.forbidden[path])
        body = json_body or {}
        o = re.escape(self.org)
        for pattern, handler in self._routes():
            m = re.fullmatch(pattern.replace("{o}", o), path)
            if m and handler[0] == method:
                if pattern == self.TEAM_REPO and method == "GET" and (headers or {}).get("Accept") != self.REPO_MEDIA:
                    self._have((m.group(1), m.group(2)) in self.access, {})
                    return {}  # GitHub: 204, no permissions, without the repository media type
                return handler[1](body, params or {}, *m.groups())
        raise GitHubError(f"{method} {path} failed", 404, "not found")

    TEAM_REPO = r"/orgs/{o}/teams/([^/]+)/repos/{o}/([^/]+)"
    REPO_MEDIA = "application/vnd.github.v3.repository+json"

    def whoami(self) -> str:
        return self.login

    def token_scopes(self) -> set[str] | None:
        return self.scopes

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        pass

    def _routes(self):
        return [
            (r"/user/memberships/orgs/{o}", ("GET", lambda b, p: {"state": "active", "role": self.role})),
            (r"/orgs/{o}", ("GET", lambda b, p: {"login": self.org, "plan": {"name": self.plan}})),
            (r"/orgs/{o}/teams", ("GET", lambda b, p: [{"slug": t} for t in self.teams])),
            (r"/orgs/{o}/installations", ("GET", lambda b, p: {"installations": list(self.installations.values())})),
            (r"/user/installations/(\d+)/repositories", ("GET", lambda b, p, i: {"repositories": self._page(
                [{"name": n} for n in sorted(self.installed_on.get(int(i), set()))], p)})),
            (r"/repos/{o}/([^/]+)/environments/([^/]+)", ("GET", lambda b, p, r, e: self._have(
                (r, e) in self.environments, {"name": e, **{k: v for k, v in self.environments.get((r, e), {}).items()
                                                            if k == "deployment_branch_policy"}}))),
            (r"/repos/{o}/([^/]+)/environments/([^/]+)", ("PUT", self._put_environment)),
            (r"/repos/{o}/([^/]+)/environments/([^/]+)/deployment-branch-policies", ("GET", lambda b, p, r, e: {
                "branch_policies": list(self.environments[(r, e)]["branches"].values())})),
            (r"/repos/{o}/([^/]+)/environments/([^/]+)/deployment-branch-policies", ("POST", self._post_branch_policy)),
            (r"/repos/{o}/([^/]+)/environments/([^/]+)/deployment-branch-policies/(\d+)", ("DELETE", lambda b, p, r, e, i:
                self.environments[(r, e)]["branches"].pop(int(i)) and {})),
            (r"/repos/{o}/([^/]+)/environments/([^/]+)/variables/([^/]+)", ("GET", lambda b, p, r, e, n: self._have(
                n in self.environments.get((r, e), {}).get("variables", {}),
                {"name": n, "value": self.environments.get((r, e), {}).get("variables", {}).get(n)}))),
            (r"/repos/{o}/([^/]+)/environments/([^/]+)/variables", ("POST", lambda b, p, r, e:
                self.environments[(r, e)]["variables"].__setitem__(b["name"], b["value"]))),
            (r"/repos/{o}/([^/]+)/environments/([^/]+)/variables/([^/]+)", ("PATCH", lambda b, p, r, e, n:
                self.environments[(r, e)]["variables"].__setitem__(n, b["value"]))),
            (r"/repos/{o}/([^/]+)/environments/([^/]+)/secrets/([^/]+)", ("GET", lambda b, p, r, e, n: self._have(
                (r, e) in self.environments and (r, e, n) in self.env_secrets, {"name": n}))),
            (r"/repos/{o}/([^/]+)", ("GET", self._get_repo)),
            (r"/repos/{o}/([^/]+)/actions/permissions", ("GET", lambda b, p, r: self.actions.get(
                r, {"enabled": True, "allowed_actions": "all"}))),
            (r"/repos/{o}/([^/]+)/actions/permissions/selected-actions", ("GET", lambda b, p, r: self.selected[r])),
            (r"/orgs/{o}/actions/permissions", ("GET", lambda b, p: self.org_actions)),
            (r"/orgs/{o}/actions/permissions/selected-actions", ("GET", lambda b, p: self.selected[""])),
            (r"/orgs/{o}/teams/([^/]+)/memberships/([^/]+)", ("GET", lambda b, p, t, u: self._have(
                u in self.maintainers.get(t, []), {"role": "maintainer", "state": "active"}))),
            (r"/repos/{o}/([^/]+)", ("PATCH", self._patch_repo)),
            (r"/orgs/{o}/repos", ("POST", lambda b, p: self._create(b["name"], b["visibility"], b["auto_init"]))),
            (r"/repos/([^/]+)/([^/]+)/generate", ("POST", self._generate)),
            (r"/orgs/{o}/teams/([^/]+)", ("GET", lambda b, p, t: self._have(t in self.teams, {"id": self.teams.get(t)}))),
            (r"/orgs/{o}/teams", ("POST", lambda b, p: self.teams.setdefault(b["name"], next(self._ids)) and {})),
            (self.TEAM_REPO, ("GET", lambda b, p, t, r: self._have(
                (t, r) in self.access, {"permissions": {self.access.get((t, r), ""): True}}))),
            (r"/orgs/{o}/teams/([^/]+)/members", ("GET", lambda b, p, t: self._have(
                t in self.teams, self.members.get(t, [])[:int(p.get("per_page") or 30)]))),
            (r"/orgs/{o}/teams/([^/]+)/repos/{o}/([^/]+)", ("PUT", lambda b, p, t, r: self.access.__setitem__((t, r), b["permission"]))),
            (r"/repos/{o}/([^/]+)/branches/([^/]+)", ("GET", lambda b, p, r, br: self._have(br in self.branches(r), {}))),
            (r"/repos/{o}/([^/]+)/git/ref/heads/(.+)", ("GET", lambda b, p, r, br: {
                "object": {"sha": _git(self.bare(r), "rev-parse", br)}})),
            (r"/repos/{o}/([^/]+)/git/refs", ("POST", lambda b, p, r: _git(self.bare(r), "update-ref", b["ref"], b["sha"]))),
            (r"/repos/{o}/([^/]+)/labels", ("GET", lambda b, p, r: list(self.labels.get(r, {}).values()))),
            (r"/repos/{o}/([^/]+)/labels", ("POST", lambda b, p, r: self.labels.setdefault(r, {}).__setitem__(b["name"], b))),
            (r"/repos/{o}/([^/]+)/labels/(.+)", ("PATCH", lambda b, p, r, n: self.labels[r].__setitem__(n, b))),
            (r"/apps/([^/]+)", ("GET", lambda b, p, slug: self._have(slug in APP_IDS, {"id": APP_IDS.get(slug)}))),
            (r"/repos/{o}/([^/]+)/rulesets", ("GET", lambda b, p, r: [{"id": i, "name": x["name"]}
                                                                     for i, x in self.rulesets.get(r, {}).items()])),
            (r"/repos/{o}/([^/]+)/rulesets", ("POST", self._post_ruleset)),
            (r"/repos/{o}/([^/]+)/rulesets/(\d+)", ("GET", lambda b, p, r, i: self.rulesets[r][int(i)])),
            (r"/repos/{o}/([^/]+)/rulesets/(\d+)", ("PUT", lambda b, p, r, i: self.rulesets[r].__setitem__(int(i), b))),
            (r"/repos/{o}/([^/]+)/actions/policies", ("GET", lambda b, p, r: {"policies": [
                {"id": i, "name": x["name"]} for i, x in self.policies.get(r, {}).items()]})),
            (r"/repos/{o}/([^/]+)/actions/policies", ("POST", lambda b, p, r: self.policies.setdefault(r, {}).__setitem__(next(self._ids), b))),
            (r"/repos/{o}/([^/]+)/actions/policies/(\d+)", ("GET", lambda b, p, r, i: self.policies[r][int(i)])),
            (r"/repos/{o}/([^/]+)/actions/policies/(\d+)", ("PUT", lambda b, p, r, i: self.policies[r].__setitem__(int(i), b))),
            (r"/repos/{o}/([^/]+)/pulls", ("GET", self._list_pulls)),
            (r"/repos/{o}/([^/]+)/branches", ("GET", lambda b, p, r: self._page(
                [{"name": n} for n in sorted(self.branches(r))] if r in self.repos else [], p))),
            (r"/repos/{o}/([^/]+)/commits", ("GET", self._commits)),
            (r"/repos/{o}/([^/]+)/issues", ("GET", lambda b, p, r: self._page(self.issues.get(r, []), p))),
            (r"/repos/{o}/([^/]+)/pulls", ("POST", self._post_pull)),
        ]

    def _commits(self, b, p, r):
        """A branch's commits, newest first (none for a repo or branch not there)."""
        if r not in self.repos or p.get("sha") not in self.branches(r):
            raise GitHubError("not found", 404, "")
        log = _git(self.bare(r), "log", p["sha"], "--format=%H %P%x1f%s%x1e")
        out = []
        for rec in filter(None, (x.strip() for x in log.split("\x1e"))):
            shas, subject = rec.split("\x1f", 1)
            sha, *parents = shas.split()
            out.append({"sha": sha, "parents": [{"sha": x} for x in parents], "commit": {"message": subject}})
        return self._page(out, p)

    @staticmethod
    def _have(ok: bool, value: Any) -> Any:
        if not ok:
            raise GitHubError("not found", 404, "")
        return value

    def _get_repo(self, b, p, r):
        if r not in self.repos:
            raise GitHubError("not found", 404, "")
        return {**self.repos[r], "default_branch": self.default_branch(r), "node_id": f"R_{r}",
                "permissions": {"admin": r not in self.not_admin}}

    def _patch_repo(self, b, p, r):
        if "default_branch" in b:
            _git(self.bare(r), "symbolic-ref", "HEAD", f"refs/heads/{b['default_branch']}")
        self.repos[r].update({k: v for k, v in b.items() if k != "default_branch"})
        return {}

    def _create(self, name: str, visibility: str, auto_init: bool) -> dict:
        if auto_init:
            self.add_repo(name, visibility)
        else:
            self.bare(name).mkdir(parents=True)
            _git(self.bare(name), "init", "-q", "--bare", "-b", "main")
            self.repos[name] = {"visibility": visibility, "archived": False}
        return {}

    def _generate(self, b, p, owner, template):
        self.templates.add(f"{owner}/{template}")
        self.add_repo(b["name"], "private" if b.get("private") else "public", {"FOUNDATION.md": f"from {template}\n"})
        return {}

    def _put_environment(self, b, p, r, e):
        env = self.environments.setdefault((r, e), {"branches": {}, "variables": {}})
        env["deployment_branch_policy"] = b.get("deployment_branch_policy")
        return {}

    def _post_branch_policy(self, b, p, r, e):
        i = next(self._ids)
        self.environments[(r, e)]["branches"][i] = {"id": i, "name": b["name"], "type": b["type"]}
        return {}

    def _post_ruleset(self, b, p, r):
        self.branches_at_ruleset[r] = self.branches(r)
        self.rulesets.setdefault(r, {})[next(self._ids)] = b
        return {}

    @staticmethod
    def _page(items: list, p: dict) -> list:
        n, page = int(p.get("per_page") or 30), int(p.get("page") or 1)
        return items[(page - 1) * n:page * n]

    def _list_pulls(self, b, p, r):
        got = [{**x, "head": {"ref": x["head"]}} for x in self.pulls if x["repo"] == r
               and (not p.get("head") or f"{self.org}:{x['head']}" == p["head"])
               and (not p.get("base") or x["base"] == p["base"])
               and p.get("state", "open") in ("all", x["state"])]
        return self._page(got, p)

    def _post_pull(self, b, p, r):
        pr = {"repo": r, "state": "open", **b, "html_url": f"https://github.test/{self.org}/{r}/pull/{len(self.pulls) + 1}"}
        self.pulls.append(pr)
        return pr

    # ── GraphQL (the board) ──
    def graphql(self, query: str, variables: dict | None = None) -> dict:
        v = variables or {}
        if "projectsV2(first" in query:
            nodes = [{"id": "P1", "number": 1, "title": self.project["title"]}] if self.project else []
            return {"organization": {"id": "O1", "projectsV2": {"nodes": nodes}}}
        if "createProjectV2(" in query:
            self.project = {"title": v["t"], "fields": {"Status": {"id": "F0", "name": "Status", "options": []}},
                            "repos": set()}
            return {"createProjectV2": {"projectV2": {"id": "P1", "number": 1}}}
        if "projectV2(number" in query:
            pr = self.project
            return {"organization": {"projectV2": {"id": "P1", "fields": {"nodes": list(pr["fields"].values())},
                                                   "repositories": {"nodes": [{"name": n} for n in pr["repos"]]}}}}
        if "updateProjectV2Field" in query:
            f = next(x for x in self.project["fields"].values() if x["id"] == v["f"])
            f["options"] = [{"name": o["name"]} for o in v["o"]]
            return {}
        if "createProjectV2Field" in query:
            fid = f"F{len(self.project['fields'])}"
            self.project["fields"][v["name"]] = {"id": fid, "name": v["name"],
                                                 "options": [{"name": o["name"]} for o in v["o"] or []]}
            return {}
        if "linkProjectV2ToRepository" in query:
            self.project["repos"].add(v["r"].removeprefix("R_"))
            return {}
        raise AssertionError(f"unexpected GraphQL: {query[:60]}")
