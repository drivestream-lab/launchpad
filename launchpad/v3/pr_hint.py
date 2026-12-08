"""The command that lands local changes the only way the rulesets allow: a work branch and a PR.

The integration and release branches take pull requests only (the contract's
rulesets), so a fix that says "commit and push" bounces. Every launchpad hint
that asks a person to land changes uses this one command: a work branch named
to the contract's pattern (`{kind}/{id}`, kind = the one the contract gives
launchpad changes; the id the next free one of that kind's id format in
governance item_ids, e.g. `harness/HARNESS-SHOP-004`), the exact paths, and a
pull request into the integration branch.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any


def launchpad_kind(lock: dict[str, Any]) -> str:
    """The kind of a change launchpad lands (the pin move, harness files): the `kind/<k>` label the
    contract says launchpad sets (launchpad#140: `harness`)."""
    for label in lock.get("labels") or []:
        name = str(label.get("name") or "")
        if name.startswith("kind/") and label.get("set_by") == "launchpad":
            return name.split("/", 1)[1]
    raise ValueError("the pinned contract names no kind for launchpad changes (a kind/* label set_by launchpad) "
                     "— run launchpad apply-harness so the pin carries a contract this launchpad reads")


def work_branch(lock: dict[str, Any], kind: str, item: str) -> str:
    """`{kind}/{id}` from the contract, with an id that matches its item_id pattern."""
    item = re.sub(r"[^A-Za-z0-9-]", "", item)
    return str(lock["branches"]["work"]).replace("{kind}", kind).replace("{id}", item)


def _git(repo_path: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo_path, capture_output=True, text=True).stdout


def _worktrees(repo_path: Path) -> list[str]:
    """Registered git worktrees inside the clone, as clone-relative paths (never the clone itself)."""
    root = Path(repo_path).resolve()
    found: list[str] = []
    for line in _git(root, "worktree", "list", "--porcelain").splitlines():
        if not line.startswith("worktree "):
            continue
        wt = Path(line[len("worktree "):]).resolve()
        if wt != root and wt.is_relative_to(root):
            found.append(wt.relative_to(root).as_posix())
    return found


# The .gitignore blocks apply-harness seeds (skill links, build output). An untracked path they ignore is
# never a change to land, even in a clone whose .gitignore does not carry them yet.
MANAGED_IGNORES = tuple(Path(__file__).resolve().parent.parent / "templates" / name
                        for name in ("gitignore.harness", "gitignore.build"))


def dirty_paths(repo_path: Path) -> list[str]:
    """Uncommitted paths a person should land: tracked changes, and untracked paths that neither the clone's
    .gitignore nor launchpad's managed ignore blocks (MANAGED_IGNORES: `.next/`, `node_modules/`, …) exclude.
    Registered git worktrees are left out.

    A worktree nested in the clone (e.g. `.worktrees/<name>`) shows up as an
    untracked directory; committing it would commit another checkout, so it is
    never listed, never shown and never put into a `git add`."""
    trees = _worktrees(repo_path)
    managed = [f"--exclude-from={p}" for p in MANAGED_IGNORES if p.is_file()]

    def untracked(*args: str, own: bool = False) -> list[str]:
        out = _git(repo_path, "ls-files", "--others", "--exclude-standard", *([] if own else managed), *args)
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def is_tree(path: str) -> bool:
        path = path.rstrip("/")
        return any(path == t or path.startswith(t + "/") for t in trees)

    def holds_tree(path: str) -> bool:
        return path.endswith("/") and any(t.startswith(path) for t in trees)

    paths: set[str] = set()
    for line in _git(repo_path, "status", "--porcelain", "--untracked-files=no").splitlines():
        path = line[3:].strip()
        if path and not is_tree(path):
            paths.add(path)
    for path in untracked("--directory", own=True):  # folded into folders by the clone's own ignores
        if is_tree(path):
            continue
        kept = [p for p in untracked("--", path) if not is_tree(p)]
        if not path.endswith("/") or (not holds_tree(path) and len(kept) == len(untracked("--", path, own=True))):
            paths.update([path] if kept else [])
        else:  # it holds a worktree or build output: name its other files, so `git add` never takes either
            paths.update(kept)
    return sorted(paths)


def programme_names(lock: dict[str, Any], gov: Any, repo_path: Path, kind: str, client: Any = None) -> str:
    """The branch names and merge commit subjects of every governed repo of the programme, one per line, so a
    `{nnn}` counts programme-wide: each repo's clone beside this one (its local and remote branches, its merge
    subjects), and, with a GitHub token, each repo on GitHub (its `{kind}/` branches and the merge subjects on
    its integration branch). A repo that cannot be read adds nothing."""
    from launchpad.v3.policies import branch_names
    integration = branch_names(lock, gov.policy).get("integration", "develop")
    here = Path(repo_path).resolve()
    out: list[str] = []
    for name in gov.repos:
        sibling = here.parent / name
        if sibling != here and (sibling / ".git").exists():
            out.append(_git(sibling, "for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes"))
            out.append(_git(sibling, "log", "--all", "--merges", "--format=%s", "-n", "2000"))
    if client is None:
        import os
        if not (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")):
            return "\n".join(out)
        from launchpad.github_client import GitHubClient
        with GitHubClient(dry_run=False) as own:
            return programme_names(lock, gov, repo_path, kind, own)
    from launchpad.github_client import GitHubError
    for name in gov.repos:
        try:
            refs = client.rest("GET", f"/repos/{gov.org}/{name}/git/matching-refs/heads/{kind}/") or []
            commits = client.rest("GET", f"/repos/{gov.org}/{name}/commits",
                                  params={"sha": integration, "per_page": 100}) or []
        except GitHubError:
            continue
        out += [str(r.get("ref") or "").removeprefix("refs/heads/") for r in refs]
        out += [str((c.get("commit") or {}).get("message") or "").split("\n", 1)[0] for c in commits
                if len(c.get("parents") or []) >= 2]
    return "\n".join(out)


def next_item_id(repo_path: Path, lock: dict[str, Any], gov: Any, repo: str, client: Any = None) -> str:
    """The next free id of launchpad's kind for a change to `repo`: its id format (governance item_ids) with the
    programme and repo codes, numbered one past the highest id of that format the programme knows: this clone's
    branches (local and remote) and merge commit subjects, and every other governed repo's (programme_names), so
    a `{nnn}` is counted programme-wide and one id never names changes in two repos. launchpad changes have no
    intake issue, so {issue} takes the same number."""
    from launchpad.v3.policy_eval import ITEM_ID_PLACEHOLDERS, _PLACEHOLDER_RE, _placeholder_regex, render_item_id
    kind = launchpad_kind(lock)
    fmt = gov.item_ids.get(kind) or gov.item_ids.get("*") or ""
    cfg = {"programme_code": gov.programme_code, "repo_codes": gov.repo_codes}
    parts = _PLACEHOLDER_RE.split(fmt)
    rx = re.compile("(?<![A-Za-z0-9])" + "".join(
        re.escape(p) if i % 2 == 0 else
        (rf"(?P<n{i}>\d+)" if p not in ITEM_ID_PLACEHOLDERS or p == "issue" else _placeholder_regex(p, kind, cfg))
        for i, p in enumerate(parts)) + "(?![A-Za-z0-9])")
    known = _git(repo_path, "for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes")
    known += _git(repo_path, "log", "--all", "--merges", "--format=%s", "-n", "2000")
    known += "\n" + programme_names(lock, gov, repo_path, kind, client)
    numbers = [int(v) for m in rx.finditer(known) for v in m.groupdict().values() if v]
    number = max(numbers, default=0) + 1
    return render_item_id(fmt, kind, prog=gov.programme_code, repo=gov.repo_codes.get(repo, ""), issue=number,
                          number=number)


def pr_command(repo_path: Path, paths: list[str], *, lock: dict[str, Any], gov: Any, repo: str, integration: str,
               message: str = "harness: sync launchpad changes") -> str:
    """A pasteable command: work branch → add the paths → commit → push → PR into the integration branch."""
    branch = work_branch(lock, launchpad_kind(lock), next_item_id(repo_path, lock, gov, repo))
    shown = " ".join(paths)
    from launchpad.ui import shorten_path
    return (f'cd {shorten_path(repo_path)} && git switch -c {branch} && git add {shown} && git commit -m "{message}" '
            f"&& git push -u origin {branch} && gh pr create --base {integration} --fill")
