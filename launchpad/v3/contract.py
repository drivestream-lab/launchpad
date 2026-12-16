"""The pinned prayog-skills delivery contract, as launchpad reads it.

prayog-skills decides the delivery (roles, deciders, gates, artifacts, branch
model, code owners, rulesets, board, forge actions); launchpad only sets it
up. Launchpad therefore never names a role, decider, path or rule itself: it
reads them here, from the harness version the programme pins — never from a
copy of its own:
- the repo's `prayog-skills/` submodule, once apply-harness has mounted it;
- otherwise the lock at the programme's pinned ref (`skills[].ref` in
  harness-<org>.yaml, or the ref the interview just chose), read from GitHub
  and cached per commit.

Launchpad and prayog-skills are tied by the contract, not by a release:
launchpad sets up the contracts in SUPPORTED_CONTRACTS, at a lock schema in
LOCK_SCHEMAS, and refuses anything else with the reason.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

LOCK_NAME = "delivery-contract.lock.json"
# What this launchpad can set up. A lock with no lock_schema predates it (prayog v3.0.0-rc.9) and is schema 1.
SUPPORTED_CONTRACTS = ("sdd-delivery/v3",)
LOCK_SCHEMAS = (1, 1)
# The top-level lock keys launchpad reads — all of them, and only them.
KEYS = ("agents", "artifacts", "attestation_digest", "attributes", "autonomy", "board", "branches", "code_owners",
        "contract", "decider_source", "deciders", "evaluator", "forge_actions", "gate_lanes", "gates", "generated_workflows",
        "governance", "hold", "ids", "independence", "item_id", "kind_flows", "kind_graphs", "kinds", "labels",
        "lanes", "nodes", "policy_checks", "policy_json", "provenance", "receipts", "records", "repo_layout",
        "repo_roles", "rulesets", "task_gates", "teams", "wave_signoff")
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "launchpad" / "locks"


class ContractError(ValueError):
    """The contract lock is missing or lacks what launchpad reads."""


# set by apply-harness while it plans a pin move: every lock read sees the target commit's lock
_OVERRIDE: dict[str, Any] | None = None
# the programme whose pin load_lock() reads when no submodule is given: a config dir (CLI) or a chosen ref
_PROGRAMME: dict[str, Any] = {"config_dir": None, "ref": None}
_PROGRAMME_LOCK: dict[str, Any] | None = None


def missing_keys(data: dict[str, Any]) -> list[str]:
    return [k for k in KEYS if k not in data]


def compatibility_problem(data: dict[str, Any]) -> str:
    """Why this launchpad cannot set up a lock ("" when it can): its contract, its lock schema, its keys."""
    contract = str(data.get("contract") or "")
    if contract not in SUPPORTED_CONTRACTS:
        return (f"its contract is {contract or 'unnamed'}; this launchpad sets up {', '.join(SUPPORTED_CONTRACTS)} — "
                f"install a launchpad release that supports {contract or 'it'}")
    schema = data.get("lock_schema", 1)
    lo, hi = LOCK_SCHEMAS
    if not isinstance(schema, int) or not lo <= schema <= hi:
        return (f"its lock schema is {schema!r}; this launchpad reads schemas {lo}–{hi} — "
                + ("install a newer launchpad release" if isinstance(schema, int) and schema > hi
                   else "pin a newer prayog-skills release"))
    gone = missing_keys(data)
    if gone:
        return f"its contract lock lacks {', '.join(gone)} — pin a newer prayog-skills release"
    return ""


def github_get(path: str, params: dict[str, Any] | None = None) -> Any:
    """A GitHub REST read: with the token when one is set, else anonymous (prayog-skills is public). None on 404;
    ContractError naming the fix when GitHub cannot be read (offline, or the anonymous rate limit)."""
    import httpx
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    headers = {"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {token}"} if token else {})}
    try:
        r = httpx.get(f"https://api.github.com{path}", params=params, headers=headers, timeout=10.0)
    except httpx.HTTPError as exc:
        raise ContractError(f"could not reach GitHub to read prayog-skills ({exc}) — check the network") from exc
    if r.status_code == 404:
        return None
    if r.status_code in (403, 429):
        raise ContractError("GitHub refused the read of prayog-skills (rate limit"
                            + (")" if token else " for anonymous reads)")
                            + (" — wait and retry" if token else
                               " — set GITHUB_TOKEN (the programme's env file sets it), then retry"))
    r.raise_for_status()
    return r.json()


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


def read_at_commit(org: str, repo: str, commit: str, path: str, submodule: Path | None = None) -> tuple[str | None, bool]:
    """(text, absent) — a file at a commit of org/repo, read before anything changes.

    From the submodule's objects when it has the commit (after a fetch; the working tree is left alone), else
    from GitHub. absent is True when GitHub says the file is not at that commit; text None with absent False
    means it could not be read (offline, rate-limited, no clone)."""
    import base64
    import subprocess
    if submodule is not None and (submodule / ".git").exists():
        subprocess.run(["git", "-C", str(submodule), "fetch", "-q", "origin", commit], capture_output=True)
        shown = subprocess.run(["git", "-C", str(submodule), "show", f"{commit}:{path}"],
                               capture_output=True, text=True)
        if shown.returncode == 0:
            return shown.stdout, False
    try:
        data = github_get(f"/repos/{org}/{repo}/contents/{path}", params={"ref": commit})
    except ContractError:
        return None, False
    if not isinstance(data, dict):
        return None, True
    return base64.b64decode(data.get("content", "")).decode("utf-8"), False


def file_at_commit(org: str, repo: str, commit: str, path: str, submodule: Path | None = None) -> str | None:
    """A file's text at a commit of org/repo; None when it is not there or could not be read."""
    return read_at_commit(org, repo, commit, path, submodule)[0]


