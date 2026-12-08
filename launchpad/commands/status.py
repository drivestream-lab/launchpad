"""status — programme readiness checklist + kit health.

Two views depending on flag:

  --meta   (PM / Operator view)
    Kit version check (installed vs latest on drivestream-lab)
    Meta repo phase checklist: governance, clone, scaffold, harness
    Constitution pins declared across all harness profiles
    Skills pins declared across all harness profiles
    Foundation freshness: new tags available on scaffold template repos

  --repo <name>   (Engineer / Repo-owner view)
    Kit version check
    Repo phase checklist: governance, clone, scaffold, harness
    Constitution / skills: local HEAD vs origin tip for declared ref (SSOT)
    Exit code 1 if drift detected — safe for CI pipelines

check-harness is removed — status --repo covers its functionality.

Usage:
  launchpad status --meta
  launchpad status --repo <name>
  launchpad status --no-client --config-dir <meta>/config --workspace <root> --repo <name>
  launchpad status --repo <name> --format json
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
from packaging.version import InvalidVersion, Version

from launchpad import __version__
from launchpad import github_ops
from launchpad.forge.templates.render import build_render_context, forge_plan, get_layout
from launchpad.harness.community_skills import community_skill_names
from launchpad.clients import resolve_programme_workspace
from launchpad.output import CommandReport
from launchpad.programme.board_binding import resolve_board_binding
from launchpad.harness.paths import HARNESS_PROFILE_REL, PM_HARNESS_PROFILE, PRAYOG_SKILLS_SUBMODULE_REL
from launchpad.harness.skills_materialize import all_runtime_skills_present, hub_skill_present, runtime_skill_present
from launchpad.harness.submodules import compare_local_to_origin
from launchpad.harness.skills_resolve import (
    HarnessResolveError,
    resolve_delivery_contract,
    resolve_gate_resources,
    resolve_skill_names,
)
from launchpad.github_client import GitHubClient, GitHubError
from launchpad.schema import SchemaError
from launchpad.ui import print_next_box

_KIT_REPO = "drivestream-lab/launchpad"
_API_TIMEOUT = 4.0


# ── Helpers ──────────────────────────────────────────────────────────────────


def _find_config(config_dir: Path, pattern: str) -> Path | None:
    matches = list(config_dir.glob(pattern))
    return matches[0] if matches else None


def _mark(ok: bool | None, *, neutral: bool = False) -> str:
    """
    ok=True   → [✔]  done / healthy
    ok=False  → [✗]  expected but missing (action required)
    ok=None   → [?]  unknown / prereq not met
    neutral   → [–]  intentionally off (no action needed)
    """
    if neutral:
        return "–"
    if ok is None:
        return "?"
    return "✔" if ok else "✗"


def _section(title: str) -> None:
    print(f"\n── {title} {'─' * max(0, 54 - len(title))}")


# ── Kit version ──────────────────────────────────────────────────────────────


def _fetch_latest_kit_version() -> str | None:
    """The newest launchpad release tag (pre-releases included, so an rc build compares against rcs):
    '' when the repo has no release, None when GitHub could not be reached."""
    try:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")  # unauthenticated calls hit the rate limit
        r = httpx.get(
            f"https://api.github.com/repos/{_KIT_REPO}/releases",
            params={"per_page": 30},
            timeout=_API_TIMEOUT,
            headers={"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {token}"} if token else {})},
        )
        if r.status_code != 200:
            return None
        tags = [str(x.get("tag_name") or "").lstrip("v") for x in r.json() if not x.get("draft")]
        tags = [t for t in tags if _semver(t) > Version("0")]
        return max(tags, key=_semver) if tags else ""
    except Exception:
        return None


def _semver(v: str) -> Version:
    """Parse stable and prerelease versions for comparison."""
    try:
        return Version(v.replace("-rc.", "rc"))
    except InvalidVersion:
        return Version("0")


def _print_kit_section() -> bool:
    """Print kit version block. Returns True if upgrade needed."""
    _section("Kit")
    installed = __version__
    latest = _fetch_latest_kit_version()
    if latest is None:
        print(f"  [?] launchpad v{installed}  (GitHub releases unreachable — check the network or rate limit, "
              f"then re-run status)")
        return False
    if not latest:
        print(f"  [?] launchpad v{installed}  (no launchpad release published yet to compare with)")
        return False
    if _semver(installed) > _semver(latest):
        print(f"  [✔] launchpad v{installed}  (newer than the latest release v{latest}: a build ahead of it)")
        return False
    if _semver(latest) <= _semver(installed):
        print(f"  [✔] launchpad v{installed}  (up to date)")
        return False
    print(f"  [!] launchpad v{installed} installed — v{latest} available")
    print(f'      Upgrade: pipx install "launchpad @ git+https://github.com/{_KIT_REPO}@v{latest}"')
    return True


# ── Foundation freshness (PM view) ───────────────────────────────────────────


def _latest_tag(org: str, repo: str) -> str | None:
    """Return latest tag name without leading ``v``, or None on failure."""
    try:
        r = httpx.get(
            f"https://api.github.com/repos/{org}/{repo}/tags",
            timeout=_API_TIMEOUT,
            headers={"Accept": "application/vnd.github+json"},
        )
        if r.status_code == 200:
            tags = r.json()
            if tags:
                return tags[0]["name"].lstrip("v")
    except Exception:
        pass
    return None



def _print_foundation_section(sca: Any) -> None:
    """Print foundation freshness for all scaffold entries that have template + ref set."""
    entries: list[tuple[str, str, str]] = []  # (label, org/repo, declared_ref)

    def _collect(label: str, entry: Any) -> None:
        if entry is None:
            return
        t = getattr(entry, "template", "") or ""
        ref = getattr(entry, "ref", "") or ""
        if not t or not ref:
            return
        if t.startswith("gh:"):
            slug = t[3:]  # e.g. drivestream-lab/python-fastapi-foundation
            parts = slug.split("/", 1)
            if len(parts) == 2:
                entries.append((label, slug, ref.lstrip("v")))

    _collect("meta", sca.meta)
    for rname, rentry in (sca.repos or {}).items():
        _collect(rname, rentry)

    if not entries:
        return

    _section("Foundation updates")
    api_unavailable = False
    for label, slug, declared_ref in entries:
        parts = slug.split("/", 1)
        org_slug, repo_slug = parts[0], parts[1]
        latest = _latest_tag(org_slug, repo_slug)
        if latest is None:
            api_unavailable = True
            print(f"  [?] {repo_slug:<38}  v{declared_ref}  (check unavailable — check the network and GITHUB_TOKEN, then re-run status)")
        elif latest == declared_ref:
            print(f"  [✔] {repo_slug:<38}  v{declared_ref}  (up to date)")
        else:
            print(f"  [!] {repo_slug:<38}  v{declared_ref} declared — v{latest} available")

    if api_unavailable:
        print("  (some checks skipped — offline?)")


# ── Governance pins (PM view) ─────────────────────────────────────────────────


def _print_governance_pins(h: Any) -> None:
    _section("Governance pins  (declared in harness YAML)")
    for pname, profile in h.profiles.items():
        if profile.constitution is None:
            print(f"  –   {pname:<20}  no constitution (by design)")
        else:
            con = profile.constitution
            print(f"  [→] {pname:<20}  {con.repo:<34}  @ {con.ref}")
        if not profile.skills:
            print(f"  –   {pname:<20}  no skills (by design)")
        else:
            for skill in profile.skills:
                label = f"{skill.org}/{skill.repo}"
                print(f"  [→] {pname:<20}  {label:<34}  @ {skill.ref or 'HEAD'}")


def _print_prayog_freshness(h: Any, repo_path: Path | None = None) -> bool:
    """Advisory: declared prayog-skills refs vs the pin this launchpad records (v3/pin.py)."""
    from launchpad.v3.pin import load_pin_decision

    refs = sorted({(skill.ref or "").strip() for profile in h.profiles.values() for skill in profile.skills
                   if (skill.repo or "").split("/")[-1] == "prayog-skills" and (skill.ref or "").strip()})
    if not refs:
        return False
    _section("Prayog skills pin")
    behind = False
    from launchpad.v3.pin import supported_pin
    recorded = supported_pin()
    sha = ""  # the pin recorded in the repo's last commit (not the local checkout)
    if repo_path is not None:
        tree = _git_out(repo_path, "ls-tree", "HEAD", "prayog-skills").split()
        sha = tree[2][:7] if len(tree) >= 3 else ""
    at = f" at {sha}" if sha else ""
    for declared in refs:
        if not recorded:
            print(f"  [?] prayog-skills @{declared}{at}  (this launchpad pins no prayog version — install launchpad from a release tag)")
        elif declared == recorded:
            print(f"  [✔] prayog-skills @{declared}{at}  (the version whose contract this launchpad carries)")
        elif not re.match(r"^v\d", declared):
            print(f"  [→] prayog-skills @{declared}{at}  (a branch, for pre-release use; this launchpad carries the contract of {recorded})")
            if sha:
                url = next((f"https://github.com/{sk.org}/{sk.repo}" for pr in h.profiles.values() for sk in pr.skills
                            if (sk.repo or "").split("/")[-1] == "prayog-skills"), "")
                tip = subprocess.run(["git", "ls-remote", url, declared], capture_output=True, text=True).stdout.split()
                checkout = _git_out(repo_path, "-C", "prayog-skills", "rev-parse", "HEAD") if repo_path else ""
                if tip and not tip[0].startswith(sha):
                    if checkout and checkout == tip[0]:
                        print(f"  [→] the checkout is at the new tip {tip[0][:7]}; the pin move is not committed yet "
                              f"(GitHub governance gives the pull request to open)")
                    else:
                        client = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
                        lp = f"launchpad {'--client ' + client + ' ' if client else ''}"
                        print(f"  [✗] {declared} has moved to {tip[0][:7]} — {lp}apply-harness --meta --apply")
                        behind = True
        else:
            print(f"  [!] prayog-skills @{declared}{at}  — this launchpad carries the contract of {recorded}; "
                  f"bump skills[].ref in the harness config when ready")
    return behind


# ── Submodule drift (Engineer view) ───────────────────────────────────────────


def _get_local_submodule_ref(repo_path: Path, submodule_rel: str) -> str | None:
    """Return the current HEAD ref of a submodule, or None if not present."""
    sub_path = repo_path / submodule_rel
    if not sub_path.is_dir():
        return None
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=sub_path,
        capture_output=True,
        text=True,
    )
    sha = result.stdout.strip()
    # Try to resolve the SHA to a tag name
    tag_result = subprocess.run(
        ["git", "describe", "--tags", "--exact-match", sha],
        cwd=sub_path,
        capture_output=True,
        text=True,
    )
    if tag_result.returncode == 0:
        return tag_result.stdout.strip()
    return sha[:7] if sha else None


def _print_submodule_drift(
    *,
    section: str,
    repo_label: str,
    declared_ref: str,
    submodule_rel: str,
    repo_path: Path,
) -> bool:
    """Print local HEAD vs origin tip for declared ref. Returns True if drift."""
    _section(section)
    print(f"  [→] declared:  {repo_label} @ {declared_ref}")

    local_ref = _get_local_submodule_ref(repo_path, submodule_rel)
    if local_ref is None:
        print("  [✗] local:     not pinned yet")
        return True

    sub_path = repo_path / submodule_rel
    tip = compare_local_to_origin(sub_path, declared_ref)
    local_disp = local_ref
    local_short = (tip.local_sha or "")[:7] or "?"
    origin_short = (tip.origin_sha or "")[:7] or "?"

    if not tip.unavailable and tip.origin_sha:
        if tip.in_sync:
            print(
                f"  [✔] local:     {repo_label} @ {local_disp}  "
                f"(in sync with origin tip {origin_short})"
            )
            return False
        print(
            f"  [!] origin tip moved: local {local_short} → origin {origin_short}  "
            f"(ref {declared_ref})"
        )
        print(f"  [!] local:     {repo_label} @ {local_disp}  ← behind origin tip")
        return True

    # Origin unreachable — do not claim remote-current; fall back to local objects.
    print("  [?] origin:    tip check unavailable — check the network and GITHUB_TOKEN, then re-run status")
    declared_sha = ""
    for candidate in (f"origin/{declared_ref}", declared_ref):
        result = subprocess.run(
            ["git", "rev-parse", "--verify", candidate],
            cwd=sub_path,
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            declared_sha = result.stdout.strip()
            break

    if local_ref == declared_ref or (tip.local_sha and tip.local_sha == declared_sha):
        print(
            f"  [✔] local:     {repo_label} @ {local_disp}  "
            f"(local objects match declared; origin not verified)"
        )
        return False

    print(f"  [!] local:     {repo_label} @ {local_disp}  ← behind declared {declared_ref}")
    return True


def _print_constitution_drift(profile: Any, repo_path: Path) -> bool:
    """Print declared vs local constitution state. Returns True if drift detected."""
    con = profile.constitution
    if con is None:
        _section("Constitution")
        print("  –   no constitution for this profile (by design)")
        return False

    return _print_submodule_drift(
        section="Constitution",
        repo_label=con.repo,
        declared_ref=con.ref,
        submodule_rel=".cursor/rules",
        repo_path=repo_path,
    )


def _print_skills_drift(profile: Any, repo_path: Path) -> bool:
    """Print declared vs local skills submodule state. Returns True if any drift."""
    if not profile.skills:
        _section("Skills")
        print("  –   no skills for this profile (by design)")
        return False

    drift = False
    legacy_nested = repo_path / ".agents" / "skills" / "prayog-skills"
    if legacy_nested.is_dir() and not (repo_path / PRAYOG_SKILLS_SUBMODULE_REL).is_dir():
        _section("Skills bundle  (prayog-skills)")
        print(
            "  [✗] local:     nested .agents/skills/prayog-skills/ "
            f"(expected {PRAYOG_SKILLS_SUBMODULE_REL}/ at repo root — re-run apply-harness)"
        )
        drift = True

    for skill in profile.skills:
        declared = skill.ref or "HEAD"
        label = f"{skill.org}/{skill.repo}"
        rel = PRAYOG_SKILLS_SUBMODULE_REL
        if _print_submodule_drift(
            section=f"Skills bundle  ({skill.repo})",
            repo_label=label,
            declared_ref=declared,
            submodule_rel=rel,
            repo_path=repo_path,
        ):
            drift = True
    return drift


def _expected_skill_names(repo_path: Path, profile: Any, profile_name: str) -> list[str]:
    """Skill names that should exist in the harness hub and runtime roots."""
    submodule_root = repo_path / PRAYOG_SKILLS_SUBMODULE_REL
    names: list[str] = []
    if submodule_root.is_dir():
        try:
            names = resolve_skill_names(submodule_root, profile, profile_name)
        except HarnessResolveError:
            return community_skill_names(profile)
    return names + community_skill_names(profile)


def _harness_materialized_ok(repo_path: Path, profile_name: str, profile: Any) -> bool:
    if not profile.skills:
        return True

    if not (repo_path / PRAYOG_SKILLS_SUBMODULE_REL).is_dir():
        return False

    expected = _expected_skill_names(repo_path, profile, profile_name)
    if not expected:
        return False

    if not (repo_path / ".harness-pin.yaml").is_file():
        return False

    return all_runtime_skills_present(repo_path, expected, profile.skill_runtimes)


def _forge_state(repo_path: Path, *, is_meta: bool, gov: Any, prog: Any, provider: str) -> tuple[list[str], list[str]]:
    """(missing, stale) forge files — the same plan apply-forge-templates prints."""
    from launchpad.v3.contract import ContractError, load_lock
    if gov is None or prog is None:
        missing = [e.dest_rel for e in get_layout(provider, is_meta=is_meta) if not (repo_path / e.dest_rel).is_file()]
        return missing, []
    try:
        lock = load_lock(repo_path / "prayog-skills")
    except ContractError:
        lock = None
    plan = forge_plan(repo_path, is_meta=is_meta, provider=provider, context=build_render_context(gov, prog), lock=lock,
                      formats=gov.settings.get("item_ids") or None)
    return [f.rel for f in plan if f.state == "missing"], [f.rel for f in plan if f.state == "stale"]


def _print_materialized_skills_check(profile_name: str, repo_path: Path, profile: Any) -> bool:
    """Print hub + runtime skill path health. Returns True if any missing."""
    if not profile.skills:
        return False

    expected = _expected_skill_names(repo_path, profile, profile_name)
    if not expected:
        return False

    _section("Agent skills  (hub + runtime paths)")
    drift = False
    for name in expected:
        hub_ok = hub_skill_present(repo_path, name)
        if hub_ok:
            print(f"  [✔] .harness/skills/{name}/")
        else:
            print(f"  [✗] .harness/skills/{name}/  (missing — run apply-harness --apply)")
            drift = True
        for runtime in profile.skill_runtimes:
            if runtime_skill_present(repo_path, name, runtime):
                print(f"  [✔] {runtime}/{name}/")
            else:
                print(f"  [✗] {runtime}/{name}/  (missing — run apply-harness --apply)")
                drift = True
    return drift


def _print_delivery_contract_check(repo_path: Path, expected: str) -> bool:
    """Print expected vs pinned Prayog delivery contract. Returns drift."""
    if not expected:
        return False
    _section("Delivery contract")
    submodule_root = repo_path / PRAYOG_SKILLS_SUBMODULE_REL
    try:
        actual = resolve_delivery_contract(submodule_root)
    except HarnessResolveError as exc:
        print(f"  [✗] {exc}")
        print(
            "      Bump skills[].ref to a GitHub release that ships "
            "delivery-contract.yaml, or omit delivery_contract for a legacy pin"
        )
        return True
    if actual == expected:
        print(f"  [✔] {actual}  (matches harness)")
        return False
    print(f"  [✗] declared: {expected}  pinned: {actual}")
    print(
        "      Align harness delivery_contract with the pin, or bump skills[].ref "
        "to a release that provides the expected contract"
    )
    return True


def _print_delivery_gates_check(
    repo_path: Path,
    profile_name: str,
    delivery_roles: dict[str, str],
    org: str,
    repo: str,
    gov: Any = None,
) -> bool:
    """Print contract label and gate-decider team readiness. Returns drift."""
    submodule_root = repo_path / PRAYOG_SKILLS_SUBMODULE_REL
    try:
        role = gov.repos[repo].role if gov is not None and repo in gov.repos else ""
        labels, gate_deciders = resolve_gate_resources(submodule_root, profile_name, gov, role)
    except HarnessResolveError as exc:
        _section("Delivery gates")
        print(f"  [✗] {exc}")
        return True
    if not labels and not gate_deciders:
        return False

    _section("Delivery gates")
    drift = False
    try:
        with GitHubClient(dry_run=False) as client:
            live = github_ops.repo_labels(client, org, repo)
            for expected in labels:
                actual = live.get(expected["name"])
                if actual is None:
                    print(f"  [✗] label missing: {expected['name']}")
                    drift = True
                    continue
                color_ok = str(actual.get("color") or "").upper() == expected["color"].upper()
                description_ok = str(actual.get("description") or "") == expected["description"]
                ok = color_ok and description_ok
                print(f"  [{'✔' if ok else '✗'}] label: {expected['name']}")
                drift = drift or not ok

            for gate, role in ((g, d) for g, ds in gate_deciders.items() for d in ds):
                team = delivery_roles.get(role, "")
                if not team:
                    print(f"  [✗] {gate}: decider {role!r} has no team — map it under delivery_roles "
                          f"in harness-{org}.yaml")
                    drift = True
                    continue
                permission = github_ops.team_repo_permission(client, org, repo, team)
                if permission is None:
                    from launchpad.v3.team_check import team_problems as _tp
                    gone = [p for p in _tp(client, org, repo, team) if "does not exist" in p]
                    print(f"  [✗] {gate}: {role} → {team}  ({gone[0]})" if gone else
                          f"  [✗] {gate}: {role} → {team} has no access to {org}/{repo} — run: gh api -X PUT "
                          f"orgs/{org}/teams/{team}/repos/{org}/{repo} -f permission=push")
                    drift = True
                    continue
                from launchpad.v3.team_check import team_problems
                probs = [p for p in team_problems(client, org, repo, team) if "no members" in p]
                if probs:
                    print(f"  [✗] {gate}: {role} → {team}  ({probs[0]})")
                    drift = True
                    continue
                print(f"  [✔] {gate}: {role} → {team}  (permission: {permission})")
    except GitHubError as exc:
        print(f"  [?] gate check unavailable: {exc}")
    return drift


def _print_governance_section(gov: Any, repo: str) -> None:
    """The repo's governance as the contract reads it: task-gate level, wave sign-off, checks, flows, autonomy."""
    from launchpad.v3.contract import load_lock
    from launchpad.v3.governance_check import governance_rows
    _section("Governance")
    for mark, text in governance_rows(gov, repo, load_lock()):
        print(f"  [{mark}] {text}")


