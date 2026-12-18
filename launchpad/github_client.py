"""GitHub REST + GraphQL client with the org's setup token (a PAT)."""

from __future__ import annotations

import copy
import json
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx

_TRANSIENT_HTTP = frozenset({408, 429, 500, 502, 503, 504})
_TRANSIENT_EXC = (
    httpx.RemoteProtocolError,
    httpx.ReadTimeout,
    httpx.ConnectTimeout,
    httpx.ConnectError,
    httpx.WriteError,
)


GITHUB_COM = "github.com"


def api_urls(host: str) -> tuple[str, str]:
    """(REST base, GraphQL endpoint) of a GitHub host: github.com, a data-residency `<name>.ghe.com`, or a GitHub
    Enterprise Server."""
    if host == GITHUB_COM:
        return "https://api.github.com", "https://api.github.com/graphql"
    if host.endswith(".ghe.com"):
        return f"https://api.{host}", f"https://api.{host}/graphql"
    return f"https://{host}/api/v3", f"https://{host}/api/graphql"


# An org's policy refuses a token with a 403 whose message says which policy; each is named with its fix.
_REFUSALS = (
    ("ip allow list", "the org's IP allow list does not admit this machine's address — its owner adds the address, "
                      "or run from an allowed network"),
    ("personal access token (classic)", "the org forbids classic tokens — use a fine-grained token"),
    ("lifetime", "the org caps the lifetime of fine-grained tokens — create one that expires sooner"),
    ("resource not accessible by personal access token",
     "the token lacks this permission, or the org has not approved it yet — grant it on the token, or the org "
     "owner approves it (Settings → Personal access tokens → Pending requests)"),
)


def refusal(status: int, headers: Any, text: str) -> str:
    """Which org policy refused the call, with its fix; "" when no policy is named."""
    if status != 403:
        return ""
    sso = headers.get("X-GitHub-SSO", "")
    if sso:
        url = sso.partition("url=")[2].strip()
        return f"the org enforces SAML single sign-on — authorise the token for it{f' ({url})' if url else ''}"
    low = text.lower()
    return next((fix for needle, fix in _REFUSALS if needle in low), "")


class GitHubError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, body: str = "", reason: str = "") -> None:
        """`reason`: the org policy that refused the call, with its fix (see refusal)."""
        super().__init__(f"{message}: {reason}" if reason else message)
        self.status = status
        self.body = body
        self.reason = reason


def _api_retries() -> int:
    try:
        return max(1, int(os.environ.get("META_API_RETRIES", "3")))
    except ValueError:
        return 3


def _retry_delay_seconds(attempt: int) -> float:
    try:
        base = max(0.0, int(os.environ.get("META_API_DELAY_MS", "500")) / 1000.0)
    except ValueError:
        base = 0.5
    return base * (2**attempt)


_READS: dict[tuple[str, ...], Any] | None = None  # the per-run read cache, while cached_reads() is open


@contextmanager
def cached_reads() -> Iterator[None]:
    """Within the block, every client answers a repeated GET (and GraphQL query) from the first answer, its
    error included. For read-only runs (status), where the same team, ruleset or label is read by several
    checks."""
    global _READS
    outer = _READS
    _READS = {} if outer is None else outer
    try:
        yield
    finally:
        _READS = outer


def _cached(key: tuple[str, ...], read: Any) -> Any:
    if _READS is None:
        return read()
    if key not in _READS:
        try:
            _READS[key] = read()
        except GitHubError as exc:
            _READS[key] = exc
    got = _READS[key]
    if isinstance(got, GitHubError):
        raise got
    return copy.deepcopy(got)


