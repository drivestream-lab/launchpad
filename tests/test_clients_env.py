"""The org's setup token in env.d/<org>.env: read as written, never from the environment."""

from __future__ import annotations

import pytest

from launchpad import clients


@pytest.fixture
def env_d(tmp_path, monkeypatch):
    monkeypatch.setattr(clients, "ENV_D_DIR", tmp_path / "env.d")
    return tmp_path / "env.d"


def test_the_token_is_read_from_the_orgs_file_with_or_without_export(env_d, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "github_pat_STALE_SHELL")
    env_d.mkdir()
    (env_d / "acme.env").write_text("# a comment\nexport GITHUB_TOKEN='github_pat_ACME'\n")
    assert clients.org_token("acme") == "github_pat_ACME"


def test_an_exported_token_is_never_used(env_d, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "github_pat_STALE_SHELL")
    with pytest.raises(clients.ClientRegistryError, match="no setup token for the org acme .* launchpad org add acme"):
        clients.org_token("acme")


def test_the_written_token_is_private(env_d) -> None:
    path = clients.write_org_token("acme", "github_pat_X")
    assert oct(path.stat().st_mode)[-3:] == "600" and clients.org_token("acme") == "github_pat_X"
