"""apply-forge-templates — seed issue forms and PR template from kit + governance.

Writes contributor-facing forge artifacts into the local repo clone (GitHub today;
GitLab planned v0.6). Does not touch harness pins, skills, or CODEOWNERS.

Usage:
  launchpad apply-forge-templates --meta [--apply]
  launchpad apply-forge-templates --repo <name> [--apply]
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from launchpad.clients import resolve_programme_workspace
from launchpad.forge.templates.render import (
    build_render_context,
    forge_plan,
    get_layout,
    kit_templates_dir,
)
from launchpad.schema import SchemaError
from launchpad.schema.governance import load_governance
from launchpad.schema.programme import load_programme
from launchpad.ui import print_next_box


def _find_config(config_dir: Path, pattern: str) -> Path | None:
    matches = list(config_dir.glob(pattern))
    return matches[0] if matches else None


def _apply_forge_templates_to_repo(
    repo_path: Path,
    *,
    is_meta: bool,
    provider: str,
    context: dict[str, str],
    apply: bool,
    force: bool,
    formats: dict[str, str] | None = None,
) -> tuple[int, list[str]]:
    """Write the forge files; returns (exit code, the stale files left as they are without --force)."""
    from launchpad.v3.contract import ContractError, load_lock

    kit_dir = kit_templates_dir()
    errors = 0
    for entry in get_layout(provider, is_meta=is_meta):
        if not (kit_dir / entry.kit_name).is_file():
            print(f"  WARN: kit template missing: {entry.kit_name} — reinstall launchpad", file=sys.stderr)
            errors += 1
    try:
        lock = load_lock(repo_path / "prayog-skills")
    except ContractError as exc:
        print(f"  ERROR: {exc}", file=sys.stderr)
        return 1, []

    kept_stale: list[str] = []
    for item in forge_plan(repo_path, is_meta=is_meta, provider=provider, context=context, lock=lock,
                           formats=formats):
        if item.state == "current":
            print(f"  –  unchanged  {item.rel}")
            continue
        if item.state == "stale" and not force:
            kept_stale.append(item.rel)
            mark = "    [dry-run] " if not apply else "  !  "
            print(f"{mark}stale  {item.rel}  (differs from {item.source}; --force overwrites it)")
            continue
        verb = "write" if item.state == "missing" else "overwrite"
        if not apply:
            print(f"    [dry-run] {verb}  {item.source}  →  {item.rel}")
            continue
        dest = repo_path / item.rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(item.content, encoding="utf-8")
        print(f"  ✔  {'wrote' if item.state == 'missing' else 'overwrote'}  {item.rel}  ← {item.source}")
    return (1 if errors else 0), kept_stale


def run_apply_forge_templates(
    *,
    meta: bool = False,
    repo_name: str = "",
    apply: bool = False,
    force: bool = False,
    config_dir: Path | None = None,
    workspace: Path | None = None,
    client_id: str | None = None,
) -> int:
    if not meta and not repo_name:
        print("ERROR: pass --meta or --repo <name>", file=sys.stderr)
        return 1

    if config_dir is None:
        raise RuntimeError("config_dir not resolved — pass --client <id> or run launchpad onboard interview")
    cdir = config_dir

    gov_path = _find_config(cdir, "governance-*.yaml")
    if gov_path is None:
        print(f"ERROR: governance-<org>.yaml not found in {cdir}", file=sys.stderr)
        return 1

    prog_path = cdir / "programme.yaml"
    if not prog_path.is_file():
        print(f"ERROR: programme.yaml not found in {cdir}", file=sys.stderr)
        return 1

    try:
        gov = load_governance(gov_path)
        prog = load_programme(prog_path)
    except SchemaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    provider = prog.forge_provider
    if provider == "gitlab":
        print(
            "ERROR: forge provider 'gitlab' is not yet supported for apply-forge-templates "
            "(planned v0.6).",
            file=sys.stderr,
        )
        return 1

    ws = resolve_programme_workspace(
        client_id=client_id,
        config_dir=config_dir,
        override=workspace,
    )
    meta_repo = prog.meta_repo
    target = meta_repo if meta else repo_name

    if not meta and repo_name not in gov.repos:
        print(f"ERROR: repo '{repo_name}' not in governance yaml", file=sys.stderr)
        return 1

    repo_path = Path(ws).expanduser().resolve() / target
    context = build_render_context(gov, prog)
    scope = "meta" if meta else "app"

    print(f"apply-forge-templates  →  {gov.org}/{target}  [{scope}, provider: {provider}]")
    if not repo_path.is_dir():
        print(f"  WARN: local clone not found at {repo_path}")
        print("  Clone it first, then re-run apply-forge-templates.")
        if apply:
            return 1

    result, kept_stale = _apply_forge_templates_to_repo(
        repo_path,
        is_meta=meta,
        provider=provider,
        context=context,
        apply=apply,
        force=force,
        formats=gov.settings.get("item_ids") or None,
    )

    client_id = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
    client_prefix = f"--client {client_id} " if client_id else ""
    target_flag = "--meta" if meta else f"--repo {target}"
    if kept_stale:
        print(f"  {len(kept_stale)} stale file(s) kept as they are — --force overwrites them with the kit's version")
        print_next_box([f"launchpad {client_prefix}apply-forge-templates {target_flag} --apply --force"])
    elif not apply:
        force_hint = " --force" if force else ""
        print_next_box([f"launchpad {client_prefix}apply-forge-templates {target_flag} --apply{force_hint}"])
    else:
        from launchpad.v3.contract import load_lock
        from launchpad.v3.policies import branch_names
        from launchpad.v3.pr_hint import dirty_paths, pr_command
        steps = [f"launchpad {client_prefix}status {target_flag}"]
        changed = [p for p in dirty_paths(repo_path) if p.startswith(".github")]
        if changed:
            lock = load_lock(repo_path / "prayog-skills")
            integration = branch_names(lock, gov.policy).get("integration", "develop")
            steps.insert(0, pr_command(repo_path, changed, lock=lock, gov=gov, repo=target, integration=integration,
                                       message="harness: forge templates", reserve=True))
            harness_path = _find_config(cdir, "harness-*.yaml")
            if harness_path is not None:
                from launchpad.schema.harness import load_harness
                from launchpad.v3.policies import harness_pr_approval
                approval = harness_pr_approval(lock, gov, load_harness(harness_path).delivery_roles, changed)
                if approval:
                    steps.insert(1, approval)
        print_next_box(steps)

    return result
