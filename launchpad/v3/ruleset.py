"""Branch rulesets from the pinned contract's rulesets: common rules + one per branch role (#95, #116)."""

from __future__ import annotations

import re
from typing import Any


V2_LABELS = {"impact-map-lgtm", "spec-lgtm", "wave-accepted"}
RULESET_NAME = "sdd-governed"

GITHUB_FREE_RULES_HINT = (
    "Private repos on GitHub Free cannot use classic branch protection or "
    "repository rulesets. Make the repo public, or upgrade the org to GitHub Team."
)


def ruleset_payload(role: str, lock: dict[str, Any] | None = None) -> dict[str, Any]:
    """The branch ruleset for a contract branch role: rulesets.common with rulesets.roles.<role> on top."""
    if lock is None:
        from launchpad.v3.contract import load_lock
        lock = load_lock()
    rulesets = lock["rulesets"]
    roles = rulesets.get("roles") or {}
    if role not in roles:
        raise ValueError(f"unknown branch role {role!r} (contract rulesets.roles: {', '.join(roles)})")
    common, spec = rulesets["common"], roles[role]
    methods = list(common.get("merge_methods") or [])
    return {
        "role": role,
        "merge_method": "merge-commit-only" if methods == ["merge"] else "+".join(methods),
        "allowed_merge_methods": methods,
        "bypass": list(common.get("bypass") or []),
        "required_pull_request": common.get("required_pull_request"),
        "dismiss_stale_reviews": common.get("dismiss_stale_reviews"),
        "block_force_push": common.get("block_force_push"),
        "block_deletion": spec.get("block_deletion", common.get("block_deletion")),
        "require_up_to_date": bool(spec.get("require_up_to_date")),
        "enforcement": common.get("enforcement"),
        "required_approvals": int(common.get("required_approvals") or 0),
        "require_code_owner_reviews": bool(common.get("require_code_owner_reviews")),
        "required_status_checks": list(spec.get("checks") or []),
    }


def role_ref(branch: str) -> str:
    """A ruleset ref pattern for a role's branch: `feature/{id}` → `refs/heads/feature/*`."""
    return "refs/heads/" + re.sub(r"\{[^}]+\}", "*", branch)


def github_ruleset_body(
    role: str,
    *,
    name: str = RULESET_NAME,
    refs: list[str] | None = None,
    extra_checks: list[str] | None = None,
    lock: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = ruleset_payload(role, lock)
    pull_request: dict[str, Any] = {
        "required_approving_review_count": payload["required_approvals"],
        "dismiss_stale_reviews_on_push": bool(payload.get("dismiss_stale_reviews")),
        "require_code_owner_review": payload["require_code_owner_reviews"],
        "require_last_push_approval": False,
        "required_review_thread_resolution": False,
        "allowed_merge_methods": list(payload.get("allowed_merge_methods") or ["merge"]),
    }
    rules: list[dict[str, Any]] = [{"type": "non_fast_forward"}, {"type": "pull_request", "parameters": pull_request}]
    if payload.get("block_deletion"):
        rules.insert(0, {"type": "deletion"})
    checks = list(dict.fromkeys(str(c) for c in [*payload["required_status_checks"], *(extra_checks or [])] if str(c)))
    if checks:
        rules.append(
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": payload["require_up_to_date"],
                    "do_not_enforce_on_create": True,
                    "required_status_checks": [{"context": ctx} for ctx in checks],
                },
            }
        )
    return {
        "name": name,
        "target": "branch",
        "enforcement": payload.get("enforcement") or "active",
        "bypass_actors": [],
        "conditions": {"ref_name": {"include": [role_ref(r) for r in (refs or [])], "exclude": []}},
        "rules": rules,
    }


def github_rulesets(
    branch_names: dict[str, str],
    *,
    lock: dict[str, Any] | None = None,
    extra_checks: dict[str, list[str]] | None = None,
) -> list[dict[str, Any]]:
    """One ruleset per contract branch role, on the programme's branch (or pattern) for it, with the role's
    contract checks and the programme's required checks for that role (governance required_checks)."""
    if lock is None:
        from launchpad.v3.contract import load_lock
        lock = load_lock()
    return [github_ruleset_body(role, name=f"{RULESET_NAME}-{role}", refs=[branch],
                                extra_checks=list((extra_checks or {}).get(role) or []), lock=lock)
            for role, branch in branch_names.items()]