# ── Main ─────────────────────────────────────────────────────────────────────


def run_status(
    *,
    meta: bool = False,
    repo_name: str = "",
    config_dir: Path | None = None,  # None only in tests — main() always resolves via clients.yaml
    workspace: Path | None = None,
    client_id: str | None = None,
    output_format: str = "text",
) -> int:
    from launchpad.github_client import cached_reads
    report = CommandReport("status", output_format=output_format)
    with report, cached_reads():
        return _run_status(
            report,
            meta=meta,
            repo_name=repo_name,
            config_dir=config_dir,
            workspace=workspace,
            client_id=client_id,
        )


def _print_reviewer_teams_check(repo_path: Path, org: str, repo: str, policy: dict) -> bool:
    """Blocking reviewer teams exist, have members and write access; CODEOWNERS has no errors on GitHub."""
    from launchpad.v3.reviewers import ReviewersError, parse_reviewers
    from launchpad.v3.team_check import check_reviewer_teams, codeowners_errors

    _section("Reviewer teams")
    if not (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")):
        print("  [!] not checked  (GITHUB_TOKEN not set)")
        return True
    try:
        entries = parse_reviewers((repo_path / "REVIEWERS").read_text(encoding="utf-8"))
    except ReviewersError as exc:
        print(f"  [✗] REVIEWERS  ({exc})")
        return True
    from launchpad.github_client import GitHubClient
    with GitHubClient(dry_run=False) as client:
        problems = check_reviewer_teams(client, org, repo, entries)
        problems += codeowners_errors(client, org, repo, str(policy.get("integration_branch") or "develop"))
    if not problems:
        print("  [✔] every blocking team exists, has members and can write; CODEOWNERS has no errors")
        return False
    for p in problems:
        print(f"  [✗] {p}")
    return True


def _print_declared_ref_check(profile: Any, repo_path: Path, org: str, flag: str, channel: str) -> str:
    """The prayog-skills ref the harness config declares is one this launchpad can apply on the programme's
    channel — checked the same way apply-harness checks it, before anyone commits it. Returns the fix ("" when fine)."""
    from launchpad.harness.skills_ref import pin_ref_problem
    from launchpad.v3.contract import target_lock
    client = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
    lp = f"launchpad {'--client ' + client + ' ' if client else ''}"
    for sk in profile.skills:
        if (sk.repo or "").split("/")[-1] != "prayog-skills":
            continue
        problem = pin_ref_problem(sk.org, sk.repo, sk.ref or "", channel=channel)
        if not problem:
            problem = target_lock(sk.org, sk.repo, sk.ref or "HEAD", repo_path / "prayog-skills")[2]
        if problem:
            _section("Prayog skills ref")
            from launchpad.v3.pin import channel_pin
            use = channel_pin(channel)
            change = (problem.split(" — ", 1)[1] if " — " in problem
                      else f"set skills[].ref to {use} (the version whose contract this launchpad carries)" if use
                      else "set skills[].ref to a release tag this launchpad pairs with")
            fix = f"in config/harness-{org}.yaml: {change}; then: {lp}apply-harness {flag}"
            print(f"  [✗] {problem.split(' — ', 1)[0]} — do not commit this ref")
            print(f"      Fix: {fix}")
            return fix
    return ""


def _print_work_branch_note(repo_path: Path, gov: Any) -> None:
    """On a work branch: say what is not in the integration branch yet, and how to get back after the merge."""
    from launchpad.v3.contract import load_lock
    from launchpad.v3.policies import branch_names
    try:
        integration = branch_names(load_lock(repo_path / "prayog-skills"), gov.policy).get("integration", "develop")
    except Exception:  # noqa: BLE001 — the contract row reports an unreadable lock
        return
    branch = _git_out(repo_path, "branch", "--show-current")
    if not branch or branch == integration:
        return
    here = _git_out(repo_path, "ls-tree", "HEAD", "prayog-skills").split()
    there = _git_out(repo_path, "ls-tree", f"origin/{integration}", "prayog-skills").split()
    pending = (f"; {integration} does not carry this prayog pin ({here[2][:7]}) until its pull request merges"
               if len(here) >= 3 and len(there) >= 3 and here[2] != there[2] else "")
    _section("Work branch")
    print(f"  [→] on {branch}, not {integration}{pending}. After the pull request merges: "
          f"git switch {integration} && git pull --ff-only && git branch -d {branch}")


def _item_trees(repo_path: Path, lock: dict, gov: Any) -> tuple[dict[str, str], dict[str, list[str]]]:
    """(the programme's branch names, branch → file paths at its remote tip) for the integration branch and
    every feature branch on the remote: what item_steps reads to tell which gates each item has passed."""
    from launchpad.v3.policies import branch_names
    names = branch_names(lock, gov.policy if gov else {})
    try:
        subprocess.run(["git", "-C", str(repo_path), "fetch", "--quiet", "--prune", "origin"], capture_output=True,
                       timeout=60)
    except subprocess.TimeoutExpired:
        pass  # offline: read the remote-tracking refs as they are
    feature = re.compile(re.escape(names.get("feature", "")).replace(re.escape("{id}"), ".+"))
    refs = _git_out(repo_path, "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin/").splitlines()
    branches = [names.get("integration", "")] + [r.removeprefix("origin/") for r in refs
                                                 if feature.fullmatch(r.removeprefix("origin/"))]
    trees = {b: _git_out(repo_path, "ls-tree", "-r", "--name-only", f"origin/{b}").splitlines() for b in branches if b}
    return names, trees


def _git_out(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True).stdout.strip()


def _declared_tips(h: Any) -> set[str]:
    """The current commit of every prayog-skills ref the harness declares (branch tip or tag)."""
    tips: set[str] = set()
    for profile in h.profiles.values():
        for sk in profile.skills:
            if (sk.repo or "").split("/")[-1] != "prayog-skills" or not sk.ref:
                continue
            out = subprocess.run(["git", "ls-remote", f"https://github.com/{sk.org}/{sk.repo}", sk.ref],
                                 capture_output=True, text=True).stdout.split()
            tips.update(out[0::2])
    return tips


def _print_github_governance_check(repo_path: Path, org: str, repo: str, gov, h, flag: str = "",
                                   ref_blocked: bool = False) -> str:
    """What the contract needs on GitHub and locally: every decider bound to a team that can sign,
    each branch role's branch on GitHub with its ruleset targeting it, Issues on, nothing
    uncommitted or unpushed. Returns the command that fixes the first problem ("" when none)."""
    import subprocess
    from launchpad.v3.contract import load_lock
    from launchpad.v3.policies import branch_names, standing_branches
    from launchpad.v3.ruleset import RULESET_NAME, role_ref
    from launchpad.v3.team_check import check_decider_teams

    _section("GitHub governance")
    client_id = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
    lp = f"launchpad {'--client ' + client_id + ' ' if client_id else ''}"
    problems: list[tuple[str, str]] = []  # (problem, the command that fixes it)
    lock = load_lock(repo_path / "prayog-skills")
    declared = set(gov.team_names)
    roles = h.delivery_roles or {}
    for decider in lock["deciders"]:
        team = roles.get(decider, "")
        if team and team not in declared:
            problems.append((f"{decider} → {team}: not declared under teams: in governance-{org}.yaml",
                             f"declare {team} under teams: in governance-{org}.yaml (or map {decider} to an existing "
                             f"team in harness-{org}.yaml), then: {lp}init-client --meta --apply, then: "
                             f"{lp}apply-harness {flag} --apply"))
    if os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"):
        from launchpad.github_client import GitHubClient, GitHubError
        from launchpad.v3.governance_check import github_problems
        with GitHubClient(dry_run=False) as client:
            problems += github_problems(client, gov, repo, lock)
            for prob in check_decider_teams(client, org, repo, roles, list(lock["deciders"])):
                fix = (f"{lp}init-client --meta --apply" if "init-client" in prob
                       else prob.split("run: ", 1)[1] if "run: " in prob
                       else f"add the decider's team under delivery_roles in harness-{org}.yaml")
                problems.append((prob, fix))
            info = client.rest("GET", f"/repos/{org}/{repo}") or {}
            if not info.get("has_issues", True):
                fix = f"gh api -X PATCH repos/{org}/{repo} -F has_issues=true"
                problems.append((f"Issues are disabled — the board's tickets need them; run: {fix}", fix))
            from launchpad.v3.governance_check import merge_settings_problems
            problems += merge_settings_problems(info, lock, f"{lp}apply-rulesets {flag} --apply")
            names = branch_names(lock, gov.policy)
            for role, branch in standing_branches(lock, gov.policy).items():
                try:
                    client.rest("GET", f"/repos/{org}/{repo}/branches/{branch}")
                except GitHubError as exc:
                    if exc.status == 404:
                        fix = f"{lp}init-client {flag} --apply"
                        problems.append((f"the {role} branch {branch} does not exist on GitHub — {fix}", fix))
            try:
                rulesets = {r.get("name"): r for r in client.rest("GET", f"/repos/{org}/{repo}/rulesets") or []}
                for role, branch in names.items():
                    fix = f"{lp}apply-rulesets {flag} --apply"
                    rs = rulesets.get(f"{RULESET_NAME}-{role}")
                    if rs is None:
                        problems.append((f"no ruleset for the {role} branch ({branch}) — {fix}", fix))
                        continue
                    full = client.rest("GET", f"/repos/{org}/{repo}/rulesets/{rs['id']}") or {}
                    include = ((full.get("conditions") or {}).get("ref_name") or {}).get("include") or []
                    if role_ref(branch) not in include:
                        problems.append((f"ruleset {rs['name']} targets {', '.join(include) or 'nothing'}, but the "
                                         f"{role} branch is {branch} — {fix}", fix))
            except GitHubError as exc:
                problems.append((f"rulesets unavailable ({exc.status}) — GitHub Free enforces rulesets only on "
                                 f"public repos; set visibility: public for {repo} in governance-{org}.yaml",
                                 f"set visibility: public for {repo} in governance-{org}.yaml"))
    else:
        problems.append(("not checked on GitHub (GITHUB_TOKEN not set)",
                         f"add GITHUB_TOKEN to ~/.config/launchpad/env.d/<client>.env, then {lp}doctor"))
    from launchpad.v3.pr_hint import dirty_paths, pr_command
    integration = branch_names(lock, gov.policy).get("integration", "develop")
    paths = dirty_paths(repo_path)
    if "prayog-skills" in paths:
        paths.remove("prayog-skills")
        checkout = _git_out(repo_path / "prayog-skills", "rev-parse", "HEAD")
        tips = _declared_tips(h)
        if checkout and checkout in tips:  # apply-harness moved the pin; it is not committed yet
            fix = pr_command(repo_path, ["prayog-skills"] + paths, lock=lock, gov=gov, repo=repo,
                             integration=integration, message=f"harness: move the prayog-skills pin to {checkout[:7]}")
            from launchpad.v3.policies import harness_pr_approval
            approval = harness_pr_approval(lock, gov, roles, ["prayog-skills"] + paths)
            problems.append((f"the prayog-skills pin moved to {checkout[:7]} and is not committed — land it "
                             f"through a pull request: {fix}" + (f"; {approval}" if approval else ""), fix))
            paths = []
        else:  # the checkout drifted off both the recorded pin and the declared ref
            fix = f"{lp}apply-harness {flag} --apply"
            problems.append((f"the prayog-skills checkout ({checkout[:7] or '?'}) is neither the recorded pin nor "
                             f"the tip of the declared ref — {fix} (do not commit it by hand)", fix))
    if paths and ref_blocked:  # never offer to land a harness config whose prayog ref cannot be applied
        shown = " ".join(paths[:6]) + (" …" if len(paths) > 6 else "")
        problems.append((f"uncommitted changes in the clone: {shown} — fix the prayog-skills ref first "
                         f"(Prayog skills ref, above); land them only after apply-harness accepts it", ""))
        paths = []
    if paths:
        shown = " ".join(paths[:6]) + (" …" if len(paths) > 6 else "")
        fix = pr_command(repo_path, paths, lock=lock, gov=gov, repo=repo, integration=integration)
        problems.append((f"uncommitted changes in the clone: {shown} — land them through a pull request "
                         f"({integration} takes pull requests only): {fix}", fix))
    ahead = subprocess.run(["git", "rev-list", "--count", "@{u}..HEAD"], cwd=repo_path, capture_output=True, text=True)
    if ahead.returncode == 0 and ahead.stdout.strip() not in ("", "0"):
        fix = f"git -C {repo_path} push"
        problems.append((f"{ahead.stdout.strip()} local commit(s) not pushed — {fix}", fix))
    if not problems:
        print("  [✔] deciders bound to teams that can sign, each branch role's branch and ruleset, merge commits only "
              "and head branches deleted on merge, Issues on, teams visible, agent identities without admin or "
              "bypass, clone clean")
        return ""
    for prob, _ in problems:
        print(f"  [✗] {prob}")
    return next((f for _, f in problems if f), "fix the ✗ rows above")


def _print_policy_checks(repo_path: Path, org: str, repo: str, gov: Any, h: Any, flag: str) -> str:
    """The generated policy checks (#125-#130, #140): what each pull request needs, whether the generated
    files and policy.json's decider lists match the contract, governance and the teams, and on GitHub the
    rulesets' checks / pins / bypass actors, the Actions event policies and bypassed pushes. Returns the
    command that fixes the first problem ("" when none)."""
    import json as _json
    from launchpad.v3.contract import load_lock
    from launchpad.v3.policies import (actions_event_policies, audit_finding_rows, branch_names, decider_drift, default_branch_problems,
                                       drift, event_policy_problems, generated_files, list_event_policies,
                                       has_task_prs, held_rows, independence_warning, integration_ref, open_audit_findings,
                                       open_pr_policy_rows, read_file,
                                       policy_config, pr_needs, stale_feature_rows, team_members,
                                       unlisted_bots)
    from launchpad.v3.reviewers import ReviewersError, render_reviewers
    from launchpad.v3.ruleset import (RULESET_NAME, BypassError, github_rulesets, resolve_bypass, resolve_check_apps,
                                      ruleset_drift)

    _section("Policy checks")
    client_id = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
    lp = f"launchpad {'--client ' + client_id + ' ' if client_id else ''}"
    lock = load_lock(repo_path / "prayog-skills")
    entry = gov.repos.get(repo)
    role = entry.role if entry else ("meta" if flag == "--meta" else "")
    roles = h.delivery_roles or {}
    for row in pr_needs(lock, gov, repo, role, roles):
        print(f"  [→] {row}")
    problems: list[tuple[str, str]] = []
    token = bool(os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))
    client = None
    if token:
        from launchpad.github_client import GitHubClient
        client = GitHubClient(dry_run=False)
    try:
        reviewers_text = render_reviewers(lock, role, org=org, delivery_roles=roles, known_teams=set(gov.team_names),
                                          extra=gov.reviewers_extra(repo))
    except ReviewersError as exc:
        print(f"  [✗] policy.json not checked: {exc}")
        return f"{lp}apply-harness {flag} --apply"
    harness = f"{lp}apply-harness {flag} --apply"
    config = policy_config(lock, gov, repo, repo_role=role, delivery_roles=roles, reviewers_text=reviewers_text,
                           members=team_members(gov, client))
    lonely = independence_warning(config, flag, has_task_prs(lock, role))
    if lonely:
        print(f"  [!] {lonely}")
    files = generated_files(lock, gov, config)
    # the landed files: the integration branch's, whatever branch the clone has checked out
    integration_name = branch_names(lock, gov.policy)["integration"]
    ref = integration_ref(repo_path, integration_name)
    stale = drift(repo_path, files, ref)
    if stale:
        on = f" on {ref}" if ref else ""
        problems.append((f"generated policy files{on} differ from the contract and governance: {', '.join(stale)} — "
                         f"{harness}, then land them through a pull request", harness))
    written = read_file(repo_path, lock["policy_json"]["path"], ref)
    if written is not None and gov.decider_source["type"] == "generated":
        try:
            rows = decider_drift(_json.loads(written), config)
        except ValueError:
            rows = ["policy.json is not valid JSON"]
        if rows:
            src = "the teams on GitHub" if token else f"the members declared in governance-{org}.yaml"
            problems.append((f"policy.json deciders differ from {src}: {'; '.join(rows[:4])} — {harness}, then land "
                             f"it through a pull request (policy-gate reads the committed list)", harness))
    if client is not None:
        from launchpad.github_client import GitHubError
        rulesets_fix = f"{lp}apply-rulesets {flag} --apply"
        apps: dict[str, int] = {}
        try:
            actors = resolve_bypass(client, org, gov.bypass)
            apps = resolve_check_apps(client, org, gov.check_apps(repo))
        except BypassError as exc:
            problems.append((str(exc), str(exc).split(" — ", 1)[-1]))
            actors = None
        try:
            listed = {r.get("name"): r for r in client.rest("GET", f"/repos/{org}/{repo}/rulesets") or []}
            if actors is not None:
                for body in github_rulesets(branch_names(lock, gov.policy), lock=lock,
                                            extra_checks=gov.required_checks(repo), bypass_actors=actors,
                                            check_apps=apps):
                    rs = listed.get(body["name"])
                    if rs is None:
                        continue  # GitHub governance names the missing ruleset
                    live = client.rest("GET", f"/repos/{org}/{repo}/rulesets/{rs['id']}") or {}
                    for gap in ruleset_drift(live, body):
                        if not gap.startswith("targets "):
                            problems.append((f"ruleset {body['name']} {gap} — {rulesets_fix}", rulesets_fix))
            for rs in listed.values():
                live = client.rest("GET", f"/repos/{org}/{repo}/rulesets/{rs['id']}") or {}
                for a in live.get("bypass_actors") or []:
                    print(f"  [!] bypass actor on {rs.get('name')}: {a.get('actor_type')} {a.get('actor_id')} "
                          f"({a.get('bypass_mode')}) — every push it makes skips the policy checks")
            suites = client.rest("GET", f"/repos/{org}/{repo}/rulesets/rule-suites",
                                 params={"rule_suite_result": "bypass", "time_period": "week"}) or []
            for suite in suites[:3]:
                fix = f"{lock['receipts']['repair']}, or revert it through a pull request"
                problems.append((f"{suite.get('actor_name')} bypassed the rulesets on {suite.get('ref')} "
                                 f"({str(suite.get('after_sha') or '')[:7]}, {suite.get('pushed_at')}) — {fix}", fix))
        except GitHubError as exc:
            print(f"  [?] rulesets not checked ({exc.status})")
        try:
            integration = branch_names(lock, gov.policy)["integration"]
            problems += default_branch_problems(client, org, repo, integration,
                                                lock["generated_workflows"]["policy"]["file"], rulesets_fix)
            problems += audit_finding_rows(client, org, repo, config, open_audit_findings(client, org, repo), lp, flag)
        except GitHubError as exc:
            print(f"  [?] default branch and policy-audit findings not checked ({exc.status})")
        try:
            gaps = event_policy_problems(list_event_policies(client, org, repo), actions_event_policies(lock))
            problems += [(f"{g} (public repos run pull_request_target only where a policy allows it) — "
                          f"{rulesets_fix}", rulesets_fix) for g in gaps]
        except GitHubError as exc:
            print(f"  [?] Actions event policies not checked ({exc.status})")
        try:
            for row in open_pr_policy_rows(client, org, repo, list(lock["generated_workflows"]["policy"]["posts"])):
                print(f"  [→] {row}")
            for row in held_rows(client, org, repo, config["hold_label"]):
                print(f"  [‖] {row}")
            names = branch_names(lock, gov.policy)
            for row in stale_feature_rows(client, org, repo, names["integration"], names["feature"], sorted(files)):
                print(f"  [!] {row}")
            gov_file = f"governance-{org}.yaml"
            for login, acts in unlisted_bots(client, org, repo, list(gov.agent_logins),
                                             lock["policy_json"]["shape"]["verified_label"]).items():
                print(f"  [!] {login} is a bot that {', '.join(acts[:4])} but is not listed under agents: in "
                      f"{gov_file}, so the policy checks count it as a person — list it under agents: (login, "
                      f"type, model) in {gov_file} and run {harness}, or remove its access to {repo}")
        except GitHubError as exc:
            print(f"  [?] open pull requests not checked ({exc.status})")
        client.close()
    else:
        print("  [?] rulesets, bypass and Actions event policies not checked on GitHub (GITHUB_TOKEN not set)")
    if not problems:
        print("  [✔] generated policy files and deciders current; the integration branch is the default branch "
              "and carries policy.yml; rulesets require and pin the policy checks; Actions event policies in place; "
              "no open policy-audit finding")
        return ""
    for prob, _ in problems:
        print(f"  [✗] {prob}")
    return next((f for _, f in problems if f), "fix the ✗ rows above")


