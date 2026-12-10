"""apply-harness — pin constitution + skills submodules per stack.

Reads harness-<org>.yaml + governance-<org>.yaml.
harness_profile resolves as: repos.<name> override → repo.stack from governance.

Usage:
  launchpad apply-harness --meta [--apply]
  launchpad apply-harness --repo <name> [--apply]
  launchpad apply-harness --no-client --config-dir <meta>/config --workspace <root> --repo <name> --apply
  launchpad apply-harness --repo <name> --apply --format json
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from launchpad.clients import ClientRegistryError, resolve_programme_workspace
from launchpad.harness.community_skills import (
    REGISTRY_PATH,
    check_community_pins,
    community_skill_names,
    CommunityPinError,
    install_community_skills,
)
from launchpad.harness.paths import (
    HARNESS_PROFILE_REL,
    PM_HARNESS_PROFILE,
    PRAYOG_SKILLS_SUBMODULE_REL,
)
from launchpad.harness.pin_render import render_harness_pin
from launchpad.harness.skills_materialize import lane_key_for_profile, materialize_skill_tree
from launchpad.harness.skills_ref import SkillsRefResolveError, resolve_skills_ref
from launchpad.harness.skills_resolve import (
    HarnessResolveError,
    copy_harness_profile,
    resolve_delivery_contract,
    resolve_gate_resources,
    resolve_skill_names,
    slash_list,
)
from launchpad.harness.submodules import pin_submodule
from launchpad.output import CommandReport
from launchpad.programme.board_binding import resolve_board_binding
from launchpad.schema import SchemaError
from launchpad.schema.harness import HarnessProfile, load_harness
from launchpad.schema.governance import load_governance
from launchpad.ui import print_next_box
from launchpad.v3.contract import load_lock
from launchpad.v3.reviewers import ReviewersError, parse_reviewers, removal_row, removed_lines, render_reviewers
from launchpad.v3.scaffold import seed_governed_repo
from launchpad.v3.team_check import check_decider_teams, check_reviewer_teams


def _find_config(config_dir: Path, pattern: str) -> Path | None:
    matches = list(config_dir.glob(pattern))
    return matches[0] if matches else None


def _kit_templates_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "templates"


def _resolve_kit_template(filename: str) -> Path | None:
    path = _kit_templates_dir() / filename
    return path if path.is_file() else None


def _resolve_profile_skill_refs(
    profile: HarnessProfile,
    *,
    channel: str,
) -> list[tuple[Any, str]]:
    """Return (skill, ref) pairs as pinned; a ref that is not a valid pin on the channel is refused."""
    resolved: list[tuple[Any, str]] = []
    for skill in profile.skills:
        concrete = resolve_skills_ref(skill.org, skill.repo, skill.ref or "HEAD", channel=channel)
        resolved.append((skill, concrete))
    return resolved


def _seed_harness_pin(
    repo_path: Path,
    profile: HarnessProfile,
    profile_name: str,
    skill_names: list[str],
    delivery_contract: str,
    *,
    apply: bool,
    agent_skills_ref: str = "",
) -> None:
    if not apply:
        print("    [dry-run] harness-pin ← generate  →  .harness-pin.yaml")
        return

    dest = repo_path / ".harness-pin.yaml"
    content = render_harness_pin(
        profile,
        profile_name,
        skill_names=skill_names,
        delivery_contract=delivery_contract,
        agent_skills_ref=agent_skills_ref,
    )
    dest.write_text(content, encoding="utf-8")
    print(f"  ✔  harness-pin generated  (profile: {profile_name})")


_RUNTIME_NAMES = {".agents/skills": "Cursor / PI / OpenCode", ".claude/skills": "Claude Code",
                  ".cursor/skills": "Cursor"}


def runtime_text(roots: list[str]) -> str:
    """The skill roots this profile materializes (harness skill_runtimes), each with the runtimes that read it."""
    return " and ".join(f"`{r}/`" + (f" ({_RUNTIME_NAMES[r]})" if r in _RUNTIME_NAMES else "") for r in roots)


def _fill_agents_placeholders(
    content: str,
    *,
    profile_name: str,
    profile: HarnessProfile,
    skill_names: list[str],
    delivery_contract: str,
    target: str,
    org: str,
    meta_repo: str,
    board_name: str,
    board_url: str,
    agent_skills_ref: str = "",
) -> str:
    con = profile.constitution
    skill = profile.skills[0] if profile.skills else None
    filled = content
    filled = filled.replace("{{DISPLAY_NAME}}", org)
    filled = filled.replace("{{ORG}}", org)
    filled = filled.replace("{{META_REPO}}", meta_repo)
    filled = filled.replace("{{SERVICE_NAME}}", target)
    filled = filled.replace("{{PROFILE}}", profile_name)
    filled = filled.replace("{{RULES_PIN}}", con.ref if con else "")
    skills_ref = agent_skills_ref or (skill.ref if skill else "")
    filled = filled.replace("{{AGENT_SKILLS_REF}}", skills_ref)
    filled = filled.replace("{{DELIVERY_CONTRACT}}", delivery_contract)
    filled = filled.replace("{{BOARD_NAME}}", board_name or "Engineering board")
    filled = filled.replace(
        "{{BOARD_URL}}", board_url or f"https://github.com/orgs/{org}/projects"
    )
    filled = filled.replace("{{AGENT_SKILLS_SLASH_LIST}}", slash_list(skill_names))
    filled = filled.replace("{{SKILL_RUNTIMES}}", runtime_text(profile.skill_runtimes))
    filled = filled.replace("{{CHECK_COMMAND}}", "")
    filled = filled.replace("{{TEST_COMMAND}}", "")
    filled = filled.replace("{{VERIFY_SMOKE}}", "")
    filled = filled.replace("{{SETUP_NOTES}}", "")
    return filled


_HARNESS_BLOCK_START = "<!-- launchpad:harness-start -->"
_HARNESS_BLOCK_END = "<!-- launchpad:harness-end -->"
_HARNESS_BLOCK_RE = re.compile(
    re.escape(_HARNESS_BLOCK_START) + r".*?" + re.escape(_HARNESS_BLOCK_END),
    re.DOTALL,
)


def _harness_block_present(text: str) -> bool:
    return bool(_HARNESS_BLOCK_RE.search(text))


def _extract_harness_block(text: str) -> str | None:
    match = _HARNESS_BLOCK_RE.search(text)
    return match.group(0) if match else None


def _replace_harness_block(text: str, new_block: str) -> str:
    if not _HARNESS_BLOCK_RE.search(text):
        raise ValueError("AGENTS.md has no launchpad harness markers")
    return _HARNESS_BLOCK_RE.sub(new_block.strip(), text, count=1)


def _insert_harness_block(text: str, block: str) -> str:
    """Insert managed harness block after the first H1 (or at file start)."""
    block = block.strip() + "\n\n"
    match = re.search(r"^# .+$", text, re.MULTILINE)
    if match is None:
        return block + text.lstrip()
    insert_at = match.end()
    # skip a single blank line after the title if present
    if insert_at < len(text) and text[insert_at] == "\n":
        insert_at += 1
    return text[:insert_at] + "\n" + block + text[insert_at:].lstrip("\n")


# Unmarked AGENTS.md: strip known factory prose before inserting the managed block
# so older kit files do not keep duplicate Shared-rules / Delivery / Board sections.
_FACTORY_SECTION_RES: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"^## Harness\b.*?(?=^## |\Z)",
        re.MULTILINE | re.DOTALL | re.IGNORECASE,
    ),
    re.compile(
        r"^### Delivery bootstrap\b.*?(?=^#{1,3} |\Z)",
        re.MULTILINE | re.DOTALL | re.IGNORECASE,
    ),
    re.compile(
        r"^### Programme board\b.*?(?=^#{1,3} |\Z)",
        re.MULTILINE | re.DOTALL | re.IGNORECASE,
    ),
)

_FACTORY_LINE_RE = re.compile(
    r"^(?:"
    r"Shared rules:"
    r"|Agent skills:"
    r"|Prayog PM bundle"
    r"|Installed under \*\*`"
    r"|Pin record:"
    r"|Re-sync after clone:"
    r"|\*\*Do not edit\*\* `\.\s*cursor/rules"
    r"|Skill changes go upstream"
    r"|Community: `/prd`"
    r")",
    re.IGNORECASE,
)


def _strip_factory_owned_agents_prose(text: str) -> str:
    """Remove unmarked factory-owned chunks; leave team sections intact."""
    updated = text
    for pattern in _FACTORY_SECTION_RES:
        updated = pattern.sub("", updated)

    kept: list[str] = []
    for line in updated.splitlines(keepends=True):
        stripped = line.lstrip()
        if _FACTORY_LINE_RE.match(stripped):
            continue
        if ".agents/skills/prayog-skills/" in line:
            # Stale nested path lines from pre-v0.5.20 kit templates
            continue
        kept.append(line)

    # Collapse runs of blank lines left by stripped sections
    cleaned = "".join(kept)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip() + ("\n" if cleaned.strip() else "")


def _prepare_unmarked_agents_for_insert(text: str, block: str) -> str:
    """Insert managed harness block into unmarked AGENTS.md without duplicating factory prose."""
    prepared = _strip_factory_owned_agents_prose(text)
    return _insert_harness_block(prepared, block)


def _render_agents_document(
    tpl_path: Path,
    *,
    profile_name: str,
    profile: HarnessProfile,
    skill_names: list[str],
    delivery_contract: str,
    target: str,
    org: str,
    meta_repo: str,
    board_name: str,
    board_url: str,
    agent_skills_ref: str = "",
) -> str:
    return _fill_agents_placeholders(
        tpl_path.read_text(encoding="utf-8"),
        profile_name=profile_name,
        profile=profile,
        skill_names=skill_names,
        delivery_contract=delivery_contract,
        target=target,
        org=org,
        meta_repo=meta_repo,
        board_name=board_name,
        board_url=board_url,
        agent_skills_ref=agent_skills_ref,
    )


def _render_harness_block(
    tpl_path: Path,
    *,
    profile_name: str,
    profile: HarnessProfile,
    skill_names: list[str],
    delivery_contract: str,
    target: str,
    org: str,
    meta_repo: str,
    board_name: str,
    board_url: str,
    agent_skills_ref: str = "",
) -> str:
    rendered = _render_agents_document(
        tpl_path,
        profile_name=profile_name,
        profile=profile,
        skill_names=skill_names,
        delivery_contract=delivery_contract,
        target=target,
        org=org,
        meta_repo=meta_repo,
        board_name=board_name,
        board_url=board_url,
        agent_skills_ref=agent_skills_ref,
    )
    block = _extract_harness_block(rendered)
    if block is None:
        raise ValueError(
            f"kit template {tpl_path.name} is missing "
            f"{_HARNESS_BLOCK_START} / {_HARNESS_BLOCK_END} markers"
        )
    return block


def _seed_agents_md(
    repo_path: Path,
    profile_name: str,
    profile: HarnessProfile,
    skill_names: list[str],
    delivery_contract: str,
    *,
    target: str,
    org: str,
    meta_repo: str,
    board_name: str,
    board_url: str,
    apply: bool,
    agent_skills_ref: str = "",
) -> None:
    """Seed or refresh AGENTS.md using a launchpad-owned harness marker block.

    Ownership contract:
    - Between ``<!-- launchpad:harness-start -->`` / ``end`` → factory regenerates
    - Outside markers → team-owned; never overwritten by apply-harness
    - Existing file without markers → strip stale factory prose, insert marked block
    """
    is_meta = profile_name == PM_HARNESS_PROFILE
    tpl_name = "AGENTS.meta.md" if is_meta else "AGENTS.md"
    tpl_path = _resolve_kit_template(tpl_name)
    if tpl_path is None:
        return

    dest = repo_path / "AGENTS.md"
    render_kwargs = dict(
        profile_name=profile_name,
        profile=profile,
        skill_names=skill_names,
        delivery_contract=delivery_contract,
        target=target,
        org=org,
        meta_repo=meta_repo,
        board_name=board_name,
        board_url=board_url,
        agent_skills_ref=agent_skills_ref,
    )

    if not apply:
        if not dest.is_file():
            print(f"    [dry-run] AGENTS.md  (seed from {tpl_name})")
        elif _harness_block_present(dest.read_text(encoding="utf-8")):
            print("    [dry-run] AGENTS.md  (refresh launchpad harness block)")
        else:
            print(
                "    [dry-run] AGENTS.md  "
                "(insert launchpad harness block; keep team sections)"
            )
        return

    if not dest.is_file():
        dest.write_text(_render_agents_document(tpl_path, **render_kwargs), encoding="utf-8")
        print(f"  ✔  AGENTS.md  ← {tpl_name}")
        return

    original = dest.read_text(encoding="utf-8")
    try:
        new_block = _render_harness_block(tpl_path, **render_kwargs)
    except ValueError as exc:
        print(f"  WARN: {exc} — leaving AGENTS.md unchanged", file=sys.stderr)
        return

    if _harness_block_present(original):
        updated = _replace_harness_block(original, new_block)
        if updated == original:
            print("  –  AGENTS.md  (harness block already current)")
        else:
            dest.write_text(updated, encoding="utf-8")
            print("  ✔  AGENTS.md  (refreshed launchpad harness block)")
        return

    updated = _prepare_unmarked_agents_for_insert(original, new_block)
    dest.write_text(updated, encoding="utf-8")
    print("  ✔  AGENTS.md  (inserted launchpad harness block — team content kept)")


_CLAUDE_MD = """# Claude Code

