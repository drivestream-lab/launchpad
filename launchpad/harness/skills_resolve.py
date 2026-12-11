"""Resolve prayog skill names from a pinned submodule checkout."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from launchpad.harness.paths import HARNESS_PROFILE_REL, PM_HARNESS_PROFILE
from launchpad.schema.harness import HarnessProfile

SKILLS_KEY = "skills"   # a prayog profile's one list: every skill the repo mounts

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


def _parse_skill_list_block(text: str, key: str) -> list[str]:
    pattern = re.compile(rf"^{re.escape(key)}:[^\n]*\n((?:[ \t]*-[ \t]*\S+[ \t]*\n?)+)", re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return []
    return re.findall(r"-\s*(\S+)", match.group(1))


def resolve_skill_names(
    submodule_root: Path,
    profile: HarnessProfile,
    harness_profile_name: str,
) -> list[str]:
    """The skills a repo mounts: prayog profiles/{name}.yaml `skills:` at the pinned ref, each one a package on
    the pin (skills/{name}/ or skills/forge/{name}/). Identity equality: harness profile name ==
    profiles/{name}.yaml."""
    profile_path = submodule_root / "profiles" / f"{harness_profile_name}.yaml"
    if not profile_path.is_file():
        raise HarnessResolveError(
            f"prayog profile not found: profiles/{harness_profile_name}.yaml in the pinned prayog-skills "
            f"submodule. Stack key must equal profiles/{harness_profile_name}.yaml at the pinned skills ref "
            f"(no aliases)."
        )
    names = list(dict.fromkeys(_parse_skill_list_block(profile_path.read_text(encoding="utf-8"), SKILLS_KEY)))
    if not names:
        raise HarnessResolveError(
            f"profiles/{harness_profile_name}.yaml has no {SKILLS_KEY}: list at the pinned prayog ref."
        )
    missing = [n for n in names if find_skill_source_dir(submodule_root, n) is None]
    if missing:
        raise HarnessResolveError(
            f"profiles/{harness_profile_name}.yaml lists {', '.join(missing)}, which the pinned prayog-skills "
            f"does not carry (skills/{{name}}/ or skills/forge/{{name}}/) — bump the pin or fix the profile"
        )
    return names


def find_skill_source_dir(submodule_root: Path, skill_name: str) -> Path | None:
    """A skill package on the pin: skills/{name}/, else skills/forge/{name}/."""
    for candidate in (submodule_root / "skills" / skill_name, submodule_root / "skills" / "forge" / skill_name):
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
