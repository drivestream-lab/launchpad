#!/usr/bin/env python3
"""Release launchpad with production guards; the release pins a prayog-skills tag.

Usage: scripts/release.py VERSION STEP [--prayog TAG] [--apply] [--stable] [--notes FILE]

An rc (0.5.40-rc.8, pyproject 0.5.40rc8) is a pre-release from contract-v3:
never Latest, never main. A stable version (0.5.41) is refused unless --stable
is given; it then runs the same steps from main and becomes Latest.

Release prayog-skills first: launchpad pins its tag (--prayog v3.0.0-rc.8).

Steps, in order. Each is a dry run that prints every action unless --apply:
  prepare   branch release/vVERSION from origin/<base>; write pyproject + __version__,
            PIN_REF and the pin decisions; sync the contract lock from the prayog tag
  pr        check the branch (versions, pin, lock, README, CHANGELOG), push it, open the PR
  tag       after the PR merges: tag its merge commit vVERSION, push the tag
  notes     check the release notes file (--apply writes a template when it is missing)
  publish   create the release from --notes; rc: --prerelease --latest=false; Latest and main must not move
  verify    release kind, Latest and main untouched, a clean install of the tag reports the version and pin

Every refusal names its fix; every run ends with a NEXT box. Exit 0 = done or
dry run clean, 1 = refused or a post-check failed, 2 = usage.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "drivestream-lab/launchpad"
PRAYOG = "drivestream-lab/prayog-skills"
RC_BASE = "contract-v3"
STABLE_BASE = "main"
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(-rc\.\d+)?$")
PRAYOG_TAG_RE = re.compile(r"^v\d+\.\d+\.\d+(-rc\.\d+)?$")
STEPS = ("prepare", "pr", "tag", "notes", "publish", "verify")
PIN_PY = "launchpad/v3/pin.py"
DECISIONS = ("decisions/pin-prayog-skills-v3.yaml", "launchpad/decisions/pin-prayog-skills-v3.yaml")
LOCK = "launchpad/contract/delivery-contract.lock.json"
BUMPED = ("pyproject.toml", "launchpad/__init__.py", PIN_PY, *DECISIONS, LOCK)
NOTES_TEMPLATE = """**Pre-release for v3 programmes only (sdd-delivery/v3).** Pins **prayog-skills {pin}**; the shipped contract lock is synced from that tag. `main` and the Latest release are unchanged.

```bash
pipx install --force "launchpad @ git+https://github.com/{repo}@{tag}"
launchpad --version   # {pep}
```

### Highlights
- TODO one line per user-visible change

### Re-applying an existing v3 programme
TODO what changes on re-apply; run each command dry first, then `--apply`, and land changes through the PRs NEXT prints.