def _run_status(
    report: CommandReport,
    *,
    meta: bool,
    repo_name: str,
    config_dir: Path | None,
    workspace: Path | None,
    client_id: str | None,
) -> int:
    if not meta and not repo_name:
        print("ERROR: pass --meta or --repo <name>", file=sys.stderr)
        report.error = "pass --meta or --repo <name>"
        return report.finish(1)

    if config_dir is None:
        # Should not reach here — main() blocks client-less commands early.
        raise RuntimeError("config_dir not resolved — pass --client <id> or run launchpad onboard interview")
    cdir = config_dir

    # Load schemas (best-effort)
    prog, gov, sca, h = None, None, None, None

    prog_path = cdir / "programme.yaml"
    if prog_path.is_file():
        try:
            from launchpad.schema.programme import load_programme
            prog = load_programme(prog_path)
        except SchemaError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            report.error = str(exc)
            return report.finish(1)

    gov_path = _find_config(cdir, "governance-*.yaml")
    if gov_path:
        try:
            from launchpad.schema.governance import load_governance
            gov = load_governance(gov_path)
        except SchemaError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            client_id = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
            flag = "--meta" if meta else f"--repo {repo_name}"
            print_next_box([f"fix {gov_path.name} as the error says, then: "
                            f"launchpad {'--client ' + client_id + ' ' if client_id else ''}status {flag}"])
            report.error = str(exc)
            return report.finish(1)

    sca_path = _find_config(cdir, "scaffold-*.yaml")
    if sca_path:
        try:
            from launchpad.schema.scaffold import load_scaffold
            sca = load_scaffold(sca_path)
        except SchemaError:
            pass

    h_path = _find_config(cdir, "harness-*.yaml")
    if h_path:
        try:
            from launchpad.schema.harness import load_harness
            h = load_harness(h_path)
        except SchemaError:
            pass

    try:
        ws = resolve_programme_workspace(
            client_id=client_id,
            config_dir=cdir,
            override=workspace,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        report.error = str(exc)
        return report.finish(1)
    meta_repo = prog.meta_repo if prog else (
        cdir.parent.name if cdir.parent.name.endswith("-meta") else "unknown-meta"
    )
    org = prog.org if prog else "unknown"

    if meta:
        target = meta_repo
        stack = (gov.repos[target].stack if gov and target in gov.repos else "meta-pm")
    else:
        target = repo_name
        stack = gov.repos[repo_name].stack if gov and repo_name in gov.repos else ""

    report.repo = target
    print(f"\nstatus  →  {org}/{target}")

    # ── Kit version ──────────────────────────────────────────────────────────
    kit_upgrade_needed = _print_kit_section()

    # ── Repo phase checklist ─────────────────────────────────────────────────
    _section("Repo")

    gov_ok = gov is not None and target in gov.repos
    stack_label = f"stack: {stack}" if gov_ok and stack else f"add '{target}' to governance repos:"
    print(f"  [{_mark(gov_ok)}] Governance declared       ({stack_label})")

    board_detail = "not configured"
    board_neutral = True
    board_ok = False
    if gov and gov.project_board:
        binding = resolve_board_binding(org, gov.project_board)
        if binding.configured:
            board_neutral = False
            board_ok = bool(binding.url or binding.number is not None)
            board_detail = binding.name
            if binding.number is not None:
                board_detail += f" (#{binding.number})"
            if binding.url:
                board_detail += f" — {binding.url}"
            if not meta and stack != PM_HARNESS_PROFILE:
                board_detail += " — /sync-board projects tickets after the gates that carry it"
        else:
            board_detail = "project_board disabled in governance"
    board_fix = ""
    if board_ok and binding.number is not None and (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")):
        from launchpad.github_client import GitHubClient, GitHubError
        from launchpad.github_ops import board_columns
        from launchpad.v3.contract import load_lock
        states = list(load_lock()["board"]["states"])
        try:
            with GitHubClient(dry_run=False) as client:
                have = board_columns(client, org, binding.number)
            if have != states:
                board_ok = False
                board_fix = f"launchpad board-bind {'--meta' if meta else '--repo ' + target} --apply"
                board_detail += (f" — Status options {', '.join(have) or 'none'}, not the contract's states "
                                 f"{', '.join(states)}: {board_fix}")
        except GitHubError as exc:
            board_detail += f" — Status options not checked ({exc.status})"
    print(f"  [{_mark(board_ok if not board_neutral else None, neutral=board_neutral)}] Programme board          ({board_detail})")

    # Clone path comes from clients.yaml (resolve_programme_workspace), never
    # from a committed programme.yaml workspace field (#66).
    repo_path = Path(ws).expanduser().resolve() / target
    clone_ok = (repo_path / ".git").is_dir()
    clone_detail = str(repo_path) if clone_ok else (
        f"not a git repo: {repo_path}  (run init-client --apply)"
        if repo_path.is_dir() else f"not found: {repo_path}"
    )
    print(f"  [{_mark(clone_ok)}] Local clone (git repo)    ({clone_detail})")

    # Scaffold — [✔] applied, [–] off (intentional), [✗] enabled but not run
    sca_applied = False
    sca_pending = False
    if meta:
        sca_configured = sca is not None and sca.meta is not None
        sca_enabled = sca_configured and sca.meta.enabled  # type: ignore[union-attr]
    else:
        sca_configured = sca is not None and repo_name in sca.repos
        sca_enabled = sca_configured and sca.repos[repo_name].enabled  # type: ignore[index]

    if not sca_configured or not sca_enabled:
        # Scaffold is intentionally off — neutral, not a failure
        print(f"  [{_mark(None, neutral=True)}] Scaffold                  (off — enable in scaffold YAML to opt in)")
    else:
        # Scaffold is enabled — check marker written by apply-scaffold
        sca_applied = clone_ok and (repo_path / ".launchpad-scaffold").is_file()
        sca_pending = clone_ok and not sca_applied
        print(f"  [{_mark(sca_applied)}] Scaffold                  "
              f"({'applied' if sca_applied else 'enabled but not applied — run apply-scaffold --apply --force'})")

    # ── The pinned contract must be one this launchpad reads ─────────────────
    if clone_ok and h and h.delivery_contract and (repo_path / "prayog-skills").is_dir():
        from launchpad.v3.contract import ContractError, load_lock as _ll
        try:
            _ll(repo_path / "prayog-skills")
        except ContractError as exc:
            client_id = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
            lp = f"launchpad {'--client ' + client_id + ' ' if client_id else ''}"
            flag = "--meta" if meta else f"--repo {target}"
            sha = subprocess.run(["git", "-C", str(repo_path / "prayog-skills"), "rev-parse", "--short", "HEAD"],
                                 capture_output=True, text=True).stdout.strip()
            _section("Delivery contract")
            print(f"  [✗] the prayog-skills checkout ({sha or '?'}) is not one this launchpad reads ({exc})")
            fix = f"{lp}apply-harness {flag} --apply   (it moves the checkout to the pin the harness config declares)"
            print(f"      Fix: {fix}")
            print_next_box([fix])
            report.add_check("contract", False, str(exc))
            return report.finish(1)

    # Harness — [✔] pinned, [–] no profile (opt-out), [✗] profile defined but not applied, [?] prereq missing
    harness_ok = False
    harness_neutral = False
    harness_detail = ""
    profile = None
    if not clone_ok:
        harness_detail = "clone required first"
    elif not h:
        harness_neutral = True
        harness_detail = "no harness config found"
    else:
        profile_name = h.resolve_profile(target, stack)
        if not profile_name or profile_name not in h.profiles:
            harness_neutral = True
            harness_detail = f"no profile defined for stack '{stack}' — add one to harness YAML to opt in"
        else:
            profile = h.profiles[profile_name]
            con = profile.constitution
            if con is None:
                harness_pin_path = repo_path / ".harness-pin.yaml"
                harness_ok = harness_pin_path.is_file() and _harness_materialized_ok(
                    repo_path, profile_name, profile
                )
                harness_detail = (
                    f"profile: {profile_name}"
                    if harness_ok
                    else f"not applied  (profile: {profile_name}) — run apply-harness --apply"
                )
            else:
                rules_path = repo_path / ".cursor" / "rules"
                harness_ok = rules_path.is_dir() and _harness_materialized_ok(
                    repo_path, profile_name, profile
                )
                harness_detail = (
                    f"profile: {profile_name}"
                    if harness_ok
                    else f"not applied  (profile: {profile_name}) — run apply-harness --apply"
                )

    if not clone_ok:
        print(f"  [{_mark(None)}] Harness                   ({harness_detail})")
    elif harness_neutral:
        print(f"  [{_mark(None, neutral=True)}] Harness                   ({harness_detail})")
    else:
        print(f"  [{_mark(harness_ok)}] Harness                   ({harness_detail})")

    # Forge contributor templates (issue forms + PR template)
    forge_provider = prog.forge_provider if prog else "github"
    forge_ok = False
    forge_stale = False
    forge_detail = ""
    if not clone_ok:
        forge_detail = "clone required first"
    elif forge_provider == "gitlab":
        forge_detail = "gitlab layout not yet supported (planned v0.6)"
        forge_ok = True
    else:
        missing, stale = _forge_state(repo_path, is_meta=meta, gov=gov, prog=prog, provider=forge_provider)
        forge_ok, forge_stale = not missing, bool(stale)
        if missing:
            forge_detail = f"missing: {', '.join(missing)} — run apply-forge-templates --apply"
        elif stale:
            forge_detail = f"stale: {', '.join(stale)} — run apply-forge-templates --apply --force"
        else:
            forge_detail = "present"

    if not clone_ok:
        print(f"  [{_mark(None)}] Forge templates           ({forge_detail})")
    elif forge_provider == "gitlab":
        print(f"  [{_mark(None, neutral=True)}] Forge templates           ({forge_detail})")
    else:
        mark_ok = forge_ok and not forge_stale
        print(f"  [{_mark(mark_ok)}] Forge templates           ({forge_detail})")

    if gov_ok:
        _print_governance_section(gov, target)

    ref_fix = ""
    if clone_ok and profile and h and h.delivery_contract:
        ref_fix = _print_declared_ref_check(profile, repo_path, org, "--meta" if meta else f"--repo {target}",
                                             h.channel)
        if ref_fix:
            drift_detected = True
        if gov:
            _print_work_branch_note(repo_path, gov)

    # ── PM view: constitution pins + foundation freshness ────────────────────
    drift_detected = False
    gate_drift = False
    if profile and clone_ok and h:
        if not h.delivery_contract:
            _section("Delivery contract")
            print("  [–] not declared  (legacy Prayog pin; gate checks skipped)")
        else:
            if _print_delivery_contract_check(repo_path, h.delivery_contract):
                drift_detected = True
            if _print_delivery_gates_check(
                repo_path,
                profile_name,
                h.delivery_roles,
                org,
                target,
                gov,
            ):
                drift_detected = True
                gate_drift = True
    reviewer_drift = False
    if clone_ok and (repo_path / "REVIEWERS").is_file():
        if _print_reviewer_teams_check(repo_path, org, target, (gov.policy if gov else {}) or {}):
            drift_detected = True
            reviewer_drift = True
    gov_fix = ""
    policy_fix = ""
    if clone_ok and h and h.delivery_contract and gov:
        gov_fix = _print_github_governance_check(repo_path, org, target, gov, h,
                                                 "--meta" if meta else f"--repo {target}", bool(ref_fix))
        if gov_fix:
            drift_detected = True
        policy_fix = _print_policy_checks(repo_path, org, target, gov, h, "--meta" if meta else f"--repo {target}")
        if policy_fix:
            drift_detected = True
    if meta:
        if h:
            _print_governance_pins(h)
            if _print_prayog_freshness(h, repo_path):
                drift_detected = True
        if sca:
            _print_foundation_section(sca)
        if profile and clone_ok and profile.skills:
            if _print_materialized_skills_check(profile_name, repo_path, profile):
                drift_detected = True
                client = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
                prefix = f"--client {client} " if client else ""
                print(f"      Fix: launchpad {prefix}apply-harness --meta --apply")

    # ── Engineer view: constitution + skills drift ────────────────────────────
    else:
        if profile and clone_ok:
            harness_drift = _print_constitution_drift(profile, repo_path)
            if harness_drift:
                drift_detected = True
            if _print_skills_drift(profile, repo_path):
                drift_detected = True
                harness_drift = True
            if _print_materialized_skills_check(profile_name, repo_path, profile):
                drift_detected = True
                harness_drift = True
            if harness_drift:
                client = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
                prefix = f"--client {client} " if client else ""
                print(f"      Fix: launchpad {prefix}apply-harness --repo {target} --apply")

    # ── NEXT ─────────────────────────────────────────────────────────────────
    print()
    client_id = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
    client_prefix = f"--client {client_id} " if client_id else ""
    flag = "--meta" if meta else f"--repo {target}"
    if kit_upgrade_needed:
        next_cmd = "upgrade launchpad kit (see Kit section above)"
    elif not gov_ok:
        next_cmd = f"add '{target}' to governance-{org}.yaml repos"
    elif not clone_ok:
        next_cmd = f"launchpad {client_prefix}init-client {flag} --apply"
    elif ref_fix:  # a ref this launchpad cannot apply comes before anything that would apply or commit it
        next_cmd = ref_fix
    elif sca_pending:
        next_cmd = f"launchpad {client_prefix}apply-scaffold {flag} --apply --force"
    elif not harness_neutral and not harness_ok and clone_ok:
        next_cmd = f"launchpad {client_prefix}apply-harness {flag} --apply"
    elif clone_ok and forge_provider == "github" and (not forge_ok or forge_stale):
        force = " --force" if forge_stale else ""
        next_cmd = f"launchpad {client_prefix}apply-forge-templates {flag} --apply{force}"
    elif gov_fix:
        next_cmd = gov_fix
    elif policy_fix:
        next_cmd = policy_fix
    elif board_fix:
        next_cmd = board_fix
    elif gate_drift:
        next_cmd = f"launchpad {client_prefix}apply-gates {flag} --apply"
    elif reviewer_drift:
        next_cmd = f"launchpad {client_prefix}init-client --meta --apply  (teams and members), then apply-harness {flag} --apply"
    elif drift_detected:
        next_cmd = f"launchpad {client_prefix}apply-harness {flag} --apply"
    else:
        from launchpad.v3.contract import load_lock
        from launchpad.v3.policies import delivery_next, item_steps
        role = gov.repos[target].role if gov and target in gov.repos else ("meta" if meta else "service")
        lock = load_lock()
        items = item_steps(lock, role, *_item_trees(repo_path, lock, gov)) if clone_ok else []
        next_cmd = ("all checks pass; next delivery step: " + ("; ".join(items) if items else delivery_next(lock, role)))

    print_next_box([next_cmd.strip()])

    # Exit 1 for actionable failures — neutral states (scaffold off, no profile) are not failures
    has_failure = (
        not gov_ok
        or not clone_ok
        or sca_pending
        or (not harness_neutral and not harness_ok and clone_ok)
        or (clone_ok and forge_provider == "github" and (not forge_ok or forge_stale))
        or drift_detected
        or bool(board_fix)
    )
    report.add_check("governance", gov_ok, stack_label)
    report.add_check("board", True if board_neutral else board_ok, board_detail)
    report.add_check("clone", clone_ok, clone_detail)
    if not sca_configured or not sca_enabled:
        report.add_check("scaffold", True, "off")
    else:
        report.add_check(
            "scaffold",
            sca_applied and not sca_pending,
            "applied" if sca_applied else "enabled but not applied",
        )
    if not clone_ok:
        report.add_check("harness", False, harness_detail)
    elif harness_neutral:
        report.add_check("harness", True, harness_detail)
    else:
        report.add_check("harness", harness_ok, harness_detail)
    if not clone_ok:
        report.add_check("forge", True, forge_detail)
    elif forge_provider == "gitlab":
        report.add_check("forge", True, forge_detail)
    else:
        report.add_check("forge", forge_ok and not forge_stale, forge_detail)
    report.add_check("drift", not drift_detected, "detected" if drift_detected else "none")
    return report.finish(1 if has_failure else 0)