This programme uses the same v3 pin as `AGENTS.md`. Cursor is not required.

After `launchpad apply-harness --apply`, skills are at `.claude/skills/<name>/`.
Invoke with `/skill-name` (for example `/write-outline`, `/sign-gate`, `/write-spec`).
Artifact paths are the contract paths under `docs/`.
"""


def _seed_claude_md(repo_path: Path, *, apply: bool) -> None:
    """Seed CLAUDE.md once so Claude Code has a project instruction file."""
    dest = repo_path / "CLAUDE.md"
    if not apply:
        if dest.is_file():
            print("    [dry-run] CLAUDE.md  (present)")
        else:
            print("    [dry-run] CLAUDE.md  ← seed Claude Code instructions")
        return
    if dest.is_file():
        print("  –  CLAUDE.md  (exists)")
        return
    dest.write_text(_CLAUDE_MD, encoding="utf-8")
    print("  ✔  CLAUDE.md  ← Claude Code instructions")


_HARNESS_GITIGNORE_MARKER = "# launchpad harness — skill symlinks (apply-harness)"
_BUILD_GITIGNORE_MARKER = "# launchpad harness — build output (apply-harness)"
_GITIGNORE_BLOCKS = (("gitignore.harness", _HARNESS_GITIGNORE_MARKER), ("gitignore.build", _BUILD_GITIGNORE_MARKER))


_DELIVERY_WORKFLOW_TEMPLATES: tuple[str, ...] = (
    "github/workflows/ci.yml",
)
_V3_CONTRACT = "sdd-delivery/v3"


def _resolve_v3_labels(
    prayog_submodule: Path,
    profile_name: str,
    *,
    apply: bool,
) -> list[dict[str, str]] | None:
    """Profile-scoped labels from the pinned contract. Never a test fixture.

    None means dry-run before the submodule exists. Missing contract on
    apply is an error.
    """
    contract_path = prayog_submodule / "delivery-contract.yaml"
    if contract_path.is_file():
        labels, _roles = resolve_gate_resources(prayog_submodule, profile_name)
        return labels
    if apply:
        raise HarnessResolveError(
            "pinned prayog-skills has no delivery-contract.yaml; "
            "bump skills[].ref to a GitHub release that ships the contract"
        )
    return None


def _seed_policy_files(repo_path: Path, *, governance, role: str, org: str, delivery_roles: dict[str, str] | None,
                       reviewers_extra: list[str] | None, known_teams: set[str] | None, apply: bool) -> None:
    """Write the generated policy checks (policy.json, the evaluator, the policy workflows) from the pinned
    contract and governance (every v3 repo). Deciders: the bound teams' members on GitHub (the declared
    members without a token)."""
    from launchpad.v3.policies import generated_files, policy_config, team_members
    lock = load_lock(repo_path / PRAYOG_SKILLS_SUBMODULE_REL)
    reviewers_text = render_reviewers(lock, role, org=org, delivery_roles=delivery_roles or {},
                                      known_teams=known_teams, extra=reviewers_extra)
    client = None
    if os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"):
        from launchpad.github_client import GitHubClient
        client = GitHubClient(dry_run=False)
    try:
        config = policy_config(lock, governance, repo_path.name, repo_role=role, delivery_roles=delivery_roles or {},
                               reviewers_text=reviewers_text, members=team_members(governance, client))
    finally:
        if client is not None:
            client.close()
    for rel, text in generated_files(lock, governance, config).items():
        dest = repo_path / rel
        same = dest.is_file() and dest.read_text(encoding="utf-8") == text
        if not apply:
            print(f"    [dry-run] {rel}  ← contract + governance{'  (unchanged)' if same else ''}")
            continue
        if same:
            print(f"  –  unchanged  {rel}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        print(f"  ✔  policy check  ← contract + governance  →  {rel}")


def _warn_seeded_drift(dest: Path, tpl_path: Path, kit_rel: str, shown: int = 20) -> None:
    """A seeded file the repo owns (it adds its own build steps) is never overwritten; when it differs from the
    current template, say so with the diff, so template fixes reach existing repos by hand."""
    import difflib
    have = dest.read_text(encoding="utf-8").splitlines()
    want = tpl_path.read_text(encoding="utf-8").splitlines()
    if have == want:
        return
    rel = f".github/workflows/{dest.name}"
    diff = list(difflib.unified_diff(have, want, f"{rel} (yours)", f"{kit_rel} (template)", lineterm="", n=1))
    print(f"  WARN: {rel} differs from launchpad's template ({kit_rel}); it is yours, so it is not overwritten — "
          f"merge the template's changes below into it by hand (or delete it and re-run apply-harness to take the "
          f"template), then land it through a pull request")
    for line in diff[:shown]:
        print(f"      {line}")
    if len(diff) > shown:
        print(f"      … {len(diff) - shown} more diff line(s)")


def _seed_delivery_workflows(
    repo_path: Path,
    *,
    delivery_contract: str,
    profile_name: str,
    repo_role: str = "",
    apply: bool,
) -> None:
    """Seed SDD delivery GitHub workflows into code repos (never meta: governance required_checks requires the
    seeded `ci` only where it is seeded, seeds_ci)."""
    from launchpad.schema.governance import seeds_ci
    if profile_name == PM_HARNESS_PROFILE or not delivery_contract or not seeds_ci(repo_role):
        return

    for kit_rel in _DELIVERY_WORKFLOW_TEMPLATES:
        tpl_path = _resolve_kit_template(kit_rel)
        workflow_name = Path(kit_rel).name
        dest = repo_path / ".github" / "workflows" / workflow_name

        if tpl_path is None:
            print(
                f"  WARN: workflow template '{kit_rel}' not found in kit — skipping",
                file=sys.stderr,
            )
            continue

        if not apply:
            if dest.is_file():
                print(f"    [dry-run] skip (exists)  .github/workflows/{workflow_name}")
                _warn_seeded_drift(dest, tpl_path, kit_rel)
            else:
                print(
                    f"    [dry-run] .github/workflows/{workflow_name}  ← {kit_rel}"
                )
            continue

        if dest.is_file():
            print(f"  –  skip (exists)  .github/workflows/{workflow_name}")
            _warn_seeded_drift(dest, tpl_path, kit_rel)
            continue

        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(tpl_path.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"  ✔  workflow  ← {kit_rel}  →  .github/workflows/{workflow_name}")


def _seed_v3_governed(
    repo_path: Path,
    *,
    delivery_contract: str,
    profile_name: str,
    role: str,
    labels: list[dict[str, str]],
    apply: bool,
    reviewers_extra: list[str] | None = None,
    org: str = "",
    delivery_roles: dict[str, str] | None = None,
    known_teams: set[str] | None = None,
    pin_ref: str | None = None,
    team_checker=None,
    governance=None,
) -> None:
    if delivery_contract != _V3_CONTRACT:
        return
    if team_checker is not None:
        lock = load_lock(repo_path / PRAYOG_SKILLS_SUBMODULE_REL)
        if known_teams is not None:  # every decider, on every repo role, before REVIEWERS is rendered
            undeclared = [f"{d} → {t}: team {org}/{t} is not declared under teams: in governance-{org}.yaml"
                          for d in lock.get("deciders") or []
                          for t in [str((delivery_roles or {}).get(d) or "")] if t and t not in known_teams]
            if undeclared:
                raise ReviewersError("decider teams are not declared — REVIEWERS / CODEOWNERS "
                                     + ("not written" if apply else "would not be written") + ":\n"
                                     + "\n".join(f"    {u}" for u in undeclared))
        entries = parse_reviewers(render_reviewers(
            lock, role, org=org, delivery_roles=delivery_roles or {}, known_teams=known_teams,
            extra=reviewers_extra))
        problems = team_checker(entries)
        if problems:  # the dry run refuses exactly as apply would
            lines = "\n".join(f"    {p}" for p in problems)
            raise ReviewersError(
                "decider / reviewer teams are not ready on GitHub — REVIEWERS / CODEOWNERS "
                + ("not written" if apply else "would not be written") + ":\n" + lines)
    reviewers_file = repo_path / "REVIEWERS"
    removed = removed_lines(reviewers_file.read_text(encoding="utf-8"), render_reviewers(
        load_lock(repo_path / PRAYOG_SKILLS_SUBMODULE_REL), role, org=org, delivery_roles=delivery_roles or {},
        known_teams=known_teams, extra=reviewers_extra)) if reviewers_file.is_file() else []
    planned = seed_governed_repo(
        repo_path,
        role=role,
        labels=labels,
        reviewers_extra=reviewers_extra,
        stack_profile=profile_name,
        apply=apply,
        org=org,
        delivery_roles=delivery_roles,
        known_teams=known_teams,
        pin_ref=pin_ref,
    )
    for key, rel in planned.items():
        prefix = "    [dry-run] " if not apply else "  ✔  "
        print(f"{prefix}v3 {key}  →  {rel}")
    if governance is not None:
        _seed_policy_files(repo_path, governance=governance, role=role, org=org, delivery_roles=delivery_roles,
                           reviewers_extra=reviewers_extra, known_teams=known_teams, apply=apply)
    if removed:
        print(f"{'    [dry-run] ' if not apply else '  !  '}{removal_row(removed, apply=apply, org=org, repo=repo_path.name)}")


def _refusal_next(message: str, meta: bool, target: str, org: str = "<org>") -> str:
    """The command that clears a team refusal: the first fix the message names, then apply-harness again."""
    client = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
    lp = f"launchpad {'--client ' + client + ' ' if client else ''}"
    flag = "--meta" if meta else f"--repo {target}"
    import re
    missing = (re.search(r"team [\w.-]+/([\w.-]+) does not exist", message)
               or re.search(r"team [\w.-]+/([\w.-]+) is not declared", message)
               or re.search(r"REVIEWERS team '([\w.-]+)' is not declared", message))
    if missing:
        return (f"declare {missing.group(1)} under teams: in governance-{org}.yaml (or map the decider to an "
                f"existing team in harness-{org}.yaml), then: {lp}init-client --meta --apply, "
                f"then: {lp}apply-harness {flag} --apply")
    if "run: gh api" in message:
        first = message.split("run: ", 1)[1].splitlines()[0].strip()
        return f"{first}   then: {lp}apply-harness {flag} --apply"
    if "delivery_roles" in message and "init-client" not in message:
        return f"fix delivery_roles in harness-{org}.yaml as above, then: {lp}apply-harness {flag} --apply"
    return f"{lp}init-client --meta --apply   then: {lp}apply-harness {flag} --apply"


def _github_team_checker(org: str, repo: str, delivery_roles: dict | None = None):
    """Check blocking reviewer teams against GitHub (Mandate L1); no token is a problem, not a pass."""
    def check(entries) -> list[str]:
        if not (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")):
            return ["GITHUB_TOKEN is not set — launchpad cannot check the reviewer teams on GitHub"]
        from launchpad.github_client import GitHubClient
        with GitHubClient(dry_run=False) as client:
            lock = load_lock()
            problems = check_reviewer_teams(client, org, repo, entries)
            return problems + [p for p in check_decider_teams(client, org, repo, delivery_roles or {},
                                                               list(lock.get("deciders") or []))
                               if p.split(": ", 1)[-1] not in {q.split(": ", 1)[-1] for q in problems}]
    return check


def _seed_gitignore_harness(repo_path: Path, *, apply: bool) -> None:
    """Append each managed .gitignore block (skill links, build output) once, by its marker line."""
    dest = repo_path / ".gitignore"
    for template, marker in _GITIGNORE_BLOCKS:
        tpl_path = _resolve_kit_template(template)
        if tpl_path is None:
            print(f"  WARN: {template} template not found in kit templates/ — skipping")
            continue
        block = tpl_path.read_text(encoding="utf-8").rstrip() + "\n"
        text = dest.read_text(encoding="utf-8") if dest.is_file() else ""
        if not apply:
            print(f"    [dry-run] .gitignore  {'(' + template + ' block present)' if marker in text else '← ' + template}")
            continue
        if marker in text:
            continue
        if text:
            dest.write_text(text + ("" if text.endswith("\n") else "\n") + "\n" + block, encoding="utf-8")
            print(f"  ✔  .gitignore  ← appended {template} block")
        else:
            dest.write_text(block, encoding="utf-8")
            print(f"  ✔  .gitignore  ← {template}")


def _preview_or_resolve_skills(
    prayog_submodule: Path,
    profile: HarnessProfile,
    profile_name: str,
) -> list[str] | None:
    if not prayog_submodule.is_dir():
        print(
            f"    [dry-run] prayog skills: resolve from profiles/{profile_name}.yaml "
            f"after submodule pin"
        )
        return None
    return resolve_skill_names(prayog_submodule, profile, profile_name)


def _verify_delivery_contract(prayog_submodule: Path, expected: str) -> str:
    """Resolve and compare the pinned Prayog workflow contract."""
    if not expected:
        return ""
    actual = resolve_delivery_contract(prayog_submodule)
    if actual != expected:
        raise HarnessResolveError(
            f"delivery contract mismatch: harness expects {expected!r}, "
            f"pinned prayog-skills provides {actual!r}"
        )
    return actual


def _apply_harness_to_repo(
    repo_path: Path,
    profile: HarnessProfile,
    profile_name: str,
    org: str,
    delivery_contract: str,
    *,
    target: str,
    meta_repo: str,
    board_name: str = "",
    board_url: str = "",
    apply: bool = False,
    meta_templates: Path | None = None,
    repo_role: str = "",
    reviewers_extra: list[str] | None = None,
    delivery_roles: dict[str, str] | None = None,
    known_teams: set[str] | None = None,
    governance=None,
    channel: str,
) -> int:
    prayog_submodule = repo_path / PRAYOG_SKILLS_SUBMODULE_REL
    skill_names: list[str] = []
    community_dirs = [spec.submodule_dir for spec in profile.community_skills]
    lane_key = lane_key_for_profile(profile_name)

    try:
        skill_pins = _resolve_profile_skill_refs(profile, channel=channel)
    except SkillsRefResolveError as exc:
        print(f"ERROR: {exc} — nothing was changed.", file=sys.stderr)
        flag = "--meta" if target == meta_repo else f"--repo {target}"
        print_next_box([f"fix the prayog-skills ref or channel in config/harness-{org}.yaml as above, then: "
                        f"launchpad apply-harness {flag}"])
        return 1
    agent_skills_ref = skill_pins[0][1] if skill_pins else ""

    # Before anything changes: the prayog-skills this pin lands on must carry a lock this launchpad reads.
    from launchpad.v3 import contract as v3_contract
    from launchpad.v3.contract import target_lock
    target_commit, target_lk = "", None
    for skill, concrete_ref in skill_pins:
        if (skill.repo or "").split("/")[-1] != "prayog-skills":
            continue
        target_commit, target_lk, problem = target_lock(skill.org, skill.repo, concrete_ref, prayog_submodule)
        if problem:
            flag = "--meta" if target == meta_repo else f"--repo {target}"
            print(f"ERROR: {problem} — nothing was changed.", file=sys.stderr)
            from launchpad.v3.pin import supported_pin
            use = supported_pin()
            print_next_box([f"set the prayog-skills ref for profile {profile_name} in config/harness-{org}.yaml to "
                            + (f"{use} (the version whose contract this launchpad carries)" if use
                               else "the release tag this launchpad pairs with")
                            + f", then: launchpad apply-harness {flag}"])
            return 1
    # Community pins are checked against the registry of the prayog-skills the core pin lands on.
    community_pins: list[str] = []
    if profile.community_skills:
        from launchpad.v3.contract import file_at_commit, resolve_commit
        core_pins = [(f"{skill.org}/{skill.repo}", concrete_ref) for skill, concrete_ref in skill_pins]
        prayog = next((skill for skill, _ in skill_pins if (skill.repo or "").split("/")[-1] == "prayog-skills"), None)
        registry_text = (file_at_commit(prayog.org, prayog.repo, target_commit, REGISTRY_PATH, prayog_submodule)
                         if prayog is not None and target_commit else None)
        community_pins, refusals = check_community_pins(
            profile, core_pins, registry_text, harness_file=f"config/harness-{org}.yaml", resolve=resolve_commit)
        if refusals:
            for refusal in refusals:
                print(f"ERROR: {refusal}", file=sys.stderr)
            print("  nothing was changed.", file=sys.stderr)
            flag = "--meta" if target == meta_repo else f"--repo {target}"
            print_next_box([f"fix the community_skills entries in config/harness-{org}.yaml as above, then: "
                            f"launchpad apply-harness {flag}"])
            return 1
    # the plan (and the apply) read the target commit's lock, not the current checkout's;
    # run_apply_harness resets this when the repo is done
    if target_lk is not None:
        v3_contract._OVERRIDE = target_lk

    if not apply:
        con = profile.constitution
        if con:
            print(f"    [dry-run] constitution submodule: {con.submodule_url}@{con.ref}")
        else:
            print("    [dry-run] constitution: (none — no .cursor/rules submodule for this profile)")
        moving = False  # the prayog-skills checkout is behind the tip the pin lands on: the plan reads the target
        for skill, concrete_ref in skill_pins:
            skill_url = f"https://github.com/{skill.org}/{skill.repo}"
            declared = skill.ref or "HEAD"
            suffix = ""
            here = subprocess.run(["git", "-C", str(prayog_submodule), "rev-parse", "HEAD"],
                                  capture_output=True, text=True).stdout.strip()
            tip_sha = target_commit
            if here and tip_sha and here != tip_sha:
                moving = (skill.repo or "").split("/")[-1] == "prayog-skills"
                suffix = f"  (tip moves {here[:7]} → {tip_sha[:7]})"
            elif here and tip_sha:
                suffix = f"  (at {here[:7]}, unchanged)"
            print(
                f"    [dry-run] skills submodule: {PRAYOG_SKILLS_SUBMODULE_REL} "
                f"← {skill_url}@{concrete_ref}{suffix}"
            )
        install_community_skills(repo_path, profile, community_pins, apply=False)
        if moving:  # the checkout's skills and contract are the old tip's: the apply reads them after the move
            print(f"    [dry-run] prayog skills: resolve from profiles/{profile_name}.yaml after the tip moves")
            preview = None
        else:
            try:
                preview = _preview_or_resolve_skills(prayog_submodule, profile, profile_name)
            except HarnessResolveError as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                return 1
        if moving and delivery_contract and target_lk is not None:
            actual_contract = str(target_lk.get("contract") or "")
            if actual_contract != delivery_contract:
                print(f"ERROR: delivery contract mismatch: harness expects {delivery_contract!r}, prayog-skills at "
                      f"{target_commit[:7]} provides {actual_contract!r} — nothing was changed.", file=sys.stderr)
                flag = "--meta" if target == meta_repo else f"--repo {target}"
                print_next_box([f"set delivery_contract or the prayog-skills ref in config/harness-{org}.yaml so they "
                                f"match, then: launchpad apply-harness {flag}"])
                return 1
            print(f"    [dry-run] delivery contract: {actual_contract} (at {target_commit[:7]})")
        elif prayog_submodule.is_dir() and delivery_contract:
            try:
                actual_contract = _verify_delivery_contract(
                    prayog_submodule, delivery_contract
                )
                print(f"    [dry-run] delivery contract: {actual_contract}")
            except HarnessResolveError as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                return 1
        preview_names = (preview or []) + community_skill_names(profile)
        if preview is not None:
            preview_materialized = materialize_skill_tree(
                repo_path,
                prayog_submodule_rel=PRAYOG_SKILLS_SUBMODULE_REL,
                skill_names=preview,
                runtime_roots=profile.skill_runtimes,
                lane_key=lane_key,
                community_submodule_dirs=community_dirs,
                apply=False,
            )
            if len(preview_materialized) < len(preview):
                missing = [name for name in preview if name not in preview_materialized]
                print(
                    f"ERROR: missing skill sources for {len(missing)}/{len(preview)} "
                    f"prayog skills: {', '.join(missing)}. "
                    f"Expected under skills/{{requirements|development|forge}}/<name>/ "
                    f"in {PRAYOG_SKILLS_SUBMODULE_REL} at the pinned ref.",
                    file=sys.stderr,
                )
                return 1
        copy_harness_profile(
            prayog_submodule,
            profile,
            repo_path / HARNESS_PROFILE_REL,
            harness_profile_name=profile_name,
            apply=False,
        )
        _seed_harness_pin(
            repo_path,
            profile,
            profile_name,
            skill_names=preview_names,
            delivery_contract=delivery_contract,
            apply=False,
            agent_skills_ref=agent_skills_ref,
        )
        _seed_agents_md(
            repo_path,
            profile_name,
            profile,
            skill_names=preview_names,
            delivery_contract=delivery_contract,
            target=target,
            org=org,
            meta_repo=meta_repo,
            board_name=board_name,
            board_url=board_url,
            apply=False,
            agent_skills_ref=agent_skills_ref,
        )
        _seed_claude_md(repo_path, apply=False)
        _seed_gitignore_harness(repo_path, apply=False)
        _seed_delivery_workflows(
            repo_path,
            delivery_contract=delivery_contract,
            profile_name=profile_name,
            repo_role=repo_role,
            apply=False,
        )
        v3_labels: list[dict[str, str]] = []
        if delivery_contract == _V3_CONTRACT:
            try:
                resolved = _resolve_v3_labels(
                    prayog_submodule, profile_name, apply=False
                )
            except HarnessResolveError as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                return 1
            if resolved is None:
                print(
                    "    [dry-run] v3 labels  ← pinned delivery-contract.yaml "
                    "after submodule pin"
                )
            else:
                v3_labels = resolved
        try:
            _seed_v3_governed(
                repo_path,
                delivery_contract=delivery_contract,
                profile_name=profile_name,
                role=repo_role,
                labels=v3_labels,
                reviewers_extra=reviewers_extra,
                apply=False,
                org=org,
                delivery_roles=delivery_roles,
                known_teams=known_teams,
                pin_ref=agent_skills_ref or None,
                team_checker=_github_team_checker(org, target, delivery_roles),
                governance=governance,
            )
        except ReviewersError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            print_next_box([_refusal_next(str(exc), target == meta_repo, target, org)])
            return 1
        return 0

    con = profile.constitution
    if con:
        if pin_submodule(
            repo_path,
            ".cursor/rules",
            con.submodule_url,
            con.ref,
            label="constitution",
        ):
            print(f"  ✔  constitution pinned: {con.repo}@{con.ref}")
        else:
            print(f"  ✗  constitution pin failed: {con.submodule_url}@{con.ref}", file=sys.stderr)
            return 1
    else:
        print(f"  –  constitution: (none — profile {profile_name} declares no rules submodule)")

    for skill, concrete_ref in skill_pins:
        skill_url = f"https://github.com/{skill.org}/{skill.repo}"
        declared = skill.ref or "HEAD"
        if not pin_submodule(
            repo_path,
            PRAYOG_SKILLS_SUBMODULE_REL,
            skill_url,
            concrete_ref,
            label=f"skills/{skill.repo}",
        ):
            print(f"  ✗  skills pin failed: {skill_url}@{concrete_ref}", file=sys.stderr)
            return 1
        print(f"  ✔  skills pinned: {skill.org}/{skill.repo}@{concrete_ref}")

    try:
        actual_contract = _verify_delivery_contract(
            prayog_submodule, delivery_contract
        )
        if actual_contract:
            print(f"  ✔  delivery contract: {actual_contract}")
        skill_names = resolve_skill_names(prayog_submodule, profile, profile_name)
    except HarnessResolveError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    materialized = materialize_skill_tree(
        repo_path,
        prayog_submodule_rel=PRAYOG_SKILLS_SUBMODULE_REL,
        skill_names=skill_names,
        runtime_roots=profile.skill_runtimes,
        lane_key=lane_key,
        community_submodule_dirs=community_dirs,
        apply=True,
    )
    if len(materialized) < len(skill_names):
        missing = [name for name in skill_names if name not in materialized]
        print(
            f"ERROR: missing skill sources for {len(missing)}/{len(skill_names)} "
            f"prayog skills: {', '.join(missing)}. "
            f"Expected under skills/{{requirements|development|forge}}/<name>/ "
            f"in {PRAYOG_SKILLS_SUBMODULE_REL} at the pinned ref.",
            file=sys.stderr,
        )
        return 1

    copy_harness_profile(
        prayog_submodule,
        profile,
        repo_path / HARNESS_PROFILE_REL,
        harness_profile_name=profile_name,
        apply=True,
    )

    try:
        community_names = install_community_skills(repo_path, profile, community_pins, apply=True)
    except CommunityPinError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        flag = "--meta" if target == meta_repo else f"--repo {target}"
        print_next_box([f"check that the community repo and ref in config/harness-{org}.yaml are reachable "
                        f"(git ls-remote <url> <ref>), fix the community_skills entry, then: "
                        f"launchpad apply-harness {flag} --apply"])
        return 1
    all_skill_names = skill_names + community_names

    _seed_harness_pin(
        repo_path,
        profile,
        profile_name,
        skill_names=all_skill_names,
        delivery_contract=delivery_contract,
        apply=True,
        agent_skills_ref=agent_skills_ref,
    )
    _seed_agents_md(
        repo_path,
        profile_name,
        profile,
        skill_names=all_skill_names,
        delivery_contract=delivery_contract,
        target=target,
        org=org,
        meta_repo=meta_repo,
        board_name=board_name,
        board_url=board_url,
        apply=True,
        agent_skills_ref=agent_skills_ref,
    )
    _seed_claude_md(repo_path, apply=True)
    _seed_gitignore_harness(repo_path, apply=True)
    _seed_delivery_workflows(
        repo_path,
        delivery_contract=delivery_contract,
        profile_name=profile_name,
        repo_role=repo_role,
        apply=True,
    )
    v3_labels: list[dict[str, str]] = []
    if delivery_contract == _V3_CONTRACT:
        try:
            resolved = _resolve_v3_labels(prayog_submodule, profile_name, apply=True)
        except HarnessResolveError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        v3_labels = resolved or []
    try:
        _seed_v3_governed(
            repo_path,
            delivery_contract=delivery_contract,
            profile_name=profile_name,
            role=repo_role,
            labels=v3_labels,
            reviewers_extra=reviewers_extra,
            apply=True,
            org=org,
            delivery_roles=delivery_roles,
            known_teams=known_teams,
            pin_ref=agent_skills_ref or None,
            team_checker=_github_team_checker(org, target, delivery_roles),
            governance=governance,
        )
    except (ReviewersError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print_next_box([_refusal_next(str(exc), target == meta_repo, target, org)])
        return 1
    return 0


def run_apply_harness(
    *,
    meta: bool = False,
    repo_name: str = "",
    apply: bool = False,
    config_dir: Path | None = None,
    workspace: Path | None = None,
    client_id: str | None = None,
    output_format: str = "text",
) -> int:
    report = CommandReport("apply-harness", output_format=output_format)
    with report:
        return _run_apply_harness(
            report,
            meta=meta,
            repo_name=repo_name,
            apply=apply,
            config_dir=config_dir,
            workspace=workspace,
            client_id=client_id,
        )


def _run_apply_harness(
    report: CommandReport,
    *,
    meta: bool,
    repo_name: str,
    apply: bool,
    config_dir: Path | None,
    workspace: Path | None,
    client_id: str | None,
) -> int:
    def done(rc: int, error: str | None = None) -> int:
        if error:
            report.error = error
        return report.finish(rc)

    if not meta and not repo_name:
        print("ERROR: pass --meta or --repo <name>", file=sys.stderr)
        return done(1, "pass --meta or --repo <name>")

    if config_dir is None:
        raise RuntimeError("config_dir not resolved — pass --client <id> or run launchpad onboard interview")
    cdir = config_dir

    harness_path = _find_config(cdir, "harness-*.yaml")
    if harness_path is None:
        msg = f"harness-<org>.yaml not found in {cdir}"
        print(f"ERROR: {msg}", file=sys.stderr)
        return done(1, msg)

    gov_path = _find_config(cdir, "governance-*.yaml")
    if gov_path is None:
        msg = f"governance-<org>.yaml not found in {cdir}"
        print(f"ERROR: {msg}", file=sys.stderr)
        return done(1, msg)

    try:
        h = load_harness(harness_path)
        gov = load_governance(gov_path)
    except SchemaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return done(1, str(exc))

    org = gov.org
    prog = None
    meta_repo = cdir.parent.name
    try:
        prog_path = cdir / "programme.yaml"
        if prog_path.is_file():
            from launchpad.schema.programme import load_programme

            prog = load_programme(prog_path)
            meta_repo = prog.meta_repo
    except SchemaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return done(1, str(exc))

    try:
        ws = resolve_programme_workspace(
            client_id=client_id,
            config_dir=cdir,
            override=workspace,
        )
    except ClientRegistryError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return done(1, str(exc))

    if meta:
        target = meta_repo
        stack = gov.repos[target].stack if target in gov.repos else PM_HARNESS_PROFILE
    else:
        target = repo_name
        if repo_name not in gov.repos:
            msg = f"repo '{repo_name}' not in governance yaml"
            print(f"ERROR: {msg}", file=sys.stderr)
            return done(1, msg)
        stack = gov.repos[repo_name].stack

    report.repo = target
    profile_name = h.resolve_profile(target, stack)
    if profile_name is None or profile_name not in h.profiles:
        print(f"  No harness profile found for {target} (stack={stack}) — skipping.")
        print(f"  Add a '{stack}' profile to harness-{h.org}.yaml and re-run.")
        report.add_check("profile", True, f"no profile for stack {stack} — skipped")
        return done(0)

    profile = h.profiles[profile_name]
    repo_path = Path(ws).expanduser().resolve() / target
    binding = resolve_board_binding(org, gov.project_board)
    board_name = binding.name if binding.configured and profile_name != PM_HARNESS_PROFILE else ""
    board_url = binding.url if binding.configured and profile_name != PM_HARNESS_PROFILE else ""

    print(f"apply-harness  →  {h.org}/{target}  [profile: {profile_name}]")
    clone_ok = repo_path.is_dir()
    report.add_check("clone", clone_ok, str(repo_path))
    if not clone_ok:
        print(f"  WARN: local clone not found at {repo_path}")
        print("  Clone it first, then re-run apply-harness.")
        if apply:
            return done(1, f"local clone not found at {repo_path}")

    entry = gov.repos.get(target)
    repo_role = entry.role if entry else ""
    if h.delivery_contract and not repo_role:
        msg = f"governance repos.{target} has no role — set role: <one of the contract's repo_roles>"
        print(f"ERROR: {msg}", file=sys.stderr)
        print_next_box([f"set repos.{target}.role in {gov_path.name} (meta or service), then: launchpad apply-harness "
                        f"{'--meta' if meta else '--repo ' + target}"])
        return done(1, msg)
    target_flag = "--meta" if meta else f"--repo {target}"
    # the integration branch must exist (and be the default branch) before anything is written: a refusal after
    # the files are written would leave a half-applied clone behind a failing exit code
    if os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"):
        from launchpad.github_client import GitHubClient
        from launchpad.v3.policies import DefaultBranchError, branch_names, ensure_integration_default
        integration = branch_names(load_lock(), gov.policy)["integration"]
        try:
            with GitHubClient(dry_run=False) as client:
                default_line = ensure_integration_default(client, org, target, integration, apply=apply,
                                                          flag=target_flag)
        except DefaultBranchError as exc:
            print(f"ERROR: {exc} — nothing was changed.", file=sys.stderr)
            print_next_box([f"{str(exc).split(' — ', 1)[-1]}, then: launchpad apply-harness {target_flag}"
                            + (" --apply" if apply else "")])
            return done(1, str(exc))
        print(f"  {'✔  ' if apply else ''}{default_line}")
    from launchpad.v3 import contract as _v3c
    try:
        result = _apply_harness_to_repo(
            repo_path,
            profile,
            profile_name,
            org,
            h.delivery_contract,
            target=target,
            meta_repo=meta_repo,
            board_name=board_name,
            board_url=board_url,
            apply=apply,
            meta_templates=cdir / "templates",
            repo_role=repo_role,
            reviewers_extra=gov.reviewers_extra(target),
            delivery_roles=h.delivery_roles,
            known_teams=set(gov.team_names),
            governance=gov,
            channel=h.channel,
        )
    finally:
        _v3c._OVERRIDE = None
    if result != 0:
        report.add_check("apply", False, "apply-harness failed")
        return done(result, "apply-harness failed")

    report.add_check("apply", True, f"profile: {profile_name}")
    if meta and not (repo_path / ".launchpad-version").is_file():
        from launchpad import __version__
        if apply:
            (repo_path / ".launchpad-version").write_text(__version__ + "\n", encoding="utf-8")
            print(f"  ✔  .launchpad-version {__version__} (the installed launchpad; doctor compares it)")
        else:
            print(f"    [dry-run] .launchpad-version {__version__} (the installed launchpad; doctor compares it)")
    if not apply:
        print_next_box([f"launchpad apply-harness {target_flag} --apply"])
    else:
        client_id = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
        client_prefix = f"--client {client_id} " if client_id else ""
        next_steps = [f"launchpad {client_prefix}status {target_flag}".strip()]
        from launchpad.v3.pr_hint import dirty_paths
        changed = dirty_paths(repo_path)
        if changed:
            from launchpad.v3.policies import branch_names
            from launchpad.v3.pr_hint import pr_command
            lock = load_lock(repo_path / PRAYOG_SKILLS_SUBMODULE_REL)
            integration = branch_names(lock, gov.policy).get("integration", "develop")
            tip = subprocess.run(["git", "-C", str(repo_path / PRAYOG_SKILLS_SUBMODULE_REL), "rev-parse",
                                  "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
            pin = f" (prayog-skills pin {tip})" if "prayog-skills" in changed and tip else ""
            next_steps.insert(0, pr_command(repo_path, changed, lock=lock, gov=gov, repo=target, integration=integration,
                                            message=f"harness: sync harness and delivery workflows{pin}", reserve=True))
            from launchpad.v3.policies import harness_pr_approval
            approval = harness_pr_approval(lock, gov, h.delivery_roles, changed)
            if approval:
                next_steps.insert(1, approval)
            if "REVIEWERS" in changed:
                head = subprocess.run(["git", "show", "HEAD:REVIEWERS"], cwd=repo_path,
                                      capture_output=True, text=True).stdout
                dropped = removed_lines(head, (repo_path / "REVIEWERS").read_text(encoding="utf-8"))
                if dropped:
                    next_steps.insert(0, f"git -C {repo_path} diff REVIEWERS .github/CODEOWNERS   (check the "
                                         f"{len(dropped)} removed reviewer line(s) before you land the pull request)")
            policy_json = load_lock(repo_path / PRAYOG_SKILLS_SUBMODULE_REL)["policy_json"]["path"]
            first = subprocess.run(["git", "cat-file", "-e", f"HEAD:{policy_json}"], cwd=repo_path,
                                   capture_output=True).returncode != 0
            if first:  # the bootstrap: the gates, rulesets and forms come after this pull request lands
                next_steps[-1] = f"once it has merged: launchpad {client_prefix}apply-gates {target_flag} --apply"
        print_next_box(next_steps)

    return done(0)
