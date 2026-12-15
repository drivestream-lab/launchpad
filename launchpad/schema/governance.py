"""GovernanceConfig schema — GitHub org governance for a programme.

File: config/governance-<org>.yaml
Kind: GovernanceConfig

Three kinds of key, validated in one pass:

- launchpad's own setup keys: org, stack_profiles, teams, repos (stack, teams,
  visibility, description, role), policy, project_board, tracker.
- the governance keys the pinned delivery contract declares (`governance:` in
  delivery-contract.lock.json). Each says its scope (repo | programme), its
  values (a list, or a lock path such as `task_gates.levels`) or its shape,
  and its default. launchpad lists none of them itself: a key the contract
  adds is validated from the lock, and a contract key launchpad has no shape
  check for refuses to load (upgrade launchpad).
  A key the contract marks `preflight: launchpad` (repo_visibility) is a
  check launchpad runs, not a file setting.
- launchpad mechanics the contract leaves to the forge set-up: programme
  `decider_source` (where generated policy checks read decider teams), and
  per repo `code_owners_extra` (the programme's own CODEOWNERS lines) and
  `check_apps` (the GitHub App that posts a required check, when it is not
  GitHub Actions).

Unknown keys are refused, naming the keys this launchpad reads. See
docs/SCHEMA.md (GovernanceConfig) for every key, its options and its default.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

import yaml

from launchpad.schema.errors import SchemaError

API_VERSION = "launchpad/v1"
KIND = "GovernanceConfig"

_VALID_VISIBILITY = {"private", "public", "internal"}
# GitHub's team privacy value for each contract team visibility (teams.visibility)
_TEAM_PRIVACY = {"visible": "closed", "secret": "secret"}

_BASE_KEYS = ("apiVersion", "kind", "org", "stack_profiles", "teams", "repos", "policy", "project_board", "tracker")
_BASE_REPO_KEYS = ("stack", "teams", "visibility", "description", "role")

# GitHub ruleset bypass_actors for each contract bypass type (governance bypass)
BYPASS_ACTOR_TYPES = {"team": "Team", "repository-role": "RepositoryRole", "integration": "Integration",
                      "org-admin": "OrganizationAdmin"}
BYPASS_GITHUB_MODES = {"always": "always", "pull-request": "pull_request"}
# launchpad mechanics (not delivery rules): the decider source; per repo programme CODEOWNERS lines
DECIDER_SOURCES = ("generated", "app-token")
_LAUNCHPAD_KEYS = ("decider_source",)
_LAUNCHPAD_REPO_KEYS = ("code_owners_extra", "check_apps")
_APP_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62})$")
# preflight requirements (governance keys marked preflight: launchpad) this launchpad checks
PREFLIGHT_REQUIREMENTS = ("public-repo-or-paid-plan",)

_LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})(?:\[bot\])?$")
_CHECK_RE = re.compile(r"^\S(?:.*\S)?$")
_SECRET_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")


def _lock() -> dict[str, Any]:
    from launchpad.v3.contract import load_lock
    return load_lock()


def lock_value(lock: dict[str, Any], dotted: str) -> Any:
    """The lock value at a dotted path (`task_gates.levels`), or None."""
    node: Any = lock
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _values(lock: dict[str, Any], spec: dict[str, Any]) -> list[Any] | None:
    """A governance key's allowed values: a literal list, or the keys/items at a lock path."""
    values = spec.get("values")
    if isinstance(values, str):
        found = lock_value(lock, values)
        return list(found) if isinstance(found, (dict, list)) else None
    return list(values) if isinstance(values, list) else None


def choice_keys(lock: dict[str, Any]) -> dict[str, list[Any]]:
    """Programme governance keys whose values the contract lists literally (e.g. [true, false]): launchpad asks,
    checks and carries each one with no code of its own — the interview from the key's `ask:` text, policy.json
    wherever the contract's policy_json.shape says `governance <key>`."""
    return {k: list(spec["values"]) for k, spec in (lock.get("governance") or {}).items()
            if isinstance(spec.get("values"), list) and spec.get("scope") == "programme"}


def contract_default(lock: dict[str, Any], key: str) -> Any:
    """A governance key's default: a lock path (`autonomy.default`) resolves; anything else is literal."""
    default = (lock.get("governance") or {}).get(key, {}).get("default")
    if isinstance(default, str):
        found = lock_value(lock, default)
        if found is not None:
            return found
    return default


SEEDED_CI = Path(__file__).resolve().parent.parent / "templates" / "github" / "workflows" / "ci.yml"


def seeds_ci(repo_role: str) -> bool:
    """Whether apply-harness seeds the CI workflow into a repo of this role: every code repo, never meta (the
    meta-pm profile), the same split as a gate whose repo_role is `service`."""
    from launchpad.v3.governance_check import gate_applies
    return gate_applies("service", repo_role)


def seeded_ci_checks(lock: dict[str, Any], workflow: Path = SEEDED_CI) -> dict[str, list[str]]:
    """The checks the seeded CI workflow posts, per branch role it runs on: each job's name (the check
    context), on every role whose contract default branch its `pull_request.branches` filter covers
    (`feature/**` covers `feature/{id}`)."""
    if not workflow.is_file():
        return {}
    raw = yaml.safe_load(workflow.read_text(encoding="utf-8")) or {}
    on = raw.get("on", raw.get(True)) or {}  # YAML 1.1 reads a bare `on:` key as True
    filters = [str(b) for b in ((on.get("pull_request") or {}) if isinstance(on, dict) else {}).get("branches") or []]
    jobs = [str((spec or {}).get("name") or job) for job, spec in (raw.get("jobs") or {}).items()]
    out: dict[str, list[str]] = {}
    for role, spec in ((lock.get("branches") or {}).get("roles") or {}).items():
        branch = str(spec.get("default") or "")
        prefix = branch.split("{", 1)[0]
        if any(f == branch or ("{" in branch and f == prefix + "**") for f in filters) and jobs:
            out[role] = jobs
    return out