class GitHubClient:
    def __init__(self, token: str, *, host: str = GITHUB_COM, dry_run: bool = True) -> None:
        """`token`: the org's setup token and `host` its GitHub (launchpad org add); launchpad reads no token from
        the environment."""
        self.token = token
        self.host = host
        self.dry_run = dry_run
        rest_url, self._graphql_url = api_urls(host)
        self._rest = httpx.Client(
            base_url=rest_url,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=60.0,
        )

    def close(self) -> None:
        self._rest.close()

    def __enter__(self) -> GitHubClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def whoami(self) -> str:
        return self.rest("GET", "/user")["login"]

    def _request(self, method: str, path: str, *, json_body: dict | None = None, params: dict | None = None,
                 headers: dict | None = None) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(_api_retries()):
            try:
                return self._rest.request(method, path, json=json_body, params=params, headers=headers)
            except _TRANSIENT_EXC as exc:
                last_exc = exc
                if attempt + 1 >= _api_retries():
                    break
                delay = _retry_delay_seconds(attempt)
                print(f"  [retry] {method} {path} — {exc!s}; wait {delay:.1f}s")
                time.sleep(delay)
        raise GitHubError(f"{method} {path} failed after retries", body=str(last_exc)) from last_exc

    def token_scopes(self) -> set[str] | None:
        """Classic token scopes from X-OAuth-Scopes; None for a fine-grained token (no header)."""
        r = self._request("GET", "/user")
        header = r.headers.get("X-OAuth-Scopes")
        if header is None:
            return None
        return {s.strip() for s in header.split(",") if s.strip()}

    def rest(
        self,
        method: str,
        path: str,
        *,
        json_body: dict | None = None,
        params: dict | None = None,
        headers: dict | None = None,
    ) -> Any:
        path = path if path.startswith("/") else f"/{path}"
        if self.dry_run and method != "GET":
            print(f"[dry-run] {method} {path}")
            return {}
        if method == "GET" and json_body is None:
            key = (str(self.token), path, json.dumps(params or {}, sort_keys=True), json.dumps(headers or {}, sort_keys=True))
            return _cached(key, lambda: self._rest_uncached(method, path, params=params, headers=headers))
        return self._rest_uncached(method, path, json_body=json_body, params=params, headers=headers)

    def _rest_uncached(self, method: str, path: str, *, json_body: dict | None = None, params: dict | None = None,
                       headers: dict | None = None) -> Any:
        last_error: GitHubError | None = None
        for attempt in range(_api_retries()):
            r = self._request(method, path, json_body=json_body, params=params, headers=headers)
            if r.status_code == 204:
                return {}
            if r.status_code in _TRANSIENT_HTTP and attempt + 1 < _api_retries():
                delay = _retry_delay_seconds(attempt)
                print(f"  [retry] {method} {path} — HTTP {r.status_code}; wait {delay:.1f}s")
                time.sleep(delay)
                continue
            if r.status_code >= 400:
                last_error = GitHubError(f"{method} {path} failed", r.status_code, r.text,
                                         refusal(r.status_code, r.headers, r.text))
                if attempt + 1 < _api_retries() and r.status_code in _TRANSIENT_HTTP:
                    time.sleep(_retry_delay_seconds(attempt))
                    continue
                raise last_error
            if not r.content:
                return {}
            return r.json()
        if last_error:
            raise last_error
        return {}

    def graphql(self, query: str, variables: dict | None = None) -> dict:
        if self.dry_run and self.token == "dry-run":
            return {}
        if self.dry_run and "mutation" in query.lower():
            print(f"[dry-run] GraphQL mutation")
            return {}
        if "mutation" not in query.lower():
            key = (str(self.token), "graphql", query, json.dumps(variables or {}, sort_keys=True))
            return _cached(key, lambda: self._graphql_uncached(query, variables))
        return self._graphql_uncached(query, variables)

    def _graphql_uncached(self, query: str, variables: dict | None) -> dict:
        last_error: GitHubError | None = None
        for attempt in range(_api_retries()):
            try:
                r = self._request(
                    "POST",
                    self._graphql_url,
                    json_body={"query": query, "variables": variables or {}},
                )
            except GitHubError:
                if attempt + 1 >= _api_retries():
                    raise
                time.sleep(_retry_delay_seconds(attempt))
                continue
            data = r.json()
            if r.status_code in _TRANSIENT_HTTP and attempt + 1 < _api_retries():
                delay = _retry_delay_seconds(attempt)
                print(f"  [retry] GraphQL — HTTP {r.status_code}; wait {delay:.1f}s")
                time.sleep(delay)
                continue
            if r.status_code >= 400 or data.get("errors"):
                last_error = GitHubError(
                    "GraphQL error",
                    r.status_code,
                    json.dumps(data.get("errors", data), indent=2),
                    refusal(r.status_code, r.headers, r.text),
                )
                if attempt + 1 < _api_retries():
                    time.sleep(_retry_delay_seconds(attempt))
                    continue
                raise last_error
            return data.get("data", {})
        if last_error:
            raise last_error
        return {}

    def org_ok(self, org: str) -> bool:
        if self.dry_run and self.token == "dry-run":
            return True
        try:
            self.rest("GET", f"/orgs/{org}")
            return True
        except GitHubError:
            return False
