"""Greenfield onboard interview — day-1 meta config from operator answers. Setup facts only.

Flow:
  1. Programme name / slug / GitHub org / workspace
  2. The channel (stable | pre-release) and the prayog-skills ref to pin, then
     one team per decider the pinned delivery contract names, and repo visibility
  3. The programme and meta repo codes the contract's item id formats name, and
     the agents' GitHub logins
  4. Creates <workspace>/<slug>-meta/config/ with all 5 YAML files
  5. Patches ~/.config/launchpad/clients.yaml with path + workspace
  6. Writes env.d/<slug>.env stub; prints NEXT

prayog-skills decides the delivery: every delivery rule keeps the pinned
contract's default, and the programme changes one in its config files. The
interview asks only who and where. People are added to the teams by hand in
GitHub; no file lists them.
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
                       programme: str = "", visibility: str = "public",
                       governance: dict[str, Any] | None = None, repo_settings: dict[str, Any] | None = None,
                       app_settings: dict[str, Any] | None = None) -> str:
    """governance-<org>.yaml. `governance` holds the programme keys, `repo_settings` the meta repo's own
    keys, `app_settings` the per-repo answers for app repos (written into the Day-N repo example)."""
    import json
    programme = programme or org
    teams = list(dict.fromkeys(delivery_roles.values()))
    team_block = "".join(
        f"  - name: {t}\n    description: \"{_team_desc(t, delivery_roles)}\"\n    privacy: closed\n" for t in teams)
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
# contract asks) and grants it write access on the repos that list it. Add people
# to each team by hand in GitHub; the policy checks read the teams live.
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
  # ─── Day N — an app repo ──
  # <repo-name>:
  #   stack: python-backend
  #   role: service
  #   teams: [{', '.join(teams)}]
  #   visibility: {visibility}
{app_example}
# Setup facts: the codes and agent logins. Every delivery rule keeps the
# contract's default; docs/SCHEMA.md lists the keys a programme may set here.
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


def _ask_list(label: str, *, input_fn, out) -> list[str]:
    raw = _ask(label, "none", required=False, input_fn=input_fn, out=out)
    return [] if raw.strip().lower() in ("", "none") else [x.strip() for x in raw.split(",") if x.strip()]


def _parse_agent(text: str, types: list[str]) -> dict[str, str] | None:
    parts = [p.strip() for p in text.split(":", 2)]
    if len(parts) != 3 or parts[1] not in types or not parts[0] or not parts[2]:
        return None
    return {"login": parts[0].lstrip("@"), "type": parts[1], "model": parts[2]}


def _ask_codes(lock: dict[str, Any], *, slug: str, meta_repo: str, input_fn,
               out) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The codes the contract's item id formats name (programme_code, repos.<name>.code): the programme's
    and each repo's stable short identity. (programme keys, meta repo keys, app repo example keys)."""
    from launchpad.schema.governance import _SHAPES, code_pattern, contract_default, suggest_code
    from launchpad.schema.errors import SchemaError
    spec = lock.get("governance") or {}
    formats = dict(contract_default(lock, "item_ids") or {})
    programme: dict[str, Any] = {}
    meta: dict[str, Any] = {}
    app: dict[str, Any] = {}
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
            out.write(f"\n  Programme code ({key}) — the programme's short identity in item ids: capitals and digits "
                      f"({pattern}).\n  Recommended: {rec or 'the initials of the programme'} (from {slug}).\n")
            programme[key] = ask_code("Programme code", rec)
        else:
            rec = suggest_code(meta_repo, slug, pattern=pattern)
            app_rec = suggest_code(f"{slug}-api", slug, pattern=pattern)
            out.write(f"\n  Repo code ({key}) — each repo's stable short identity in item ids ({pattern}), from its name\n"
                      f"  without the programme prefix (e.g. {app_rec} for {slug}-api). Add one to each repo you add later.\n")
            meta[key] = ask_code(f"Code for {meta_repo}", rec)
            app[key] = app_rec
    return programme, meta, app


def _ask_agents(lock: dict[str, Any], *, input_fn, out) -> list[dict[str, str]]:
    """The GitHub logins the programme's agents act as (setup facts; what agents may do is delivery's)."""
    types = list((lock.get("agents") or {}).get("types") or [])
    out.write(f"\n  Agent identities — GitHub logins your agents act as ({' | '.join(types)}). Unlisted logins count as\n"
              "  people. Agents never hold admin or bypass, and never belong to a decider team. Write\n"
              "  login:type:model, comma-separated; an app's login is <app-slug>[bot]. none if people do everything.\n")
    while True:
        raw = _ask_list("Agent identities", input_fn=input_fn, out=out)
        agents = [_parse_agent(a, types) for a in raw]
        if all(agents):
            return [a for a in agents if a]
        out.write(f"    Write login:type:model with type one of {', '.join(types)} (e.g. shop-agent[bot]:app:<model>)\n")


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

    meta_repo = f"{slug}-meta"
    governance, meta_settings, app_settings = _ask_codes(lock, slug=slug, meta_repo=meta_repo,
                                                         input_fn=input_fn, out=out)
    governance["agents"] = _ask_agents(lock, input_fn=input_fn, out=out)
    # the policy checks read each decider team's members live from GitHub (people are added there by hand)
    governance["decider_source"] = {"type": "app-token", "secret": str(lock["decider_source"]["app_token_secret"])}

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
        out.write(f"  {d + ':':<23}{t}\n")
    out.write(f"  channel:         {channel}\n")
    out.write(f"  prayog skills:   ref: {ref}\n")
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
            org, meta_repo, delivery_roles=delivery_roles, programme=programme,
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
