#!/usr/bin/env python3
"""Copy the part of prayog-skills' delivery-contract.lock.json that launchpad reads (contract.KEYS) at a ref.

Usage: sync_contract_lock.py REF            write launchpad/contract/delivery-contract.lock.json
                                            and record lock_ref / lock_commit / lock_sha256
       sync_contract_lock.py --check        the shipped lock still matches the recorded sha256
       sync_contract_lock.py --check REF    ... and equals the lock at REF on GitHub
       sync_contract_lock.py REF --local DIR    read the lock from a local prayog-skills checkout at REF
                                                (unpushed work; nothing is fetched from GitHub)

Launchpad reads the delivery model from this lock before any repo carries
the prayog-skills submodule (the onboarding interview, init-client). It carries
only the keys launchpad reads, so an upstream change to anything else never
changes launchpad. Run it at every pin bump; before a release REF is the tag the
pin records.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from launchpad.v3.contract import KEYS  # noqa: E402
LOCK = ROOT / "launchpad" / "contract" / "delivery-contract.lock.json"
DECISION = ROOT / "decisions" / "pin-prayog-skills-v3.yaml"
PACKAGED_DECISION = ROOT / "launchpad" / "decisions" / "pin-prayog-skills-v3.yaml"
REPO = "drivestream-lab/prayog-skills"


def fetch_local(ref: str, checkout: str) -> tuple[bytes, str]:
    raw = subprocess.run(["git", "-C", checkout, "show", f"{ref}:delivery-contract.lock.json"],
                         capture_output=True, check=True).stdout
    sha = subprocess.run(["git", "-C", checkout, "rev-parse", ref], capture_output=True, text=True,
                         check=True).stdout.strip()
    return raw, sha


def fetch(ref: str) -> tuple[bytes, str]:
    raw = subprocess.run(["gh", "api", f"repos/{REPO}/contents/delivery-contract.lock.json?ref={ref}",
                          "-H", "Accept: application/vnd.github.raw"], capture_output=True, check=True).stdout
    sha = subprocess.run(["gh", "api", f"repos/{REPO}/commits/{ref}", "--jq", ".sha"],
                         capture_output=True, text=True, check=True).stdout.strip()
    return raw, sha


def subset(raw: bytes) -> bytes:
    """The keys launchpad reads, in KEYS order; a lock that lacks one is refused."""
    data = json.loads(raw)
    gone = [k for k in KEYS if k not in data]
    if gone:
        raise SystemExit(f"FAIL  the prayog-skills lock lacks {gone}, which launchpad reads")
    return (json.dumps({k: data[k] for k in KEYS}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def record(field: str, value: str, text: str) -> str:
    line = f"{field}: {value}"
    if re.search(rf"^{field}:", text, re.M):
        return re.sub(rf"^{field}:.*$", line, text, flags=re.M)
    return text.rstrip("\n") + "\n" + line + "\n"


def recorded(field: str) -> str:
    m = re.search(rf"^{field}:\s*(\S+)", DECISION.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else ""


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "--check":
        have = hashlib.sha256(LOCK.read_bytes()).hexdigest()
        if have != recorded("lock_sha256"):
            print(f"FAIL  shipped lock sha256 {have[:12]} ≠ recorded {recorded('lock_sha256')[:12]}; re-run sync")
            return 1
        if len(argv) > 2:
            raw, _ = fetch(argv[2])
            if subset(raw) != LOCK.read_bytes():
                print(f"FAIL  shipped lock differs from prayog-skills@{argv[2]}; run sync_contract_lock.py {argv[2]}")
                return 1
        print(f"PASS  shipped lock = recorded ({recorded('lock_ref')} @ {recorded('lock_commit')[:7]})")
        return 0
    local = None
    if "--local" in argv:
        i = argv.index("--local")
        local = argv[i + 1] if i + 1 < len(argv) else None
        argv = argv[:i] + argv[i + 2:]
    if len(argv) != 2:
        print(__doc__)
        return 2
    raw, sha = fetch_local(argv[1], local) if local else fetch(argv[1])
    raw = subset(raw)
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    LOCK.write_bytes(raw)
    text = DECISION.read_text(encoding="utf-8")
    for f, v in (("lock_ref", argv[1]), ("lock_commit", sha), ("lock_sha256", hashlib.sha256(raw).hexdigest())):
        text = record(f, v, text)
    DECISION.write_text(text, encoding="utf-8")
    PACKAGED_DECISION.write_text(text, encoding="utf-8")
    print(f"wrote {LOCK.relative_to(ROOT)} from {REPO}@{argv[1]} ({sha[:7]})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
