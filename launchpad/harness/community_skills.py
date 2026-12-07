"""Community agent skills declared in harness YAML.

A community pin is checked before anything changes (``check_community_pins``):

- a full commit sha is immutable and is pinned as given;
- the curated copy (source = the profile's core prayog-skills repo) must sit at the
  core pin's ref, so the review that shipped with that release is the one in force,
  and the skill must be listed in that release's ``skills/community/registry.yaml``;
- any other source pinned by tag must match an active registry entry (same upstream
  repo, tag and skill folder), and the tag must still point at the commit the
  registry recorded. The verified commit is what gets pinned. A moved tag, or a tag
  or branch nobody reviewed, is refused with the fix named (pin the full commit).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Callable

import yaml

from launchpad.harness.skills_materialize import materialize_community_skill_tree
from launchpad.harness.submodules import pin_submodule
from launchpad.schema.harness import CommunitySkillRef, HarnessProfile

REGISTRY_PATH = "skills/community/registry.yaml"
_FULL_SHA = re.compile(r"^[0-9a-f]{40}$")


class CommunityPinError(RuntimeError):
    """A community skill submodule could not be pinned at its checked ref."""


def _reviewed_entry(registry: dict[str, Any], spec: CommunitySkillRef) -> dict[str, Any] | None:
    """The active registry entry that reviewed this upstream repo, tag and skill folder."""
    for entry in registry.get("skills") or []:
        up = entry.get("upstream") or {}
        if entry.get("status", "active") != "active":
            continue
        if str(up.get("repo") or "").lower() != spec.source.lower() or str(up.get("tag") or "") != spec.ref:
            continue
        paths = ["/" + str(p) for p in (entry.get("files") or {}).values()]
        if any(f"/{spec.skill}/" in p for p in paths):
            return entry
    return None


def check_community_pins(
    profile: HarnessProfile,
    core_pins: list[tuple[str, str]],
    registry_text: str | None,
    *,
    harness_file: str,
    resolve: Callable[[str, str], str],
) -> tuple[list[str], list[str]]:
    """(the ref to pin for each community_skills entry, refusals). Changes nothing.

    core_pins: (org/repo, concrete ref) of the profile's core skill pins. registry_text: the core
    prayog-skills registry at the commit the core pin lands on (None when it could not be read).
    resolve(url, ref) returns the commit a tag points at upstream ("" when unknown).
    """
    registry: dict[str, Any] | None = None
    if registry_text is not None:
        registry = yaml.safe_load(registry_text) or {}
    core = {slug.lower(): ref for slug, ref in core_pins}
    where = f"for this community_skills entry in {harness_file}"
    pins: list[str] = []
    refusals: list[str] = []
    for spec in profile.community_skills:
        label = f"community skill {spec.skill} ({spec.source}@{spec.ref})"
        if _FULL_SHA.match(spec.ref):
            pins.append(spec.ref)
            continue
        core_ref = core.get(spec.source.lower())
        if core_ref is not None:
            pins.append(core_ref)
            if spec.ref != core_ref:
                refusals.append(f"{label}: the curated copy must sit at the core pin {core_ref}, so the review that "
                                f"shipped with that release is in force — set ref: {core_ref} {where}")
            elif registry is not None and not any(
                    e.get("name") == spec.skill and e.get("status", "active") == "active"
                    for e in registry.get("skills") or []):
                refusals.append(f"{label}: not an active curated skill in {REGISTRY_PATH} at {core_ref} — set skill: "
                                f"to a name listed there, or remove the entry {where}")
            continue
        pins.append(spec.ref)
        if registry is None:
            refusals.append(f"{label}: the prayog-skills registry could not be read, so the tag cannot be checked "
                            f"against a reviewed commit — set GH_TOKEN and run again, or set ref: to a full 40-char "
                            f"commit sha {where}")
            continue
        entry = _reviewed_entry(registry, spec)
        now = resolve(spec.url, spec.ref)
        if entry is None:
            today = f" ({spec.ref} points at {now} today)" if now else ""
            refusals.append(f"{label}: prayog-skills has not reviewed this tag, and a tag can move{today} — set ref: "
                            f"to a full 40-char commit sha after your own review (community-skills policy, 'A "
                            f"programme's own adoption') {where}")
            continue
        reviewed = str((entry.get("upstream") or {}).get("commit") or "")
        curated = core_pins[0] if core_pins else None
        copy = (f", or mount the curated copy (source: {curated[0]}, ref: {curated[1]}, skill: {entry.get('name')})"
                if curated else "")
        if not now:
            refusals.append(f"{label}: tag {spec.ref} is not on {spec.source} any more — set ref: {reviewed} (the "
                            f"commit prayog-skills reviewed) {where}{copy}")
        elif now != reviewed:
            refusals.append(f"{label}: tag {spec.ref} moved — it points at {now[:12]} now, prayog-skills reviewed "
                            f"{reviewed[:12]} — set ref: {reviewed} (the reviewed commit) {where}{copy}")
        else:
            pins[-1] = reviewed
    return pins, refusals


def install_community_skills(
    repo_path: Path,
    profile: HarnessProfile,
    pins: list[str],
    *,
    apply: bool,
) -> list[str]:
    """Pin community skill repos at the checked refs and materialize hub + runtime symlinks."""
    installed: list[str] = []
    for spec, ref in zip(profile.community_skills, pins):
        if not apply:
            print(
                f"    [dry-run] community submodule: {spec.submodule_rel} "
                f"← {spec.url}@{ref}"
            )
            if materialize_community_skill_tree(
                repo_path,
                community_submodule_rel=spec.submodule_rel,
                skill_name=spec.skill,
                runtime_roots=profile.skill_runtimes,
                apply=False,
            ):
                installed.append(spec.skill)
            continue

        if pin_submodule(
            repo_path,
            spec.submodule_rel,
            spec.url,
            ref,
            label=f"community/{spec.submodule_dir}",
        ):
            if materialize_community_skill_tree(
                repo_path,
                community_submodule_rel=spec.submodule_rel,
                skill_name=spec.skill,
                runtime_roots=profile.skill_runtimes,
                apply=True,
            ):
                installed.append(spec.skill)
        else:
            print(f"  ✗  community submodule pin failed: {spec.url}@{ref}", file=sys.stderr)
            raise CommunityPinError(f"community submodule {spec.submodule_rel} could not be pinned at "
                                    f"{spec.url}@{ref}")

    return installed


def community_skill_names(profile: HarnessProfile) -> list[str]:
    return [spec.skill for spec in profile.community_skills]
