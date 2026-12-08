"""Branch rulesets from the pinned contract's rulesets: common rules + one per branch role (#95, #116, #125, #130, #140).

Each role's ruleset requires the contract's checks for the role plus the
programme's own required checks from governance, every one pinned to the App
that posts it (GitHub Actions, or the App governance `check_apps` names for a
programme check), so a hand-posted status never satisfies them. Bypass is empty unless governance declares `bypass:`; apply-rulesets
writes that list on every run, so a declared actor is never dropped.
"""

from __future__ import annotations

import re
from typing import Any


V2_LABELS = {"impact-map-lgtm", "spec-lgtm", "wave-accepted"}
RULESET_NAME = "sdd-governed"

GITHUB_FREE_RULES_HINT = (
    "Private repos on GitHub Free cannot use classic branch protection or "
    "repository rulesets. Make the repo public, or upgrade the org to GitHub Team."
)
# GitHub's built-in repository role ids for RepositoryRole bypass actors
REPOSITORY_ROLE_IDS = {"maintain": 2, "write": 4, "admin": 5}


class BypassError(ValueError):
    """A governance bypass entry GitHub repo rulesets cannot take, or whose actor does not resolve."""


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


def resolve_bypass(client: Any, org: str, bypass: list[dict[str, str]]) -> list[dict[str, Any]]:
    """GitHub bypass_actors for the governance bypass list (gov.bypass). GitHub repo rulesets take Team,
    RepositoryRole, Integration and OrganizationAdmin actors (the contract's bypass types); the governance
    schema refuses a single user before this runs."""
    out: list[dict[str, Any]] = []
    for entry in bypass:
        kind, actor, mode = entry["actor_type"], entry.get("actor") or "", entry["bypass_mode"]
        if kind == "OrganizationAdmin":
            actor_id: int | None = 1
        elif kind == "Team":
            actor_id = _id(client, f"/orgs/{org}/teams/{actor}", f"team {org}/{actor}",
                           f"declare it under teams: in governance-{org}.yaml and run launchpad init-client --meta --apply")
        elif kind == "Integration":
            actor_id = _id(client, f"/apps/{actor}", f"GitHub App {actor}",
                           f"install the App {actor} on {org}, or fix its slug under bypass: in governance-{org}.yaml")
        elif kind == "RepositoryRole":
            actor_id = REPOSITORY_ROLE_IDS.get(actor) or next(
                (int(r["id"]) for r in (client.rest("GET", f"/orgs/{org}/custom-repository-roles") or {})
                 .get("custom_roles") or [] if r.get("name") == actor), None)
            if actor_id is None:
                raise BypassError(f"bypass: repository role {actor} does not exist on {org} — name one of "
                                  f"{', '.join(REPOSITORY_ROLE_IDS)} or a custom role under bypass: in governance-{org}.yaml")
        else:
            raise BypassError(f"bypass: actor type {kind} is not supported — install the launchpad release that "
                              f"pairs with the pinned prayog-skills")
        out.append({"actor_id": actor_id, "actor_type": kind, "bypass_mode": mode})
    return out


def resolve_check_apps(client: Any, org: str, apps: dict[str, str]) -> dict[str, int]:
    """check → App id for the governance check_apps (gov.check_apps(repo)): the checks a GitHub App other than
    GitHub Actions posts. Raises BypassError with the fix when an App does not resolve."""
    return {check: _id(client, f"/apps/{slug}", f"GitHub App {slug} (check_apps.{check})",
                       f"install the App {slug} on {org}, or fix its slug under check_apps: in governance-{org}.yaml")
            for check, slug in apps.items()}


def _id(client: Any, path: str, what: str, fix: str) -> int:
    try:
        got = client.rest("GET", path) or {}
    except Exception as exc:  # noqa: BLE001 — 404 / no access: the actor cannot be resolved
        raise BypassError(f"bypass: {what} not found ({getattr(exc, 'status', exc)}) — {fix}") from exc
    if not got.get("id"):
        raise BypassError(f"bypass: {what} not found — {fix}")
    return int(got["id"])


