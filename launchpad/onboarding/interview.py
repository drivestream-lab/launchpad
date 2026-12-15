"""Greenfield onboard interview — day-1 meta config from operator answers.

Flow:
  1. Programme name / slug / GitHub org / workspace
  2. The channel (stable | pre-release) and the prayog-skills ref to pin (default:
     the recorded pin for that channel), then one team
     per decider the pinned delivery contract names, and each team's members
  3. The governance the contract declares (`governance:` in the lock), each
     with its options and a recommendation: task gate, wave sign-off,
     required checks, agent identities, autonomy (always asked — never
     applied silently), verifiers, independence, kind flows, item id formats
     and the programme and repo codes they name, bypass actors, decider
     source, extra CODEOWNERS lines
  4. Creates <workspace>/<slug>-meta/config/ with all 5 YAML files
  5. Patches ~/.config/launchpad/clients.yaml with path + workspace
  6. Writes env.d/<slug>.env stub; prints NEXT

prayog-skills decides the delivery: the deciders come from the contract lock
shipped with launchpad, never from this file. The programme answers only who
and where: team slugs, their members, the org, the workspace and the pin.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Callable, TextIO

import yaml

from launchpad.clients import CLIENTS_FILE, CONFIG_DIR, ENV_D_DIR
from launchpad.ui import format_next_box, shorten_path

_SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")
_LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")


# ─── Prompt helpers ─────────────────────────────────────────────────────────


def _ask(
    label: str,
    default: str = "",
    *,
    required: bool = True,
    input_fn: Callable[[str], str] | None = None,
    out: TextIO = sys.stdout,
) -> str:
    reader = input_fn or input
    hint = f" [{default}]" if default else ""
    while True:
        value = reader(f"  {label}{hint}: ").strip()
        if not value:
            if default:
                return default
            if required:
                out.write("    (required)\n")
                continue
            return ""
        return value


def _ask_slug(
    label: str,
    default: str = "",
    *,
    input_fn: Callable[[str], str] | None = None,
    out: TextIO = sys.stdout,
) -> str:
    reader = input_fn or input
    while True:
        hint = f" [{default}]" if default else ""
        value = reader(f"  {label}{hint}: ").strip() or default
        if not value:
            out.write("    (required)\n")
            continue
        if not _SLUG_RE.match(value):
            out.write("    Must be lowercase [a-z][a-z0-9-]+\n")
            continue
        return value


def _derive_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


# ─── 5-YAML renderer ────────────────────────────────────────────────────────


def _render_programme(slug: str, programme: str, org: str, meta_repo: str) -> str:
    return f"""\
apiVersion: launchpad/v1
kind: Programme
programme: {programme}
programme_slug: {slug}
org: {org}
meta_repo: {meta_repo}
forge:
  provider: github
"""


def _team_desc(team: str, delivery_roles: dict[str, str]) -> str:
    signs = sorted(d for d, t in delivery_roles.items() if t == team)
    return "Signs: " + ", ".join(signs) if signs else ""


def _yaml_block(data: dict[str, Any]) -> str:
    """Block style at the top level (a mapping of scalars would otherwise dump as one `{a: b}` line with no
    key); nested collections of scalars stay on one line."""
    flat = all(not isinstance(v, (dict, list)) for v in data.values())
    return yaml.safe_dump(data, sort_keys=False, default_flow_style=False if flat else None, width=100).rstrip("\n")


def _render_governance(org: str, meta_repo: str, *, delivery_roles: dict[str, str],
                       members: dict[str, list[str]], programme: str = "", visibility: str = "public",
                       governance: dict[str, Any] | None = None, repo_settings: dict[str, Any] | None = None,
                       app_settings: dict[str, Any] | None = None) -> str:
    """governance-<org>.yaml. `governance` holds the programme keys, `repo_settings` the meta repo's own
    keys, `app_settings` the per-repo answers for app repos (written into the Day-N repo example)."""
    import json
    programme = programme or org
    teams = list(dict.fromkeys(delivery_roles.values()))
    team_block = "".join(
        f"  - name: {t}\n    description: \"{_team_desc(t, delivery_roles)}\"\n    privacy: closed\n"
        f"    members: {json.dumps(members.get(t) or [])}\n" for t in teams)
    meta_extra = "".join(f"    {line}\n" for line in _yaml_block(repo_settings).splitlines()) if repo_settings else ""
    app_example = "".join(f"  #   {line}\n" for line in _yaml_block(app_settings).splitlines()) if app_settings else ""
    programme_block = (_yaml_block(governance) + "\n") if governance else ""
    return f"""\
apiVersion: launchpad/v1
kind: GovernanceConfig

# Day 1: meta repo only.
# Add app repos incrementally (Day N) by adding repo blocks.
org: {org}