Full notes: CHANGELOG.md.
"""


def pep440(version: str) -> str:
    """0.5.40-rc.8 → 0.5.40rc8 (the pyproject / __version__ spelling)."""
    return version.replace("-rc.", "rc")


class Refusal(Exception):
    """What is wrong — and the fix. `next_cmd` goes into the NEXT box."""

    def __init__(self, what: str, fix: str, next_cmd: str = "") -> None:
        super().__init__(f"{what} — {fix}")
        self.next_cmd = next_cmd


class Runner:
    """Reads always run; acts run only with --apply, otherwise they are printed."""

    def __init__(self, apply: bool, cwd: Path = ROOT) -> None:
        self.apply = apply
        self.cwd = cwd

    def _exec(self, cmd: list[str]) -> tuple[int, str]:
        p = subprocess.run(cmd, cwd=self.cwd, capture_output=True, text=True)
        return p.returncode, (p.stdout if p.returncode == 0 else p.stdout + p.stderr).strip()

    def read(self, *cmd: str) -> tuple[int, str]:
        return self._exec(list(cmd))

    def out(self, *cmd: str) -> str:
        rc, text = self._exec(list(cmd))
        if rc != 0:
            raise Refusal(f"`{' '.join(cmd)}` failed: {text.splitlines()[-1] if text else rc}",
                          "run it by hand to see why (gh auth status, git fetch origin), then re-run")
        return text

    def act(self, *cmd: str) -> str:
        line = " ".join(cmd)
        if not self.apply:
            print(f"  would run  {line}")
            return ""
        print(f"  run        {line}")
        rc, text = self._exec(list(cmd))
        if rc != 0:
            raise Refusal(f"`{line}` failed: {text}", "fix the cause above, then re-run this step with --apply")
        return text


def next_box(lines: list[str]) -> None:
    sys.path.insert(0, str(ROOT))
    from launchpad.ui import print_next_box
    print_next_box(lines)


def terms_pattern(root: Path = ROOT) -> re.Pattern:
    """Programme names from the shipped-files guard list plus the notes-only list."""
    terms: list[str] = []
    for name in ("programme-terms.txt", "release-notes-terms.txt"):
        path = root / "tests" / name
        if path.is_file():
            terms += [t.strip() for t in path.read_text(encoding="utf-8").splitlines()
                      if t.strip() and not t.startswith("#")]
    return re.compile(r"(?<![\w-])(" + "|".join(re.escape(t) for t in terms) + r")(?!\w)", re.I)


# ---- pure edits (prepare) -------------------------------------------------
def set_pyproject(text: str, version: str) -> str:
    return re.sub(r'^version = ".*"$', f'version = "{pep440(version)}"', text, count=1, flags=re.M)


def set_init(text: str, version: str) -> str:
    text = re.sub(r'^__version__ = ".*"$', f'__version__ = "{pep440(version)}"', text, count=1, flags=re.M)
    return re.sub(r"^v\d\S* — ", f"v{version} — ", text, count=1, flags=re.M)


def set_pin(text: str, pin: str) -> str:
    return re.sub(r'^PIN_REF = ".*"$', f'PIN_REF = "{pin}"', text, count=1, flags=re.M)


def set_decision(text: str, old_pin: str, pin: str, sha: str) -> str:
    text = re.sub(r"^ref: .*$", f"ref: {pin}", text, count=1, flags=re.M)
    text = re.sub(r"^local_sha: .*$", f"local_sha: {sha}", text, count=1, flags=re.M)
    text = re.sub(r"^# .*\b[Tt]agged\b.*$", f"# Tagged {pin} on contract-v3.", text, count=1, flags=re.M)
    return text.replace(old_pin, pin) if old_pin else text


def pin_of(pin_py: str) -> str:
    m = re.search(r'^PIN_REF = "(.*)"$', pin_py, re.M)
    return m.group(1) if m else ""


def field(text: str, name: str) -> str:
    m = re.search(rf"^{name}:\s*(\S+)", text, re.M)
    return m.group(1) if m else ""


class Release:
    def __init__(self, version: str, *, stable: bool, notes: Path | None, prayog: str | None,
                 run: Runner, root: Path = ROOT) -> None:
        self.version = version
        self.stable = stable
        self.notes = notes
        self.prayog = prayog
        self.run = run
        self.root = root
        self.tag = f"v{version}"
        self.branch = f"release/{self.tag}"
        self.base = STABLE_BASE if stable else RC_BASE
        self.cmd = f"scripts/release.py {version}" + (" --stable" if stable else "")

    # ---- guards -------------------------------------------------------
    def check_version(self) -> None:
        if not VERSION_RE.match(self.version):
            raise Refusal(f"{self.version!r} is not N.N.N or N.N.N-rc.N",
                          "pass the version without a leading v, e.g. 0.5.40-rc.8")
        is_rc = "-rc." in self.version
        if not is_rc and not self.stable:
            raise Refusal(f"{self.version} is a stable version and stable releases are protected",
                          "release an rc (N.N.N-rc.N) from contract-v3, or pass --stable to release from main")
        if is_rc and self.stable:
            raise Refusal(f"{self.version} is an rc; --stable is for N.N.N only",
                          "drop --stable (an rc is always a pre-release from contract-v3)")
        if self.prayog is not None and not PRAYOG_TAG_RE.match(self.prayog):
            raise Refusal(f"--prayog {self.prayog!r} is not a prayog-skills release tag",
                          "pass the tag, e.g. --prayog v3.0.0-rc.8 (a pin is a release tag, never a branch or SHA)")

    def check_pin(self, pin: str) -> None:
        """The pin is a prayog tag that exists, agrees with --prayog, and is stable for a stable release."""
        if self.prayog and pin != self.prayog:
            raise Refusal(f"PIN_REF is {pin!r}, not --prayog {self.prayog}",
                          f"re-run prepare, or set PIN_REF in {PIN_PY} and run scripts/sync_contract_lock.py {self.prayog}")
        if not PRAYOG_TAG_RE.match(pin):
            raise Refusal(f"PIN_REF {pin!r} is not a prayog-skills release tag",
                          "release prayog-skills first and pin its tag")
        if self.stable and "-rc." in pin:
            raise Refusal(f"stable {self.tag} would pin the prayog rc {pin}",
                          "release a stable prayog-skills first and pin it")
        if self.run.read("gh", "api", f"repos/{PRAYOG}/git/ref/tags/{pin}", "--jq", ".ref")[0] != 0:
            raise Refusal(f"prayog-skills tag {pin} does not exist",
                          f"release prayog-skills {pin} first (its scripts/release.py), then re-run")

    def check_clean(self) -> None:
        if self.run.out("git", "status", "--porcelain"):
            raise Refusal("the working tree has uncommitted changes",
                          "commit or stash them (git status), then re-run")

    def tag_exists(self) -> bool:
        local = self.run.read("git", "rev-parse", "-q", "--verify", f"refs/tags/{self.tag}")[0] == 0
        remote = self.run.out("git", "ls-remote", "--tags", "origin", f"refs/tags/{self.tag}")
        return local or bool(remote)

    def check_no_tag(self) -> None:
        if self.tag_exists():
            raise Refusal(f"tag {self.tag} already exists", "a released tag never moves; pick the next version")

    def show(self, ref: str, path: str) -> str:
        return self.run.out("git", "show", f"{ref}:{path}")

    def check_tree(self, ref: str, where: str) -> str:
        """Versions, pin, decisions and README agree at ref; returns the pin."""
        want = pep440(self.version)
        have = re.search(r'^version = "(.*)"$', self.show(ref, "pyproject.toml"), re.M)
        if not have or have.group(1) != want:
            raise Refusal(f"pyproject version on {where} is {have.group(1) if have else '?'!r}, not {want}",
                          f"set version = \"{want}\" in pyproject.toml on {self.branch} (prepare does it)")
        init = re.search(r'^__version__ = "(.*)"$', self.show(ref, "launchpad/__init__.py"), re.M)
        if not init or init.group(1) != want:
            raise Refusal(f"launchpad.__version__ on {where} is {init.group(1) if init else '?'!r}, not {want}",
                          f"set __version__ = \"{want}\" in launchpad/__init__.py on {self.branch}")
        pin = pin_of(self.show(ref, PIN_PY))
        self.check_pin(pin)
        texts = [self.show(ref, d) for d in DECISIONS]
        if texts[0] != texts[1]:
            raise Refusal(f"the two pin decisions differ on {where}",
                          f"copy {DECISIONS[0]} to {DECISIONS[1]} and commit")
        if field(texts[0], "ref") != pin:
            raise Refusal(f"pin decision ref on {where} is {field(texts[0], 'ref')!r}, not PIN_REF {pin}",
                          f"set ref: {pin} in both pin decisions (prepare does it)")
        readme = self.show(ref, "README.md")
        for name in (self.tag, pin):
            if name not in readme:
                raise Refusal(f"README.md on {where} does not name {name}",
                              f"name the kit tag {self.tag} and the pin {pin} in the README header on {self.branch}")
        return pin

    def merged_pr(self) -> tuple[int, str]:
        raw = self.run.out("gh", "pr", "list", "-R", REPO, "--state", "merged", "--head", self.branch,
                           "--json", "number,baseRefName,mergeCommit,headRefOid")
        prs = json.loads(raw or "[]")
        if not prs:
            raise Refusal(f"no merged pull request from {self.branch}",
                          "open it with the pr step and get it merged first", f"{self.cmd} pr --apply")
        pr = prs[0]
        if pr["baseRefName"] != self.base:
            raise Refusal(f"PR #{pr['number']} merged into {pr['baseRefName']}, not {self.base}",
                          f"release {'stable from main' if self.stable else 'an rc from contract-v3'} only; "
                          f"open a new {self.branch} PR against {self.base}")
        sha = (pr.get("mergeCommit") or {}).get("oid", "")
        parents = self.run.out("git", "rev-list", "--parents", "-n", "1", sha).split()
        if len(parents) != 3 or parents[2] != pr["headRefOid"]:
            raise Refusal(f"{sha[:7]} is not the merge commit of PR #{pr['number']} (squash or rebase merge)",
                          "release PRs land with a merge commit; re-open the release PR and merge it with a merge commit")
        if self.run.read("git", "merge-base", "--is-ancestor", sha, f"origin/{self.base}")[0] != 0:
            raise Refusal(f"{sha[:7]} is not on origin/{self.base}", f"run git fetch origin {self.base}, then re-run")
        return pr["number"], sha

    def check_notes(self, pin: str) -> None:
        if self.notes is None:
            raise Refusal("no release notes file given", "pass --notes FILE (the notes step writes a template)",
                          f"{self.cmd} notes --notes rn-{self.version}.md --apply")
        if not self.notes.is_file():
            raise Refusal(f"release notes {self.notes} do not exist",
                          "write them, or run the notes step with --apply for a template",
                          f"{self.cmd} notes --notes {self.notes} --apply")
        text = self.notes.read_text(encoding="utf-8")
        hits = sorted({m.group(0) for m in terms_pattern(self.root).finditer(text)})
        if hits:
            raise Refusal(f"release notes name a test programme: {', '.join(hits)}",
                          "use a neutral example (INIT-SHOP-012, shop-api / shop-web) and re-run")
        if "TODO" in text:
            raise Refusal("release notes still contain TODO", f"fill every TODO in {self.notes}")
        for name in (self.tag, pin):
            if name not in text:
                raise Refusal(f"release notes do not name {name}",
                              f"name the kit tag {self.tag} and the prayog pin {pin} in {self.notes}")

    def latest(self) -> str:
        rc, tag = self.run.read("gh", "api", f"repos/{REPO}/releases/latest", "--jq", ".tag_name")
        return tag if rc == 0 else ""

    def main_sha(self) -> str:
        return self.run.out("gh", "api", f"repos/{REPO}/commits/{STABLE_BASE}", "--jq", ".sha")

    def tag_commit(self) -> str:
        return self.run.out("gh", "api", f"repos/{REPO}/commits/{self.tag}", "--jq", ".sha")

    def need_prayog(self) -> str:
        if not self.prayog:
            raise Refusal("prepare needs the prayog-skills tag this release pins",
                          "pass --prayog TAG, e.g. --prayog v3.0.0-rc.8", f"{self.cmd} prepare --prayog <tag>")
        return self.prayog

    # ---- steps --------------------------------------------------------
    def prepare(self) -> list[str]:
        pin = self.need_prayog()
        self.check_clean()
        self.check_no_tag()
        self.check_pin(pin)
        self.run.out("git", "fetch", "-q", "origin", self.base)
        if self.run.read("git", "rev-parse", "-q", "--verify", f"refs/heads/{self.branch}")[0] == 0:
            raise Refusal(f"branch {self.branch} already exists locally",
                          f"continue on it with the pr step, or delete it (git branch -D {self.branch})",
                          f"{self.cmd} pr")
        old_pin = pin_of(self.show(f"origin/{self.base}", PIN_PY))
        old_kit = re.search(r'^version = "(.*)"$', self.show(f"origin/{self.base}", "pyproject.toml"), re.M)
        old_kit_tag = "v" + old_kit.group(1).replace("rc", "-rc.") if old_kit else ""
        sha = self.run.out("gh", "api", f"repos/{PRAYOG}/commits/{pin}", "--jq", ".sha")
        self.run.act("git", "switch", "-c", self.branch, f"origin/{self.base}")
        edits = {"pyproject.toml": lambda t: set_pyproject(t, self.version),
                 "launchpad/__init__.py": lambda t: set_init(t, self.version),
                 PIN_PY: lambda t: set_pin(t, pin),
                 **{d: (lambda t: set_decision(t, old_pin, pin, sha)) for d in DECISIONS}}
        for path, edit in edits.items():
            print(f"  {'write' if self.run.apply else 'would write':<10} {path}")
            if self.run.apply:
                p = self.root / path
                p.write_text(edit(p.read_text(encoding="utf-8")), encoding="utf-8")
        print(f"             {pep440(self.version)} · PIN_REF {pin} · local_sha {sha[:7]}")
        self.run.act(sys.executable, "scripts/sync_contract_lock.py", pin)
        self.run.act("git", "commit", "-q", "-m", f"chore: release {self.tag} pinning prayog-skills {pin}.",
                     "--", *BUMPED)
        stale = []
        if self.run.apply:
            patterns = [arg for old in (old_kit_tag, old_pin) if old for arg in ("-e", old)]
            rc, out = self.run.read("git", "grep", "-l", *patterns, "--", ".", ":!CHANGELOG.md")
            stale = out.splitlines() if rc == 0 else []
        lines = [f"Add `## [{self.version}]` to CHANGELOG.md and name {self.tag} and {pin} in README.md."]
        if stale:
            lines.append(f"Still naming {old_kit_tag} / {old_pin}: {', '.join(stale)}")
        return lines + ["Commit on the branch, then:", f"{self.cmd} pr --prayog {pin}"]

    def pr(self) -> list[str]:
        self.check_clean()
        self.check_no_tag()
        head = self.run.out("git", "rev-parse", "--abbrev-ref", "HEAD")
        if head != self.branch:
            raise Refusal(f"on branch {head}, not {self.branch}", f"git switch {self.branch} (or run prepare)",
                          f"{self.cmd} prepare --prayog <tag> --apply")
        self.run.out("git", "fetch", "-q", "origin", self.base)
        if self.run.read("git", "merge-base", "--is-ancestor", f"origin/{self.base}", "HEAD")[0] != 0:
            raise Refusal(f"{self.branch} is not based on the tip of origin/{self.base}",
                          f"git rebase origin/{self.base}, then re-run")
        pin = self.check_tree("HEAD", self.branch)
        rc, out = self.run.read(sys.executable, "scripts/sync_contract_lock.py", "--check", pin)
        if rc != 0:
            raise Refusal(f"the shipped contract lock is not prayog-skills@{pin}: {out.splitlines()[-1] if out else rc}",
                          f"run scripts/sync_contract_lock.py {pin} and commit the lock and decisions")
        changelog = self.show("HEAD", "CHANGELOG.md")
        if not re.search(rf"^## \[{re.escape(self.version)}\]", changelog, re.M):
            raise Refusal(f"CHANGELOG.md has no `## [{self.version}]` section",
                          f"add it under [Unreleased] on {self.branch} and commit")
        self.run.act("git", "push", "-q", "-u", "origin", self.branch)
        self.run.act("gh", "pr", "create", "-R", REPO, "--base", self.base, "--head", self.branch,
                     "--title", f"release: {self.tag}",
                     "--body", f"Release {self.tag} pinning prayog-skills {pin}: versions, pin, contract lock, "
                               f"README, CHANGELOG. Merge with a merge commit; then `{self.cmd} tag --apply`.")
        return ["Get the PR reviewed and merged with a merge commit, then:", f"{self.cmd} tag"]

    def tag_step(self) -> list[str]:
        self.check_clean()
        self.check_no_tag()
        self.run.out("git", "fetch", "-q", "origin", self.base)
        number, sha = self.merged_pr()
        pin = self.check_tree(sha, f"merge commit {sha[:7]}")
        print(f"  verified   PR #{number} merge commit {sha[:7]} on {self.base}, pins {pin}")
        self.run.act("git", "tag", "-a", self.tag, sha, "-m", f"{self.tag} (prayog-skills {pin})")
        self.run.act("git", "push", "-q", "origin", f"refs/tags/{self.tag}")
        return [f"{self.cmd} notes --notes rn-{self.version}.md --apply   (then fill it)",
                f"{self.cmd} publish --notes rn-{self.version}.md"]

    def pin_for_notes(self) -> str:
        if self.prayog:
            return self.prayog
        return pin_of(self.run.out("gh", "api", f"repos/{REPO}/contents/{PIN_PY}?ref={self.tag}",
                                   "-H", "Accept: application/vnd.github.raw"))

    def notes_step(self) -> list[str]:
        if self.notes is not None and not self.notes.exists():
            print(f"  {'write' if self.run.apply else 'would write':<10} {self.notes} from the template")
            if self.run.apply:
                pin = self.prayog or "<prayog tag>"
                self.notes.write_text(NOTES_TEMPLATE.format(pin=pin, repo=REPO, tag=self.tag,
                                                            pep=pep440(self.version)), encoding="utf-8")
                return [f"Fill every TODO in {self.notes}, then:", f"{self.cmd} notes --notes {self.notes}"]
            return [f"{self.cmd} notes --notes {self.notes} --apply"]
        pin = self.pin_for_notes()
        self.check_notes(pin)
        print(f"  checked    {self.notes}: names {self.tag} and {pin}, no TODO, no test programme names")
        return [f"{self.cmd} publish --notes {self.notes}"]

    def publish(self) -> list[str]:
        if not self.tag_exists():
            raise Refusal(f"tag {self.tag} does not exist", "tag the release PR merge commit first",
                          f"{self.cmd} tag --apply")
        _, sha = self.merged_pr()
        if self.tag_commit() != sha:
            raise Refusal(f"tag {self.tag} is not on the merge commit {sha[:7]} of {self.branch}",
                          "delete the stray tag (git push origin :refs/tags/TAG) and re-run the tag step")
        if self.run.read("gh", "release", "view", self.tag, "-R", REPO, "--json", "tagName")[0] == 0:
            raise Refusal(f"release {self.tag} already exists", "a published release is not re-created",
                          f"{self.cmd} verify")
        pin = self.check_tree(sha, f"merge commit {sha[:7]}")
        self.check_notes(pin)
        latest, main = self.latest(), self.main_sha()
        print(f"  before     Latest = {latest or '(none)'}, {STABLE_BASE} = {main[:7]}")
        kind = ["--latest"] if self.stable else ["--prerelease", "--latest=false"]
        self.run.act("gh", "release", "create", self.tag, "-R", REPO, "--verify-tag", "--title", self.tag,
                     "--notes-file", str(self.notes), *kind)
        if self.run.apply and not self.stable:
            after_latest, after_main = self.latest(), self.main_sha()
            if after_latest != latest:
                raise Refusal(f"Latest moved from {latest} to {after_latest}",
                              f"restore it now: gh release edit {latest} -R {REPO} --latest")
            if after_main != main:
                raise Refusal(f"{STABLE_BASE} moved from {main[:7]} to {after_main[:7]}",
                              f"find who pushed to {STABLE_BASE} and restore {main[:7]}; a release never moves it")
            print(f"  checked    Latest still {latest}, {STABLE_BASE} still {main[:7]}")
        return [f"{self.cmd} verify"]

    def verify(self) -> list[str]:
        rc, raw = self.run.read("gh", "release", "view", self.tag, "-R", REPO, "--json", "isPrerelease,tagName")
        if rc != 0:
            raise Refusal(f"release {self.tag} does not exist", "publish it first",
                          f"{self.cmd} publish --notes rn-{self.version}.md")
        pre = json.loads(raw)["isPrerelease"]
        latest = self.latest()
        sha = self.tag_commit()
        if self.stable:
            if pre or latest != self.tag:
                raise Refusal(f"stable {self.tag} is {'a pre-release' if pre else 'published'} and Latest is {latest}",
                              f"gh release edit {self.tag} -R {REPO} --prerelease=false --latest")
        else:
            if not pre:
                raise Refusal(f"{self.tag} is not marked pre-release",
                              f"gh release edit {self.tag} -R {REPO} --prerelease --latest=false")
            if latest == self.tag:
                raise Refusal(f"Latest is the rc {self.tag}",
                              f"point Latest back at the stable release: gh release edit <stable tag> -R {REPO} --latest")
            status = self.run.out("gh", "api", f"repos/{REPO}/compare/{STABLE_BASE}...{sha}", "--jq", ".status")
            if status in ("behind", "identical"):
                raise Refusal(f"{STABLE_BASE} contains the rc commit {sha[:7]} (compare: {status})",
                              f"an rc never lands on {STABLE_BASE}; restore {STABLE_BASE} to the last stable release")
        print(f"  checked    {self.tag} {'stable' if self.stable else 'pre-release'}, Latest = {latest or '(none)'}"
              + ("" if self.stable else f", {STABLE_BASE} does not contain {sha[:7]}"))
        with tempfile.TemporaryDirectory() as tmp:
            venv = Path(tmp) / "venv"
            self.run.out(sys.executable, "-m", "venv", str(venv))
            self.run.out(str(venv / "bin" / "pip"), "install", "-q", f"git+https://github.com/{REPO}@{self.tag}")
            version = self.run.out(str(venv / "bin" / "launchpad"), "--version")
            if pep440(self.version) not in version.split():
                raise Refusal(f"a clean install of {self.tag} reports {version!r}",
                              "the tag is on the wrong commit; stop and ask the release decider")
            pin = self.run.out(str(venv / "bin" / "python"), "-c",
                               "from launchpad.v3.pin import PIN_REF; print(PIN_REF)")
            self.check_pin(pin)
        print(f"  checked    clean install of {self.tag}: launchpad {pep440(self.version)}, PIN_REF {pin} (tag exists)")
        return [f"Announce {self.tag} (pins prayog-skills {pin}): programmes run",
                "launchpad --client <id> apply-harness --meta (dry run first)."]


def main(argv: list[str] | None = None, run: Runner | None = None, root: Path = ROOT) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version")
    ap.add_argument("step", choices=STEPS)
    ap.add_argument("--prayog", help="prayog-skills tag this release pins (required for prepare)")
    ap.add_argument("--apply", action="store_true", help="act (default: dry run that prints every action)")
    ap.add_argument("--stable", action="store_true", help="a stable N.N.N release from main (protected)")
    ap.add_argument("--notes", type=Path, help="release notes file (notes, publish)")
    args = ap.parse_args(argv)
    rel = Release(args.version, stable=args.stable, notes=args.notes, prayog=args.prayog,
                  run=run or Runner(args.apply), root=root)
    mode = "apply" if rel.run.apply else "dry run"
    print(f"release {rel.tag} · {args.step} · {mode} · base {rel.base}")
    try:
        rel.check_version()
        step = {"prepare": rel.prepare, "pr": rel.pr, "tag": rel.tag_step, "notes": rel.notes_step,
                "publish": rel.publish, "verify": rel.verify}[args.step]
        nxt = step()
    except Refusal as r:
        print(f"REFUSED  {r}")
        next_box([r.next_cmd] if r.next_cmd else [f"Fix the above, then: {rel.cmd} {args.step}"])
        return 1
    checked_notes = args.step == "notes" and rel.notes is not None and rel.notes.exists()
    if not rel.run.apply and args.step != "verify" and not checked_notes:
        extra = (f" --prayog {rel.prayog}" if rel.prayog else "") + (f" --notes {rel.notes}" if rel.notes else "")
        nxt = [f"Dry run clean. Act with: {rel.cmd} {args.step}{extra} --apply"]
    next_box(nxt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
