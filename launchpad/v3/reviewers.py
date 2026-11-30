"""REVIEWERS file: parse, reject catch-all blocking, generate CODEOWNERS (#41, #97)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

ENTRY_RE = re.compile(
    r"^(?P<path>\S+)\s+(?P<owner>@\S+)\s+(?P<mode>blocking|advisory)"
    r"(?:\s+threshold=(?P<threshold>\d+))?\s*$"
)

CODEOWNERS_HEADER = (
    "# Generated from REVIEWERS blocking entries.\n"
    "# Thresholds and advisory entries are Mandate-only; GitHub enforces "
    "blocking paths only.\n"
    "# Both files are read from the base branch (develop).\n"
)


class ReviewersError(ValueError):
    """REVIEWERS file is invalid for v3."""


@dataclass(frozen=True)
class ReviewerEntry:
    path: str
    owner: str
    mode: str
    threshold: int | None = None


def parse_reviewers(text: str) -> list[ReviewerEntry]:
    entries: list[ReviewerEntry] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = ENTRY_RE.fullmatch(line)
        if not match:
            raise ReviewersError(f"invalid REVIEWERS line: {raw_line!r}")
        path = match.group("path")
        mode = match.group("mode")
        if path == "*" and mode == "blocking":
            raise ReviewersError(
                "catch-all blocking is rejected: '* @… blocking' is not allowed"
            )
        threshold_raw = match.group("threshold")
        threshold = int(threshold_raw) if threshold_raw else None
        entries.append(
            ReviewerEntry(
                path=path,
                owner=match.group("owner"),
                mode=mode,
                threshold=threshold,
            )
        )
    return entries


PORTABLE_OWNER_TO_ROLE = {
    "product-manager": "intent-decider",
    "tech-lead": "design-decider",
    "platform-engineer": "release-decider",
    "sre": "housekeeping-decider",
}


def bind_reviewers(
    text: str,
    *,
    org: str,
    delivery_roles: dict[str, str],
    known_teams: set[str] | None = None,
) -> str:
    """Replace portable @role owners with @{org}/{governance-team}."""
    if not delivery_roles:
        raise ReviewersError(
            "delivery_roles is required to bind REVIEWERS on a v3 repo"
        )
    org_slug = org.strip()
    if not org_slug:
        raise ReviewersError("org is required to bind REVIEWERS to GitHub teams")
    lines: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            lines.append(raw_line)
            continue
        match = ENTRY_RE.fullmatch(stripped)
        if not match:
            raise ReviewersError(f"invalid REVIEWERS line: {raw_line!r}")
        owner = match.group("owner")
        portable = owner.lstrip("@").split("/")[-1]
        role = PORTABLE_OWNER_TO_ROLE.get(portable)
        if role is None:
            lines.append(raw_line)
            continue
        team = str(delivery_roles.get(role) or "").strip()
        if not team:
            raise ReviewersError(
                f"delivery_roles has no team for {role} (from REVIEWERS owner {owner})"
            )
        if known_teams is not None and team not in known_teams:
            raise ReviewersError(
                f"REVIEWERS team {team!r} is not declared in governance.teams"
            )
        rebuilt = (
            f"{match.group('path')} @{org_slug}/{team} {match.group('mode')}"
        )
        if match.group("threshold"):
            rebuilt += f" threshold={match.group('threshold')}"
        lines.append(rebuilt)
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def generate_codeowners(entries: list[ReviewerEntry]) -> str:
    blocking = [item for item in entries if item.mode == "blocking"]
    lines = [CODEOWNERS_HEADER.rstrip(), ""]
    for item in blocking:
        lines.append(f"{item.path} {item.owner}")
    return "\n".join(lines).rstrip() + "\n"


def load_reviewers(path: Path) -> list[ReviewerEntry]:
    return parse_reviewers(path.read_text(encoding="utf-8"))
