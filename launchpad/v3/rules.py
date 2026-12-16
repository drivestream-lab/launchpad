"""The policy rules of the programme's pinned prayog-skills: launchpad carries no copy of its own.

The contract lock carries the text of the policy checks' code (`evaluator.sources`, contract github.evaluator),
so the rules launchpad consults while it sets a repo up (item id formats, guarded paths, policy.json's schema)
are those of the very commit whose contract it renders, and whose files it copies into the repo.
"""

from __future__ import annotations

import hashlib
import sys
import types
from typing import Any

RULES = "prayog/rules/policy.py"
_LOADED: dict[str, types.ModuleType] = {}


def rules(lock: dict[str, Any]) -> types.ModuleType:
    """prayog/rules/policy.py of the lock's commit, as a module (stdlib only; loaded once per text)."""
    text = lock["evaluator"]["sources"][RULES]
    key = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    if key not in _LOADED:
        name = f"_prayog_rules_{key}"
        mod = types.ModuleType(name)
        mod.__file__ = f"<{RULES} from the contract lock>"
        sys.modules[name] = mod  # dataclasses resolve their module while the code runs
        exec(compile(text, mod.__file__, "exec"), mod.__dict__)
        _LOADED[key] = mod
    return _LOADED[key]


def evaluator_files(lock: dict[str, Any]) -> dict[str, str]:
    """repo-relative path → text of every file the policy checks run from (contract github.evaluator)."""
    ev = lock["evaluator"]
    return {f"{ev['dir']}/{f}": ev["sources"][f] for f in ev["files"]}


def entry(lock: dict[str, Any]) -> str:
    """The file whose presence says a checkout carries the policy checks (the adapter the workflows run)."""
    ev = lock["evaluator"]
    return f"{ev['dir']}/{ev['files'][-1]}"


def run_line(lock: dict[str, Any], mode: str) -> str:
    return lock["evaluator"]["run"].format(mode=mode)
