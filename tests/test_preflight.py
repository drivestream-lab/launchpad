"""Preflight: token scopes and visibility vs plan (gate F27, F28)."""

from __future__ import annotations

from launchpad.preflight import token_scope_problems, visibility_problems


class Fake:
    def __init__(self, scopes, plan="free"):
        self.scopes, self.plan = scopes, plan

    def token_scopes(self):
        return self.scopes

    def rest(self, method, path, **kw):
        return {"plan": {"name": self.plan}}


def test_missing_scopes_are_named_with_the_fix() -> None:
    probs = token_scope_problems(Fake({"repo", "workflow", "read:org"}))
    assert probs and "admin:org" in probs[0] and "project" in probs[0]
    assert "gh auth refresh" not in probs[0] and "env.d/<client>.env" in probs[0]  # launchpad reads the env file
    named = token_scope_problems(Fake({"repo"}), env_file="/home/x/.config/launchpad/env.d/shop.env")
    assert "as GITHUB_TOKEN in /home/x/.config/launchpad/env.d/shop.env" in named[0]
    assert token_scope_problems(Fake({"repo", "workflow", "admin:org", "project"})) == []
    assert token_scope_problems(Fake(None)) == []  # fine-grained token: no scope header


def test_private_repos_on_free_are_refused() -> None:
    probs = visibility_problems(Fake(set()), "org", {"a-meta": "private", "a-web": "public"})
    assert probs and "a-meta" in probs[0] and "a-web" not in probs[0]
    assert visibility_problems(Fake(set(), plan="team"), "org", {"a-meta": "private"}) == []
    assert visibility_problems(Fake(set()), "org", {"a-meta": "public"}) == []
