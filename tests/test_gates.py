from __future__ import annotations

from typing import Any

import pytest

from launchpad.github_client import GitHubError
from launchpad.github_ops import ensure_label, ensure_ruleset, team_repo_permission


class FakeClient:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str, dict | None]] = []

    def rest(self, method: str, path: str, *, json_body: dict | None = None, headers: dict | None = None,
             params: dict | None = None):
        self.calls.append((method, path, json_body))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def test_ensure_label_creates_missing_label() -> None:
    client = FakeClient([GitHubError("missing", status=404), {}])
    ensure_label(
        client,  # type: ignore[arg-type]
        "org",
        "repo",
        "impact-map-pending",
        color="bfd4f2",
        description="prd-impact-acceptance awaiting PE review",
    )
    assert client.calls[-1] == (
        "POST",
        "/repos/org/repo/labels",
        {
            "name": "impact-map-pending",
            "color": "BFD4F2",
            "description": "prd-impact-acceptance awaiting PE review",
        },
    )


def test_ensure_label_is_idempotent() -> None:
    client = FakeClient(
        [{"color": "bfd4f2", "description": "prd-impact-acceptance awaiting PE review"}]
    )
    ensure_label(
        client,  # type: ignore[arg-type]
        "org",
        "repo",
        "impact-map-pending",
        color="BFD4F2",
        description="prd-impact-acceptance awaiting PE review",
    )
    assert len(client.calls) == 1


def test_ensure_label_updates_drift() -> None:
    client = FakeClient([{"color": "ffffff", "description": "old"}, {}])
    ensure_label(
        client,  # type: ignore[arg-type]
        "org",
        "repo",
        "impact-map-pending",
        color="BFD4F2",
        description="prd-impact-acceptance awaiting PE review",
    )
    assert client.calls[-1][0] == "PATCH"


def test_ensure_ruleset_fails_when_get_existing_fails() -> None:
    body = {"name": "sdd-governed", "rules": []}
    client = FakeClient(
        [
            [{"id": 9, "name": "sdd-governed"}],
            GitHubError("read failed", status=500),
        ]
    )
    with pytest.raises(GitHubError, match="read failed"):
        ensure_ruleset(
            client,  # type: ignore[arg-type]
            "org",
            "repo",
            body,
        )
    assert not any(method == "PUT" for method, _path, _body in client.calls)


def test_team_repo_permission_reads_the_team_repo_listing() -> None:
    # GitHub's single-repo endpoint answers 204 with no body; the listing carries role_name (FG-09)
    client = FakeClient([[{"name": "other", "role_name": "read"},
                          {"name": "repo", "role_name": "write", "permissions": {"push": True, "pull": True}}]])
    assert team_repo_permission(client, "org", "repo", "pe-team") == "write"  # type: ignore[arg-type]
    client = FakeClient([[{"name": "repo", "permissions": {"pull": True}}]])
    assert team_repo_permission(client, "org", "repo", "pe-team") == "read"  # type: ignore[arg-type]
    client = FakeClient([[{"name": "other", "role_name": "write"}]])
    assert team_repo_permission(client, "org", "repo", "pe-team") is None  # type: ignore[arg-type]
