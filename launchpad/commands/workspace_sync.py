"""launchpad workspace sync — code access for the solution lane (rc.9, #183).

Sets up what /map-impact reads: every live repo of the programme cloned beside the
meta repo, shallow and on the integration branch, and the programme's code-graph
MCP configured for the agent runtimes. Setup only: launchpad never reads the code
for an item; the skills do.

  launchpad workspace sync                 dry run: what would be cloned, fetched and written
  launchpad workspace sync --apply         clone the missing repos (shallow), fetch the others,
                                           write the MCP config into the meta repo

A repo already cloned (someone's working clone) is only fetched, never reset. Each
repo's row also says whether the session's token can read it (the solution lane needs
every repo; an unreadable one is a setup gap, not a skip).

Governance (optional):
  code_access:
    integration_branch: develop          # default: develop
    mcp:                                 # written to .cursor/mcp.json and .mcp.json in the meta repo
      code-graph: {url: https://…/mcp}   # or {command: …, args: […]}
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import yaml

from launchpad.schema.catalog import load_catalog


def _run(*a: str, cwd: Path | None = None) -> tuple[int, str]:
    r = subprocess.run(list(a), capture_output=True, text=True, cwd=cwd)
    return r.returncode, (r.stdout + r.stderr).strip()


def _governance(config_dir: Path) -> dict[str, Any]:
    files = sorted(config_dir.glob("governance-*.yaml"))
    return (yaml.safe_load(files[0].read_text(encoding="utf-8")) or {}) if files else {}


def plan(config_dir: Path, workspace: Path) -> dict[str, Any]:
    cats = sorted(config_dir.glob("service-catalog-*.yaml"))
    if not cats:
        raise FileNotFoundError(f"no service-catalog-*.yaml in {config_dir}")
    cat = load_catalog(cats[0])
    gov = _governance(config_dir)
    access = gov.get("code_access") or {}
    branch = str(access.get("integration_branch") or "develop")
    rows = []
    for svc in cat.live_services:
        target = workspace / svc.name
        action = "fetch" if (target / ".git").exists() else "clone"
        rows.append({"repo": svc.name, "slug": f"{cat.org}/{svc.name}", "path": str(target), "action": action})
    return {"org": cat.org, "branch": branch, "repos": rows, "mcp": access.get("mcp") or {}}


def readable(slug: str) -> bool:
    return _run("gh", "api", f"repos/{slug}", "--jq", ".full_name")[0] == 0


def write_mcp(meta: Path, servers: dict[str, Any]) -> list[str]:
    """The programme's MCP servers for the runtimes that read repo config (Cursor .cursor/mcp.json, Claude
    Code .mcp.json). A runtime-global plugin (e.g. Cursor's Figma plugin) is outside launchpad's reach: the
    skills' preflight checks the session instead."""
    written = []
    for rel in (".cursor/mcp.json", ".mcp.json"):
        p = meta / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        have = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        have.setdefault("mcpServers", {}).update(servers)
        p.write_text(json.dumps(have, indent=2) + "\n", encoding="utf-8")
        written.append(rel)
    return written


def run_workspace_sync(*, config_dir: Path, workspace: Path, meta: Path | None, apply: bool) -> int:
    p = plan(config_dir, workspace)
    print(f"workspace sync — {p['org']} · branch {p['branch']} · {workspace}{'' if apply else '  (dry run)'}")
    gaps = 0
    for r in p["repos"]:
        can = readable(r["slug"])
        gaps += 0 if can else 1
        mark = "✔" if can else "✗"
        print(f"  [{mark}] {r['repo']:<28} {r['action']:<6} {'readable' if can else 'NOT readable by this token'}")
        if not apply or not can:
            continue
        if r["action"] == "clone":
            rc, out = _run("git", "clone", "-q", "--depth", "1", "--branch", p["branch"],
                           f"https://github.com/{r['slug']}.git", r["path"])
        else:
            rc, out = _run("git", "-C", r["path"], "fetch", "-q", "--depth", "1", "origin", p["branch"])
        if rc:
            gaps += 1
            print(f"      ✗ {out.splitlines()[-1] if out else 'failed'}")
    if p["mcp"]:
        target = meta or (Path(config_dir).parent)
        if apply:
            print(f"  [✔] MCP servers {', '.join(p['mcp'])} written to {', '.join(write_mcp(target, p['mcp']))} "
                  f"in {target.name}")
        else:
            print(f"  [·] would write MCP servers {', '.join(p['mcp'])} to .cursor/mcp.json and .mcp.json "
                  f"in {target.name}")
    from launchpad.ui import print_next_box
    if gaps:
        print_next_box([f"grant read access to the {gaps} repo(s) marked ✗ (the solution lane reads every repo), "
                        f"then: launchpad workspace sync --apply"])
        return 1
    print_next_box(["code access is set up — /map-impact can search every repo" if apply
                    else "launchpad workspace sync --apply"])
    return 0
