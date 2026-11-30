"""init-client rejects --force with a pointer at apply-scaffold (#65)."""

from __future__ import annotations

from launchpad.cli import build_parser, main
from launchpad.commands.init_client import INIT_CLIENT_FORCE_HINT, run_init_client


def test_init_client_force_rejected_without_client(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = main(["init-client", "--meta", "--force"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "--force is not valid for init-client" in err
    assert "apply-scaffold" in err
    assert "--apply --force" in err


def test_init_client_force_rejected_with_apply(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = main(["init-client", "--repo", "example-api", "--apply", "--force"])
    assert rc == 1
    assert "--force is not valid for init-client" in capsys.readouterr().err


def test_init_client_help_documents_force() -> None:
    parser = build_parser()
    init_parser = parser._subparsers._group_actions[0].choices["init-client"]  # type: ignore[union-attr]
    init_help = init_parser.format_help()
    assert "--force" in init_help
    assert "apply-scaffold" in init_help


def test_run_init_client_force_short_circuits(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = run_init_client(meta=True, force=True, config_dir=None)
    assert rc == 1
    assert "--force is not valid for init-client" in capsys.readouterr().err


def test_force_hint_names_scaffold_commands() -> None:
    assert "apply-scaffold --meta --apply --force" in INIT_CLIENT_FORCE_HINT
    assert "apply-scaffold --repo <name> --apply --force" in INIT_CLIENT_FORCE_HINT