def target_lock(org: str, repo: str, ref: str, submodule: Path | None = None) -> tuple[str, dict[str, Any] | None, str]:
    """(commit, lock, problem) for the prayog-skills a pin lands on — read before anything changes.

    problem is "" when this launchpad can set it up; lock is None when it could not be read at all (offline)."""
    url = f"https://github.com/{org}/{repo}"
    commit = resolve_commit(url, ref)
    if not commit:
        return "", None, f"{ref!r} is not a branch, tag or commit of {org}/{repo}"
    cached = CACHE_DIR / f"{commit}.json"
    raw, absent = ((cached.read_text(encoding="utf-8"), False) if cached.is_file()
                   else read_at_commit(org, repo, commit, LOCK_NAME, submodule))
    if absent:
        return commit, None, (f"prayog-skills {ref} ({commit[:7]}) has no contract lock: it predates "
                              f"{', '.join(SUPPORTED_CONTRACTS)} — pin a prayog-skills release that ships one")
    if raw is None:
        return commit, None, ""
    try:
        data = json.loads(raw)
    except ValueError:
        return commit, None, f"the contract lock at {commit[:7]} is not valid JSON"
    if not cached.is_file():  # a commit's lock never changes: keep it for the next read
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cached.write_text(raw, encoding="utf-8")
    problem = compatibility_problem(data)
    return commit, data, (f"prayog-skills {ref} ({commit[:7]}): {problem}" if problem else "")


def lock_at_ref(org: str, repo: str, ref: str, submodule: Path | None = None) -> dict[str, Any]:
    """The lock at a ref this launchpad can set up; ContractError with the reason otherwise."""
    commit, data, problem = target_lock(org, repo, ref, submodule)
    if problem:
        raise ContractError(problem)
    if data is None:
        raise ContractError(f"could not read the contract lock of {org}/{repo}@{ref} — check the network, "
                            f"or run launchpad apply-harness --apply so the pinned prayog-skills is mounted")
    return data


def use_config_dir(config_dir: Path | None) -> None:
    """The programme whose pinned prayog-skills load_lock() reads (the CLI sets it from --client / --config-dir)."""
    global _PROGRAMME_LOCK
    _PROGRAMME.update(config_dir=config_dir, ref=None)
    _PROGRAMME_LOCK = None


def use_ref(org: str, repo: str, ref: str) -> dict[str, Any]:
    """Read every later lock from this ref (the interview, once the programme chose it). Returns the lock."""
    global _PROGRAMME_LOCK
    _PROGRAMME_LOCK = lock_at_ref(org, repo, ref)
    _PROGRAMME.update(config_dir=None, ref=(org, repo, ref))
    return _PROGRAMME_LOCK


def programme_pin(config_dir: Path) -> tuple[str, str, str, Path | None]:
    """(org, repo, ref, mounted submodule) of the prayog-skills the programme's harness config pins."""
    import yaml
    from launchpad.v3.pin import PRAYOG_ORG, PRAYOG_REPO
    for path in sorted(config_dir.glob("harness-*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for profile in (raw.get("profiles") or {}).values():
            for sk in (profile or {}).get("skills") or []:
                name = str(sk.get("repo") or "")
                if name.split("/")[-1] == PRAYOG_REPO and str(sk.get("ref") or "").strip():
                    org = name.split("/")[0] if "/" in name else PRAYOG_ORG
                    sub = config_dir.parent / PRAYOG_REPO
                    return org, PRAYOG_REPO, str(sk["ref"]).strip(), (sub if sub.is_dir() else None)
    raise ContractError(f"no prayog-skills ref in {config_dir}/harness-*.yaml — set skills[].ref to the "
                        f"prayog-skills release the programme uses (launchpad onboard interview offers one)")


def _programme_lock() -> dict[str, Any]:
    global _PROGRAMME_LOCK
    if _PROGRAMME_LOCK is None:
        config_dir = _PROGRAMME["config_dir"]
        if config_dir is None:
            raise ContractError("no programme chosen: pass --client <id> (or --config-dir), or run "
                                "launchpad onboard interview to choose the prayog-skills release")
        org, repo, ref, sub = programme_pin(Path(config_dir))
        _PROGRAMME_LOCK = lock_at_ref(org, repo, ref, sub)
    return _PROGRAMME_LOCK


def load_lock(submodule_root: Path | None = None) -> dict[str, Any]:
    """The contract lock: apply-harness's planned target, else the repo's mounted prayog-skills, else the
    programme's pinned ref."""
    if _OVERRIDE is not None:
        return _OVERRIDE
    if submodule_root is not None and (submodule_root / LOCK_NAME).is_file():
        path = submodule_root / LOCK_NAME
        data = json.loads(path.read_text(encoding="utf-8"))
        problem = compatibility_problem(data)
        if problem:
            raise ContractError(f"{path}: {problem}")
        return data
    return _programme_lock()


def deciders(lock: dict[str, Any]) -> list[str]:
    return list(lock["deciders"])


def contract_id(lock: dict[str, Any]) -> str:
    return str(lock["contract"])