def shape_fields(shape: str) -> list[str]:
    """The field names a contract shape string names in braces: `kind: {flow, integrate_decider}`."""
    m = re.search(r"\{([^}]*)\}", shape or "")
    return [f.strip() for f in m.group(1).split(",") if f.strip()] if m else []


def shape_options(shape: str, field: str) -> list[str]:
    """The options a contract shape string gives a field: `type: team|user|integration` → [team, user, integration]."""
    m = re.search(rf"\b{re.escape(field)}:\s*([\w*-]+(?:\|[\w*-]+)+)", shape or "")
    return m.group(1).split("|") if m else []


def team_privacy(lock: dict[str, Any]) -> str:
    """GitHub's team privacy value for the contract's team visibility (visible → closed)."""
    return _TEAM_PRIVACY.get(str((lock.get("teams") or {}).get("visibility") or "visible"), "closed")


class TeamEntry:
    def __init__(self, raw: dict[str, Any], *, idx: int, path: str = "", lock: dict[str, Any]) -> None:
        name = str(raw.get("name") or "").strip()
        if not name:
            raise SchemaError(
                f"teams[{idx}] is missing required field 'name'", path=path
            )
        self.name = name
        self.description = str(raw.get("description") or "").strip()
        visibility = str((lock.get("teams") or {}).get("visibility") or "visible")
        want = team_privacy(lock)
        privacy = str(raw.get("privacy") or want).strip().lower()
        if privacy != want:
            raise SchemaError(
                f"teams[{idx}] ({name!r}) has privacy={privacy!r}; the delivery contract wants every team "
                f"{visibility} (teams.visibility), so stops can mention the team handle",
                path=path,
                hint=f"set privacy: {want} (GitHub's value for a {visibility} team), or drop the line",
            )
        self.privacy = privacy
        members = raw.get("members") or []
        if not isinstance(members, list) or not all(isinstance(m, str) and m.strip() for m in members):
            raise SchemaError(f"teams[{idx}] ({name!r}) members must be a list of GitHub logins", path=path)
        self.members: list[str] = [m.strip() for m in members]


def _check_names(value: Any, *, where: str, roles: list[str], path: str) -> dict[str, list[str]]:
    if not isinstance(value, dict):
        raise SchemaError(f"{where} must map a branch role to a list of check names", path=path,
                          hint=f"e.g. {where}: {{feature: [pytest]}}  (roles: {', '.join(roles)})")
    out: dict[str, list[str]] = {}
    for role, checks in value.items():
        if role not in roles:
            raise SchemaError(f"{where}.{role}: {role!r} is not a branch role of the contract", path=path,
                              hint=f"use one of: {', '.join(roles)}")
        if not isinstance(checks, list) or not all(isinstance(c, str) and _CHECK_RE.match(c) for c in checks):
            raise SchemaError(f"{where}.{role} must be a list of check names (the names your CI posts)", path=path,
                              hint=f"e.g. {where}: {{{role}: [pytest, bandit]}}")
        out[role] = list(dict.fromkeys(checks))
    return out


class RepoEntry:
    def __init__(
        self,
        name: str,
        raw: dict[str, Any],
        *,
        known_stacks: set[str],
        known_teams: set[str],
        path: str = "",
        lock: dict[str, Any],
        repo_keys: dict[str, dict[str, Any]],
    ) -> None:
        unknown = sorted(set(raw) - set(_BASE_REPO_KEYS) - set(repo_keys) - set(_LAUNCHPAD_REPO_KEYS))
        if unknown:
            raise SchemaError(
                f"repos.{name!r} has unknown keys: {', '.join(unknown)}", path=path,
                hint="remove them; a repo takes: "
                     + ", ".join([*_BASE_REPO_KEYS, *repo_keys, *_LAUNCHPAD_REPO_KEYS]))
        stack = str(raw.get("stack") or "").strip()
        if not stack:
            raise SchemaError(
                f"repos.{name!r} missing required field 'stack'",
                path=path,
                hint=f"Add stack: <profile>.  Known profiles: {sorted(known_stacks)}",
            )
        if stack not in known_stacks:
            raise SchemaError(
                f"repos.{name!r} stack={stack!r} is not in stack_profiles",
                path=path,
                hint=f"Add {stack!r} to stack_profiles or use one of: {sorted(known_stacks)}",
            )
        self.name = name
        self.stack = stack

        teams = raw.get("teams") or []
        if not isinstance(teams, list) or len(teams) == 0:
            raise SchemaError(
                f"repos.{name!r} requires at least one team in 'teams'",
                path=path,
                hint="Set teams: [<team-slug>] — must reference entries in the teams: block",
            )
        unknown_teams = [t for t in teams if t not in known_teams]
        if unknown_teams:
            raise SchemaError(
                f"repos.{name!r} references unknown teams: {unknown_teams}",
                path=path,
                hint="Declare them in the teams: block first",
            )
        self.teams: list[str] = list(teams)

        visibility = str(raw.get("visibility") or "private").strip().lower()
        if visibility not in _VALID_VISIBILITY:
            raise SchemaError(
                f"repos.{name!r} visibility={visibility!r} is invalid",
                path=path,
                hint=f"Use one of: {sorted(_VALID_VISIBILITY)}",
            )
        self.visibility = visibility
        self.description = str(raw.get("description") or "").strip()
        role = str(raw.get("role") or "").strip()
        roles = list(lock.get("repo_roles") or [])
        if role and role not in roles:
            raise SchemaError(
                f"repos.{name!r} role={role!r} is invalid",
                path=path,
                hint=f"Use one of: {roles}",
            )
        self.role = role

        # contract-declared repo keys (task_gate, wave_signoff, required_checks, …)
        self.settings: dict[str, Any] = {}
        for key, spec in repo_keys.items():
            if key in raw:
                self.settings[key] = _validate_key(lock, key, spec, raw[key], where=f"repos.{name}.{key}",
                                                   path=path, teams=known_teams)

        self.code_owners_extra: list[str] = _validate_code_owners_extra(
            raw.get("code_owners_extra") or [], repo=name, role=role, lock=lock, path=path)
        self.check_apps: dict[str, str] = _validate_check_apps(raw.get("check_apps") or {}, repo=name, path=path)


