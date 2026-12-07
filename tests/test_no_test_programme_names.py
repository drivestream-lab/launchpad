"""Our throwaway regression and gate programmes never appear in anything launchpad ships."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TERMS = ROOT / "tests" / "programme-terms.txt"
SKIP = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build"}


def programme_names() -> re.Pattern:
    terms = [t.strip() for t in TERMS.read_text(encoding="utf-8").splitlines() if t.strip() and not t.startswith("#")]
    return re.compile(r"(?<![\w-])(" + "|".join(re.escape(t) for t in terms) + r")(?!\w)", re.I)


def test_shipped_files_name_no_test_programme() -> None:
    names = programme_names()
    hits = []
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT)
        if not p.is_file() or SKIP & set(rel.parts) or p == TERMS:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        hits += [f"{rel}:{n}" for n, line in enumerate(text.splitlines(), 1) if names.search(line)]
    assert not hits, f"test programme names in shipped files (use a neutral demo name): {hits}"
