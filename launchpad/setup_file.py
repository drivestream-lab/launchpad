"""The programme's setup facts: `<meta>/.prayog/setup-<org>.yaml`, the one file launchpad reads (docs/setup-file.md).

It holds what the setup needs and nothing of delivery: the org and code host, the repos (role, stack, visibility, team
access, status, an optional prayog pin), the stacks (foundation template, constitution, the checks their CI posts), the
programme's default prayog pin, team names, branch names, the board and the evaluator's credential (an App or a token). Delivery rules live in the delivery file and
delivery knowledge in the service catalogue — both prayog formats launchpad never reads.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

API_VERSION = "launchpad/v1"
KIND = "Setup"
CODE_HOSTS = ("github",)
TRACKERS = ("github",)
STATUSES = ("planned", "live", "archived", "external")
VISIBILITIES = ("public", "private", "internal")
PERMISSIONS = ("pull", "triage", "push", "maintain", "admin")
CHANNELS = ("pre-release", "stable")
# What posts the evaluator's check: a GitHub App (the default: the ruleset pins the check to it) or a token.
CREDENTIALS = ("app", "token")
MIGRATION_GUIDE = "docs/migration-setup-file.md"
OLD_LAYOUT = ("governance-*.yaml", "harness-*.yaml", "programme-*.yaml")
_NAME = re.compile(r"^[A-Za-z0-9._-]+$")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_FULL = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")


class SetupError(ValueError):
    """What is wrong, where, and the fix: `where: problem — fix`."""

    def __init__(self, where: str, problem: str, fix: str) -> None:
        super().__init__(f"{where}: {problem} — {fix}")


@dataclass(frozen=True)
class Pin:
    """A prayog-skills release a repo runs: a git source (URL or local path) and a ref (tag, branch or commit)."""
    source: str
    ref: str
    channel: str = "pre-release"


@dataclass(frozen=True)
class Evaluator:
    """The team's choice of the identity that posts the evaluator's check (docs/setup-file.md)."""
    credential: str
    app: str = ""

    def facts(self) -> dict[str, str]:
        return {"credential": self.credential, **({"app": self.app} if self.app else {})}


@dataclass
class Repo:
    name: str
    role: str
    stack: str
    visibility: str
    status: str
    teams: dict[str, str]
    pin: Pin
    code_owners_extra: list[str] = field(default_factory=list)
    check_apps: dict[str, str] = field(default_factory=dict)

    @property
    def managed(self) -> bool:
        """planned and live repos are set up; archived and external ones are not."""
        return self.status in ("planned", "live")


@dataclass
class Stack:
    name: str
    template: str = ""
    constitution: dict[str, str] = field(default_factory=dict)
    ci_checks: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Setup:
    path: Path
    org: str
    code_host: str
    tracker: str
    pin: Pin
    branches: dict[str, str]
    board: dict[str, Any]
    teams: list[str]
    stacks: dict[str, Stack]
    repos: dict[str, Repo]
    evaluator: Evaluator

    @property
    def meta(self) -> Repo:
        return next(r for r in self.repos.values() if r.role == "meta")

    @property
    def meta_dir(self) -> Path:
        return self.path.parent.parent

    def repo(self, name: str) -> Repo:
        if name not in self.repos:
            raise SetupError(f"{self.path.name}", f"has no repo {name!r}",
                             f"add it under repos: first (one of: {', '.join(self.repos)})")
        return self.repos[name]

    def facts(self) -> dict[str, Any]:
        """The setup facts the prayog renderer takes (prayog docs/setup-interface.md)."""
        return {
            "org": self.org, "code_host": self.code_host, "meta_repo": self.meta.name,
            "tracker": {"kind": self.tracker}, "branches": dict(self.branches), "board": dict(self.board),
            "teams": list(self.teams), "evaluator": self.evaluator.facts(),
            "repos": {r.name: {"role": r.role, "stack": r.stack, "visibility": r.visibility, "status": r.status,
                               "code_owners_extra": list(r.code_owners_extra), "check_apps": dict(r.check_apps),
                               "ci_checks": {k: list(v) for k, v in self.stacks.get(r.stack, Stack(r.stack)).ci_checks.items()}}
                      for r in self.repos.values()},
        }


def find_setup_file(meta: Path) -> Path:
    """The meta repo's setup file; the old layout is refused with the migration guide."""
    d = meta / ".prayog"
    old = sorted(p.name for pattern in OLD_LAYOUT for p in d.glob(pattern)) if d.is_dir() else []
    if old:
        raise SetupError(f"{meta.name}/.prayog", f"holds the old layout ({', '.join(old)})",
                         f"move it to setup-<org>.yaml and the delivery file ({MIGRATION_GUIDE}), then remove them")
    found = sorted(d.glob("setup-*.yaml")) if d.is_dir() else []
    if len(found) != 1:
        raise SetupError(f"{meta.name}/.prayog/setup-<org>.yaml", f"{len(found)} files found",
                         "keep exactly one setup file (docs/setup-file.md)")
    return found[0]