stack_profiles:
  meta-pm: Programme management meta repo
  # Add a stack for each technology profile you use; each needs a harness profile.
  # python-backend: Python / FastAPI microservice
  # nextjs-frontend: Next.js frontend or BFF
  # terraform-iac: Terraform infrastructure-as-code

# One team per decider of the pinned delivery contract (delivery_roles in the
# harness config binds them); init-client creates each team (visible, as the
# contract asks), adds its members and grants it write access on the repos that list it.
teams:
{team_block}
repos:
  {meta_repo}:
    stack: meta-pm
    role: meta
    teams: [{', '.join(teams)}]
    visibility: {visibility}
    description: "Meta repo of {programme}"
{meta_extra}
  # ─── Day N — an app repo, with the task gate and wave sign-off you chose ──
  # <repo-name>:
  #   stack: python-backend
  #   role: service
  #   teams: [{', '.join(teams)}]
  #   visibility: {visibility}
{app_example}
# Governance the delivery contract declares (docs/SCHEMA.md lists each key,
# its options and its default). The interview asked each one.
{programme_block}
# Branch names for the contract's branch roles. The integration branch is the
# GitHub default branch (GitHub loads the policy workflows from it). Branch
# rules come from the contract's rulesets (launchpad apply-rulesets).
policy:
  integration_branch: develop
  release_branch: main

project_board:
  enabled: true
  name: {json.dumps(programme)}
"""


def _render_harness(org: str, *, contract: str, delivery_roles: dict[str, str], ref: str,
                    meta_repo: str, channel: str) -> str:
    roles = "".join(f"  {d}: {t}\n" for d, t in delivery_roles.items())
    return f"""\
apiVersion: launchpad/v1
kind: HarnessConfig
org: {org}

# The delivery contract and its deciders come from prayog-skills at the pin;
# each decider is bound to the team that signs for it.
delivery_contract: {contract}
# stable: release tags only; pre-release: rc tags and branches (work in progress).
channel: {channel}
delivery_roles:
{roles}
profiles:
  meta-pm:
    skills:
      - repo: prayog-skills
        ref: {ref}
    skill_runtimes:
      - .agents/skills
      - .claude/skills

  # ─── Day N — add a profile when you add a repo of that stack ─────────────
  # (stack → constitution repo: docs/SCHEMA.md, Stacks; the ref is a tag)
  # python-backend:
  #   constitution:
  #     repo: python-services-rules
  #     ref: <tag>
  #   skills:
  #     - repo: prayog-skills
  #       ref: {ref}
  #   skill_runtimes: [.agents/skills, .claude/skills]
  # nextjs-frontend:
  #   constitution:
  #     repo: nextjs-bff-rules
  #     ref: <tag>
  #   skills:
  #     - repo: prayog-skills
  #       ref: {ref}
  #   skill_runtimes: [.agents/skills, .claude/skills]

repos:
  {meta_repo}: meta-pm
"""


def _render_scaffold(org: str) -> str:
    return f"""\
apiVersion: launchpad/v1
kind: ScaffoldConfig

# Scaffold is optional and entirely YAML-driven.
# Enable a block and fill in template + ref + context, then run:
#   launchpad apply-scaffold --meta --apply
org: {org}

meta:
  enabled: false
  engine: cookiecutter
  # template: gh:drivestream-lab/tenant-meta-foundation
  # ref: v0.1.0
  # context:
  #   meta_repo: <meta-repo>
  #   client_id: <slug>
  #   display_name: <Programme name>
  #   org: {org}
  #   forge_type: github

# App repos — add a block for each repo when you are ready to scaffold.
repos: {{}}

  # ── Python / FastAPI microservice ───────────────────────────────────────
  # <repo-name>:
  #   enabled: true
  #   engine: cookiecutter
  #   template: gh:drivestream-lab/python-fastapi-foundation
  #   ref: v0.3.5
  #   context:
  #     service_name: <repo-name>
  #     service_description: <one line>
  #     default_port: "8000"

  # ── Next.js BFF / frontend ───────────────────────────────────────────────
  # <repo-name>:
  #   enabled: true
  #   engine: cookiecutter
  #   template: gh:drivestream-lab/nextjs-bff-foundation
  #   ref: v0.1.0
  #   context:
  #     portal_name: <repo-name>
  #     portal_description: <one line>
  #     default_port: "3000"
  #     upstream_service_name: <api-repo-name>
  #     auth_mode: dev-stub
"""


def _render_catalog(org: str, meta_repo: str, *, teams: list[str]) -> str:
    return f"""\
apiVersion: launchpad/v1
kind: ServiceCatalog