def _validate_check_apps(apps: Any, *, repo: str, path: str) -> dict[str, str]:
    """repos.<name>.check_apps: {check-name: GitHub App slug} for a required check a GitHub App other than GitHub
    Actions posts. Every other required check is pinned to GitHub Actions."""
    where = f"repos.{repo}.check_apps"
    if not isinstance(apps, dict) or not all(isinstance(k, str) and _CHECK_RE.match(k) for k in apps):
        raise SchemaError(f"{where} must map a check name to a GitHub App slug", path=path,
                          hint=f"e.g. {where}: {{sonarcloud: sonarcloud}} (only for checks GitHub Actions does not post)")
    for check, slug in apps.items():
        if not isinstance(slug, str) or not _APP_SLUG_RE.match(slug):
            raise SchemaError(f"{where}.{check}: {slug!r} is not a GitHub App slug", path=path,
                              hint="the slug in the App's URL, github.com/apps/<slug>")
    return dict(apps)


def _validate_code_owners_extra(extra: Any, *, repo: str, role: str, lock: dict[str, Any], path: str) -> list[str]:
    from launchpad.v3.codeowners import ENTRY_RE
    where = f"repos.{repo}.code_owners_extra"
    if not isinstance(extra, list):
        raise SchemaError(f"{where} must be a list of CODEOWNERS lines", path=path,
                          hint=f"e.g. {where}: [\"src/payments/ @payments-team\"]")
    contract_paths = {r.get("path") for r in (lock.get("code_owners") or {}).get(role) or []} if role else set()
    out: list[str] = []
    for line in extra:
        text = " ".join(str(line or "").split())
        m = ENTRY_RE.fullmatch(text)
        if not m:
            raise SchemaError(f"{where}: {line!r} is not a CODEOWNERS line", path=path,
                              hint="write 'path @owner' (owner: a team from teams:, @org/team or a GitHub login)")
        if m.group("path") in contract_paths:
            raise SchemaError(f"{where}: {m.group('path')} already has a contract code-owner line for role {role} "
                              f"(the contract's line wins)", path=path,
                              hint=f"remove the line, or use a narrower path under {m.group('path')}")
        out.append(text)
    return out


# ── contract-declared governance keys ────────────────────────────────────────


def _team(lock, key, spec, value, *, where, path, teams, **_):
    if value in (None, "none"):
        return "none"
    if not isinstance(value, str) or value not in teams:
        raise SchemaError(f"{where}: {value!r} is not a team declared under teams:", path=path,
                          hint=f"name one of: {', '.join(sorted(teams)) or '(no teams yet)'}, or none")
    return value


def _required_checks(lock, key, spec, value, *, where, path, teams, **_):
    return _check_names(value, where=where, roles=list((lock.get("branches") or {}).get("roles") or {}), path=path)


def _kind_flows(lock, key, spec, value, *, where, path, teams, **_):
    flows = lock.get("kind_flows") or {}
    fields = shape_fields(spec.get("shape", ""))
    building = {k for k, f in flows.items() if f.get("integrate_decider")}
    building_flows = sorted({flows[k]["flow"] for k in building})
    deciders = list(lock.get("deciders") or [])
    if not isinstance(value, dict):
        raise SchemaError(f"{where} must map a kind to {{{', '.join(fields)}}}", path=path,
                          hint=f"e.g. {where}: {{chore: {{integrate_decider: housekeeping-decider}}}}")
    for kind, over in value.items():
        if kind not in flows:
            raise SchemaError(f"{where}.{kind}: {kind!r} is not a kind of the contract", path=path,
                              hint=f"use one of: {', '.join(flows)}")
        if not isinstance(over, dict) or not over or set(over) - set(fields):
            raise SchemaError(f"{where}.{kind} may set only: {', '.join(fields)}", path=path,
                              hint=f"e.g. {where}: {{{kind}: {{{fields[0] if fields else 'flow'}: …}}}}")
        if kind not in building:
            raise SchemaError(f"{where}.{kind}: {kind} builds nothing (flow {flows[kind].get('flow')}), so it has no "
                              f"flow or integrate decider to override", path=path, hint=f"remove {where}.{kind}")
        if "flow" in over and over["flow"] not in building_flows:
            raise SchemaError(f"{where}.{kind}.flow={over['flow']!r} is not a building flow", path=path,
                              hint=f"use one of: {', '.join(building_flows)} (the integrate gate always stays)")
        if "integrate_decider" in over and over["integrate_decider"] not in deciders:
            raise SchemaError(f"{where}.{kind}.integrate_decider={over['integrate_decider']!r} is not a decider",
                              path=path, hint=f"use one of: {', '.join(deciders)}")
    return {k: dict(v) for k, v in value.items()}


def _agents(lock, key, spec, value, *, where, path, teams, **_):
    contract = lock.get("agents") or {}
    fields = list(contract.get("fields") or shape_fields(spec.get("shape", "")))
    types = list(contract.get("types") or [])
    if not isinstance(value, list):
        raise SchemaError(f"{where} must be a list of agent identities", path=path,
                          hint=f"e.g. {where}: [{{login: shop-agent[bot], type: app, model: <model id>}}]")
    seen: set[str] = set()
    out = []
    for i, a in enumerate(value):
        if not isinstance(a, dict) or set(a) != set(fields):
            raise SchemaError(f"{where}[{i}] must have exactly: {', '.join(fields)}", path=path,
                              hint=f"e.g. {{login: shop-agent[bot], type: {types[0] if types else 'app'}, "
                                   f"model: <model id>}}")
        login = str(a.get("login") or "").strip().lstrip("@")
        if not _LOGIN_RE.match(login):
            raise SchemaError(f"{where}[{i}].login={a.get('login')!r} is not a GitHub login", path=path,
                              hint="an app identity is <app-slug>[bot]; a machine user is its plain login")
        if a.get("type") not in types:
            raise SchemaError(f"{where}[{i}] ({login}) type={a.get('type')!r} is invalid", path=path,
                              hint=f"use one of: {', '.join(types)}")
        if not str(a.get("model") or "").strip():
            raise SchemaError(f"{where}[{i}] ({login}) needs a model (stamps record it)", path=path,
                              hint="set model: <the model id the agent runs>")
        if login in seen:
            raise SchemaError(f"{where}: {login} is listed twice", path=path, hint="keep one entry")
        seen.add(login)
        out.append({**a, "login": login})
    return out


