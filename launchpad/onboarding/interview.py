"""Greenfield onboard interview — day-1 meta config from operator answers.

Flow:
  1. Programme name / slug / GitHub org / workspace
  2. The channel (stable | pre-release) and the prayog-skills ref to pin (default:
     the recorded pin for that channel), then one team
     per decider the pinned delivery contract names, and each team's members
  3. Creates <workspace>/<slug>-meta/config/ with all 5 YAML files
  4. Patches ~/.config/launchpad/clients.yaml with path + workspace
  5. Writes env.d/<slug>.env stub; prints NEXT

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


def _render_governance(org: str, meta_repo: str, *, delivery_roles: dict[str, str],
                       members: dict[str, list[str]], programme: str = "", profile: str = "github",
                       visibility: str = "public") -> str:
    import json
    programme = programme or org
    teams = list(dict.fromkeys(delivery_roles.values()))
    team_block = "".join(
        f"  - name: {t}\n    description: \"{_team_desc(t, delivery_roles)}\"\n    privacy: closed\n"
        f"    members: {json.dumps(members.get(t) or [])}\n" for t in teams)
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
# harness config binds them); init-client creates each team, adds its members
# and grants it write access on the repos that list it.
teams:
{team_block}
repos:
  {meta_repo}:
    stack: meta-pm
    role: meta
    teams: [{', '.join(teams)}]
    visibility: {visibility}
    description: "Meta repo of {programme}"

# Enforcement profile (from the contract's enforcement_profiles): github —
# GitHub enforces the contract's rulesets; mandate — Mandate decides gates.
profile: {profile}

# Branch names for the contract's branch roles (integration, release). Branch
# rules come from the contract's rulesets (launchpad apply-rulesets).
policy:
  default_branch: main
  integration_branch: develop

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
  # python-backend:
  #   skills:
  #     - repo: prayog-skills
  #       ref: {ref}
  #   skill_runtimes: [.agents/skills, .claude/skills]
  # nextjs-frontend:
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
  #   project_name: {org}
  #   programme_slug: <slug>
  #   github_org: {org}

# App repos — add a block for each repo when you are ready to scaffold.
repos: {{}}

  # ── Python / FastAPI microservice ───────────────────────────────────────
  # <repo-name>:
  #   enabled: true
  #   engine: cookiecutter
  #   template: gh:drivestream-lab/python-fastapi-foundation
  #   ref: v0.3.0
  #   context:
  #     project_name: <repo-name>
  #     has_kafka: false
  #     has_postgres: true

  # ── Next.js BFF / frontend ───────────────────────────────────────────────
  # <repo-name>:
  #   enabled: true
  #   engine: cookiecutter
  #   template: gh:drivestream-lab/nextjs-bff-foundation
  #   ref: v0.1.0
  #   context:
  #     project_name: <repo-name>
  #     has_graphql: false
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
        f"# 1. Create a GitHub PAT with these scopes:\n"
        f"#      repo, admin:org, workflow, project\n"
        f"#    (GitHub → Settings → Developer settings → Personal access tokens → Fine-grained)\n"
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

    from launchpad.v3.contract import contract_id, deciders, load_lock
    from launchpad.v3.pin import CHANNELS, channel_pin, supported_pin

    lock = load_lock()
    contract = contract_id(lock)
    out.write("\n  Channel: stable pins release tags only (a production programme); pre-release\n")
    out.write("  opts into rc tags and branches, to try work in progress.\n")
    if not channel_pin("stable"):
        out.write(f"  This launchpad build carries {supported_pin() or 'no prayog release'}, a pre-release — a stable\n")
        out.write("  programme needs a stable launchpad release.\n")
    default_channel = "stable" if channel_pin("stable") else "pre-release"
    while True:
        channel = _ask(f"Channel ({' | '.join(CHANNELS)})", default_channel, input_fn=input_fn, out=out)
        if channel in CHANNELS:
            break
        out.write(f"    One of: {', '.join(CHANNELS)}\n")
    pinned = channel_pin(channel)
    out.write(f"\n  prayog-skills defines the delivery ({contract}). Pin a release tag; on the\n")
    out.write("  pre-release channel an rc tag or a branch (never a bare commit).\n")
    from launchpad.harness.skills_ref import pin_ref_problem
    ref = _ask("prayog-skills ref", pinned, input_fn=input_fn, out=out)
    while pin_ref_problem(org, "prayog-skills", ref, channel=channel):
        out.write(f"  {pin_ref_problem(org, 'prayog-skills', ref, channel=channel)}\n")
        ref = _ask("prayog-skills ref", pinned, input_fn=input_fn, out=out)

    out.write("\n  One team signs each decider's gates (one team may sign several).\n")
    delivery_roles: dict[str, str] = {}
    for d in deciders(lock):
        delivery_roles[d] = _ask_slug(f"Team for {d}", f"{slug}-{d.removesuffix('-decider')}",
                                      input_fn=input_fn, out=out)
    profiles = list(lock["enforcement_profiles"])
    out.write(f"\n  Enforcement profile ({' | '.join(profiles)}): github — GitHub enforces the contract's\n")
    out.write("  rulesets; mandate — the Mandate app decides gates (needs its app id in governance).\n")
    while True:
        profile = _ask("Enforcement profile", "github" if "github" in profiles else profiles[0],
                       input_fn=input_fn, out=out)
        if profile in profiles:
            break
        out.write(f"    One of: {', '.join(profiles)}\n")
    out.write("\n  Repo visibility. GitHub Free enforces branch rulesets only on public repos;\n")
    out.write("  choose private only on a paid plan.\n")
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
    out.write(f"  profile:         {profile}\n")
    out.write(f"  visibility:      {visibility}\n")
    out.write(f"  workspace:       {workspace_path}\n")
    out.write(f"  local path:      {meta_path}\n")
    out.write("─" * 50 + "\n\n")

    config_dir.mkdir(parents=True, exist_ok=True)

    files: dict[str, str] = {
        "programme.yaml": _render_programme(slug, programme, org, meta_repo),
        f"governance-{org}.yaml": _render_governance(
            org, meta_repo, delivery_roles=delivery_roles, members=members, programme=programme,
            profile=profile, visibility=visibility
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
            "Replace github_pat_REPLACE_ME with your GitHub PAT",
            "Scopes: repo, admin:org, workflow, project",
            f"2. chmod 600 {env_display}",
            f"3. launchpad --client {slug} doctor",
            f"4. launchpad --client {slug} init-client --meta --apply",
            f"5. launchpad --client {slug} apply-harness --meta --apply",
            f"6. launchpad --client {slug} apply-gates --meta --apply",
        ])
    )
    out.write("\n")