# Required — at least one service must be listed.
# Day 1: only the meta repo is live.
# Promote app repos from 'planned' to 'live' once they are scaffolded.
org: {org}

services:
  {meta_repo}:
    stack: meta-pm
    description: Meta repo
    status: live
    teams: [{', '.join(teams)}]
    links:
      repo: https://github.com/{org}/{meta_repo}

  # ─── Day-N examples (uncomment when the repo is live) ───────────────────
  #
  # <slug>-api:
  #   stack: python-backend
  #   description: Core platform microservice
  #   status: planned
  #   teams: [<team>]
  #
  # <slug>-web:
  #   stack: nextjs-frontend
  #   description: Web UI
  #   status: planned
  #   teams: [<team>]
"""


# ─── Governance questions (from the contract's governance: block) ───────────


def _ask_choice(label: str, options: list[str], default: str, *, input_fn, out) -> str:
    while True:
        value = _ask(f"{label} ({' | '.join(options)})", default, input_fn=input_fn, out=out)
        if value in options:
            return value
        out.write(f"    One of: {', '.join(options)}\n")


def _ask_list(label: str, *, input_fn, out) -> list[str]:
    raw = _ask(label, "none", required=False, input_fn=input_fn, out=out)
    return [] if raw.strip().lower() in ("", "none") else [x.strip() for x in raw.split(",") if x.strip()]


def _parse_agent(text: str, types: list[str]) -> dict[str, str] | None:
    parts = [p.strip() for p in text.split(":", 2)]
    if len(parts) != 3 or parts[1] not in types or not parts[0] or not parts[2]:
        return None
    return {"login": parts[0].lstrip("@"), "type": parts[1], "model": parts[2]}


def _parse_bypass(text: str, teams: list[str], types: list[str]) -> dict[str, str] | None:
    """`org-admin` or `<type>:<actor>` → a governance bypass entry (types from the contract's shape)."""
    kind, _, actor = text.partition(":")
    if kind not in types or (kind == "org-admin") == bool(actor) or (kind == "team" and actor not in teams):
        return None
    return {"type": kind, **({"actor": actor} if actor else {})}


# what each item id placeholder stands for (the contract lists them in item_id.placeholders)
_PLACEHOLDER_TEXT = {"prog": "the programme code", "repo": "the code of the repo that holds the intake issue",
                     "issue": "the intake issue number", "KIND": "the kind upper-cased"}


def _placeholder_text(name: str) -> str:
    return _PLACEHOLDER_TEXT.get(name) or f"the next free number, zero-padded to {len(name)} digits"


def _ask_item_ids(lock: dict[str, Any], spec: dict[str, Any], *, slug: str, meta_repo: str, input_fn,
                  out) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The id format per kind (item_ids) and the codes the formats name (programme_code, repos.<name>.code):
    (programme keys, meta repo keys, app repo keys)."""
    from launchpad.schema.errors import SchemaError
    from launchpad.schema.governance import (_SHAPES, _item_ids, code_pattern, contract_default,
                                             item_id_placeholders, suggest_code)
    programme: dict[str, Any] = {}
    meta: dict[str, Any] = {}
    app: dict[str, Any] = {}
    formats = dict(contract_default(lock, "item_ids") or {})
    out.write("\n  Item ids (item_ids) — the id format of each kind of item. Triage proposes ids from it and the\n"
              "  policy checks refuse a branch whose id does not match its kind's format. Placeholders:\n")
    for p in item_id_placeholders(lock):
        out.write(f"    {'{' + p + '}':<8} {_placeholder_text(p)}\n")
    out.write("  The contract's formats ('*' for a kind without its own):\n")
    for kind, fmt in formats.items():
        out.write(f"    {kind:<16} {fmt}\n")
    out.write("  Recommended: keep the contract's formats (change one later in governance item_ids:).\n")
    if _ask_choice("Keep the contract's id formats", ["yes", "no"], "yes", input_fn=input_fn, out=out) == "no":
        for kind in list(formats):
            while True:
                fmt = _ask(f"{kind} id format", formats[kind], input_fn=input_fn, out=out)
                try:
                    _item_ids(lock, "item_ids", spec["item_ids"], {kind: fmt}, where="item_ids", path="")
                except SchemaError as exc:
                    out.write(f"    {str(exc).splitlines()[0]} — {exc.hint}\n")
                    continue
                formats[kind] = fmt
                break
    programme["item_ids"] = formats

    for key, key_spec in spec.items():
        needed = str(key_spec.get("required_when") or "")
        if not needed or not any(needed in f for f in formats.values()):
            continue
        pattern = code_pattern(lock, key_spec)
        check = _SHAPES[str(key_spec.get("shape"))]

        def ask_code(label: str, rec: str) -> str:
            while True:
                value = _ask(label, rec, input_fn=input_fn, out=out)
                try:
                    return check(lock, key, key_spec, value, where=key, path="")
                except SchemaError as exc:
                    out.write(f"    {exc.hint}\n")

        if key_spec.get("scope") == "programme":
            rec = suggest_code(slug, pattern=pattern)
            out.write(f"\n  Programme code ({key}) — {needed} in the id formats: capitals and digits ({pattern}).\n"
                      f"  Recommended: {rec or 'the initials of the programme'} (from {slug}).\n")
            programme[key] = ask_code("Programme code", rec)
        else:
            rec = suggest_code(meta_repo, slug, pattern=pattern)
            app_rec = suggest_code(f"{slug}-api", slug, pattern=pattern)
            out.write(f"\n  Repo codes ({key}) — {needed} in the id formats: each repo's own short code, repos.<name>.{key}\n"
                      f"  ({pattern}), from its name without the programme prefix (e.g. {app_rec} for {slug}-api).\n"
                      f"  Every repo sets one; add it to each app repo you add on Day N.\n")
            meta[key] = ask_code(f"Code for {meta_repo}", rec)
            app[key] = app_rec
    return programme, meta, app


def _ask_contract_choice(lock: dict[str, Any], key: str, values: list[Any], *, input_fn=None,
                         out: TextIO = sys.stdout) -> Any:
    """A governance key the contract lists values for, asked in the contract's words: `ask:` (the question),
    `explain:` (what it means), `recommend:` (why the default). Without them, the key's name is the question."""
    from launchpad.schema.governance import contract_default
    spec = (lock.get("governance") or {}).get(key) or {}
    shown = {(str(v).lower() if isinstance(v, bool) else str(v)): v for v in values}
    default = contract_default(lock, key)
    rec = str(default).lower() if isinstance(default, bool) else str(default)
    question = str(spec.get("ask") or key.replace("_", " ").capitalize())
    out.write(f"\n  {question} ({key})" + (f" — {spec['explain']}" if spec.get("explain") else "") + "\n")
    out.write(f"  Recommended: {rec}" + (f" ({spec['recommend']})" if spec.get("recommend") else "") + ".\n")
    return shown[_ask_choice(question, list(shown), rec if rec in shown else next(iter(shown)), input_fn=input_fn,
                             out=out)]


def ask_governance(lock: dict[str, Any], *, teams: list[str], org: str, slug: str = "", meta_repo: str = "",
                   input_fn=None, out: TextIO = sys.stdout) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Ask every governance key the contract declares, with its options and a recommendation.

    Returns (programme keys, meta repo keys, app repo keys). Nothing is applied silently: each answer
    is asked, and written to the governance file even when it equals the contract default."""
    from launchpad.schema.governance import (DECIDER_SOURCES, choice_keys, contract_default, contract_keys,
                                             gate_keyed, signed_gates, unknown_contract_keys)
    gone = unknown_contract_keys(lock)
    if gone:
        raise SystemExit(f"the pinned contract declares governance keys this launchpad does not know "
                         f"({', '.join(gone)}) — install a newer launchpad release, or pin a prayog-skills release "
                         f"whose contract this one sets up")
    spec = lock.get("governance") or {}
    programme: dict[str, Any] = {}
    meta: dict[str, Any] = {}
    app: dict[str, Any] = {}
    out.write("\n  ── Governance ─────────────────────────────────────────────────\n")
    out.write("  Each answer goes into governance-<org>.yaml; change it there later (docs/SCHEMA.md).\n")

    if "task_gate" in spec:
        levels = (lock.get("task_gates") or {}).get("levels") or {}
        out.write("\n  Task gate (task_gate) — what a task pull request into an app repo's feature branch needs:\n")
        for level, rule in levels.items():
            out.write(f"    {level:<11} {', '.join(rule.get('needs') or []) or 'required checks only'}\n")
        default = contract_default(lock, "task_gate")
        out.write(f"  Recommended: {default}. Set per app repo (repos.<name>.task_gate).\n")
        app["task_gate"] = _ask_choice("Task gate for app repos", list(levels), default, input_fn=input_fn, out=out)

    if "wave_signoff" in spec:
        ws = lock.get("wave_signoff") or {}
        out.write(f"\n  Wave sign-off (wave_signoff) — how a wave's closeout PR merges: none (required checks only), label "
                  f"({ws.get('label')} on the wave ticket), gate (the {ws.get('gate')} gate signs it).\n")
        default = contract_default(lock, "wave_signoff")
        out.write(f"  Recommended: {default}; choose label or gate for a checkpoint per wave.\n")
        app["wave_signoff"] = _ask_choice("Wave sign-off for app repos", list(ws.get("options") or []), default,
                                          input_fn=input_fn, out=out)

    if "required_checks" in spec:
        roles = list((lock.get("branches") or {}).get("roles") or {})
        out.write("\n  Required checks (required_checks) — the names your own CI posts (e.g. pytest, bandit) that must pass before a\n"
                  "  merge, on top of the contract's policy checks. Comma-separated per branch role; none for none.\n"
                  "  Recommended: your test job at least. Set per repo (repos.<name>.required_checks).\n")
        checks = {r: _ask_list(f"Required checks into {r}", input_fn=input_fn, out=out) for r in roles}
        checks = {r: c for r, c in checks.items() if c}
        if checks:
            meta["required_checks"] = checks
            app["required_checks"] = checks

    if "agents" in spec:
        types = list((lock.get("agents") or {}).get("types") or [])
        out.write(f"\n  Agent identities (agents) — GitHub logins your agents act as ({' | '.join(types)}). Unlisted logins\n"
                  "  count as people. Agents never hold admin or bypass. Write login:type:model, comma-separated;\n"
                  "  an app's login is <app-slug>[bot]. Recommended: list every agent; none if people do everything.\n")
        while True:
            raw = _ask_list("Agent identities", input_fn=input_fn, out=out)
            agents = [_parse_agent(a, types) for a in raw]
            if all(agents):
                break
            out.write(f"    Write login:type:model with type one of {', '.join(types)} (e.g. shop-agent[bot]:app:<model>)\n")
        programme["agents"] = agents

    if "autonomy" in spec:
        au = lock.get("autonomy") or {}
        values, default = list(au.get("values") or []), au.get("default") or {}
        out.write("\n  Autonomy (autonomy) — who may do each act: human (only a person of the owning team) or agent (a listed\n"
                  "  agent may also act). The contract default is sign: human, review: agent, verify: human,\n"
                  "  accept: human. With verify: human and task gate reviewed, EVERY task pull request waits for\n"
                  "  a person to add the verified label; an agent-only programme sets verify: agent.\n"
                  "  sign is asked per gate unless one signer type signs every gate. Per kind rules go in\n"
                  "  governance autonomy: later.\n")
        if not programme.get("agents"):
            out.write("  No agents are listed, so 'agent' lets nobody extra act. Recommended: human for every act.\n")
        else:
            out.write("  Recommended: the contract default; verify: agent only if no person verifies.\n")
        answers: dict[str, Any] = {}
        for act in au.get("acts") or []:
            rule = default.get(act) or {}
            if gate_keyed(lock, act):
                rec = str((rule.get("*") or {}).get("*") or values[0])
                if _ask_choice(f"Same {act}er type for every gate", ["yes", "no"], "yes", input_fn=input_fn,
                               out=out) == "yes":
                    answers[act] = {"*": {"*": _ask_choice(f"{act} (every gate)", values, rec, input_fn=input_fn,
                                                           out=out)}}
                else:
                    answers[act] = {g: {"*": _ask_choice(f"{act} {g}", values, str((rule.get(g) or {}).get("*") or rec),
                                                         input_fn=input_fn, out=out)}
                                    for g in signed_gates(lock)}
            else:
                rec = str(rule.get("*") or values[0])
                answers[act] = {"*": _ask_choice(act, values, rec, input_fn=input_fn, out=out)}
        programme["autonomy"] = answers

    if "verifiers" in spec:
        out.write("\n  Verifiers (verifiers) — a team that verifies task PRs (adds the verified label), or none: any person of\n"
                  "  the owning teams may. Recommended: none, unless a QA team verifies.\n")
        programme["verifiers"] = _ask_choice("Verifier team", ["none", *teams], "none", input_fn=input_fn, out=out)

    for key, values in choice_keys(lock).items():
        programme[key] = _ask_contract_choice(lock, key, values, input_fn=input_fn, out=out)

    if "kind_flows" in spec:
        flows = lock.get("kind_flows") or {}
        building = [k for k, f in flows.items() if f.get("integrate_decider")]
        out.write("\n  Kind flows (kind_flows) — how each kind of item merges, and who signs its integrate gate:\n")
        for k in building:
            out.write(f"    {k:<16} {flows[k]['flow']:<26} integrate: {flows[k]['integrate_decider']}\n")
        out.write("  Recommended: keep the contract's flows (override per kind in governance kind_flows: later).\n")
        if _ask_choice("Keep the contract's kind flows", ["yes", "no"], "yes", input_fn=input_fn, out=out) == "no":
            options = sorted({flows[k]["flow"] for k in building})
            deciders = list(lock.get("deciders") or [])
            overrides: dict[str, Any] = {}
            for k in building:
                flow = _ask_choice(f"{k} flow", options, flows[k]["flow"], input_fn=input_fn, out=out)
                decider = _ask_choice(f"{k} integrate decider", deciders, flows[k]["integrate_decider"],
                                      input_fn=input_fn, out=out)
                change = {**({"flow": flow} if flow != flows[k]["flow"] else {}),
                          **({"integrate_decider": decider} if decider != flows[k]["integrate_decider"] else {})}
                if change:
                    overrides[k] = change
            if overrides:
                programme["kind_flows"] = overrides

    if "item_ids" in spec:
        slug = slug or org
        ids = _ask_item_ids(lock, spec, slug=slug, meta_repo=meta_repo or f"{slug}-meta", input_fn=input_fn, out=out)
        programme.update(ids[0])
        meta.update(ids[1])
        app.update(ids[2])

    if "bypass" in spec:
        from launchpad.schema.governance import shape_options
        types = shape_options(str(spec["bypass"].get("shape") or ""), "type")
        forms = ", ".join("org-admin" if t == "org-admin" else f"{t}:<{'slug' if t != 'user' else 'login'}>"
                          for t in types)
        out.write("\n  Ruleset bypass (bypass) — actors that may merge past the rulesets (apply-rulesets writes them\n"
                  f"  and never drops them): {forms}. Agents never bypass. Launchpad's own pin move goes through\n"
                  "  the harness gate, so it needs none. Recommended: none.\n")
        while True:
            raw = _ask_list("Bypass actors", input_fn=input_fn, out=out)
            bypass = [_parse_bypass(b, teams, types) for b in raw]
            if all(bypass):
                break
            out.write(f"    Write {forms.replace('team:<slug>', 'team:<one of ' + ', '.join(teams) + '>')}\n")
        if bypass:
            programme["bypass"] = bypass

    out.write("\n  Decider source (decider_source) — how the generated policy checks know who is in each decider team:\n"
              "  generated (launchpad writes the list into .github/prayog/policy.json and status checks it\n"
              "  against the teams) or app-token (the checks read the teams with a GitHub App token kept in a\n"
              "  repo secret). Recommended: generated.\n")
    source = _ask_choice("Decider source", list(DECIDER_SOURCES), DECIDER_SOURCES[0], input_fn=input_fn, out=out)
    programme["decider_source"] = {"type": source}
    if source != DECIDER_SOURCES[0]:
        while True:
            secret = _ask("App token secret name", "POLICY_APP_TOKEN", input_fn=input_fn, out=out)
            if re.fullmatch(r"[A-Z_][A-Z0-9_]*", secret):
                break
            out.write("    An Actions secret name: A-Z, 0-9, _\n")
        programme["decider_source"]["secret"] = secret

    out.write("\n  Extra CODEOWNERS lines (code_owners_extra) for the meta repo — owners the contract does not name, written after the\n"
              "  contract's lines (the contract wins on the same path): 'path @owner',\n"
              "  comma-separated (owner: a team above or a login). Recommended: none.\n")
    from launchpad.v3.codeowners import ENTRY_RE
    while True:
        extra = _ask_list("Extra CODEOWNERS lines", input_fn=input_fn, out=out)
        bad = [e for e in extra if not ENTRY_RE.fullmatch(" ".join(e.split()))]
        if not bad:
            break
        out.write(f"    Not CODEOWNERS lines: {bad} (write 'path @owner')\n")
    if extra:
        meta["code_owners_extra"] = [" ".join(e.split()) for e in extra]
    return programme, meta, app


# ─── Registry helpers ────────────────────────────────────────────────────────


def _patch_clients_yaml(slug: str, meta_path: Path, *, workspace: Path) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if CLIENTS_FILE.is_file():
        with CLIENTS_FILE.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    else:
        data = {}
    if not isinstance(data, dict):
        data = {}
    clients: list[dict[str, Any]] = data.get("clients") or []
    if not isinstance(clients, list):
        clients = []

    entry = {
        "id": slug,
        "path": str(meta_path),
        "workspace": str(workspace),
        "forge": "github",
    }
    clients = [c for c in clients if not (isinstance(c, dict) and c.get("id") == slug)]
    clients.append(entry)
    data["clients"] = clients

    with CLIENTS_FILE.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False, default_flow_style=False)


def _write_env_stub(slug: str, org: str, meta_path: Path) -> Path:
    ENV_D_DIR.mkdir(parents=True, exist_ok=True)
    path = ENV_D_DIR / f"{slug}.env"
    if path.is_file():
        return path
    path.write_text(
        f"# {slug} factory secrets\n"
        f"# ─────────────────────────────────────────────────────────────────\n"
        f"# 1. Create a fine-grained PAT, resource owner {org}, with the permissions in\n"
        f"#    launchpad docs/bootstrap.md §1 (classic PAT fallback: repo, admin:org, workflow, project)\n"
        f"# 2. Paste the token below (replace github_pat_REPLACE_ME)\n"
        f"# 3. Save, then run:  chmod 600 {path}\n"
        f"# ─────────────────────────────────────────────────────────────────\n"
        f"GITHUB_TOKEN=github_pat_REPLACE_ME\n"
        f"\n"
        f"# GitHub org:  {org}\n"
        f"# Meta repo:   https://github.com/{org}/{slug}-meta\n",
        encoding="utf-8",
    )
    path.chmod(0o600)
    return path


# ─── Public entry point ──────────────────────────────────────────────────────


def run_interview(
    *,
    input_fn: Callable[[str], str] | None = None,
    out: TextIO = sys.stdout,
) -> None:
    """Run the interview, write config files, patch registry, print NEXT."""
    out.write("\n")
    out.write("╔══════════════════════════════════════════╗\n")
    out.write("║   launchpad — onboard interview          ║\n")
    out.write("╚══════════════════════════════════════════╝\n")
    out.write("\n")
    out.write("Day 1 sets up your meta programme locally.\n")
    out.write("Team slugs you enter are written into governance/harness YAML;\n")
    out.write("init-client creates those GitHub teams from the YAML.\n\n")

    programme = _ask("Programme name  (e.g. KOLA)", input_fn=input_fn, out=out)

    derived = _derive_slug(programme)
    out.write(f"\n  Auto-derived slug: {derived}\n")
    slug = _ask_slug(
        "Programme slug  (confirm or override)",
        derived,
        input_fn=input_fn,
        out=out,
    )

    out.write("\n  GitHub org — the exact organisation slug on GitHub.\n")
    out.write("  Example: apex-common, acme-corp, my-startup\n")
    org = _ask("GitHub org", input_fn=input_fn, out=out)

    default_ws = str(Path("~/Workspace").expanduser())
    out.write("\n  Parent directory where your meta repo will live.\n")
    workspace = _ask("Workspace path", default_ws, input_fn=input_fn, out=out)

    from launchpad.harness.skills_ref import pin_ref_problem
    from launchpad.v3.contract import ContractError, contract_id, deciders, use_ref
    from launchpad.v3.pin import CHANNELS, PRAYOG_ORG, PRAYOG_REPO, channel_pin

    out.write("\n  Channel: stable pins release tags only (a production programme); pre-release\n")
    out.write("  opts into rc tags and branches, to try work in progress.\n")
    stable, _ = channel_pin("stable")
    if not stable:
        out.write("  prayog-skills has no stable release this launchpad can set up yet — choose pre-release.\n")
    while True:
        channel = _ask(f"Channel ({' | '.join(CHANNELS)})", "stable" if stable else "pre-release",
                       input_fn=input_fn, out=out)
        if channel in CHANNELS:
            break
        out.write(f"    One of: {', '.join(CHANNELS)}\n")
    offered, why = (stable, "") if channel == "stable" and stable else channel_pin(channel)
    out.write(f"\n  prayog-skills defines the delivery. Pin a release tag; on the pre-release\n")
    out.write("  channel an rc tag or a branch (never a bare commit).\n")
    if offered:
        out.write(f"  Newest on {channel} that this launchpad sets up: {offered}\n")
    else:
        out.write(f"  {why}\n")

    def pick_problem(ref: str) -> str:
        problem = pin_ref_problem(PRAYOG_ORG, PRAYOG_REPO, ref, channel=channel)
        if problem:
            return problem
        try:
            use_ref(PRAYOG_ORG, PRAYOG_REPO, ref)
        except ContractError as exc:
            return str(exc)
        return ""

    ref = _ask("prayog-skills ref", offered, input_fn=input_fn, out=out)
    while problem := pick_problem(ref):
        out.write(f"  {problem}\n")
        ref = _ask("prayog-skills ref", offered, input_fn=input_fn, out=out)
    from launchpad.v3.contract import load_lock
    lock = load_lock()
    contract = contract_id(lock)
    out.write(f"  prayog-skills {ref}: {contract}\n")

    out.write("\n  One team signs each decider's gates (one team may sign several).\n")
    delivery_roles: dict[str, str] = {}
    for d in deciders(lock):
        delivery_roles[d] = _ask_slug(f"Team for {d}", f"{slug}-{d.removesuffix('-decider')}",
                                      input_fn=input_fn, out=out)
    out.write("\n  Repo visibility. GitHub Free enforces branch rulesets only on public repos, so on a free\n")
    out.write("  plan every gate of a private repo would be advisory; choose private only on a paid plan.\n")
    while True:
        visibility = _ask("Repo visibility (public | private | internal)", "public", input_fn=input_fn, out=out)
        if visibility in ("public", "private", "internal"):
            break

    members: dict[str, list[str]] = {}
    out.write("\n  Members — GitHub logins, comma-separated, at least one per team.\n")
    for team in dict.fromkeys(delivery_roles.values()):
        while True:
            raw = _ask(f"Members of {team}", input_fn=input_fn, out=out)
            logins = [x.strip().lstrip("@") for x in raw.split(",") if x.strip()]
            bad = [x for x in logins if not _LOGIN_RE.match(x)]
            if logins and not bad:
                members[team] = logins
                break
            out.write(f"    Not GitHub logins: {bad or raw!r}\n")

    meta_repo = f"{slug}-meta"
    governance, meta_settings, app_settings = ask_governance(
        lock, teams=list(dict.fromkeys(delivery_roles.values())), org=org, slug=slug, meta_repo=meta_repo,
        input_fn=input_fn, out=out)

    workspace_path = Path(workspace).expanduser().resolve()
    meta_path = workspace_path / meta_repo
    config_dir = meta_path / "config"

    out.write("\n")
    out.write("─" * 50 + "\n")
    out.write(f"  programme:       {programme}\n")
    out.write(f"  slug:            {slug}\n")
    out.write(f"  org:             {org}\n")
    out.write(f"  meta repo:       {meta_repo}\n")
    out.write(f"  contract:        {contract}\n")
    for d, t in delivery_roles.items():
        out.write(f"  {d + ':':<23}{t}  ({', '.join(members[t])})\n")
    out.write(f"  channel:         {channel}\n")
    out.write(f"  prayog skills:   ref: {ref}\n")
    for key in ("task_gate", "wave_signoff"):
        if key in app_settings:
            out.write(f"  {key.replace('_', ' ') + ':':<17}{app_settings[key]}  (app repos)\n")
    for act, rule in (governance.get("autonomy") or {}).items():
        shown = ", ".join(f"{g if g != '*' else 'every gate'} {w.get('*')}" if isinstance(w, dict) else str(w)
                          for g, w in rule.items())
        out.write(f"  {act + ':':<17}{shown}\n")
    if governance.get("programme_code"):
        out.write(f"  programme code:  {governance['programme_code']}\n")
    if meta_settings.get("code"):
        out.write(f"  meta repo code:  {meta_settings['code']}\n")
    out.write(f"  agents:          {', '.join(a['login'] for a in governance.get('agents') or []) or 'none'}\n")
    out.write(f"  visibility:      {visibility}\n")
    out.write(f"  workspace:       {workspace_path}\n")
    out.write(f"  local path:      {meta_path}\n")
    out.write("─" * 50 + "\n\n")

    config_dir.mkdir(parents=True, exist_ok=True)

    files: dict[str, str] = {
        "programme.yaml": _render_programme(slug, programme, org, meta_repo),
        f"governance-{org}.yaml": _render_governance(
            org, meta_repo, delivery_roles=delivery_roles, members=members, programme=programme,
            visibility=visibility, governance=governance, repo_settings=meta_settings, app_settings=app_settings,
        ),
        f"harness-{org}.yaml": _render_harness(
            org, contract=contract, delivery_roles=delivery_roles, ref=ref, meta_repo=meta_repo, channel=channel
        ),
        f"scaffold-{org}.yaml": _render_scaffold(org),
        f"service-catalog-{org}.yaml": _render_catalog(
            org, meta_repo, teams=list(dict.fromkeys(delivery_roles.values()))
        ),
    }

    for filename, content in files.items():
        fpath = config_dir / filename
        if not fpath.exists():
            fpath.write_text(content, encoding="utf-8")
            out.write(f"  ✔  {fpath.relative_to(meta_path)}\n")
        else:
            out.write(f"  –  {fpath.relative_to(meta_path)}  (already exists, skipped)\n")

    _patch_clients_yaml(slug, meta_path, workspace=workspace_path)
    out.write(f"\n  ✔  ~/.config/launchpad/clients.yaml  (id: {slug})\n")
    out.write(f"       path:      {meta_path}\n")
    out.write(f"       workspace: {workspace_path}\n")

    env_path = _write_env_stub(slug, org, meta_path)
    out.write(f"  ✔  {env_path}  (PAT stub)\n")

    env_display = shorten_path(env_path)
    out.write("\n")
    out.write(
        format_next_box([
            f"1. Open: {env_display}",
            "Replace github_pat_REPLACE_ME with your fine-grained PAT (permissions: docs/bootstrap.md §1)",
            f"2. chmod 600 {env_display}",
            f"3. launchpad --client {slug} doctor",
            "Each command's NEXT names the next one (the whole sequence: docs/bootstrap.md §3)",
        ])
    )
    out.write("\n")
