"""The pinned prayog-skills delivery contract, as launchpad reads it.

prayog-skills decides the delivery (roles, deciders, gates, artifacts, branch
model, code owners, rulesets, board, forge actions); launchpad only sets it
up. Launchpad therefore never names a role, decider, path or rule itself: it
reads them here.

Two sources, one shape (`delivery-contract.lock.json`):
- the pinned submodule's lock, once a repo carries `prayog-skills/` (from
  apply-harness on);
- the lock shipped inside launchpad — the `KEYS` launchpad reads, copied from
  the recorded pin by `scripts/sync_contract_lock.py` — for steps that run
  before any repo exists (the onboarding interview, init-client).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

SHIPPED_LOCK = Path(__file__).resolve().parent.parent / "contract" / "delivery-contract.lock.json"
LOCK_NAME = "delivery-contract.lock.json"
# The top-level lock keys launchpad reads — all of them, and only them. The shipped lock carries exactly these
# (scripts/sync_contract_lock.py), so a prayog-skills change launchpad does not read never changes launchpad.
KEYS = ("agents", "artifacts", "attestation_digest", "attributes", "autonomy", "board", "branches", "code_owners",
        "contract", "decider_source", "deciders", "forge_actions", "gate_lanes", "gates", "generated_workflows",
        "governance", "hold", "ids", "independence", "item_id", "kind_flows", "kind_graphs", "kinds", "labels",
        "lanes", "nodes", "policy_checks", "policy_json", "provenance", "receipts", "records", "repo_layout",
        "repo_roles", "rulesets", "task_gates", "teams", "wave_signoff")


class ContractError(ValueError):
    """The contract lock is missing or lacks what launchpad reads."""


def lock_path(submodule_root: Path | None = None) -> Path:
    """The pinned submodule's lock when present, else the shipped lock."""
    if submodule_root is not None and (submodule_root / LOCK_NAME).is_file():
        return submodule_root / LOCK_NAME
    return SHIPPED_LOCK


# set by apply-harness while it plans a pin move: every lock read sees the target commit's lock
_OVERRIDE: dict[str, Any] | None = None


def missing_keys(data: dict[str, Any]) -> list[str]:
    return [k for k in KEYS if k not in data]


def resolve_commit(url: str, ref: str) -> str:
    """The commit a ref names (a tag is peeled to its commit; a SHA is itself)."""
    import re
    import subprocess
    if re.fullmatch(r"[0-9a-f]{40}", ref):
        return ref
    out = subprocess.run(["git", "ls-remote", url, ref, f"{ref}^{{}}"], capture_output=True, text=True).stdout
    rows = [ln.split() for ln in out.splitlines() if ln.strip()]
    peeled = [r[0] for r in rows if r[1].endswith("^{}")]
    return peeled[0] if peeled else (rows[0][0] if rows else "")


def file_at_commit(org: str, repo: str, commit: str, path: str, submodule: Path | None = None) -> str | None:
    """A file's text at a commit of org/repo, read before anything changes.

    Reads it from GitHub when a token is set, else from the submodule's objects after a fetch (the working tree is
    left alone). None when the file is not there or it could not be read (offline, no token and no clone)."""
    import base64
    import os
    import subprocess
    raw = None
    if os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"):
        try:
            from launchpad.github_client import GitHubClient
            with GitHubClient(dry_run=False) as client:
                data = client.rest("GET", f"/repos/{org}/{repo}/contents/{path}", params={"ref": commit})
            raw = base64.b64decode((data or {}).get("content", "")).decode("utf-8") if data else None
        except Exception:  # noqa: BLE001 — 404 (no such file at that commit) or offline: try the clone
            raw = None
    if raw is None and submodule is not None and (submodule / ".git").exists():
        subprocess.run(["git", "-C", str(submodule), "fetch", "-q", "origin", commit], capture_output=True)
        shown = subprocess.run(["git", "-C", str(submodule), "show", f"{commit}:{path}"],
                               capture_output=True, text=True)
        raw = shown.stdout if shown.returncode == 0 else None
    return raw


def target_lock(org: str, repo: str, ref: str, submodule: Path | None = None) -> tuple[str, dict[str, Any] | None, str]:
    """(commit, lock, problem) for the prayog-skills a pin move would land on — read before anything changes.

    Reads the lock at that commit from GitHub (or from the submodule's objects after a fetch, which
    leaves the working tree alone). problem is "" when this launchpad can read it; lock is None when
    it could not be checked at all (offline, no token and no clone)."""
    url = f"https://github.com/{org}/{repo}"
    commit = resolve_commit(url, ref)
    if not commit:
        return "", None, f"{ref!r} is not a branch, tag or commit of {org}/{repo}"
    raw = file_at_commit(org, repo, commit, LOCK_NAME, submodule)
    if raw is None:
        return commit, None, ""
    try:
        data = json.loads(raw)
    except ValueError:
        return commit, None, f"the contract lock at {commit[:7]} is not valid JSON"
    gone = missing_keys(data)
    if gone:
        return commit, data, (f"prayog-skills at {commit[:7]} ({ref}) is older than this launchpad supports "
                              f"(its contract lock lacks {', '.join(gone)})")
    return commit, data, ""


def load_lock(submodule_root: Path | None = None) -> dict[str, Any]:
    if _OVERRIDE is not None:
        return _OVERRIDE
    path = lock_path(submodule_root)
    if not path.is_file():
        raise ContractError(f"contract lock not found: {path} — run launchpad apply-harness --apply so the pinned "
                            f"prayog-skills is present, or reinstall launchpad")
    data = json.loads(path.read_text(encoding="utf-8"))
    missing = [k for k in KEYS if k not in data]
    if missing:
        raise ContractError(
            f"{path} lacks {missing}: the pinned prayog-skills is older than this launchpad expects"
        )
    return data


def lock_sha256(path: Path | None = None) -> str:
    return hashlib.sha256((path or SHIPPED_LOCK).read_bytes()).hexdigest()


def deciders(lock: dict[str, Any]) -> list[str]:
    return list(lock["deciders"])


def contract_id(lock: dict[str, Any]) -> str:
    return str(lock["contract"])
