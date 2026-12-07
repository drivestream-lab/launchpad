"""Resolve prayog skill names from a pinned submodule checkout."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from launchpad.harness.paths import HARNESS_PROFILE_REL, PM_HARNESS_PROFILE
from launchpad.schema.harness import HarnessProfile

_SKILL_LIST_KEYS = {
    PM_HARNESS_PROFILE: "requirements_skills",
}

FORGE_SKILLS_KEY = "forge_skills"

class HarnessResolveError(Exception):
    """Prayog profile or skill list could not be resolved at the pinned ref."""


def load_delivery_contract(submodule_root: Path) -> dict:
    """Load and minimally validate the pinned Prayog delivery contract."""
    contract_path = submodule_root / "delivery-contract.yaml"
    workflow_path = submodule_root / "workflow.yaml"
    if not contract_path.is_file():
        raise HarnessResolveError(
            "pinned prayog-skills has no delivery-contract.yaml; "
            "bump skills[].ref to a release that ships the contract"
        )
    if not workflow_path.is_file():
        raise HarnessResolveError(
            "pinned prayog-skills has no workflow.yaml required by its delivery contract"
        )
    raw = yaml.safe_load(contract_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise HarnessResolveError("delivery-contract.yaml must be a mapping")
    contract_id = str(raw.get("id") or "").strip()
    version = raw.get("version")
    if not contract_id or version in (None, ""):
        raise HarnessResolveError(
            "delivery-contract.yaml must define non-empty id and version"
        )
    declared_workflow = str(raw.get("workflow") or "").strip()
    if declared_workflow and declared_workflow != "workflow.yaml":
        if not (submodule_root / declared_workflow).is_file():
            raise HarnessResolveError(
                f"delivery contract workflow not found: {declared_workflow}"
            )
    return raw


def resolve_delivery_contract(submodule_root: Path) -> str:
    """Return ``id/vN`` from the pinned Prayog delivery contract."""
    raw = load_delivery_contract(submodule_root)
    contract_id = str(raw["id"]).strip()
    version = raw["version"]
    return f"{contract_id}/v{version}"


def _profile_matches(profile_name: str, profiles: list[str]) -> bool:
    """Match harness profile against contract profile list.

    Token ``app`` means any non-meta-pm delivery repo (stack-agnostic).
    """
    if not profiles:
        return True
    if profile_name in profiles:
        return True
    if "app" in profiles and profile_name != PM_HARNESS_PROFILE:
        return True
    return False


def resolve_gate_resources(
    submodule_root: Path,
    profile_name: str,
    governance=None,
    repo_role: str = "",
) -> tuple[list[dict[str, str]], dict[str, list[str]]]:
    """Profile-scoped labels and gate deciders, read from the pinned contract lock.

    Labels come from the lock's ``labels``; deciders from ``gates.<g>.decider``. With a
    ``repo_role`` the gates are the ones that apply to that role (``gates.<g>.repo_role``,
    as policy.json has them), else the profile's.
    A gate whose decider comes from elsewhere (``decider_from: kind_flows.<field>``)
    lists every decider that field names across the kinds, with the programme's
    governance overrides when ``governance`` is given. Gates with decider ``none``
    are left out (their rule is the task-gate level, not a team).
    """
    from launchpad.v3.contract import ContractError, load_lock

    try:
        lock = load_lock(submodule_root)
    except ContractError as exc:
        raise HarnessResolveError(str(exc)) from exc

    labels: list[dict[str, str]] = []
    for entry in lock.get("labels") or []:
        if not isinstance(entry, dict):
            raise HarnessResolveError("contract lock labels must be mappings")
        if not _profile_matches(profile_name, [str(p) for p in (entry.get("profiles") or [])]):
            continue
        name = str(entry.get("name") or "").strip()
        color = str(entry.get("color") or "").strip().lstrip("#")
        if not name or not color:
            raise HarnessResolveError("contract lock label requires name and color")
        labels.append({"name": name, "color": color, "description": str(entry.get("description") or "").strip()})

    kinds = list(lock.get("kind_flows") or {})
    flows = {k: (governance.kind_flow(k) if governance is not None else (lock.get("kind_flows") or {})[k])
             for k in kinds}
    deciders: dict[str, list[str]] = {}
    for gate, rule in (lock.get("gates") or {}).items():
        if not isinstance(rule, dict):
            raise HarnessResolveError(f"contract lock gates.{gate} must be a mapping")
        if repo_role:
            from launchpad.v3.governance_check import gate_applies
            if not gate_applies(str(rule.get("repo_role") or "any"), repo_role):
                continue
        elif not _profile_matches(profile_name, [str(p) for p in (rule.get("profiles") or [])]):
            continue
        decider = str(rule.get("decider") or "none")
        if decider == "none":
            continue
        source = str(rule.get("decider_from") or "")
        if source.startswith("kind_flows."):
            field = source.split(".", 1)[1]
            named = sorted({str(f[field]) for f in flows.values() if f.get(field)})
            deciders[str(gate)] = named or [decider]
        else:
            deciders[str(gate)] = [decider]
    return labels, deciders


def skill_list_key(harness_profile_name: str) -> str:
    return _SKILL_LIST_KEYS.get(harness_profile_name, "development_skills")


def _parse_skill_list_block(text: str, key: str) -> list[str]:
    pattern = re.compile(rf"^{re.escape(key)}:\s*\n((?:[ \t]*-[ \t]*\S+[ \t]*\n?)+)", re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return []
    return re.findall(r"-\s*(\S+)", match.group(1))


def parse_forge_skill_names(profile_path: Path) -> list[str]:
    """Return forge_skills names from a prayog profile YAML path."""
    return _parse_skill_list_block(profile_path.read_text(encoding="utf-8"), FORGE_SKILLS_KEY)


def resolve_skill_names(
    submodule_root: Path,
    profile: HarnessProfile,
    harness_profile_name: str,
) -> list[str]:
    """Return lane + forge skill directory names from prayog profiles/{name}.yaml.

    Order is stable: lane skills first, then forge_skills (deduped, first wins).
    ``forge_skills`` must be present and non-empty at the pinned ref.
    Identity equality: harness profile name == profiles/{name}.yaml.
    """
    profile_file = harness_profile_name
    profile_path = submodule_root / "profiles" / f"{profile_file}.yaml"
    if not profile_path.is_file():
        hint = (
            f"Stack key must equal profiles/{profile_file}.yaml at the pinned "
            f"skills ref (no aliases)."
        )
        raise HarnessResolveError(
            f"prayog profile not found: profiles/{profile_file}.yaml "
            f"in pinned prayog-skills submodule. {hint}"
        )

    text = profile_path.read_text(encoding="utf-8")
    key = skill_list_key(harness_profile_name)
    lane_names = _parse_skill_list_block(text, key)
    if not lane_names:
        raise HarnessResolveError(
            f"profiles/{profile_file}.yaml has no {key} list at the pinned prayog ref."
        )

    forge_names = _parse_skill_list_block(text, FORGE_SKILLS_KEY)
    if not forge_names:
        raise HarnessResolveError(
            f"profiles/{profile_file}.yaml has no {FORGE_SKILLS_KEY} list at the pinned "
            f"prayog ref. Add a non-empty {FORGE_SKILLS_KEY} block "
            f"(e.g. commit-workspace, open-pr, sync-board)."
        )

    seen: set[str] = set()
    names: list[str] = []
    for name in lane_names + forge_names:
        if name in seen:
            continue
        seen.add(name)
        names.append(name)
    return _v3_walking_skeleton_names(submodule_root, names)


def _v3_walking_skeleton_names(submodule_root: Path, names: list[str]) -> list[str]:
    """On sdd-delivery/v3, the pin lists flat v3 packages and forge helpers only.

    Frozen v0.5.x lanes are not on this pin. Profile YAML lists walking-skeleton
    names only; this filter still drops anything without skills/{name}/ or
    skills/forge/{name}/.
    """
    try:
        raw = load_delivery_contract(submodule_root)
    except HarnessResolveError:
        return names
    if str(raw.get("version")) != "3":
        return names
    kept: list[str] = []
    for name in names:
        flat = submodule_root / "skills" / name / "SKILL.md"
        forge = submodule_root / "skills" / "forge" / name / "SKILL.md"
        if flat.is_file() or forge.is_file():
            kept.append(name)
    if not kept:
        raise HarnessResolveError(
            "sdd-delivery/v3 pin resolved no walking-skeleton skills "
            "(skills/{name}/ or skills/forge/{name}/)"
        )
    return kept


def find_skill_source_dir(submodule_root: Path, skill_name: str, *, lane_key: str) -> Path | None:
    """Locate a skill package inside the pinned prayog-skills tree.

    v3: ``skills/{name}/`` then ``skills/forge/{name}/``.
    v0.5.6: ``skills/{requirements|development|forge}/{name}/``.
    """
    flat = submodule_root / "skills" / skill_name
    if (flat / "SKILL.md").is_file():
        return flat
    bucket = "requirements" if lane_key == "requirements_skills" else "development"
    for area in (bucket, "forge"):
        candidate = submodule_root / "skills" / area / skill_name
        if (candidate / "SKILL.md").is_file():
            return candidate
    return None


def copy_harness_profile(
    submodule_root: Path,
    profile: HarnessProfile,
    dest: Path,
    *,
    harness_profile_name: str,
    apply: bool,
) -> bool:
    """Copy prayog profiles/{profile}.yaml → consumer .harness/profile.yaml (app repos)."""
    if harness_profile_name == PM_HARNESS_PROFILE:
        return False

    profile_file = harness_profile_name
    src = submodule_root / "profiles" / f"{profile_file}.yaml"
    if not src.is_file():
        return False

    if not apply:
        print(
            f"    [dry-run] harness profile  ← profiles/{profile_file}.yaml  "
            f"→  {HARNESS_PROFILE_REL}"
        )
        return True

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"  ✔  harness profile  ← profiles/{profile_file}.yaml")
    return True


def slash_list(skill_names: list[str]) -> str:
    return ", ".join(f"`/{name}`" for name in skill_names)
