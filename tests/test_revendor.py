"""scripts/revendor.py refuses a directory that is not a prayog-skills checkout, and touches nothing then."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from conftest import PRAYOG

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "revendor.py"


def test_revendor_refuses_a_directory_that_is_not_a_prayog_checkout(tmp_path, capsys) -> None:
    spec = importlib.util.spec_from_file_location("revendor", SCRIPT)
    revendor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(revendor)
    before = {p: p.read_bytes() for p in PRAYOG.rglob("*") if p.is_file()}
    assert revendor.main(["--prayog", str(tmp_path)]) == 2
    assert "is not a prayog-skills checkout (no bin/prayog) — pass --prayog DIR" in capsys.readouterr().out
    assert {p: p.read_bytes() for p in PRAYOG.rglob("*") if p.is_file()} == before
