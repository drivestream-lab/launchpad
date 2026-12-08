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
    """What a `{nnn}` is counted over, one per line, from the contract's item_id.nnn_sources over the repos of
    item_id.nnn_scope (programme: every governed repo; else this clone only, read by next_item_id itself), in the
    contract's order:
      intake-markers  the item keys in the board markers of the programme's issues (board.marker, on GitHub)
      branches        each repo's branch names (a clone beside this one: local and remote; on GitHub: `{kind}/`)
      pr-heads        each repo's pull request head branches in any state, closed and unmerged included (GitHub)
      merge-subjects  each repo's merge commit subjects (a clone beside this one; on GitHub: the integration
                      branch's)
    An id followed by a suffix counts too (`{kind}/{id}-TSK-W1-01`, `{kind}/{id}-integrate`). GitHub is read
    only with a token. A repo or search that cannot be read adds nothing."""
    from launchpad.v3.policies import branch_names
    ids = lock.get("item_id") or {}
    if ids.get("nnn_scope", "programme") != "programme":
        return ""
    known_sources = ("intake-markers", "branches", "pr-heads", "merge-subjects")
    order = [x for x in ids.get("nnn_sources") or ["branches", "merge-subjects"] if x in known_sources]
    sources = set(order)
    integration = branch_names(lock, gov.policy).get("integration", "develop")
    here = Path(repo_path).resolve()
    out: list[str] = []
    for name in gov.repos:
        sibling = here.parent / name
        if sibling != here and (sibling / ".git").exists():
            if "branches" in sources:
                out.append(_git(sibling, "for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes"))
            if "merge-subjects" in sources:
                out.append(_git(sibling, "log", "--all", "--merges", "--format=%s", "-n", "2000"))
    if client is None:
        import os
        if not (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")):
            return "\n".join(out)
        from launchpad.github_client import GitHubClient
        with GitHubClient(dry_run=False) as own:
            return programme_names(lock, gov, repo_path, kind, own)
    from launchpad.github_client import GitHubError

    def intake_markers() -> list[str]:
        marker = str((lock.get("board") or {}).get("marker") or "")
        if "{key}" not in marker:
            return []
        head, tail = marker.split("{key}", 1)
        phrase = head.removeprefix("<!--").strip()
        key = re.compile(re.escape(head) + r"(\S+?)" + re.escape(tail))
        got = client.rest("GET", "/search/issues",
                          params={"q": f'"{phrase}" in:body org:{gov.org}', "per_page": 100}) or {}
        return [k for hit in got.get("items") or []
                if str(hit.get("repository_url") or "").rsplit("/", 1)[-1] in gov.repos
                for k in key.findall(str(hit.get("body") or ""))]

    def branches(name: str) -> list[str]:
        refs = client.rest("GET", f"/repos/{gov.org}/{name}/git/matching-refs/heads/{kind}/") or []
        return [str(r.get("ref") or "").removeprefix("refs/heads/") for r in refs]

    def pr_heads(name: str) -> list[str]:  # every pull request's head branch, closed and unmerged included
        prs = client.rest("GET", f"/repos/{gov.org}/{name}/pulls", params={"state": "all", "per_page": 100}) or []
        return [str((p.get("head") or {}).get("ref") or "") for p in prs]

    def merge_subjects(name: str) -> list[str]:
        commits = client.rest("GET", f"/repos/{gov.org}/{name}/commits",
                              params={"sha": integration, "per_page": 100}) or []
        return [str((c.get("commit") or {}).get("message") or "").split("\n", 1)[0] for c in commits
                if len(c.get("parents") or []) >= 2]

    per_repo = {"branches": branches, "pr-heads": pr_heads, "merge-subjects": merge_subjects}
    for source in order:  # the contract's order: intake-markers, branches, pr-heads, merge-subjects
        for name in ([None] if source == "intake-markers" else list(gov.repos)):
            try:
                out += intake_markers() if name is None else per_repo[source](name)
            except GitHubError:
                continue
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


def _ok(repo_path: Path, *args: str) -> bool:
    return subprocess.run(["git", *args], cwd=repo_path, capture_output=True, text=True).returncode == 0


RESERVED = "launchpad-reserved"  # git config branch.<name>.launchpad-reserved: a branch pr_command reserved


def reserved_branch(repo_path: Path, lock: dict[str, Any]) -> str:
    """A work branch pr_command reserved in this clone for the next change and nobody has used yet: marked
    reserved, never pushed (no upstream, no origin/<branch>) and without commits of its own (an ancestor of
    HEAD). '' when there is none."""
    prefix = str(lock["branches"]["work"]).replace("{kind}", launchpad_kind(lock)).split("{id}", 1)[0]
    for name in _git(repo_path, "for-each-ref", "--format=%(refname:short)", f"refs/heads/{prefix}").split():
        if (_git(repo_path, "config", f"branch.{name}.{RESERVED}").strip() == "true"
                and not _git(repo_path, "config", f"branch.{name}.remote").strip()
                and not _ok(repo_path, "rev-parse", "--verify", "-q", f"refs/remotes/origin/{name}")
                and _ok(repo_path, "merge-base", "--is-ancestor", name, "HEAD")):
            return name
    return ""


def pr_command(repo_path: Path, paths: list[str], *, lock: dict[str, Any], gov: Any, repo: str, integration: str,
               message: str = "harness: sync launchpad changes", reserve: bool = False) -> str:
    """A pasteable command: work branch → add the paths → commit → push → PR into the integration branch.

    With reserve (a command that wrote the changes: apply-harness, apply-forge-templates --apply), the work
    branch is created locally at HEAD before the command is printed, so the id is taken at once: another
    repo's apply-harness counts it (programme_names reads the clones beside this one) even before anyone runs
    the printed command and pushes. A reserved branch that is still unpushed and has no commits of its own
    is reused (`git switch -C` restarts it from HEAD), so a re-run never takes a second id."""
    branch = reserved_branch(repo_path, lock)
    if not branch:
        branch = work_branch(lock, launchpad_kind(lock), next_item_id(repo_path, lock, gov, repo))
        if reserve and _ok(repo_path, "branch", branch, "HEAD"):
            _ok(repo_path, "config", f"branch.{branch}.{RESERVED}", "true")
    # -C: the reserved branch has nothing of its own, so it starts again from HEAD with the changes
    exists = _ok(repo_path, "rev-parse", "--verify", "-q", f"refs/heads/{branch}")
    switch = "git switch -C" if exists else "git switch -c"
    shown = " ".join(paths)
    from launchpad.ui import shorten_path
    return (f'cd {shorten_path(repo_path)} && {switch} {branch} && git add {shown} && git commit -m "{message}" '
            f"&& git push -u origin {branch} && gh pr create --base {integration} --fill")
