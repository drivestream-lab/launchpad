"""The org's GitHub host (github.com, a `<name>.ghe.com`, an Enterprise Server) and the org policies that refuse a
token, each named with its fix."""
from __future__ import annotations

import httpx
import pytest

from launchpad.github_client import GitHubClient, GitHubError, api_urls, refusal
from launchpad.programme import remote_url


@pytest.mark.parametrize("host, rest, graphql", [
    ("github.com", "https://api.github.com", "https://api.github.com/graphql"),
    ("acme.ghe.com", "https://api.acme.ghe.com", "https://api.acme.ghe.com/graphql"),
    ("git.acme.test", "https://git.acme.test/api/v3", "https://git.acme.test/api/graphql"),
])
def test_each_host_has_its_api(host, rest, graphql) -> None:
    assert api_urls(host) == (rest, graphql)
    with GitHubClient("t", host=host) as gh:
        assert str(gh._rest.base_url).rstrip("/") == rest and gh._graphql_url == graphql


def test_git_remotes_follow_the_host(monkeypatch) -> None:
    monkeypatch.delenv("LAUNCHPAD_GIT_BASE", raising=False)
    assert remote_url("git.acme.test", "acme", "api") == "https://git.acme.test/acme/api.git"
    assert remote_url("github.com", "acme", "api") == "https://github.com/acme/api.git"


SSO = {"X-GitHub-SSO": "required; url=https://github.com/orgs/acme/sso?authorization_request=X"}


@pytest.mark.parametrize("headers, message, named", [
    (SSO, "Resource protected by organization SAML enforcement.", "SAML single sign-on — authorise the token for it "
                                                                   "(https://github.com/orgs/acme/sso?authorization_request=X)"),
    ({}, "Although you appear to have the correct authorization credentials, the `acme` organization has an IP allow "
         "list enabled, and your IP address is not permitted to access this resource.", "IP allow list"),
    ({}, "`acme` forbids access via a personal access token (classic). Please use a GitHub App, OAuth App, or a "
         "personal access token with fine-grained permissions.", "forbids classic tokens — use a fine-grained token"),
    ({}, "The `acme` organization forbids access via a fine-grained personal access tokens if the token's lifetime "
         "is greater than 90 days.", "caps the lifetime"),
    ({}, "Resource not accessible by personal access token", "Pending requests"),
])
def test_an_org_policy_refusal_is_named(headers, message, named) -> None:
    assert named in refusal(403, httpx.Headers(headers), f'{{"message": "{message}"}}')


def test_other_refusals_name_no_policy() -> None:
    assert refusal(403, httpx.Headers({}), '{"message": "Must have admin rights to Repository."}') == ""
    assert refusal(404, httpx.Headers(SSO), '{"message": "Not Found"}') == ""


def test_the_client_names_the_policy_in_its_error(monkeypatch) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, headers=SSO, json={"message": "Resource protected by organization SAML enforcement."})
    gh = GitHubClient("t", host="acme.ghe.com", dry_run=False)
    gh._rest = httpx.Client(base_url="https://api.acme.ghe.com", transport=httpx.MockTransport(respond))
    with pytest.raises(GitHubError) as got:
        gh.rest("GET", "/orgs/acme")
    assert got.value.status == 403 and "SAML single sign-on" in got.value.reason and "SAML" in str(got.value)