def _str(raw: dict, key: str, where: str, pattern: re.Pattern = _NAME) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not pattern.match(value):
        raise SetupError(f"{where}.{key}", f"{value!r} is not valid", f"set {key} (docs/setup-file.md)")
    return value


def _choice(raw: dict, key: str, where: str, choices: tuple[str, ...], default: str | None = None) -> str:
    value = raw.get(key, default)
    if value not in choices:
        raise SetupError(f"{where}.{key}", f"{value!r} is not supported", f"use one of: {', '.join(choices)}")
    return str(value)


def _pin(raw: Any, where: str, default: Pin | None = None) -> Pin:
    if raw is None and default is not None:
        return default
    if not isinstance(raw, dict) or set(raw) - {"source", "ref", "channel"}:
        raise SetupError(where, "must be {source, ref, channel}", "e.g. prayog: {source: <git url or path>, ref: v3.0.0-rc.9.1}")
    source = raw.get("source", default.source if default else None)
    ref = raw.get("ref", default.ref if default else None)
    if not source or not ref:
        raise SetupError(where, "names no source or ref", "set prayog.source and prayog.ref")
    return Pin(str(source), str(ref), _choice(raw, "channel", where, CHANNELS, default.channel if default else "pre-release"))


def _evaluator(raw: Any, where: str) -> Evaluator:
    if not isinstance(raw, dict) or set(raw) - {"credential", "app"}:
        raise SetupError(where, "is {credential, app}",
                         "e.g. evaluator: {credential: app, app: <the programme's GitHub App slug>} (docs/setup-file.md)")
    credential = _choice(raw, "credential", where, CREDENTIALS, "app")
    if credential == "token":
        if raw.get("app"):
            raise SetupError(f"{where}.app", "names an App for a token credential", "remove it, or use credential: app")
        return Evaluator("token")
    if not isinstance(raw.get("app"), str) or not _SLUG.match(raw["app"]):
        raise SetupError(f"{where}.app", f"{raw.get('app')!r} is not a GitHub App slug",
                         "name the programme's GitHub App (docs/kickoff.md), or set credential: token")
    return Evaluator("app", raw["app"])


