"""The prayog-skills a programme pins: offered by channel from prayog's releases, never carried by launchpad.

Launchpad sets up whichever harness version the programme chooses. It records no prayog version of its own:
the interview offers the newest prayog release on the programme's channel whose contract this launchpad can
set up (contract.SUPPORTED_CONTRACTS), and writes that tag into harness-<org>.yaml. The pin moves only
through a harness change, never on its own.
"""

from __future__ import annotations

import re
from typing import Any

PRAYOG_ORG = "drivestream-lab"
PRAYOG_REPO = "prayog-skills"

_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
_RELEASE_RE = re.compile(r"^v\d+\.\d+\.\d+$")
_TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)(?:-rc\.(\d+)(?:\.(\d+))?)?$")

# The programme's channel (harness-<org>.yaml `channel:`): stable programmes pin release tags only;
# pre-release programmes opt into rc tags and branches (work in progress).
CHANNELS = ("stable", "pre-release")
DEFAULT_CHANNEL = "stable"


def is_release(ref: str) -> bool:
    """True for a stable release tag (vX.Y.Z); an rc tag or a branch is pre-release work."""
    return bool(_RELEASE_RE.fullmatch((ref or "").strip()))


def is_commit(ref: str) -> bool:
    return bool(_SHA_RE.fullmatch((ref or "").strip()))


def tag_order(tag: str) -> tuple[int, ...] | None:
    """A sortable key for vX.Y.Z, vX.Y.Z-rc.N and vX.Y.Z-rc.N.M (a release sorts after its rcs); None otherwise."""
    m = _TAG_RE.fullmatch((tag or "").strip())
    if not m:
        return None
    x, y, z, rc, sub = m.groups()
    return (int(x), int(y), int(z), 0 if rc is not None else 1, int(rc or 0), int(sub or 0))


def _releases(org: str, repo: str) -> list[dict[str, Any]]:
    """prayog's published releases (drafts excluded), read anonymously from the public repo."""
    from launchpad.v3.contract import github_get
    rows = github_get(f"/repos/{org}/{repo}/releases", params={"per_page": 100}) or []
    return [r for r in rows if isinstance(r, dict) and not r.get("draft")]


def channel_tags(channel: str, org: str = PRAYOG_ORG, repo: str = PRAYOG_REPO) -> list[str]:
    """Release tags on a channel, newest first: stable takes vX.Y.Z only; pre-release takes rc tags as well."""
    tags = [str(r.get("tag_name") or "") for r in _releases(org, repo)]
    keep = [t for t in tags if tag_order(t) is not None and (channel == "pre-release" or is_release(t))]
    return sorted(keep, key=tag_order, reverse=True)


def channel_pin(channel: str, org: str = PRAYOG_ORG, repo: str = PRAYOG_REPO) -> tuple[str, str]:
    """(tag, why-not) — the newest release on the channel whose contract this launchpad sets up.

    tag is "" when there is none; why-not then says what was found, for the interview to show."""
    from launchpad.v3.contract import ContractError, lock_at_ref
    newest_unsupported = ""
    for tag in channel_tags(channel, org, repo):
        try:
            lock_at_ref(org, repo, tag)
        except ContractError as exc:
            newest_unsupported = newest_unsupported or f"{tag}: {exc}"
            continue
        return tag, ""
    return "", (f"no {channel} prayog-skills release has a contract this launchpad sets up"
                + (f" (newest: {newest_unsupported})" if newest_unsupported else ""))


def render_v3_harness_pin(*, profile: str, role: str, ref: str, contract: str) -> str:
    return (
        f"profile: {profile}\n"
        f"delivery_contract: {contract}\n"
        f"role: {role}\n"
        "agent_skills:\n"
        f"  repo: {PRAYOG_ORG}/{PRAYOG_REPO}\n"
        f"  ref: {ref}\n"
    )