def github_ruleset_body(
    role: str,
    *,
    name: str = RULESET_NAME,
    refs: list[str] | None = None,
    extra_checks: list[str] | None = None,
    bypass_actors: list[dict[str, Any]] | None = None,
    check_apps: dict[str, int] | None = None,
    lock: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One branch ruleset. Every required check is pinned: the contract's policy checks and the programme's own
    (the seeded `ci` job and any check a GitHub Actions workflow posts) to GitHub Actions, a programme check
    governance check_apps names (resolved: check → App id) to that App."""
    if lock is None:
        from launchpad.v3.contract import load_lock
        lock = load_lock()
    from launchpad.v3.policies import GITHUB_ACTIONS_APP_ID, generated_checks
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
    pinned = set(generated_checks(lock))
    checks = list(dict.fromkeys(str(c) for c in [*payload["required_status_checks"], *(extra_checks or [])] if str(c)))
    if checks:
        rules.append(
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": payload["require_up_to_date"],
                    "do_not_enforce_on_create": True,
                    "required_status_checks": [
                        {"context": ctx, "integration_id": GITHUB_ACTIONS_APP_ID if ctx in pinned
                         else (check_apps or {}).get(ctx, GITHUB_ACTIONS_APP_ID)}
                        for ctx in checks],
                },
            }
        )
    return {
        "name": name,
        "target": "branch",
        "enforcement": payload.get("enforcement") or "active",
        "bypass_actors": list(bypass_actors or []),
        "conditions": {"ref_name": {"include": [role_ref(r) for r in (refs or [])], "exclude": []}},
        "rules": rules,
    }


def github_rulesets(
    branch_names: dict[str, str],
    *,
    lock: dict[str, Any] | None = None,
    extra_checks: dict[str, list[str]] | None = None,
    bypass_actors: list[dict[str, Any]] | None = None,
    check_apps: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """One ruleset per contract branch role, on the programme's branch (or pattern) for it, with the role's
    contract checks, the programme's required checks for that role (governance required_checks) and the
    declared bypass actors (governance bypass, resolved)."""
    if lock is None:
        from launchpad.v3.contract import load_lock
        lock = load_lock()
    return [github_ruleset_body(role, name=f"{RULESET_NAME}-{role}", refs=[branch],
                                extra_checks=list((extra_checks or {}).get(role) or []),
                                bypass_actors=bypass_actors, check_apps=check_apps, lock=lock)
            for role, branch in branch_names.items()]


def ruleset_drift(live: dict[str, Any], want: dict[str, Any]) -> list[str]:
    """What a live ruleset lacks or adds against the generated one: refs, required checks (and their App
    pin), bypass actors, enforcement."""
    def checks(body: dict[str, Any]) -> dict[str, Any]:
        return {c["context"]: c.get("integration_id") for r in body.get("rules") or []
                if r.get("type") == "required_status_checks"
                for c in (r.get("parameters") or {}).get("required_status_checks") or []}

    def bypass(body: dict[str, Any]) -> set[tuple]:
        return {(a.get("actor_type"), a.get("actor_id"), a.get("bypass_mode")) for a in body.get("bypass_actors") or []}

    out = []
    have_refs = set(((live.get("conditions") or {}).get("ref_name") or {}).get("include") or [])
    want_refs = set(want["conditions"]["ref_name"]["include"])
    if have_refs != want_refs:
        out.append(f"targets {', '.join(sorted(have_refs)) or 'nothing'}, not {', '.join(sorted(want_refs))}")
    have, need = checks(live), checks(want)
    gone = [c for c in need if c not in have]
    if gone:
        out.append(f"does not require {', '.join(gone)}")
    unpinned = [c for c, app in need.items() if app and c in have and have[c] != app]
    if unpinned:
        from launchpad.v3.policies import GITHUB_ACTIONS_APP_ID
        apps = {need[c] for c in unpinned}
        to = "GitHub Actions" if apps == {GITHUB_ACTIONS_APP_ID} else "the App that posts it"
        out.append(f"does not pin {', '.join(unpinned)} to {to}")
    extra = bypass(live) - bypass(want)
    if extra:
        out.append("has undeclared bypass actors: " + ", ".join(f"{t} {i} ({m})" for t, i, m in sorted(extra, key=str)))
    missing = bypass(want) - bypass(live)
    if missing:
        out.append("lacks declared bypass actors: " + ", ".join(f"{t} {i}" for t, i, _ in sorted(missing, key=str)))
    if live.get("enforcement") != want.get("enforcement"):
        out.append(f"enforcement is {live.get('enforcement')}, not {want.get('enforcement')}")
    return out
