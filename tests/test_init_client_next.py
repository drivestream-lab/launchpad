"""init-client names the next command on a refusal and on a re-run (launchpad#172 LP-9, LP-10)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from launchpad.commands import init_client

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "tenant-meta" / "config"


@pytest.fixture
def cdir(tmp_path: Path, monkeypatch) -> Path:
    cdir = tmp_path / "example-meta" / "config"
    shutil.copytree(EXAMPLE, cdir)
    monkeypatch.setenv("LAUNCHPAD_CLIENT", "example")
    monkeypatch.setattr(init_client, "resolve_programme_workspace", lambda **kw: tmp_path)
    return cdir


class _Client:
    scopes: set[str] | None = {"repo", "workflow"}

    def __init__(self, *a, **kw) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a) -> None:
        pass

    def token_scopes(self):
        return self.scopes

    def rest(self, method, path, **kw):
        return {"plan": {"name": "team"}}


def test_a_missing_scope_refusal_ends_with_next_and_names_the_env_file(cdir, monkeypatch, capsys) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr("launchpad.github_client.GitHubClient", _Client)
    assert init_client.run_init_client(meta=True, apply=True, dry_run=False, config_dir=cdir) == 1
    out = capsys.readouterr()
    assert "lacks scope(s) admin:org, project" in out.err and "gh auth refresh" not in out.err
    assert "env.d/example.env" in out.err
    assert "NEXT" in out.out and "init-client --meta --apply" in " ".join(out.out.replace("║", " ").split())


class _Forge:
    def __init__(self, *a, **kw) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a) -> None:
        pass

    def __getattr__(self, name):
        return lambda *a, **kw: ""


def test_a_re_run_after_the_harness_is_applied_points_at_status(cdir, monkeypatch, capsys) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "t")

    class _FineGrained(_Client):
        scopes = None  # a fine-grained token: no scope header

    monkeypatch.setattr("launchpad.github_client.GitHubClient", _FineGrained)
    monkeypatch.setattr("launchpad.forge.providers.github.GitHubForgeProvider", _Forge)
    monkeypatch.setattr(init_client, "_setup_local_repo", lambda *a, **kw: True)
    monkeypatch.setattr(init_client, "_checkout", lambda *a, **kw: None)
    monkeypatch.setattr(init_client, "_patch_clients_yaml", lambda *a, **kw: None)
    gov = cdir / "governance-example-org.yaml"
    gov.write_text(gov.read_text(encoding="utf-8").replace("enabled: true", "enabled: false"), encoding="utf-8")
    meta = cdir.parent
    assert init_client.run_init_client(meta=True, apply=True, dry_run=False, config_dir=cdir) == 0
    first = " ".join(capsys.readouterr().out.replace("║", " ").split())
    assert "apply-harness --meta --apply" in first  # Day 1: the harness comes next
    (meta / ".github" / "prayog").mkdir(parents=True)
    (meta / ".github" / "prayog" / "policy.json").write_text("{}", encoding="utf-8")
    assert init_client.run_init_client(meta=True, apply=True, dry_run=False, config_dir=cdir) == 0
    again = " ".join(capsys.readouterr().out.replace("║", " ").split())
    assert "status --meta" in again and "apply-harness" not in again