def gate_keyed(lock: dict[str, Any], act: str) -> bool:
    """True when the contract's autonomy default keys an act by gate first (sign: {gate: {kind: …}})."""
    entry = ((lock.get("autonomy") or {}).get("default") or {}).get(act)
    return isinstance(entry, dict) and any(isinstance(v, dict) for v in entry.values())


def signed_gates(lock: dict[str, Any]) -> list[str]:
    """Gates a decider signs (a gate-keyed autonomy act names one of these)."""
    return [g for g, d in (lock.get("gates") or {}).items() if d.get("decider") not in (None, "none")]


def _autonomy(lock, key, spec, value, *, where, path, teams, **_):
    contract = lock.get("autonomy") or {}
    acts, values = list(contract.get("acts") or []), list(contract.get("values") or [])
    kinds = ["*", *(lock.get("kinds") or [])]
    gates = ["*", *signed_gates(lock)]
    if not isinstance(value, dict):
        raise SchemaError(f"{where} must map an act ({', '.join(acts)}) to who may do it", path=path,
                          hint=f"e.g. {where}: {{verify: {{'*': agent}}}}")

    def by_kind(m: Any, w: str) -> dict[str, str]:
        if not isinstance(m, dict) or not m:
            raise SchemaError(f"{w} must map a kind (or '*') to {' | '.join(values)}", path=path,
                              hint=f"e.g. {w}: {{'*': {values[0] if values else 'human'}}}")
        for k, v in m.items():
            if k not in kinds:
                raise SchemaError(f"{w}.{k}: {k!r} is not a kind", path=path,
                                  hint=f"use '*' or one of: {', '.join(kinds[1:])}")
            if v not in values:
                raise SchemaError(f"{w}.{k}={v!r} is invalid", path=path, hint=f"use one of: {', '.join(values)}")
        return dict(m)

    out: dict[str, Any] = {}
    lanes = ["*", *(lock.get("lanes") or {})]
    for act, rule in value.items():
        if act == "authorize":  # who drives a lane: keyed by lane, not kind
            if not isinstance(rule, dict) or not rule:
                raise SchemaError(f"{where}.authorize must map a lane (or '*') to {' | '.join(values)}", path=path,
                                  hint=f"e.g. {where}.authorize: {{spec: agent, build: agent}}")
            for lane, v in rule.items():
                if lane not in lanes:
                    raise SchemaError(f"{where}.authorize.{lane}: {lane!r} is not a lane", path=path,
                                      hint=f"use '*' or one of: {', '.join(lanes[1:])}")
                if v not in values:
                    raise SchemaError(f"{where}.authorize.{lane}={v!r} is invalid", path=path,
                                      hint=f"use one of: {', '.join(values)}")
            out[act] = dict(rule)
            continue
        if act not in acts:
            raise SchemaError(f"{where}.{act}: {act!r} is not an act of the contract", path=path,
                              hint=f"use one of: {', '.join(acts)}")
        if gate_keyed(lock, act):
            if not isinstance(rule, dict) or not rule:
                raise SchemaError(f"{where}.{act} must map a gate (or '*') to {{kind: {' | '.join(values)}}}",
                                  path=path, hint=f"e.g. {where}.{act}: {{spec: {{'*': agent}}}}")
            for gate in rule:
                if gate not in gates:
                    raise SchemaError(f"{where}.{act}.{gate}: {gate!r} is not a gate a decider signs", path=path,
                                      hint=f"use '*' or one of: {', '.join(gates[1:])}")
            out[act] = {g: by_kind(m, f"{where}.{act}.{g}") for g, m in rule.items()}
        else:
            out[act] = by_kind(rule, f"{where}.{act}")
    return out


# shape checks: by the contract's shape string where it is generic, by key where the shape is specific
_SHAPES: dict[str, Callable[..., Any]] = {
    "team": _team,
    "branch-role: [check-name]": _required_checks,
}
_SHAPE_KEYS: dict[str, Callable[..., Any]] = {
    "kind_flows": _kind_flows,
    "agents": _agents,
    "autonomy": _autonomy,
}


def _validate_key(lock: dict[str, Any], key: str, spec: dict[str, Any], value: Any, *, where: str, path: str,
                  teams: set[str], **extra: Any) -> Any:
    if spec.get("preflight") == "launchpad":
        if value != spec.get("default"):
            raise SchemaError(f"{where}: launchpad checks {spec.get('requirement')} at preflight; it is not a setting",
                              path=path, hint=f"remove {where} from the governance file")
        return value
    allowed = _values(lock, spec)
    if allowed is not None:
        if value not in allowed:
            shown = " | ".join(str(v).lower() if isinstance(v, bool) else str(v) for v in allowed)
            default = contract_default(lock, key)
            raise SchemaError(f"{where}={value!r} is invalid", path=path,
                              hint=f"use one of: {shown}  (default: "
                                   f"{str(default).lower() if isinstance(default, bool) else default})")
        return value
    check = _SHAPE_KEYS.get(key) or _SHAPES.get(str(spec.get("shape") or ""))
    if check is None:  # the contract declares a key this launchpad cannot check
        raise SchemaError(f"the delivery contract declares governance key {key!r} (shape {spec.get('shape')!r}), "
                          f"which this launchpad does not know", path=path,
                          hint="install a newer launchpad release, or pin a prayog-skills release whose contract this one sets up")
    return check(lock, key, spec, value, where=where, path=path, teams=teams, **extra)


def contract_keys(lock: dict[str, Any], scope: str) -> dict[str, dict[str, Any]]:
    """The contract's governance keys of one scope (repo | programme), in contract order."""
    return {k: v for k, v in (lock.get("governance") or {}).items() if v.get("scope") == scope}


