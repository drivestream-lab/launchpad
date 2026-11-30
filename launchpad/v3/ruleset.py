"""Ruleset payload from recorded defaults (#95)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

RULESET_DEFAULTS = (
    Path(__file__).resolve().parent.parent / "templates" / "github" / "ruleset-defaults.yaml"
)
V2_LABELS = {"impact-map-lgtm", "spec-lgtm", "wave-accepted"}


def load_ruleset_defaults(path: Path | None = None) -> dict[str, Any]:
    raw = yaml.safe_load((path or RULESET_DEFAULTS).read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError("ruleset defaults must be a mapping")
    return raw


def ruleset_payload(profile: str, defaults: dict[str, Any] | None = None) -> dict[str, Any]:
    data = defaults or load_ruleset_defaults()
    if profile not in ("mandate", "github"):
        raise ValueError(f"unknown enforcement profile {profile!r}")
    checks = (data.get("required_status_checks") or {}).get(profile) or []
    approvals = (data.get("required_approvals") or {}).get(profile)
    return {
        "merge_method": data.get("merge_method"),
        "allowed_merge_methods": ["merge"],
        "bypass": list(data.get("bypass") or []),
        "required_pull_request": data.get("required_pull_request"),
        "dismiss_stale_reviews": data.get("dismiss_stale_reviews"),
        "block_force_push": data.get("block_force_push"),
        "block_deletion": data.get("block_deletion"),
        "require_up_to_date": data.get("require_up_to_date"),
        "enforcement": data.get("enforcement"),
        "required_approvals": approvals,
        "required_status_checks": list(checks),
        "require_code_owner_reviews": profile == "github",
        "profile": profile,
    }


RULESET_NAME = "sdd-governed"
MANDATE_GATE_CHECK = "mandate/gate-decision"


def require_mandate_check_app(profile: str, check_apps: dict[str, int] | None) -> None:
    """Fail closed: mandate required checks must name an App integration_id."""
    if profile != "mandate":
        return
    apps = check_apps or {}
    if MANDATE_GATE_CHECK not in apps:
        raise ValueError(
            "profile mandate requires status_check_apps"
            f"[{MANDATE_GATE_CHECK!r}] (GitHub App integration_id)"
        )

GITHUB_FREE_RULES_HINT = (
    "Private repos on GitHub Free cannot use classic branch protection or "
    "repository rulesets. Make the repo public, or upgrade the org to GitHub Team."
)


def merge_status_check_apps(
    body: dict[str, Any],
    existing: dict[str, Any],
) -> dict[str, Any]:
    """Copy integration_id from an existing ruleset onto matching contexts.

    Programme-supplied integration_id on the new body wins. Existing fills gaps
    so re-apply does not strip an App bind set in GitHub or governance.
    """
    existing_by_context: dict[str, int] = {}
    for rule in existing.get("rules") or []:
        if not isinstance(rule, dict) or rule.get("type") != "required_status_checks":
            continue
        for item in (rule.get("parameters") or {}).get("required_status_checks") or []:
            if not isinstance(item, dict):
                continue
            ctx = str(item.get("context") or "").strip()
            app_id = item.get("integration_id")
            if ctx and app_id is not None:
                existing_by_context[ctx] = int(app_id)
    for rule in body.get("rules") or []:
        if not isinstance(rule, dict) or rule.get("type") != "required_status_checks":
            continue
        params = rule.setdefault("parameters", {})
        merged_checks: list[dict[str, Any]] = []
        for item in params.get("required_status_checks") or []:
            if not isinstance(item, dict):
                continue
            check = dict(item)
            ctx = str(check.get("context") or "").strip()
            if check.get("integration_id") is None and ctx in existing_by_context:
                check["integration_id"] = existing_by_context[ctx]
            merged_checks.append(check)
        params["required_status_checks"] = merged_checks
    return body


def github_ruleset_body(
    profile: str,
    *,
    name: str = RULESET_NAME,
    check_apps: dict[str, int] | None = None,
) -> dict[str, Any]:
    payload = ruleset_payload(profile)
    pull_request: dict[str, Any] = {
        "required_approving_review_count": int(payload.get("required_approvals") or 0),
        "dismiss_stale_reviews_on_push": bool(payload.get("dismiss_stale_reviews")),
        "require_code_owner_review": bool(payload.get("require_code_owner_reviews")),
        "require_last_push_approval": False,
        "required_review_thread_resolution": False,
        "allowed_merge_methods": ["merge"],
    }
    rules: list[dict[str, Any]] = [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {"type": "pull_request", "parameters": pull_request},
    ]
    checks = [str(item) for item in (payload.get("required_status_checks") or []) if str(item)]
    apps = check_apps or {}
    if checks:
        required: list[dict[str, Any]] = []
        for ctx in checks:
            entry: dict[str, Any] = {"context": ctx}
            if ctx in apps:
                entry["integration_id"] = int(apps[ctx])
            required.append(entry)
        rules.append(
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": False,
                    "do_not_enforce_on_create": True,
                    "required_status_checks": required,
                },
            }
        )
    return {
        "name": name,
        "target": "branch",
        "enforcement": payload.get("enforcement") or "active",
        "bypass_actors": [],
        "conditions": {
            "ref_name": {
                "include": ["refs/heads/main", "refs/heads/develop"],
                "exclude": [],
            }
        },
        "rules": rules,
    }
