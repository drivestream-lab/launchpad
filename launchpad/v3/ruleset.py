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
        "workflows_codeowner": data.get("workflows_codeowner"),
        "required_approvals": approvals,
        "required_status_checks": list(checks),
        "require_code_owner_reviews": profile == "github",
        "profile": profile,
    }


RULESET_NAME = "sdd-governed"

GITHUB_FREE_RULES_HINT = (
    "Private repos on GitHub Free cannot use classic branch protection or "
    "repository rulesets. Make the repo public, or upgrade the org to GitHub Team."
)


def github_ruleset_body(profile: str, *, name: str = RULESET_NAME) -> dict[str, Any]:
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
    if checks:
        rules.append(
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": False,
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
        "conditions": {
            "ref_name": {
                "include": ["refs/heads/main", "refs/heads/develop"],
                "exclude": [],
            }
        },
        "rules": rules,
    }