def unknown_contract_keys(lock: dict[str, Any]) -> list[str]:
    """Contract governance keys this launchpad has no check for ([] when it knows them all)."""
    def known(k: str, spec: dict[str, Any]) -> bool:
        if spec.get("preflight") == "launchpad":
            return spec.get("requirement") in PREFLIGHT_REQUIREMENTS
        if k == "item_ids":  # the evaluator must be able to check every placeholder the contract lists
            from launchpad.v3.policy_eval import known_placeholder
            if not all(known_placeholder(p) for p in item_id_placeholders(lock)):
                return False
        return _values(lock, spec) is not None or k in _SHAPE_KEYS or str(spec.get("shape") or "") in _SHAPES
    return [k for k, spec in (lock.get("governance") or {}).items() if not known(k, spec)]


def _bypass(lock, key, spec, value, *, where, path, teams, agents=()):
    shape = str(spec.get("shape") or "")
    fields = [f.split(":")[0].strip() for f in shape_fields(shape)]
    types, modes = shape_options(shape, "type"), shape_options(shape, "mode")
    if not isinstance(value, list):
        raise SchemaError(f"{where} must be a list of actors", path=path,
                          hint=f"e.g. {where}: [{{type: org-admin}}]  (types: {', '.join(types)})")
    forbidden = "bypass" in ((lock.get("agents") or {}).get("forbidden_rights") or [])
    agent_logins = {a["login"] for a in agents}
    out: list[dict[str, str]] = []
    for i, entry in enumerate(value):
        w = f"{where}[{i}]"
        if isinstance(entry, dict) and entry.get("type") == "user":
            who = entry.get("actor") or "<login>"
            raise SchemaError(f"{w}: GitHub repository rulesets cannot exempt a single user ({who}) — put {who} in a "
                              f"team and declare it under bypass: as a team", path=path,
                              hint=f"put {who} in a team and declare {{type: team, actor: <team>}}, "
                                   f"or {{type: org-admin}} for org owners")
        if not isinstance(entry, dict) or entry.get("type") not in types or set(entry) - set(fields):
            raise SchemaError(f"{w} must be {{{', '.join(fields)}}}", path=path,
                              hint=f"type: {' | '.join(types)}; mode: {' | '.join(modes)}")
        kind, actor = entry["type"], str(entry.get("actor") or "").strip()
        mode = str(entry.get("mode") or modes[0])
        if mode not in modes:
            raise SchemaError(f"{w}.mode={mode!r} is invalid", path=path, hint=f"use one of: {', '.join(modes)}")
        if kind not in BYPASS_ACTOR_TYPES:
            raise SchemaError(f"{w}: this launchpad cannot write bypass type {kind!r}", path=path,
                              hint="install a newer launchpad release, or pin a prayog-skills release whose contract this one sets up")
        if kind == "org-admin":
            if actor:
                raise SchemaError(f"{w}: org-admin takes no actor", path=path, hint="drop actor:")
        elif not actor:
            raise SchemaError(f"{w}: type {kind} needs an actor", path=path,
                              hint={"team": "name a team from teams:", "integration": "name the GitHub App slug",
                                    "repository-role": "name a repository role, e.g. maintain"}.get(kind, "name the actor"))
        if kind == "team" and actor not in teams:
            raise SchemaError(f"{w}: team {actor!r} is not declared under teams:", path=path,
                              hint="declare it under teams: first, or name a declared team")
        if forbidden and kind == "integration" and ({actor, f"{actor}[bot]"} & agent_logins):
            raise SchemaError(f"{w}: {actor} is an agent identity, and agents never hold bypass "
                              f"(agents.forbidden_rights)", path=path,
                              hint=f"remove {w}; agents merge through the policy checks like everyone else")
        out.append({"type": kind, "actor": actor, "mode": mode, "actor_type": BYPASS_ACTOR_TYPES[kind],
                    "bypass_mode": BYPASS_GITHUB_MODES.get(mode, mode)})
    return out


_SHAPE_KEYS["bypass"] = _bypass


# ── item ids: per-kind formats and the codes they name ───────────────────────


def suggest_code(name: str, prefix: str = "", pattern: str = r"^[A-Z][A-Z0-9]{1,9}$") -> str:
    """A code recommended from a name: the initials of its hyphen-joined words, or the one word upper-cased,
    after dropping the programme prefix (`shop-api` with prefix `shop` → API; `order-service` → OS)."""
    rest = name[len(prefix):] if prefix and name.startswith(prefix + "-") else name
    words = [w for w in re.split(r"[^A-Za-z0-9]+", rest) if w]
    while words and not words[0][0].isalpha():
        words.pop(0)
    if not words:
        return ""
    code = ("".join(w[0] for w in words) if len(words) > 1 else words[0]).upper()
    if len(code) < 2:
        code = (code + words[0][1:2].upper()) if len(words[0]) > 1 else ""
    code = code[:10]
    return code if re.fullmatch(pattern, code) else ""


def _common_prefix(names: list[str]) -> str:
    """The hyphen-joined words every repo name starts with (`shop-meta`, `shop-api` → shop), when there are
    at least two names and every name has more after it."""
    if len(names) < 2:
        return ""
    split = [n.split("-") for n in names]
    out: list[str] = []
    for words in zip(*split):
        if len(set(words)) != 1:
            break
        out.append(words[0])
    if any(len(s) <= len(out) for s in split):
        out = out[:-1] if out else out
    return "-".join(out)


def code_pattern(lock: dict[str, Any], spec: dict[str, Any]) -> str:
    """A code key's pattern: a lock path (`item_id.code_pattern`) resolves; anything else is the pattern."""
    pattern = str(spec.get("pattern") or "")
    return str(lock_value(lock, pattern) or pattern)


def _code(lock, key, spec, value, *, where, path, **_):
    pattern = code_pattern(lock, spec)
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        example = suggest_code(str(value or ""), pattern=pattern) or "SHOP"
        raise SchemaError(f"{where}={value!r} is not a code", path=path,
                          hint=f"write capitals and digits, starting with a letter ({pattern}), e.g. "
                               f"{where.rsplit('.', 1)[-1]}: {example}")
    return value


