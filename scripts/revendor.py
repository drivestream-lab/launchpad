#!/usr/bin/env python3
"""Re-vendor prayog-skills' example facts and golden manifests into tests/fixtures/prayog/.

Usage: scripts/revendor.py [--prayog DIR]

DIR is a prayog-skills checkout (default: the sibling ../prayog-skills). The script
  1. copies the example setup facts and delivery files from DIR's docs/examples/
     (setup-facts.json, .prayog/delivery-example-org.yaml, .prayog/service-catalog-example-org.yaml);
  2. writes each golden manifest (example-api, example-design, example-meta) from DIR's own renderer, run on
     launchpad's facts — the contract test in tests/test_status.py with LAUNCHPAD_REVENDOR=1;
  3. runs that contract test again without it, so the goldens it leaves are the ones the test accepts;
  4. prints what changed under tests/fixtures/prayog/ (git status). Commit it with the prayog change it follows.

Exit 0 when the contract test passes on the new goldens, 1 otherwise, 2 on usage.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "prayog"
COPIED = ("setup-facts.json", ".prayog/delivery-example-org.yaml", ".prayog/service-catalog-example-org.yaml")
TEST = "tests/test_status.py::test_the_real_renderer_gives_the_golden_manifests_from_launchpads_facts"


def contract_test(prayog: Path, revendor: bool) -> int:
    env = {k: v for k, v in os.environ.items() if k != "LAUNCHPAD_REVENDOR"} | {"LAUNCHPAD_PRAYOG": str(prayog)}
    if revendor:
        env["LAUNCHPAD_REVENDOR"] = "1"
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", TEST], cwd=ROOT,
                          env=env).returncode


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--prayog", default=str(ROOT.parent / "prayog-skills"), help="a prayog-skills checkout")
    a = ap.parse_args(argv)
    prayog = Path(a.prayog).resolve()
    if not (prayog / "bin" / "prayog").is_file():
        print(f"revendor: {prayog} is not a prayog-skills checkout (no bin/prayog) — pass --prayog DIR")
        return 2
    for rel in COPIED:
        src = prayog / "docs" / "examples" / rel
        if not src.is_file():
            print(f"revendor: {src} is missing — is {prayog} a prayog-skills checkout of the pin you test?")
            return 1
        shutil.copyfile(src, FIXTURES / rel)
    if contract_test(prayog, revendor=True) or contract_test(prayog, revendor=False):
        print("revendor: the contract test fails on the re-vendored goldens")
        return 1
    print(subprocess.run(["git", "status", "--short", "--", str(FIXTURES)], cwd=ROOT, capture_output=True,
                         text=True).stdout or "revendor: tests/fixtures/prayog/ is unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
