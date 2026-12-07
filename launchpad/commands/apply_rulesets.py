"""apply-rulesets — push the contract's ruleset per branch role to GitHub (#95, #116)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from launchpad.clients import ClientRegistryError, resolve_programme_workspace
from launchpad.forge.providers.github import GitHubForgeProvider
from launchpad.github_client import GitHubError
from launchpad.schema import SchemaError
from launchpad.schema.governance import load_governance
from launchpad.schema.programme import load_programme
from launchpad.ui import print_next_box
from launchpad.v3.contract import load_lock
from launchpad.v3.policies import branch_names
from launchpad.v3.ruleset import RULESET_NAME, github_rulesets


def _find_config(config_dir: Path, pattern: str) -> Path | None:
    matches = list(config_dir.glob(pattern))
    return matches[0] if matches else None


def run_apply_rulesets(
    *,
    meta: bool = False,
    repo_name: str = "",
    apply: bool = False,
    config_dir: Path | None = None,
    workspace: Path | None = None,
    client_id: str | None = None,
) -> int:
    if not meta and not repo_name:
        print("ERROR: pass --meta or --repo <name>", file=sys.stderr)
        return 1
    if config_dir is None:
        raise RuntimeError(
            "config_dir not resolved — pass --client <id> or run launchpad onboard interview"
        )

    governance_path = _find_config(config_dir, "governance-*.yaml")
    programme_path = config_dir / "programme.yaml"
    if not governance_path or not programme_path.is_file():
        print("ERROR: programme and governance config are required", file=sys.stderr)
        return 1

    try:
        governance = load_governance(governance_path)
        programme = load_programme(programme_path)
    except SchemaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    target = programme.meta_repo if meta else repo_name
    if not meta and target not in governance.repos:
        print(f"ERROR: repo '{target}' not in governance", file=sys.stderr)
        return 1

    lock = load_lock()
    names = branch_names(lock, governance.policy)
    bodies = github_rulesets(names, lock=lock, extra_checks=governance.required_checks(target))
    print(f"apply-rulesets  →  {governance.org}/{target}  [task gate: {governance.task_gate(target)}]")
    for body in bodies:
        refs = body["conditions"]["ref_name"]["include"]
        checks = [c["context"] for r in body["rules"] if r["type"] == "required_status_checks"
                  for c in r["parameters"]["required_status_checks"]]
        pr = next((r["parameters"] for r in body["rules"] if r["type"] == "pull_request"), {})
        print(f"  {body['name']}: {', '.join(refs)}  checks: {', '.join(checks) or 'none'}  "
              f"approvals: {pr.get('required_approving_review_count', 0)}  "
              f"code-owner review: {'yes' if pr.get('require_code_owner_review') else 'no'}  "
              f"dismiss stale: {'yes' if pr.get('dismiss_stale_reviews_on_push') else 'no'}")

    try:
        resolve_programme_workspace(
            client_id=client_id,
            config_dir=config_dir,
            override=workspace,
        )
    except ClientRegistryError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"):
        from launchpad.github_client import GitHubClient
        from launchpad.preflight import visibility_problems
        with GitHubClient(dry_run=False) as client:
            problems = visibility_problems(client, governance.org, {target: governance.repos[target].visibility}
                                           if target in governance.repos else {})
        if problems:
            for prob in problems:
                print(f"ERROR: {prob}", file=sys.stderr)
            print_next_box([prob.split(" — ", 1)[1].split(", or upgrade")[0] + ", then: launchpad apply-rulesets "
                            + ("--meta" if meta else f"--repo {target}")])
            return 1

    try:
        with GitHubForgeProvider(dry_run=not apply) as forge:
            forge.ensure_merge_commit_only(governance.org, target)
            forge.delete_ruleset_named(governance.org, target, RULESET_NAME)
            for body in bodies:
                forge.ensure_ruleset(governance.org, target, body)
    except GitHubError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    target_flag = "--meta" if meta else f"--repo {target}"
    if not apply:
        print_next_box([f"launchpad apply-rulesets {target_flag} --apply"])
    else:
        print_next_box([f"launchpad status {target_flag}"])
    return 0
