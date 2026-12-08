"""apply-rulesets — push the contract's ruleset per branch role and the Actions event policies to GitHub,
and make the integration branch the default branch (#95, #116, #125, #128, #130, #140)."""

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
from launchpad.v3.policies import (DefaultBranchError, actions_event_policies, branch_names, ensure_event_policies,
                                   ensure_integration_default)
from launchpad.v3.ruleset import BypassError, github_rulesets, resolve_bypass, resolve_check_apps


def _find_config(config_dir: Path, pattern: str) -> Path | None:
    matches = list(config_dir.glob(pattern))
    return matches[0] if matches else None


def _lp() -> str:
    client = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
    return f"launchpad {'--client ' + client + ' ' if client else ''}"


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
        print_next_box([f"{_lp()}apply-rulesets --repo <name>   (or --meta)"])
        return 1
    if config_dir is None:
        raise RuntimeError(
            "config_dir not resolved — pass --client <id> or run launchpad onboard interview"
        )

    governance_path = _find_config(config_dir, "governance-*.yaml")
    programme_path = config_dir / "programme.yaml"
    if not governance_path or not programme_path.is_file():
        print("ERROR: programme and governance config are required", file=sys.stderr)
        print_next_box([f"{_lp()}onboard interview   (writes programme.yaml and governance-<org>.yaml)"])
        return 1

    try:
        governance = load_governance(governance_path)
        programme = load_programme(programme_path)
    except SchemaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print_next_box([f"fix {governance_path.name} as the error says, then: {_lp()}apply-rulesets"])
        return 1

    target = programme.meta_repo if meta else repo_name
    flag = "--meta" if meta else f"--repo {target}"
    if not meta and target not in governance.repos:
        print(f"ERROR: repo '{target}' not in governance", file=sys.stderr)
        print_next_box([f"add {target} under repos: in {governance_path.name}, then: {_lp()}apply-rulesets {flag}"])
        return 1

    org = governance.org
    users = [b for b in governance.bypass if b["actor_type"] == "User"]
    if users:  # refused before anything is read or written
        try:
            resolve_bypass(None, org, users)
        except BypassError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            print_next_box([f"replace the user entry under bypass: in {governance_path.name} with a team, then: "
                            f"{_lp()}apply-rulesets {flag}"])
            return 1

    lock = load_lock()
    names = branch_names(lock, governance.policy)
    token = bool(os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))
    bypass_actors: list[dict] = []
    apps = governance.check_apps(target)
    check_apps: dict[str, int] = {}
    if (governance.bypass or apps) and token:
        from launchpad.github_client import GitHubClient
        try:
            with GitHubClient(dry_run=False) as client:
                bypass_actors = resolve_bypass(client, org, governance.bypass)
                check_apps = resolve_check_apps(client, org, apps)
        except BypassError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            print_next_box([f"{str(exc).split(' — ', 1)[-1]}, then: {_lp()}apply-rulesets {flag}"])
            return 1
    elif (governance.bypass or apps) and apply:
        what = "bypass actors" if governance.bypass else "check_apps"
        print(f"ERROR: governance declares {what}, and resolving their GitHub ids needs GITHUB_TOKEN",
              file=sys.stderr)
        print_next_box([f"add GITHUB_TOKEN to ~/.config/launchpad/env.d/<client>.env, then: "
                        f"{_lp()}apply-rulesets {flag} --apply"])
        return 1

    bodies = github_rulesets(names, lock=lock, extra_checks=governance.required_checks(target),
                             bypass_actors=bypass_actors, check_apps=check_apps)
    print(f"apply-rulesets  →  {org}/{target}  [task gate: {governance.task_gate(target)}]")
    for body in bodies:
        refs = body["conditions"]["ref_name"]["include"]
        checks = [c["context"] + (f" (App {apps[c['context']]})" if c["context"] in apps else "*")
                  for r in body["rules"]
                  if r["type"] == "required_status_checks" for c in r["parameters"]["required_status_checks"]]
        pr = next((r["parameters"] for r in body["rules"] if r["type"] == "pull_request"), {})
        print(f"  {body['name']}: {', '.join(refs)}  checks: {', '.join(checks) or 'none'}  "
              f"approvals: {pr.get('required_approving_review_count', 0)}  "
              f"dismiss stale: {'yes' if pr.get('dismiss_stale_reviews_on_push') else 'no'}")
    print("  (* pinned to GitHub Actions, (App …) to the App governance check_apps names: a status posted by hand "
          "does not count)")
    declared = ", ".join(f"{b['type']}{(' ' + b['actor']) if b['actor'] else ''} ({b['mode']})" for b in governance.bypass)
    print(f"  bypass: {declared or 'none'}  (governance bypass:, written on every run)")
    for p in actions_event_policies(lock):
        wp = p["conditions"]["workflow_path"]
        scope = f"only {', '.join(wp['include'])}" if wp["include"] else f"every workflow but {', '.join(wp['exclude'])}"
        print(f"  Actions event policy {p['name']}: {scope}")

    try:
        resolve_programme_workspace(
            client_id=client_id,
            config_dir=config_dir,
            override=workspace,
        )
    except ClientRegistryError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print_next_box([f"{_lp()}init-client {flag}   (registers the workspace), then: {_lp()}apply-rulesets {flag}"])
        return 1

    if token:
        from launchpad.github_client import GitHubClient
        from launchpad.preflight import visibility_problems
        with GitHubClient(dry_run=False) as client:
            problems = visibility_problems(client, org, {target: governance.repos[target].visibility}
                                           if target in governance.repos else {})
        if problems:
            for prob in problems:
                print(f"ERROR: {prob}", file=sys.stderr)
            print_next_box([prob.split(" — ", 1)[1].split(", or upgrade")[0] + f", then: {_lp()}apply-rulesets {flag}"])
            return 1

    delete_on_merge = bool(lock["branches"].get("delete_on_merge"))
    try:
        with GitHubForgeProvider(dry_run=not apply) as forge:
            if token:
                print(f"  {'✔  ' if apply else ''}"
                      + ensure_integration_default(forge.client, org, target, names["integration"], apply=apply,
                                                   flag=flag))
            forge.ensure_merge_commit_only(org, target, delete_branch_on_merge=delete_on_merge)
            for body in bodies:
                forge.ensure_ruleset(org, target, body)
            if apply:
                for line in ensure_event_policies(forge.client, org, target, lock):
                    print(f"  ✔  {line}")
            else:
                print(f"  [dry-run] ensure Actions event policies by name: {org}/{target}")
    except DefaultBranchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print_next_box([f"{str(exc).split(' — ', 1)[-1]}, then: {_lp()}apply-rulesets {flag} --apply"])
        return 1
    except GitHubError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print_next_box([f"fix the GitHub error above (token scopes: repo, admin:org), then: "
                        f"{_lp()}apply-rulesets {flag} --apply"])
        return 1

    if not apply:
        print_next_box([f"{_lp()}apply-rulesets {flag} --apply"])
    elif _forge_templates_missing(workspace, client_id, config_dir, target):
        print_next_box([f"{_lp()}apply-forge-templates {flag} --apply   (issue forms and the PR template)"])
    else:
        print_next_box([f"{_lp()}status {flag}"])
    return 0


def _forge_templates_missing(workspace: Path | None, client_id: str | None, config_dir: Path, target: str) -> bool:
    """True when the clone has no issue forms yet (apply-forge-templates comes next in the bootstrap)."""
    try:
        ws = resolve_programme_workspace(client_id=client_id, config_dir=config_dir, override=workspace)
    except ClientRegistryError:
        return False
    clone = Path(ws).expanduser() / target
    return clone.is_dir() and not (clone / ".github" / "ISSUE_TEMPLATE" / "config.yml").is_file()
