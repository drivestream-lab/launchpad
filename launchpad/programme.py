"""apply, add-repo, archive-repo and status over one programme: every managed repo rendered by its own pin, its
content landed through a pull request (or as the first commit of a repo created in this run), then its forge state.
Protection waits until the repo's content is on its default branch, so a required check never blocks the pull
request that brings its workflow, and until the evaluator's credential is in place, so its check can be posted."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from launchpad import github, mount, pins
from launchpad.setup_file import Repo, Setup, SetupError, find_setup_file, load_setup

def remote_url(host: str, org: str, repo: str) -> str:
    """A repo's git URL on the org's GitHub host (LAUNCHPAD_GIT_BASE replaces `https://<host>`, for tests)."""
    return f"{os.environ.get('LAUNCHPAD_GIT_BASE', f'https://{host}').rstrip('/')}/{org}/{repo}.git"


@dataclass
class Programme:
    setup: Setup
    gh: Any
    rendered: dict[str, pins.Rendered] = field(default_factory=dict)
    checkouts: dict[str, pins.Checkout] = field(default_factory=dict)
    ids_taken: list[str] = field(default_factory=list)  # the item ids this run gave to change requests
    _ids_in_use: str | None = None
    _installations: dict[str, dict[str, Any]] = field(default_factory=dict)

    def installation(self, name: str) -> dict[str, Any] | None:
        """The org's installation of the App that posts the repo's evaluator check (None for a token); refused with
        a ForgeError when the App is missing, not installed or short of a permission the pin declares."""
        cred = self.rendered[name].manifest["evaluator"]["credential"]
        if cred["kind"] != "app":
            return None
        if cred["app"] not in self._installations:
            self._installations[cred["app"]] = github.app_installation(self.gh, self.setup.org, cred)
        return self._installations[cred["app"]]

    @property
    def workspace(self) -> Path:
        return self.setup.meta_dir.parent

    def clone(self, name: str) -> Path:
        return self.setup.meta_dir if name == self.setup.meta.name else self.workspace / name


def load(meta: Path, gh: Any) -> Programme:
    """The programme in a meta clone, with every managed repo's manifest rendered by its own pin."""
    p = Programme(load_setup(find_setup_file(meta)), gh)
    managed = [r for r in p.setup.repos.values() if r.managed]
    p.checkouts = {r.name: pins.fetch(r.pin) for r in managed}
    pins.check_schemas(p.checkouts)
    p.rendered = {r.name: pins.render(p.checkouts[r.name], p.setup, r.name) for r in managed}
    return p


def require_integration_branch(p: Programme) -> None:
    branch = mount.git(p.setup.meta_dir, "rev-parse", "--abbrev-ref", "HEAD")
    want = p.setup.branches.get("integration", "")
    if branch != want:
        raise SetupError(p.setup.meta.name, f"is on {branch}, not its integration branch {want}",
                         f"apply only what is merged: git checkout {want} && git pull, then run it again")


def _ensure_clone(p: Programme, name: str, writes: bool) -> Path:
    """The repo's clone beside the meta clone (cloned if missing), its prayog-skills at the branch's commit (launchpad
    owns that folder: a pull that moved the pin leaves it behind), fetched; one that is written must be clean."""
    d = p.clone(name)
    url = remote_url(p.gh.host, p.setup.org, name)
    if not (d / ".git").exists():
        mount.git(p.workspace, "clone", "-q", url, str(d))
    elif not mount.git(d, "remote", check=False):
        mount.git(d, "remote", "add", "origin", url)
    mount.git(d, "-c", "protocol.file.allow=always", "submodule", "update", "--init", "-q", mount.PRAYOG_DIR, check=False)
    if writes and mount.git(d, "status", "--porcelain", "--untracked-files=no"):
        raise SetupError(str(d), "has uncommitted changes", "commit or stash them, then run it again")
    mount.git(d, "fetch", "-q", "origin", check=False)
    return d


def _remote_has(d: Path, branch: str) -> bool:
    return bool(mount.git(d, "ls-remote", "--heads", "origin", branch, check=False))


