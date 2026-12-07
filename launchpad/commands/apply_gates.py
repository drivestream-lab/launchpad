"""apply-gates — provision the contract's labels and check each gate's decider team on the repo."""

from __future__ import annotations

import sys
from pathlib import Path

from launchpad.clients import ClientRegistryError, resolve_programme_workspace
from launchpad.forge.providers.github import GitHubForgeProvider
from launchpad.github_ops import GITHUB_DEFAULT_LABELS
from launchpad.harness.paths import PM_HARNESS_PROFILE, PRAYOG_SKILLS_SUBMODULE_REL
from launchpad.harness.skills_resolve import (
    HarnessResolveError,
    resolve_delivery_contract,
    resolve_gate_resources,
)
from launchpad.schema import SchemaError
from launchpad.schema.governance import load_governance
from launchpad.schema.harness import load_harness
from launchpad.schema.programme import load_programme
from launchpad.ui import print_next_box


def _find_config(config_dir: Path, pattern: str) -> Path | None:
    matches = list(config_dir.glob(pattern))
    return matches[0] if matches else None


def run_apply_gates(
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

    harness_path = _find_config(config_dir, "harness-*.yaml")
    governance_path = _find_config(config_dir, "governance-*.yaml")
    programme_path = config_dir / "programme.yaml"
    if not harness_path or not governance_path or not programme_path.is_file():
        print("ERROR: programme, governance, and harness config are required", file=sys.stderr)
        return 1

    try:
        harness = load_harness(harness_path)
        governance = load_governance(governance_path)
        programme = load_programme(programme_path)
    except SchemaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    target = programme.meta_repo if meta else repo_name
    if not meta and target not in governance.repos:
        print(f"ERROR: repo '{target}' not in governance", file=sys.stderr)
        return 1
    stack = (
        governance.repos[target].stack
        if target in governance.repos
        else PM_HARNESS_PROFILE
    )
    profile_name = harness.resolve_profile(target, stack)
    if not profile_name or profile_name not in harness.profiles:
        print(f"ERROR: no harness profile for {target}", file=sys.stderr)
        return 1

    try:
        repo_path = resolve_programme_workspace(
            client_id=client_id,
            config_dir=config_dir,
            override=workspace,
        ) / target
    except ClientRegistryError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    prayog_root = repo_path / PRAYOG_SKILLS_SUBMODULE_REL
    if not prayog_root.is_dir():
        print(
            "ERROR: pinned Prayog checkout missing — run apply-harness first",
            file=sys.stderr,
        )
        return 1

    try:
        actual_contract = resolve_delivery_contract(prayog_root)
        if actual_contract != harness.delivery_contract:
            raise HarnessResolveError(
                f"delivery contract mismatch: harness expects "
                f"{harness.delivery_contract!r}, pinned Prayog provides "
                f"{actual_contract!r}"
            )
        role = governance.repos[target].role if target in governance.repos else ""
        labels, gate_deciders = resolve_gate_resources(prayog_root, profile_name, governance, role)
    except HarnessResolveError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"apply-gates  →  {governance.org}/{target}  [profile: {profile_name}]")
    print(f"  contract: {actual_contract}")

    errors = 0
    with GitHubForgeProvider(dry_run=not apply) as forge:
        for label in labels:
            forge.ensure_label(
                governance.org,
                target,
                label["name"],
                color=label["color"],
                description=label["description"],
            )

        known_teams = {team.name for team in governance.teams}
        for gate, deciders in gate_deciders.items():
            for decider in deciders:
                team = harness.delivery_roles.get(decider, "")
                if not team:
                    print(
                        f"  ✗  {gate}: decider {decider!r} has no team — map it under "
                        f"delivery_roles in {harness_path.name}",
                        file=sys.stderr,
                    )
                    errors += 1
                    continue
                if team not in known_teams:
                    print(
                        f"  ✗  {gate}: {decider} → {team} is not declared under teams: in "
                        f"{governance_path.name}",
                        file=sys.stderr,
                    )
                    errors += 1
                    continue
                permission = forge.team_repo_permission(governance.org, target, team)
                if permission is None:
                    print(
                        f"  ✗  {gate}: {decider} → {team} has no access to {target} — run: gh api -X PUT "
                        f"orgs/{governance.org}/teams/{team}/repos/{governance.org}/{target} -f permission=push",
                        file=sys.stderr,
                    )
                    errors += 1
                    continue
                print(f"  ✔  {gate}: {decider} → {team}  (permission: {permission})")

        live_names = set(forge.list_labels(governance.org, target))
        unmanaged = sorted(
            name
            for name in live_names
            if name in GITHUB_DEFAULT_LABELS
            or name not in {item["name"] for item in labels}
        )
        default_left = sorted(name for name in unmanaged if name in GITHUB_DEFAULT_LABELS)
        if default_left:
            print(
                "  [–] unmanaged GitHub default labels (left in place): "
                + ", ".join(default_left)
            )

    target_flag = "--meta" if meta else f"--repo {target}"
    if errors:
        print_next_box([f"fix the decider teams named above, then: launchpad apply-gates {target_flag}"
                        + (" --apply" if apply else "")])
    elif not apply:
        print_next_box([f"launchpad apply-gates {target_flag} --apply"])
    elif _rulesets_missing(governance.org, target):
        print_next_box([f"launchpad apply-rulesets {target_flag} --apply   (rulesets, default branch, event policies)"])
    else:
        print_next_box([f"launchpad status {target_flag}"])
    return 1 if errors else 0


def _rulesets_missing(org: str, repo: str) -> bool:
    """True unless GitHub shows the repo's rulesets (without a token: True, apply-rulesets comes next)."""
    import os
    if not (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")):
        return True
    from launchpad.github_client import GitHubClient, GitHubError
    from launchpad.v3.ruleset import RULESET_NAME
    try:
        with GitHubClient(dry_run=False) as client:
            names = {r.get("name") for r in client.rest("GET", f"/repos/{org}/{repo}/rulesets") or []}
    except GitHubError:
        return True
    return not any(str(n).startswith(RULESET_NAME + "-") for n in names)