def item_id_placeholders(lock: dict[str, Any]) -> list[str]:
    return [str(p) for p in (lock.get("item_id") or {}).get("placeholders") or []]


def _item_ids(lock, key, spec, value, *, where, path, **_):
    """item_ids: each key a kind or '*', each value a format naming only the contract's placeholders (a run of
    3 or more n counts as {nnn}) that, rendered with sample values, is an item id within max_length."""
    from launchpad.v3.policy_eval import known_placeholder, placeholders, render_item_id
    contract = lock.get("item_id") or {}
    allowed = item_id_placeholders(lock)
    runs = any(re.fullmatch(r"n+", p) for p in allowed)
    shown = ", ".join("{" + p + "}" for p in allowed)
    kinds = ["*", *(lock.get("kinds") or [])]
    if not isinstance(value, dict):
        raise SchemaError(f"{where} must map a kind (or '*') to an id format", path=path,
                          hint=f"e.g. {where}: {{spike: 'SPK-{{repo}}-{{issue}}'}}  (placeholders: {shown})")
    limit = int(contract.get("max_length") or 64)
    for kind, fmt in value.items():
        w = f"{where}.{kind}"
        if kind not in kinds:
            raise SchemaError(f"{w}: {kind!r} is not a kind of the contract", path=path,
                              hint=f"use '*' or one of: {', '.join(kinds[1:])}")
        if not isinstance(fmt, str) or not fmt.strip():
            raise SchemaError(f"{w} must be an id format", path=path, hint=f"e.g. {w}: 'X-{{prog}}-{{nnn}}'")
        bad = [p for p in placeholders(fmt)
               if p not in allowed and not (runs and re.fullmatch(r"n{3,}", p) and known_placeholder(p))]
        if bad:
            raise SchemaError(f"{w}={fmt!r} names {', '.join('{' + p + '}' for p in bad)}, which is not a "
                              f"placeholder", path=path, hint=f"use only: {shown} ({{nnn}}: 3 or more n)")
        sample_kind = kind if kind != "*" else "chore"
        sample = render_item_id(fmt, sample_kind, prog="SHOP", repo="API", issue=31, number=7)
        if not re.fullmatch(str(contract.get("pattern") or ".*"), sample):
            raise SchemaError(f"{w}={fmt!r} renders {sample}, which is not an item id ({contract.get('pattern')})",
                              path=path, hint=f"join letters and digits with hyphens, at least two parts, e.g. "
                                              f"{w}: '{{KIND}}-{{prog}}-{{nnn}}'")
        if len(sample) > limit:
            raise SchemaError(f"{w}={fmt!r} renders {sample}, longer than {limit} characters", path=path,
                              hint="shorten the literal text of the format")
    return {str(k): str(v) for k, v in value.items()}


_SHAPES["code"] = _code
_SHAPE_KEYS["item_ids"] = _item_ids


# ── launchpad mechanics: decider_source ──────────────────────────────────────


def _validate_decider_source(value: Any, *, path: str) -> dict[str, str]:
    if value is None:
        return {"type": DECIDER_SOURCES[0]}
    if not isinstance(value, dict) or value.get("type") not in DECIDER_SOURCES or set(value) - {"type", "secret"}:
        raise SchemaError("decider_source must be {type: generated} or {type: app-token, secret: <NAME>}", path=path,
                          hint="generated (default): launchpad writes the decider list into .github/prayog/policy.json "
                               "and status checks it against the teams; app-token: the policy checks read team "
                               "membership with a GitHub App token stored in a repo secret")
    if value["type"] == "app-token":
        secret = str(value.get("secret") or "")
        if not _SECRET_RE.match(secret):
            raise SchemaError(f"decider_source.secret={value.get('secret')!r} is not a secret name", path=path,
                              hint="name the Actions secret that holds the App token, e.g. secret: POLICY_APP_TOKEN")
        return {"type": "app-token", "secret": secret}
    if value.get("secret"):
        raise SchemaError("decider_source: type generated takes no secret", path=path, hint="drop secret:")
    return {"type": "generated"}