def land_content(p: Programme, name: str, *, first_commit: bool, apply: bool, out: list[str]) -> bool:
    """The repo's manifest content against its default branch; with `apply`, written and landed — as the first
    commit of a repo this run created, else through a pull request. True when the default branch already holds it.
    The clone is left on the branch it was on."""
    m, co = p.rendered[name].manifest, p.checkouts[name]
    d = _ensure_clone(p, name, apply)
    base = m["default_branch"]
    on_remote = _remote_has(d, base)
    if on_remote:
        drift = mount.plan_ref(d, f"origin/{base}", m, mount.skill_links(m, co.path))
        gitlink = mount.git(d, "ls-tree", f"origin/{base}", mount.PRAYOG_DIR, check=False).split()
        pinned = len(gitlink) > 2 and gitlink[2] == co.sha
        if not drift.any and pinned:
            return True
        if not apply:
            out += [f"file {f}: missing" for f in drift.added] + [f"file {f}: differs" for f in drift.changed]
            out += [f"file {f}: not declared" for f in drift.removed]
            out += [] if pinned else [f"{mount.PRAYOG_DIR}: not at {co.pin.ref} ({co.sha[:7]})"]
            return False
    elif not apply:
        out.append(f"content: {base} does not exist yet (the first commit of {name})")
        return False
    was = mount.git(d, "rev-parse", "--abbrev-ref", "HEAD", check=False)
    title = f"setup: prayog-skills {co.pin.ref}"
    branch = base if first_commit else _change_branch(p, name, base, title)
    if mount.git(d, "rev-parse", "--verify", "-q", "HEAD", check=False):
        mount.git(d, "checkout", "-q", "-B", branch, *([f"origin/{base}"] if on_remote else []))
    else:  # an empty repo: the content is its first commit
        mount.git(d, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
    try:
        _write(p, name, d)
        mount.git(d, "commit", "-q", "-m", f"chore(setup): prayog-skills {co.pin.ref}")
        mount.git(d, "push", "-q", *([] if first_commit else ["--force"]), "origin", branch)
    finally:
        if was and was not in ("HEAD", branch):
            mount.git(d, "checkout", "-q", was, check=False)
            # the submodule back at the branch's commit (a branch without it leaves the folder untracked)
            mount.git(d, "-c", "protocol.file.allow=always", "submodule", "update", "-q", mount.PRAYOG_DIR, check=False)
    if first_commit:
        out.append(f"content: the first commit on {branch}")
        return True
    url = github.open_pr(p.gh, p.setup.org, name, branch, base, title,
                         "What the pinned prayog-skills declares for this repo, rendered by its own renderer.")
    out.append(f"content: pull request {url or branch} → {base} (protection waits for its merge)")
    return False


def _change_branch(p: Programme, name: str, base: str, title: str) -> str:
    """The branch of the repo's change request (the manifest's `change_request`): its open one for this pin, else a
    new id of the kind, counted programme-wide by the pin (one id per repo)."""
    cr = p.rendered[name].manifest["change_request"]
    head = github.open_pr_head(p.gh, p.setup.org, name, base, title, cr["branch"])
    if head:
        return head
    if p._ids_in_use is None:
        p._ids_in_use = github.ids_in_use(p.gh, p.setup.org, list(p.setup.repos), p.setup.branches["integration"])
    item = pins.propose_id(p.checkouts[name], p.setup, cr["kind"], p._ids_in_use, p.ids_taken)
    p.ids_taken.append(item)
    return cr["branch"].replace("{id}", item)


def _write(p: Programme, name: str, d: Path) -> None:
    """The manifest's files, the prayog pin and the stack's constitution as submodules, the skill links; staged."""
    r, m, co = p.setup.repos[name], p.rendered[name].manifest, p.checkouts[name]
    mount.write_files(d, m)
    mount.pin_submodule(d, co.pin, co.sha)
    cons = p.setup.stacks[r.stack].constitution if r.stack in p.setup.stacks else {}
    if cons:
        mount.pin_submodule(d, pins.Pin(remote_url(p.gh.host, *cons["repo"].split("/", 1)), cons["ref"]), cons["ref"],
                            cons.get("path") or "constitution")
    mount.link_skills(d, mount.skill_links(m, co.path))
    paths = [*m["files"], *(m.get("folders") or []), *(m.get("empty_files") or []), *mount.LINK_ROOTS]
    tracked = set(mount.git(d, "ls-files", "--", *mount.LINK_ROOTS).splitlines())
    mount.git(d, "add", "-A", "--", *[x for x in paths if os.path.lexists(d / x) or any(t.startswith(x) for t in tracked)])


def forge(p: Programme, name: str, *, protect: bool, apply: bool) -> list[str]:
    """The repo's forge state; branches and protection only when `protect` (its content is on the default branch)."""
    r, m, org = p.setup.repos[name], p.rendered[name].manifest, p.setup.org
    template = p.setup.stacks[r.stack].template if r.stack in p.setup.stacks else ""
    missing = github.get(p.gh, f"/repos/{org}/{name}") is None
    out = github.sync_repo(p.gh, org, name, r.visibility, template, apply)
    if missing and not apply:
        return out
    out += github.sync_teams(p.gh, org, name, p.setup.teams, r.teams, apply)
    out += github.sync_labels(p.gh, org, name, m["labels"], apply)
    out += github.sync_event_policies(p.gh, org, name, m["github"]["event_policies"], apply)
    out += github.manual_steps(p.gh, org, name, m["manual_steps"])
    changes, refused = github.sync_evaluator(p.gh, org, name, m["default_branch"], m["evaluator"], p.installation(name),
                                             apply)
    out += changes + [f"refused: {x}" for x in refused]
    if protect and refused:
        out.append("protection: refused until the evaluator's credential is in place — then run apply again")
    elif protect:
        out += github.sync_branches(p.gh, org, name, m, apply)
        out += github.sync_rulesets(p.gh, org, name, m["github"]["rulesets"], apply)
    elif github.get(p.gh, f"/repos/{org}/{name}/rulesets"):
        out.append("protection: as it is until the content is on the default branch — run apply again after the merge")
    else:
        out.append("protection: waits until the content is on the default branch — run apply again after the merge")
    return out


def board(p: Programme, apply: bool) -> list[str]:
    union = github.board_union([x.manifest["board"] for x in p.rendered.values()])
    names = [n for n in p.rendered if github.get(p.gh, f"/repos/{p.setup.org}/{n}") is not None]
    return github.sync_board(p.gh, p.setup.org, p.setup.board.get("number"), union, names, apply)


def apply_programme(p: Programme, repos: list[str], apply: bool) -> dict[str, list[str]]:
    require_integration_branch(p)
    out: dict[str, list[str]] = {}
    for name in repos or list(p.rendered):
        if name not in p.rendered:
            r = p.setup.repo(name)
            raise SetupError(f"repos.{name}", f"is {r.status}", "only planned and live repos are applied")
    for name in repos or list(p.rendered):
        p.installation(name)  # the App is refused before anything changes
    for name in repos or list(p.rendered):
        lines: list[str] = []
        exists = github.get(p.gh, f"/repos/{p.setup.org}/{name}") is not None
        if not exists:
            lines.append(f"repo {name}: not created — run launchpad add-repo {name}")
        else:
            done = land_content(p, name, first_commit=False, apply=apply, out=lines)
            lines += forge(p, name, protect=done, apply=apply)
        out[name] = lines
    out["(board)"] = board(p, apply)
    return out


def add_repo(p: Programme, name: str, apply: bool) -> list[str]:
    """Create the repo (its stack's template as the foundation), mount the constitution and the delivery harness as
    its first commit, cut the branches, then protect it. An existing repo gets its content through a pull request."""
    require_integration_branch(p)
    r = p.setup.repo(name)
    if not r.managed:
        raise SetupError(f"repos.{name}", f"is {r.status}", "set it to planned or live to add it")
    p.installation(name)  # the App is refused before anything changes
    existed = github.get(p.gh, f"/repos/{p.setup.org}/{name}") is not None
    out = github.sync_repo(p.gh, p.setup.org, name, r.visibility,
                           p.setup.stacks[r.stack].template if r.stack in p.setup.stacks else "", apply)
    if not apply:
        return out + [f"then: the content as {'a pull request' if existed else 'its first commit'}, "
                      f"teams, labels, branches, protection last, and the board"]
    done = land_content(p, name, first_commit=not existed, apply=True, out=out)
    return out + forge(p, name, protect=done, apply=True) + board(p, apply=True)


def archive_repo(p: Programme, name: str, apply: bool) -> list[str]:
    """Stop managing a repo the setup file marks archived: GitHub archives it (read-only); apply skips it."""
    r = p.setup.repo(name)
    if r.status != "archived":
        raise SetupError(f"repos.{name}", f"is {r.status}", "set its status to archived in the setup file first")
    got = github.get(p.gh, f"/repos/{p.setup.org}/{name}")
    if not got or got.get("archived"):
        return []
    out: list[str] = []
    github.do(apply, f"repo {name}: archive on GitHub",
               lambda: p.gh.rest("PATCH", f"/repos/{p.setup.org}/{name}", json_body={"archived": True}), out)
    return out


def status(p: Programme, repos: list[str]) -> dict[str, list[str]]:
    """Desired against live, per repo: its pin against its channel's newest, its content on the default branch, and
    its forge state; then the programme: mixed prayog versions and delivery keys a repo's pin does not apply."""
    out: dict[str, list[str]] = {}
    for name in repos or list(p.rendered):
        co, lines = p.checkouts[name], []
        newest = pins.newest(co.pin)
        if newest and pins.version_key(newest) > (pins.version_key(co.version) or ()):
            lines.append(f"pin {co.pin.ref} ({co.version}): behind {newest} on {co.pin.channel} — "
                         f"raise repos.{name}.prayog.ref")
        if github.get(p.gh, f"/repos/{p.setup.org}/{name}") is None:
            lines.append(f"repo {name}: not created — run launchpad add-repo {name}")
        else:
            done = land_content(p, name, first_commit=False, apply=False, out=lines)
            lines += [l for l in forge(p, name, protect=True, apply=False) if not l.startswith("protection:")]
            if not done:
                lines.append(f"run launchpad apply --repo {name}")
        lines += [f"warning: {w}" for w in p.rendered[name].warnings]
        out[name] = lines
    out["(programme)"] = programme_warnings(p) + board(p, apply=False)
    return out


def programme_warnings(p: Programme) -> list[str]:
    out = []
    versions = {n: co.version for n, co in p.checkouts.items()}
    if len(set(versions.values())) > 1:
        out.append("repos run different prayog versions: " + ", ".join(f"{n} {v}" for n, v in sorted(versions.items())))
    ignored = {n: {w.split(":", 1)[0] for w in x.warnings if w.endswith("ignored")} for n, x in p.rendered.items()}
    for n, keys in sorted(ignored.items()):
        for key in sorted(keys):
            if any(key not in other for m, other in ignored.items() if m != n):
                out.append(f"{key}: {n}'s pin {p.checkouts[n].pin.ref} does not apply it — raise its pin to apply it")
    return out
