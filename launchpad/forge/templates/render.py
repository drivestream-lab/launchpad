"""Render kit forge templates with governance / programme substitutions."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from launchpad.forge.templates import github as github_layout
from launchpad.forge.templates import gitlab as gitlab_layout
from launchpad.schema.governance import GovernanceSchema
from launchpad.schema.programme import ProgrammeSchema

ForgeTemplateEntry = github_layout.ForgeTemplateEntry


def kit_templates_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent / "templates"


def get_layout(provider: str, *, is_meta: bool) -> tuple[ForgeTemplateEntry, ...]:
    if provider == github_layout.PROVIDER:
        return github_layout.entries(is_meta=is_meta)
    if provider == gitlab_layout.PROVIDER:
        return gitlab_layout.entries(is_meta=is_meta)
    raise ValueError(
        f"Unknown forge provider: {provider!r}. Supported: {github_layout.PROVIDER!r}"
    )


def build_render_context(
    gov: GovernanceSchema,
    prog: ProgrammeSchema,
) -> dict[str, str]:
    org = gov.org
    meta_repo = prog.meta_repo
    pb = gov.project_board or {}
    board_name = str(pb.get("name") or "Engineering board")
    board_enabled = bool(pb.get("enabled"))
    number_raw = pb.get("number")
    board_number = int(number_raw) if number_raw is not None and str(number_raw).strip() else None
    board_url = str(pb.get("url") or "").strip()
    if not board_url and board_number is not None:
        board_url = f"https://github.com/orgs/{org}/projects/{board_number}"
    elif board_enabled and not board_url:
        board_url = f"https://github.com/orgs/{org}/projects/1"

    policy = gov.policy or {}
    integration_branch = str(
        policy.get("integration_branch") or "develop"
    ).strip()

    playbook_url = (
        f"https://github.com/{org}/{meta_repo}/blob/{integration_branch}/playbook/README.md"
    )
    repo_list_yaml = "\n".join(f"        - {name}" for name in sorted(gov.repos.keys()))

    return {
        "{{ORG}}": org,
        "{{META_REPO}}": meta_repo,
        "{{BOARD_NAME}}": board_name,
        "{{BOARD_URL}}": board_url,
        "{{REPO_LIST_YAML}}": repo_list_yaml,
        "{{PLAYBOOK_URL}}": playbook_url,
        "<client>-meta": meta_repo,
        "example-org": org,
        "example-meta": meta_repo,
        "YOUR_ORG": org,
        "YOUR_META_REPO": meta_repo,
    }


def render_template(content: str, context: dict[str, str]) -> str:
    rendered = content
    for key, value in context.items():
        rendered = rendered.replace(key, value)
    return rendered


@dataclass(frozen=True)
class ForgeFile:
    """One forge file as apply-forge-templates would write it, and how the clone's copy compares."""

    rel: str
    source: str  # the kit template, or "contract kinds" for an issue form
    content: str
    state: str  # "missing" | "stale" | "current"


def forge_plan(
    repo_path: Path,
    *,
    is_meta: bool,
    provider: str,
    context: dict[str, str],
    lock: dict[str, Any] | None,
    formats: dict[str, str] | None = None,
) -> list[ForgeFile]:
    """Every forge file (kit templates + the contract's issue forms) with its state. formats: governance
    item_ids (an issue form asks for the id only when triage cannot propose it).

    The one staleness check: the apply-forge-templates dry run, its apply and
    `status` all read this, so they cannot disagree."""
    from launchpad.v3.issue_forms import issue_forms

    wanted: list[tuple[str, str, str]] = []
    for entry in get_layout(provider, is_meta=is_meta):
        src = kit_templates_dir() / entry.kit_name
        if src.is_file():
            wanted.append((entry.dest_rel, entry.kit_name, render_template(src.read_text(encoding="utf-8"), context)))
    if lock is not None:
        wanted += [(rel, "contract kinds", content)
                   for rel, content in issue_forms(lock, is_meta=is_meta, formats=formats).items()]
    plan: list[ForgeFile] = []
    for rel, source, content in wanted:
        dest = repo_path / rel
        state = ("missing" if not dest.is_file()
                 else "current" if dest.read_text(encoding="utf-8") == content else "stale")
        plan.append(ForgeFile(rel, source, content, state))
    return plan
