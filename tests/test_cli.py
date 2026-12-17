"""The commands: a dry run changes nothing, status exits 1 on drift, and every refusal is one `FAIL  where: problem — fix` line."""
from __future__ import annotations

import pytest

from conftest import ORG
from launchpad import cli


@pytest.fixture
def run(world, monkeypatch, capsys):
    monkeypatch.setattr(cli, "GitHubClient", lambda dry_run=True: world.gh)

    def go(*argv: str) -> tuple[int, str, str]:
        rc = cli.main(["--meta", str(world.meta), *argv])
        out = capsys.readouterr()
        return rc, out.out, out.err
    return go


def test_a_dry_run_changes_nothing(run, world) -> None:
    rc, out, _ = run("add-repo", "example-api")
    assert rc == 0 and "would change: repo example-org/example-api: missing (create)" in out
    assert "example-api" not in world.gh.repos


def test_status_exits_one_on_drift_and_zero_in_step(run) -> None:
    rc, out, _ = run("status", "--repo", "example-api")
    assert rc == 1 and "drift: repo example-api: not created — run launchpad add-repo example-api" in out
    run("add-repo", "example-api", "--apply")
    run("apply", "--apply")
    rc, out, _ = run("status", "--repo", "example-api")
    assert rc == 0 and "example-api: in step" in out


def test_a_refusal_is_one_fail_line_with_its_fix(run, world) -> None:
    (world.meta / ".prayog" / f"governance-{ORG}.yaml").write_text("{}\n")
    rc, _, err = run("status")
    assert rc == 1 and err.startswith("FAIL  example-meta/.prayog: holds the old layout") and " — " in err
