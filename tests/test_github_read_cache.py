"""status reads each GitHub resource once per run (launchpad#154 L7)."""

from __future__ import annotations

import httpx
import pytest

from launchpad.github_client import GitHubClient, GitHubError, cached_reads


def _client(monkeypatch, calls: list) -> GitHubClient:
    def request(self, method, path, **kw):
        calls.append((method, path, kw.get("params")))
        if path.endswith("/missing"):
            return httpx.Response(404, json={"message": "Not Found"})
        return httpx.Response(200, json={"path": path, "n": len(calls)})

    monkeypatch.setattr(GitHubClient, "_request", request)
    return GitHubClient("t", dry_run=False)


def test_repeated_reads_hit_github_once_inside_cached_reads(monkeypatch) -> None:
    calls: list = []
    a, b = _client(monkeypatch, calls), GitHubClient("t", dry_run=False)
    with cached_reads():
        first = a.rest("GET", "/orgs/acme/teams/ops/members", params={"per_page": 100})
        first["n"] = "mutated by a caller"
        assert b.rest("GET", "/orgs/acme/teams/ops/members", params={"per_page": 100})["n"] == 1
        for _ in range(2):
            with pytest.raises(GitHubError):
                a.rest("GET", "/repos/acme/shop/missing")
        a.rest("GET", "/orgs/acme/teams/ops/members", params={"per_page": 1})
        a.rest("POST", "/repos/acme/shop/issues", json_body={})
        a.rest("POST", "/repos/acme/shop/issues", json_body={})
    assert [c[1] for c in calls].count("/orgs/acme/teams/ops/members") == 2  # two different params
    assert [c[1] for c in calls].count("/repos/acme/shop/missing") == 1
    assert [c[1] for c in calls].count("/repos/acme/shop/issues") == 2  # writes are never cached
    a.rest("GET", "/orgs/acme/teams/ops/members", params={"per_page": 100})
    assert [c[1] for c in calls].count("/orgs/acme/teams/ops/members") == 3  # outside the block: no cache


def test_status_runs_inside_cached_reads_and_reads_labels_once() -> None:
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "launchpad" / "commands" / "status.py").read_text(encoding="utf-8")
    assert "cached_reads()" in src and "get_label(" not in src
