"""Our throwaway regression and gate programmes never appear in anything launchpad ships."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAMES = re.compile(r"(?<![\w-])(orange[-_]man|hello[-_](aloo|kallu))(?![\w])", re.I)
SKIP = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build"}


def test_shipped_files_name_no_test_programme() -> None:
    hits = []
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT)
        if not p.is_file() or SKIP & set(rel.parts) or p == Path(__file__):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        hits += [f"{rel}:{n}" for n, line in enumerate(text.splitlines(), 1) if NAMES.search(line)]
    assert not hits, f"test programme names in shipped files (use a neutral demo name): {hits}"