def load_setup(path: Path) -> Setup:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    w = path.name
    if not isinstance(raw, dict) or raw.get("apiVersion") != API_VERSION or raw.get("kind") != KIND:
        raise SetupError(w, "is not a setup file", f"start it with apiVersion: {API_VERSION} and kind: {KIND}")
    known = {"apiVersion", "kind", "org", "code_host", "tracker", "prayog", "branches", "board", "teams", "stacks", "repos",
             "evaluator"}
    if set(raw) - known:
        raise SetupError(w, f"unknown keys {sorted(set(raw) - known)}",
                         "the setup file holds setup facts only; delivery choices go in the delivery file")
    org = _str(raw, "org", w)
    code_host = _choice(raw, "code_host", w, CODE_HOSTS)
    tracker = _choice(raw, "tracker", w, TRACKERS, "github")
    pin = _pin(raw.get("prayog"), f"{w}.prayog")
    branches = raw.get("branches") or {}
    if not isinstance(branches, dict) or set(branches) - {"integration", "release"}:
        raise SetupError(f"{w}.branches", "names only the integration and release branches",
                         "e.g. branches: {integration: develop, release: main}")
    board = raw.get("board") or {}
    if not isinstance(board, dict) or set(board) - {"name", "number"}:
        raise SetupError(f"{w}.board", "is {name, number}", "e.g. board: {name: Delivery, number: 7}")
    teams = raw.get("teams") or []
    if not isinstance(teams, list) or not all(isinstance(t, str) and _SLUG.match(t) for t in teams):
        raise SetupError(f"{w}.teams", "must be a list of team slugs", "e.g. teams: [pm-team, backend-devs]")
    stacks: dict[str, Stack] = {}
    for name, s in (raw.get("stacks") or {}).items():
        sw = f"{w}.stacks.{name}"
        if not isinstance(s, dict) or set(s) - {"template", "constitution", "ci_checks"}:
            raise SetupError(sw, "is {template, constitution, ci_checks}", "see docs/setup-file.md")
        if s.get("template") and not _FULL.match(str(s["template"])):
            raise SetupError(f"{sw}.template", f"{s['template']!r} is not owner/repo", "name the stack's template repository")
        cons = s.get("constitution") or {}
        if cons and (not isinstance(cons, dict) or set(cons) - {"repo", "ref", "path"} or not cons.get("repo") or not cons.get("ref")):
            raise SetupError(f"{sw}.constitution", "is {repo, ref, path}", "e.g. constitution: {repo: org/rules, ref: v1}")
        stacks[str(name)] = Stack(str(name), str(s.get("template") or ""), {k: str(v) for k, v in cons.items()},
                                  {k: [str(c) for c in v] for k, v in (s.get("ci_checks") or {}).items()})
    repos: dict[str, Repo] = {}
    for name, r in (raw.get("repos") or {}).items():
        rw = f"{w}.repos.{name}"
        keys = {"role", "stack", "visibility", "teams", "status", "prayog", "code_owners_extra", "check_apps"}
        if not isinstance(r, dict) or set(r) - keys:
            raise SetupError(rw, f"takes only {', '.join(sorted(keys))}",
                             "a repo's code and required checks go in the delivery file")
        access = r.get("teams") or {}
        if not isinstance(access, dict) or any(t not in teams or p not in PERMISSIONS for t, p in access.items()):
            raise SetupError(f"{rw}.teams", "maps a declared team to its permission",
                             f"e.g. teams: {{backend-devs: push}} (permissions: {', '.join(PERMISSIONS)})")
        repos[str(name)] = Repo(
            name=str(name), role=_str(r, "role", rw, _SLUG), stack=_str(r, "stack", rw, _SLUG),
            visibility=_choice(r, "visibility", rw, VISIBILITIES, "private"), status=_choice(r, "status", rw, STATUSES, "live"),
            teams={str(t): str(p) for t, p in access.items()}, pin=_pin(r.get("prayog"), f"{rw}.prayog", pin),
            code_owners_extra=[str(x) for x in r.get("code_owners_extra") or []],
            check_apps={str(k): str(v) for k, v in (r.get("check_apps") or {}).items()})
    metas = [r.name for r in repos.values() if r.role == "meta"]
    if len(metas) != 1:
        raise SetupError(f"{w}.repos", f"{len(metas)} repos with role meta", "name exactly one meta repo")
    return Setup(path, org, code_host, tracker, pin, {k: str(v) for k, v in branches.items()},
                 dict(board), list(teams), stacks, repos, _evaluator(raw.get("evaluator"), f"{w}.evaluator"))
