"""Preflight checks for launchpad (v0.5.10).

Checks:
  • clients.yaml exists and active client is resolvable
  • programme.yaml exists and is valid
  • programme_slug matches the active client id
  • env.d/<id>.env exists with a real GITHUB_TOKEN (not placeholder)
  • GitHub API is reachable with the token
  • .launchpad-version pin at meta root matches installed version
  • the channel: launchpad and the declared prayog-skills ref are a matching pair,
    and a stable programme carries no pre-release build
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from launchpad import __version__
from launchpad.clients import (
    ClientRegistryError,
    ENV_D_DIR,
    CLIENTS_FILE,
    config_dir_for_client,
    resolve_client_id,
    resolve_client_path,
)
from launchpad.github_client import GitHubClient, GitHubError


_TOKEN_PLACEHOLDER = "github_pat_REPLACE_ME"


def same_version(pin: str, installed: str) -> bool:
    """A .launchpad-version pin names the installed launchpad as the tag (v0.5.40-rc.8) or as the package
    version (0.5.40rc8)."""
    from packaging.version import InvalidVersion, Version
    try:
        return Version(pin.lstrip("v").replace("-rc.", "rc")) == Version(installed)
    except InvalidVersion:
        return pin == installed


def pair_problems(harness, version: str) -> list[str]:
    """The launchpad build and the declared prayog-skills refs match, on the programme's channel.

    A stable programme runs a stable launchpad and pins release tags only; every tag pinned is the
    one this launchpad build carries the contract of (the pin decision). Prints the pair."""
    from packaging.version import InvalidVersion, Version

    from launchpad.harness.skills_ref import pin_ref_problem
    from launchpad.v3.pin import supported_pin

    cfg = f"config/harness-{harness.org}.yaml"
    pair = supported_pin()
    print(f"channel: {harness.channel}  (launchpad v{version} pairs with prayog-skills {pair or 'none'})")
    problems: list[str] = []
    try:
        pre = Version(version).is_prerelease
    except InvalidVersion:
        pre = True
    if harness.channel == "stable" and pre:
        problems.append(f"launchpad v{version} is a pre-release build and the programme's channel is stable\n"
                        f"  Install a stable launchpad release, or set channel: pre-release in {cfg} "
                        "to opt into pre-release work.")
    for pname, profile in harness.profiles.items():
        for sk in profile.skills:
            if (sk.repo or "").split("/")[-1] != "prayog-skills":
                continue
            ref = (sk.ref or "").strip()
            problem = pin_ref_problem(sk.org, sk.repo, ref, channel=harness.channel)
            if problem:
                head, _, fix = problem.partition(" — ")
                problems.append(f"{head} (profile {pname})\n  Fix in {cfg}: {fix}")
            elif pair and ref.startswith("v") and ref != pair:
                problems.append(f"prayog-skills @{ref} (profile {pname}) is not the build launchpad v{version} "
                                f"pairs with ({pair})\n  Set skills[].ref to {pair} in {cfg}, or install the "
                                f"launchpad release that pairs with {ref}.")
    return problems


def _governance(meta_path: Path | None):
    """The programme's governance (repo visibility for the plan check), or None when it is not there or invalid
    (status and init-client report that)."""
    if meta_path is None:
        return None
    found = sorted((meta_path / "config").glob("governance-*.yaml"))
    if not found:
        return None
    try:
        from launchpad.schema.governance import load_governance
        return load_governance(found[0])
    except Exception:  # noqa: BLE001 — an invalid file: init-client and status name the fix
        return None


def run(*, verbose: bool = False) -> int:
    errors: list[str] = []
    warnings: list[str] = []

    print(f"launchpad {__version__}")
    print()

    # ── Client / clients.yaml ────────────────────────────────────────────────
    client_id = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
    if not client_id:
        # Try resolving without an explicit arg (picks up default: or sole client)
        try:
            client_id = resolve_client_id("") or ""
        except ClientRegistryError:
            client_id = ""

    if not client_id:
        errors.append(
            f"no active client — pass --client <id> or set 'default:' in {CLIENTS_FILE}\n"
            "  First time? Run: launchpad onboard interview"
        )
    else:
        print(f"client:  {client_id}")
        env_file = ENV_D_DIR / f"{client_id}.env"
        if env_file.is_file():
            print(f"secrets: {env_file}")
        else:
            warnings.append(
                f"env file not found: {env_file}\n"
                f"  Create it with your GITHUB_TOKEN — run: launchpad onboard interview"
            )

    # ── Meta repo path / programme.yaml ─────────────────────────────────────
    meta_path: Path | None = None
    if client_id:
        try:
            meta_path = resolve_client_path(client_id)
            print(f"meta:    {meta_path}")
        except ClientRegistryError as exc:
            errors.append(str(exc))

    programme_slug_from_yaml: str = ""
    if meta_path:
        prog_path = meta_path / "config" / "programme.yaml"
        if prog_path.is_file():
            try:
                from launchpad.schema.programme import load_programme
                prog = load_programme(prog_path)
                programme_slug_from_yaml = prog.programme_slug
                print(f"programme: {prog.programme}  (slug: {prog.programme_slug}  org: {prog.org})")

                if client_id and programme_slug_from_yaml and client_id != programme_slug_from_yaml:
                    warnings.append(
                        f"client id '{client_id}' does not match "
                        f"programme_slug '{programme_slug_from_yaml}' in programme.yaml\n"
                        f"  Tip: the client id in clients.yaml should equal the programme_slug."
                    )
            except Exception as exc:
                warnings.append(f"programme.yaml invalid: {exc}")
        elif verbose:
            print("programme.yaml: not found  (run: launchpad onboard interview)")

        pin_path = meta_path / ".launchpad-version"
        if pin_path.is_file():
            pin = pin_path.read_text().strip()
            print(f"pinned:  {pin}")
            if not same_version(pin, __version__):
                warnings.append(
                    f"installed v{__version__} != .launchpad-version pin '{pin}'\n"
                    f"  Update the pin or reinstall the matching version."
                )
        elif verbose:
            print(".launchpad-version: not pinned  (apply-harness --meta --apply writes it)")

        harness_matches = list((meta_path / "config").glob("harness-*.yaml"))
        if harness_matches:
            try:
                from launchpad.schema.harness import load_harness

                harness = load_harness(harness_matches[0])
                pair_errors = pair_problems(harness, __version__)
                errors.extend(pair_errors)
                if harness.delivery_contract:
                    print(f"delivery_contract: {harness.delivery_contract}")
                    print(
                        "  Tip: run `launchpad status --meta` to verify the "
                        "pinned prayog-skills contract and GitHub freshness"
                    )

            except Exception as exc:
                warnings.append(f"harness YAML invalid: {exc}")

    # ── GitHub token ─────────────────────────────────────────────────────────
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if not token:
        env_hint = ENV_D_DIR / f"{client_id or '<slug>'}.env"
        errors.append(
            f"GITHUB_TOKEN not set\n"
            f"  Add it to {env_hint} and make sure the env file is loaded.\n"
            f"  The token is loaded automatically when you pass --client <id>."
        )
    elif token == _TOKEN_PLACEHOLDER:
        env_file_path = ENV_D_DIR / f"{client_id or 'unknown'}.env"
        errors.append(
            f"GITHUB_TOKEN is still the placeholder value\n"
            f"  Replace it with a real PAT in {env_file_path}"
        )
    else:
        print("GITHUB_TOKEN: set")
        try:
            with GitHubClient(dry_run=False) as client:
                login = client.whoami()
                from launchpad.preflight import token_scope_problems, visibility_problems
                scope_problems = token_scope_problems(client, str(ENV_D_DIR / f"{client_id or '<client>'}.env"))
                gov = _governance(meta_path)
                plan_problems = visibility_problems(client, gov.org, {r: e.visibility for r, e in gov.repos.items()}
                                                    ) if gov is not None else []
            print(f"github user: {login}")
            errors.extend(scope_problems)
            if not scope_problems:
                print("token scopes: OK (repo, admin:org, workflow, project)")
            errors.extend(plan_problems)
            if gov is not None and not plan_problems:
                print(f"repo visibility: OK for the {gov.org} plan (rulesets enforce on every governed repo)")
        except GitHubError as exc:
            errors.append(f"GitHub API error: {exc}")

    print()
    for w in warnings:
        print(f"WARN:  {w}")
    for e in errors:
        print(f"ERROR: {e}", file=sys.stderr)

    from launchpad.ui import print_next_box
    prefix = f"--client {client_id} " if client_id else ""
    if errors:
        print_next_box([f"fix the first ERROR above, then: launchpad {prefix}doctor"])
        return 1

    print("doctor: OK")
    if meta_path and (meta_path / ".git").exists():
        print_next_box([f"launchpad {prefix}status --meta"])
    else:
        print_next_box([f"launchpad {prefix}init-client --meta   (dry run first; then --apply)"])
    return 0