class GovernanceSchema:
    """Validated, normalised representation of governance-<org>.yaml."""

    def __init__(self, raw: dict[str, Any], *, path: str = "", lock: dict[str, Any] | None = None) -> None:
        self._path = path
        self._lock = lock if lock is not None else _lock()
        self.org: str = ""
        self.stack_profiles: dict[str, str] = {}
        self.teams: list[TeamEntry] = []
        self.repos: dict[str, RepoEntry] = {}
        self.policy: dict[str, Any] = {}
        self.project_board: dict[str, Any] = {}
        self.tracker: dict[str, Any] = {}
        self.settings: dict[str, Any] = {}
        self.decider_source: dict[str, str] = {"type": DECIDER_SOURCES[0]}
        self._validate(raw)

    def _validate(self, raw: dict[str, Any]) -> None:
        p = self._path
        lock = self._lock
        programme_keys = contract_keys(lock, "programme")
        repo_keys = contract_keys(lock, "repo")
        unknown = sorted(set(raw) - set(_BASE_KEYS) - set(programme_keys) - set(_LAUNCHPAD_KEYS))
        if unknown:
            hint = "remove them; governance takes: " + ", ".join([*_BASE_KEYS[2:], *programme_keys, *_LAUNCHPAD_KEYS])
            scoped = [k for k in unknown if k in repo_keys]
            if scoped:
                hint = f"{', '.join(scoped)} is set per repo: move it under repos.<name>"
            raise SchemaError(f"governance has unknown keys: {', '.join(unknown)}", path=p, hint=hint)

        org = str(raw.get("org") or "").strip()
        if not org:
            raise SchemaError(
                "governance YAML missing required field 'org'",
                path=p,
                hint="Set org: to match your programme.yaml org (e.g. 'apex-common')",
            )
        self.org = org

        stacks_raw = raw.get("stack_profiles") or {}
        if not isinstance(stacks_raw, dict):
            raise SchemaError("'stack_profiles' must be a mapping", path=p)
        self.stack_profiles = {k: str(v) for k, v in stacks_raw.items()}

        teams_raw = raw.get("teams") or []
        if not isinstance(teams_raw, list):
            raise SchemaError("'teams' must be a list", path=p)
        self.teams = [TeamEntry(t, idx=i, path=p, lock=lock) for i, t in enumerate(teams_raw)]
        known_teams = {t.name for t in self.teams}

        repos_raw = raw.get("repos") or {}
        if not isinstance(repos_raw, dict):
            raise SchemaError("'repos' must be a mapping", path=p)
        for repo_name, repo_data in repos_raw.items():
            if not isinstance(repo_data, dict):
                raise SchemaError(f"repos.{repo_name!r} must be a mapping", path=p)
            self.repos[repo_name] = RepoEntry(
                repo_name,
                repo_data,
                known_stacks=set(self.stack_profiles),
                known_teams=known_teams,
                path=p,
                lock=lock,
                repo_keys=repo_keys,
            )

        for key, spec in programme_keys.items():  # agents first: bypass refuses an agent
            if key in raw:
                self.settings[key] = _validate_key(lock, key, spec, raw[key], where=key, path=p, teams=known_teams,
                                                   agents=self.agents)
        self._check_required_codes(p)
        self.decider_source = _validate_decider_source(raw.get("decider_source"), path=p)

        self.policy = dict(raw.get("policy") or {})
        unknown = sorted(set(self.policy) - {"integration_branch", "release_branch"})
        if unknown:
            raise SchemaError(f"policy.{unknown[0]} is not a policy key", path=p,
                              hint="policy takes integration_branch (also the GitHub default branch) and release_branch")
        tracker_raw = raw.get("tracker") or {}
        if tracker_raw and not isinstance(tracker_raw, dict):
            raise SchemaError("'tracker' must be a mapping", path=p)
        self.tracker = dict(tracker_raw)
        pb_raw = raw.get("project_board") or {}
        if pb_raw and not isinstance(pb_raw, dict):
            raise SchemaError("'project_board' must be a mapping", path=p)
        self.project_board = dict(pb_raw)
        number_raw = self.project_board.get("number")
        if number_raw is not None and str(number_raw).strip() != "":
            try:
                self.project_board["number"] = int(number_raw)
            except (TypeError, ValueError) as exc:
                raise SchemaError(
                    "project_board.number must be an integer",
                    path=p,
                    hint="Example: number: 3",
                ) from exc

    def _check_required_codes(self, p: str) -> None:
        """A code key (`required_when: '{prog}'`) must be set once an effective id format names its placeholder;
        repo codes are distinct ({repo} names the repo that holds the intake issue)."""
        formats = self.item_ids
        for key, spec in (self._lock.get("governance") or {}).items():
            needed = str(spec.get("required_when") or "")
            using = [k for k, f in formats.items() if needed and needed in f]
            if not using:
                continue
            why = f"the item id format of {', '.join(using)} names {needed}"
            drop = f"or drop {needed} from those formats under item_ids:"
            if spec.get("scope") == "programme" and key not in self.settings:
                raise SchemaError(f"{key} is required: {why}", path=p,
                                  hint=f"set {key}: {suggest_code(self.programme_slug()) or 'SHOP'} (capitals and digits, "
                                       f"{code_pattern(self._lock, spec)}), {drop}")
            if spec.get("scope") == "repo":
                prefix = _common_prefix(list(self.repos))
                for name, entry in self.repos.items():
                    if key not in entry.settings:
                        raise SchemaError(f"repos.{name}.{key} is required: {why}", path=p,
                                          hint=f"set repos.{name}.{key}: {suggest_code(name, prefix) or 'API'} "
                                               f"(capitals and digits, {code_pattern(self._lock, spec)}), {drop}")
                seen: dict[str, str] = {}
                for name, entry in self.repos.items():
                    code = str(entry.settings[key])
                    if code in seen:
                        raise SchemaError(f"repos.{name}.{key}={code!r} is also the code of {seen[code]}", path=p,
                                          hint=f"give each repo its own {key}: {needed} must name one repo")
                    seen[code] = name

    def programme_slug(self) -> str:
        """The programme's slug, the name a programme code is recommended from: programme.yaml's (beside this
        governance file), else the words every repo name starts with (`shop-meta`, `shop-api` → shop), else the
        org."""
        prog = Path(self._path).parent / "programme.yaml" if self._path else None
        if prog is not None and prog.is_file():
            try:
                raw = yaml.safe_load(prog.read_text(encoding="utf-8")) or {}
            except (OSError, yaml.YAMLError):
                raw = {}
            if isinstance(raw, dict):
                slug = str(raw.get("programme_slug") or "").strip()
                name = str(raw.get("programme") or "").strip()
                if slug or name:
                    return slug or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        return _common_prefix(list(self.repos)) or self.org

    # ── getters (defaults from the contract) ─────────────────────────────────

    @property
    def item_ids(self) -> dict[str, str]:
        """The effective id format per kind: the contract's formats with the programme's item_ids over them."""
        return {**dict(contract_default(self._lock, "item_ids") or {}), **(self.settings.get("item_ids") or {})}

    @property
    def programme_code(self) -> str:
        return str(self.settings.get("programme_code") or "")

    @property
    def repo_codes(self) -> dict[str, str]:
        """{repo: code} for every repo that sets one."""
        return {n: str(r.settings["code"]) for n, r in self.repos.items() if r.settings.get("code")}

    @property
    def team_names(self) -> list[str]:
        return [t.name for t in self.teams]

    def setting(self, key: str, repo: str | None = None) -> Any:
        """A contract governance key's value: the repo's (repo scope) or the programme's, else the default."""
        given = (self.repos[repo].settings if repo is not None and repo in self.repos else self.settings)
        return given[key] if key in given else contract_default(self._lock, key)

    def task_gate(self, repo: str) -> str:
        return str(self.setting("task_gate", repo))

    def task_gate_needs(self, repo: str) -> list[str]:
        """What a task PR into the repo's feature branch needs at its task-gate level."""
        levels = (self._lock.get("task_gates") or {}).get("levels") or {}
        return list((levels.get(self.task_gate(repo)) or {}).get("needs") or [])

    def wave_signoff(self, repo: str) -> str:
        return str(self.setting("wave_signoff", repo))

    def required_checks(self, repo: str) -> dict[str, list[str]]:
        """The programme's own required check names per branch role, for one repo: the repo's
        required_checks when it sets them (`{}` requires none), else the contract default plus, in a repo that
        gets the seeded CI workflow, its jobs (the `ci` job) on every branch role whose pull requests it runs
        on. A meta repo gets no seeded CI workflow (apply-harness seeds it into code repos only), so nothing
        there posts `ci` and it is not required."""
        entry = self.repos.get(repo)
        if entry is not None and "required_checks" in entry.settings:
            return dict(entry.settings["required_checks"] or {})
        out = {r: list(c) for r, c in (contract_default(self._lock, "required_checks") or {}).items()}
        if not seeds_ci(entry.role if entry else ""):
            return out
        for role, checks in seeded_ci_checks(self._lock).items():
            out[role] = list(dict.fromkeys([*out.get(role, []), *checks]))
        return out

    def check_apps(self, repo: str) -> dict[str, str]:
        """The repo's required checks that a GitHub App other than GitHub Actions posts: {check: App slug}."""
        entry = self.repos.get(repo)
        return dict(entry.check_apps) if entry else {}

    def code_owners_extra(self, repo: str) -> list[str]:
        """The repo's programme CODEOWNERS lines, owners bound to @org/team when they name a declared team."""
        entry = self.repos.get(repo)
        out = []
        for line in (entry.code_owners_extra if entry else []):
            path, owner, *rest = line.split()
            name = owner.lstrip("@")
            if "/" not in name and name in self.team_names:
                owner = f"@{self.org}/{name}"
            out.append(" ".join([path, owner, *rest]))
        return out

    def kind_flow(self, kind: str) -> dict[str, Any]:
        """The contract's kind flow for a kind with the programme's overrides (flow, integrate_decider)."""
        base = dict((self._lock.get("kind_flows") or {}).get(kind) or {})
        return {**base, **(self.settings.get("kind_flows") or {}).get(kind, {})}

    @property
    def agents(self) -> list[dict[str, Any]]:
        return list(self.settings.get("agents") or contract_default(self._lock, "agents") or [])

    @property
    def agent_logins(self) -> list[str]:
        return [a["login"] for a in self.agents]

    @property
    def bypass(self) -> list[dict[str, str]]:
        """The declared ruleset bypass actors (type, actor, mode, plus GitHub's actor_type and bypass_mode);
        apply-rulesets writes them and never drops them."""
        return list(self.settings.get("bypass") or [])

    @property
    def verify_independent(self) -> bool:
        return bool(self.setting("verify_independent"))


    @property
    def verifiers(self) -> str:
        """The verifier team, or "none" (no separate verifier team)."""
        return str(self.setting("verifiers") or "none")

    def autonomy_for(self, act: str, kind: str, gate: str | None = None) -> str:
        """Who may do an act for a kind (and gate, for a gate-keyed act): human | agent.

        The programme's rule wins over the contract default; within each, the most specific match
        wins (gate before '*', then kind before '*')."""
        default = (self._lock.get("autonomy") or {}).get("default") or {}
        for source in (self.settings.get("autonomy") or {}, default):
            rule = source.get(act)
            if rule is None:
                continue
            if gate_keyed(self._lock, act):
                levels = [rule[g] for g in (gate, "*") if g is not None and isinstance(rule.get(g), dict)]
            else:
                levels = [rule]
            for level in levels:
                for k in (kind, "*"):
                    if k in level:
                        return str(level[k])
        return str(((self._lock.get("autonomy") or {}).get("values") or ["human"])[0])

    def authorize_for(self, lane: str) -> str:
        """Who drives a lane — human | agent: the programme's autonomy.authorize, else the contract's; the lane's
        own key wins over '*'."""
        for rule in ((self.settings.get("autonomy") or {}).get("authorize") or {},
                     (self._lock.get("autonomy") or {}).get("authorize") or {}):
            for key in (lane, "*"):
                if key in rule:
                    return str(rule[key])
        return str(((self._lock.get("autonomy") or {}).get("values") or ["human"])[0])

    def autonomy_summary(self) -> dict[str, str]:
        """The programme-wide ('*') answer per act, for status and the interview."""
        acts = (self._lock.get("autonomy") or {}).get("acts") or []
        return {act: self.autonomy_for(act, "*", "*" if gate_keyed(self._lock, act) else None) for act in acts}

    def as_dict(self) -> dict[str, Any]:
        return {
            "apiVersion": API_VERSION,
            "kind": KIND,
            "org": self.org,
            "stack_profiles": self.stack_profiles,
            "teams": [{"name": t.name, "description": t.description, "privacy": t.privacy} for t in self.teams],
            "repos": {
                name: {
                    "stack": r.stack,
                    "teams": r.teams,
                    "visibility": r.visibility,
                    "description": r.description,
                    **({"role": r.role} if r.role else {}),
                    **r.settings,
                    **({"code_owners_extra": r.code_owners_extra} if r.code_owners_extra else {}),
                    **({"check_apps": r.check_apps} if r.check_apps else {}),
                }
                for name, r in self.repos.items()
            },
            "policy": self.policy,
            "project_board": self.project_board,
            **({"tracker": self.tracker} if self.tracker else {}),
            **{k: v for k, v in self.settings.items() if k != "bypass"},
            **({"bypass": [{k: b[k] for k in ("type", "actor", "mode") if b[k]} for b in self.bypass]}
               if self.bypass else {}),
            **({"decider_source": self.decider_source} if self.decider_source["type"] != "generated" else {}),
        }


def load_governance(path: str | Path) -> GovernanceSchema:
    """Load and validate a governance-<org>.yaml from *path*."""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise SchemaError(f"Governance YAML not found: {p}")
    with p.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    if not isinstance(raw, dict):
        raise SchemaError(f"Governance YAML must be a YAML mapping: {p}")
    return GovernanceSchema(raw, path=str(p))
