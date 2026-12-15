"""scripts/release.py guards a launchpad release: rc only from contract-v3, pre-release only, Latest and main
untouched, and the README and notes name the contracts this launchpad sets up. Launchpad pins no prayog-skills
release, so nothing here names one.

git and gh are mocked; nothing here touches the network or a real repo."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("release", ROOT / "scripts" / "release.py")
release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release)

SHA = "a" * 40
HEAD = "b" * 40
PARENT = "c" * 40
V = "0.5.41-rc.1"
TAG = f"v{V}"
CONTRACT = "sdd-delivery/v3"
PYPROJECT = '[project]\nname = "launchpad"\nversion = "0.5.41rc1"\n'
INIT = '"""Launchpad.\n\nv0.5.41-rc.1 — sdd-delivery/v3.\n"""\n\n__version__ = "0.5.41rc1"\n'
CONTRACT_PY = f'LOCK_NAME = "x"\nSUPPORTED_CONTRACTS = ("{CONTRACT}",)\n'
README = f"sets up any prayog-skills release whose contract is **`{CONTRACT}`**.\n"
CHANGELOG = f"## [Unreleased]\n\n## [{V}] — 2026-12-16\n"
PR_JSON = f'[{{"number":9,"baseRefName":"contract-v3","mergeCommit":{{"oid":"{SHA}"}},"headRefOid":"{HEAD}"}}]'

DEFAULTS: dict[str, object] = {
    r"^git status --porcelain": (0, ""),
    r"^git rev-parse -q --verify refs/": (1, ""),
    r"^git ls-remote --tags": (0, ""),
    r"^git fetch": (0, ""),
    r"^git rev-parse --abbrev-ref HEAD": (0, f"release/{TAG}"),
    r"^git merge-base --is-ancestor": (0, ""),
    r"^git show \S+:pyproject.toml": (0, PYPROJECT),
    r"^git show \S+:launchpad/__init__.py": (0, INIT),
    r"^git show \S+:launchpad/v3/contract.py": (0, CONTRACT_PY),
    r"^git show \S+:README.md": (0, README),
    r"^git show \S+:CHANGELOG.md": (0, CHANGELOG),
    r"^git rev-list --parents": (0, f"{SHA} {PARENT} {HEAD}"),
    r"^gh pr list": (0, PR_JSON),
    r"^gh api repos/\S+/releases/latest": (0, "v0.5.38"),
    r"^gh api repos/\S+/commits/main": (0, "d" * 40),
    rf"^gh api repos/\S+/commits/{re.escape(TAG)}": (0, SHA),
    r"^gh api repos/\S+/compare/": (0, "diverged"),
    r"^gh api repos/\S+/contents/launchpad/v3/contract.py": (0, CONTRACT_PY),
    r"^gh release view .* isPrerelease": (0, '{"isPrerelease":true,"tagName":"%s"}' % TAG),
    r"^gh release view": (1, "release not found"),
    r" -m venv ": (0, ""),
    r"/bin/pip install": (0, ""),
    r"/bin/launchpad --version": (0, "launchpad 0.5.41rc1"),
    r"/bin/python -c": (0, CONTRACT),
}


class FakeRunner(release.Runner):
    """Answers commands from a table of regex → (rc, out); a list answers successive calls."""

    def __init__(self, apply: bool, table: dict[str, object]) -> None:
        super().__init__(apply, ROOT)
        self.table = {**table, **{k: v for k, v in DEFAULTS.items() if k not in table}}  # overrides match first
        self.ran: list[str] = []

    def _exec(self, cmd: list[str]) -> tuple[int, str]:
        line = " ".join(cmd)
        self.ran.append(line)
        for pattern, answer in self.table.items():
            if re.search(pattern, line):
                if isinstance(answer, list):
                    return answer.pop(0) if len(answer) > 1 else answer[0]
                return answer
        raise AssertionError(f"unexpected command: {line}")


def run(argv: list[str], table: dict[str, object] | None = None, root: Path = ROOT):
    fake = FakeRunner("--apply" in argv, table or {})
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = release.main(argv, run=fake, root=root)
    return rc, buf.getvalue(), fake


ACT = re.compile(r"^(git (switch|commit|tag|push)|gh (pr create|release create)|\S*python\S* scripts/sync_contract_lock.py v)")


def acts(fake: FakeRunner) -> list[str]:
    return [line for line in fake.ran if ACT.match(line)]


def run(argv: list[str], table: dict[str, object] | None = None, root: Path = ROOT):
    fake = FakeRunner("--apply" in argv, table or {})
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = release.main(argv, run=fake, root=root)
    return rc, buf.getvalue(), fake


ACT = re.compile(r"^(git (switch|commit|tag|push)|gh (pr create|release create))")


def acts(fake: FakeRunner) -> list[str]:
    return [line for line in fake.ran if ACT.match(line)]


# ---- version guards ----------------------------------------------------------
def test_stable_version_is_refused_without_the_stable_flag() -> None:
    rc, out, _ = run(["0.5.41", "prepare"])
    assert rc == 1 and "stable releases are protected" in out and "--stable" in out


def test_stable_flag_with_an_rc_is_refused() -> None:
    rc, out, _ = run([V, "prepare", "--stable"])
    assert rc == 1 and "drop --stable" in out


def test_launchpad_releases_on_its_own_line_with_no_prayog_flag() -> None:
    with pytest.raises(SystemExit):
        with contextlib.redirect_stderr(io.StringIO()):
            release.main([V, "prepare", "--prayog", "v3.0.0-rc.9"], run=FakeRunner(False, {}))
    assert "prayog" not in release.BUMPED and not hasattr(release, "PIN_PY")


@pytest.mark.parametrize("version,pep", [("0.5.40-rc.8", "0.5.40rc8"), ("0.5.41", "0.5.41")])
def test_pep440_spelling(version: str, pep: str) -> None:
    assert release.pep440(version) == pep


def test_pure_edits_bump_versions_and_read_the_supported_contracts() -> None:
    assert 'version = "0.5.41rc2"' in release.set_pyproject(PYPROJECT, "0.5.41-rc.2")
    init = release.set_init(INIT, "0.5.41-rc.2")
    assert '__version__ = "0.5.41rc2"' in init and "v0.5.41-rc.2 — sdd" in init
    assert release.contracts_of(CONTRACT_PY) == [CONTRACT]
    assert release.contracts_of('SUPPORTED_CONTRACTS = ("a/v3", "a/v4")\n') == ["a/v3", "a/v4"]


# ---- prepare -----------------------------------------------------------------
def test_prepare_dry_run_prints_every_action_and_changes_nothing() -> None:
    rc, out, fake = run([V, "prepare"])
    assert rc == 0, out
    assert f"would run  git switch -c release/{TAG} origin/contract-v3" in out
    assert "would write pyproject.toml" in out and "would write launchpad/__init__.py" in out
    assert acts(fake) == []


def _old_tree(tmp_path: Path, pyproject: str, init: str) -> None:
    for path, text in {"pyproject.toml": pyproject, "launchpad/__init__.py": init}.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)


def test_prepare_apply_writes_the_versions(tmp_path: Path) -> None:
    older = (PYPROJECT.replace("rc1", "rc0"), INIT.replace("rc1", "rc0").replace("rc.1", "rc.0"))
    _old_tree(tmp_path, *older)
    table = {r"^git (switch|commit)": (0, ""), r"^git grep": (1, ""), r"^git diff --quiet": (1, ""),
             r"^git show origin/\S+:pyproject.toml": (0, older[0])}
    rc, out, fake = run([V, "prepare", "--apply"], table, root=tmp_path)
    assert rc == 0, out
    assert 'version = "0.5.41rc1"' in (tmp_path / "pyproject.toml").read_text()
    assert '__version__ = "0.5.41rc1"' in (tmp_path / "launchpad/__init__.py").read_text()
    assert acts(fake) == [f"git switch -c release/{TAG} origin/contract-v3",
                          f"git commit -q -m chore: release {TAG}. -- pyproject.toml launchpad/__init__.py"]


def test_prepare_keeps_a_version_already_set_and_commits_nothing(tmp_path: Path) -> None:
    """rc.9 needed an empty commit when the base already carried the version: now prepare says so and goes on."""
    _old_tree(tmp_path, PYPROJECT, INIT)
    table = {r"^git switch": (0, ""), r"^git grep": (1, ""), r"^git diff --quiet": (0, "")}
    rc, out, fake = run([V, "prepare", "--apply"], table, root=tmp_path)
    assert rc == 0, out
    assert "0.5.41rc1 is already set on contract-v3: nothing to commit" in out
    assert not any(a.startswith("git commit") for a in acts(fake))


def test_prepare_refuses_dirty_tree_and_existing_tag() -> None:
    rc, out, _ = run([V, "prepare"], {r"^git status": (0, " M pyproject.toml")})
    assert rc == 1 and "commit or stash" in out
    rc, out, _ = run([V, "prepare"], {r"^git ls-remote": (0, f"{SHA}\trefs/tags/{TAG}")})
    assert rc == 1 and "never moves" in out


# ---- pr ----------------------------------------------------------------------
def test_pr_dry_run_opens_against_contract_v3_naming_the_contracts() -> None:
    rc, out, fake = run([V, "pr"])
    assert rc == 0, out
    assert "gh pr create -R drivestream-lab/launchpad --base contract-v3" in out
    assert f"Release {TAG} (sets up {CONTRACT})" in out
    assert acts(fake) == []


@pytest.mark.parametrize("override,expect", [
    ({r"^git show \S+:pyproject.toml": (0, PYPROJECT.replace("rc1", "rc0"))}, "pyproject version"),
    ({r"^git show \S+:launchpad/__init__.py": (0, INIT.replace('"0.5.41rc1"', '"0.5.41rc0"'))}, "__version__"),
    ({r"^git show \S+:launchpad/v3/contract.py": (0, "LOCK_NAME = 'x'\n")}, "declares no SUPPORTED_CONTRACTS"),
    ({r"^git show \S+:README.md": (0, f"Kit tag {TAG}.")}, f"does not name the contract {CONTRACT}"),
    ({r"^git show \S+:CHANGELOG.md": (0, "## [Unreleased]\n")}, f"## [{V}]"),
    ({r"^git rev-parse --abbrev-ref HEAD": (0, "contract-v3")}, f"git switch release/{TAG}"),
    ({r"^git merge-base": (1, "")}, "git rebase origin/contract-v3"),
])
def test_pr_refusals_name_the_fix(override: dict, expect: str) -> None:
    rc, out, fake = run([V, "pr", "--apply"], override)
    assert rc == 1, out
    assert expect in out
    assert acts(fake) == []


# ---- tag ---------------------------------------------------------------------
def test_tag_tags_the_verified_merge_commit() -> None:
    rc, out, fake = run([V, "tag", "--apply"], {r"^git (tag|push)": (0, "")})
    assert rc == 0, out
    assert acts(fake) == [f"git tag -a {TAG} {SHA} -m {TAG} (sets up {CONTRACT})", f"git push -q origin refs/tags/{TAG}"]


@pytest.mark.parametrize("override,expect", [
    ({r"^gh pr list": (0, PR_JSON.replace("contract-v3", "main"))}, "not contract-v3"),
    ({r"^git rev-list --parents": (0, f"{SHA} {PARENT}")}, "merge commit"),
    ({r"^gh pr list": (0, "[]")}, f"scripts/release.py {V} pr --apply"),
    ({r"^git show \S+:README.md": (0, "no contract")}, f"does not name the contract {CONTRACT}"),
])
def test_tag_refusals(override: dict, expect: str) -> None:
    rc, out, fake = run([V, "tag", "--apply"], override)
    assert rc == 1 and expect in out, out
    assert acts(fake) == []


# ---- notes -------------------------------------------------------------------
def _term(name: str) -> str:
    return next(t.strip() for t in (ROOT / "tests" / name).read_text().splitlines()
                if t.strip() and not t.startswith("#"))


@pytest.mark.parametrize("text,expect", [
    (f"{TAG} sets up {CONTRACT}; walked on {_term('programme-terms.txt')}.", "test programme"),
    (f"{TAG} sets up {CONTRACT}; re-applied to {_term('release-notes-terms.txt')}.", "test programme"),
    (f"{TAG} sets up {CONTRACT}\n- TODO", "TODO"),
    (f"{TAG} only.", f"do not name {CONTRACT}"),
])
def test_notes_refusals(tmp_path: Path, text: str, expect: str) -> None:
    rn = tmp_path / "rn.md"
    rn.write_text(text)
    rc, out, _ = run([V, "notes", "--notes", str(rn)])
    assert rc == 1 and expect in out, out


def test_notes_template_then_clean_notes(tmp_path: Path) -> None:
    rn = tmp_path / "rn.md"
    rc, out, _ = run([V, "notes", "--notes", str(rn), "--apply"])
    assert rc == 0 and CONTRACT in rn.read_text() and "0.5.41rc1" in rn.read_text()
    assert "Pins" not in rn.read_text()
    rn.write_text(f"Pre-release {TAG}; sets up {CONTRACT}. Example: INIT-SHOP-012.")
    rc, out, _ = run([V, "notes", "--notes", str(rn)])
    assert rc == 0, out


# ---- publish -----------------------------------------------------------------
@pytest.fixture()
def notes(tmp_path: Path) -> Path:
    rn = tmp_path / "rn.md"
    rn.write_text(f"Pre-release {TAG}; sets up {CONTRACT}.")
    return rn


TAGGED = {r"^git ls-remote": (0, f"{SHA}\trefs/tags/{TAG}"), r"^gh release create": (0, "")}


def test_rc_is_always_prerelease_and_never_latest(notes: Path) -> None:
    rc, out, _ = run([V, "publish", "--notes", str(notes)], TAGGED)
    assert rc == 0, out
    assert re.search(rf"would run  gh release create {re.escape(TAG)} .*--verify-tag .*--prerelease --latest=false", out)


def test_publish_fails_when_latest_moves(notes: Path) -> None:
    table = dict(TAGGED, **{r"^gh api repos/\S+/releases/latest": [(0, "v0.5.38"), (0, TAG)]})
    rc, out, _ = run([V, "publish", "--notes", str(notes), "--apply"], table)
    assert rc == 1 and "Latest moved" in out and "gh release edit v0.5.38" in out


def test_publish_fails_when_main_moves(notes: Path) -> None:
    table = dict(TAGGED, **{r"^gh api repos/\S+/commits/main": [(0, "d" * 40), (0, "e" * 40)]})
    rc, out, _ = run([V, "publish", "--notes", str(notes), "--apply"], table)
    assert rc == 1 and "main moved" in out


def test_publish_refuses_a_tag_off_the_merge_commit(notes: Path) -> None:
    table = dict(TAGGED, **{rf"^gh api repos/\S+/commits/{re.escape(TAG)}": (0, "f" * 40)})
    rc, out, fake = run([V, "publish", "--notes", str(notes), "--apply"], table)
    assert rc == 1 and "not on the merge commit" in out
    assert acts(fake) == []


# ---- verify ------------------------------------------------------------------
def test_verify_checks_a_clean_install() -> None:
    rc, out, fake = run([V, "verify"])
    assert rc == 0, out
    assert any(f"pip install -q git+https://github.com/drivestream-lab/launchpad@{TAG}" in line for line in fake.ran)
    assert f"clean install of {TAG}: launchpad 0.5.41rc1, sets up {CONTRACT}" in out


@pytest.mark.parametrize("override,expect", [
    ({r"^gh api repos/\S+/releases/latest": (0, TAG)}, "--latest"),
    ({r"^gh api repos/\S+/compare/": (0, "identical")}, "main contains"),
    ({r"/bin/launchpad --version": (0, "launchpad 0.5.41rc0")}, "clean install"),
    ({r"/bin/python -c": (0, "")}, "sets up no contract"),
    ({r"^gh release view .* isPrerelease": (0, '{"isPrerelease":false,"tagName":"x"}')}, "--prerelease"),
])
def test_verify_failures(override: dict, expect: str) -> None:
    rc, out, _ = run([V, "verify"], override)
    assert rc == 1 and expect in out, out


def test_every_refusal_ends_with_next() -> None:
    rc, out, _ = run([V, "tag"], {r"^gh pr list": (0, "[]")})
    refusal = next(line for line in out.splitlines() if line.startswith("REFUSED"))
    assert rc == 1 and " — " in refusal and "NEXT:" in out
