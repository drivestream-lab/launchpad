"""The command that lands local changes the only way the rulesets allow: a work branch and a PR.

The integration and release branches take pull requests only (the contract's
rulesets), so a fix that says "commit and push" bounces. Every launchpad hint
that asks a person to land changes uses this one command: a work branch named
to the contract's pattern (`{kind}/{id}`), the exact paths, and a pull request
into the integration branch.
"""

from __future__ import annotations

import datetime as _dt
import re
from pathlib import Path
from typing import Any


def work_branch(lock: dict[str, Any], kind: str, item: str) -> str:
    """`{kind}/{id}` from the contract, with an id that matches its item_id pattern."""
    item = re.sub(r"[^A-Za-z0-9-]", "", item)
    return str(lock["branches"]["work"]).replace("{kind}", kind).replace("{id}", item)


def pr_command(repo_path: Path, paths: list[str], *, lock: dict[str, Any], integration: str,
               item: str | None = None, message: str = "chore: sync launchpad changes") -> str:
    """A pasteable command: work branch → add the paths → commit → push → PR into the integration branch."""
    item = item or f"SYNC-{_dt.date.today():%Y%m%d}"
    branch = work_branch(lock, "chore", item)
    shown = " ".join(paths)
    return (f'cd {repo_path} && git switch -c {branch} && git add {shown} && git commit -m "{message}" '
            f"&& git push -u origin {branch} && gh pr create --base {integration} --fill")
