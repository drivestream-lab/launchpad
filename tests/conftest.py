"""A programme on disk: remotes as bare repos, a meta clone on its integration branch holding the setup file and
prayog's example delivery files, a pin of prayog-skills whose renderer returns prayog's golden manifests (and
records the setup facts it was given), and a fake GitHub. Nothing touches the network."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from fakegh import FakeGitHub

PRAYOG = Path(__file__).parent / "fixtures" / "prayog"
ORG = "example-org"

SETUP = """apiVersion: launchpad/v1
kind: Setup
org: example-org
code_host: github
prayog: {source: PIN, ref: REF}
branches: {integration: develop, release: main}
board: {name: example-org Board}
teams: [pm-team, pe-team, backend-devs]
evaluator: {credential: app, app: example-prayog}
stacks:
  python-backend:
    ci_checks: {integration: [ci], feature: [ci], release: [ci]}
repos:
  example-meta: {role: meta, stack: meta-pm, visibility: public, teams: {pm-team: maintain}}
  example-api:
    role: service
    stack: python-backend
    visibility: public
    teams: {backend-devs: push}
    code_owners_extra: ["/migrations/ @backend-devs"]
"""

RENDERER = '''#!/usr/bin/env python3
"""A pin's renderer for tests: records the facts and returns the golden manifest of the repo; `ids propose` gives
the next {KIND}-EX-{nnn} over the ids in the text and --existing."""
import json, re, sys
from pathlib import Path
if sys.argv[1] == "ids":
    kind = sys.argv[sys.argv.index("--kind") + 1].upper()
    text = sys.stdin.read() + " " + " ".join(a for i, a in enumerate(sys.argv) if sys.argv[i - 1] == "--existing")
    n = max([int(x) for x in re.findall(kind + r"-EX-(\\d{3})", text)] or [0]) + 1
    print(json.dumps({"id": f"{kind}-EX-{n:03d}"}))
    sys.exit(0)
args = dict(zip(sys.argv[2::2], sys.argv[3::2]))
here = Path(__file__).resolve().parent.parent
facts = json.loads(Path(args["--facts"]).read_text())
(here / "seen").mkdir(exist_ok=True)
(here / "seen" / (args["--repo"] + ".json")).write_text(json.dumps({"facts": facts, "meta": args["--meta"]}))
golden = here / "manifests" / (args["--repo"] + ".json")
if args["--repo"] not in facts["repos"] or not golden.is_file():
    print("FAIL  " + args["--repo"] + ": not a repo of the setup facts — add it", file=sys.stderr)
    sys.exit(1)
print(golden.read_text())
'''


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def make_pin(root: Path, version: str, *, manifest_schema: int = 2, edit=None) -> Path:
    """A prayog-skills repo tagged v<version>: VERSION, the lock, bin/prayog, the skills the manifests name."""
    pin = root / "prayog-skills"
    if not pin.exists():
        pin.mkdir(parents=True)
        git(pin, "init", "-q", "-b", "main")
    (pin / "VERSION").write_text(version + "\n")
    (pin / "delivery-contract.lock.json").write_text(json.dumps({"contract": "sdd-delivery/v3",
                                                                 "manifest_schema": manifest_schema}))
    (pin / "bin").mkdir(exist_ok=True)
    (pin / "bin" / "prayog").write_text(RENDERER)
    (pin / "manifests").mkdir(exist_ok=True)
    for name in ("example-api", "example-meta"):
        m = json.loads((PRAYOG / f"{name}.json").read_text())
        m["manifest_schema"] = manifest_schema
        if edit:
            edit(name, m)
        (pin / "manifests" / f"{name}.json").write_text(json.dumps(m))
        for skill in [*m["skills"]["skills"], *m["skills"]["extra"]]:
            (pin / "skills" / skill).mkdir(parents=True, exist_ok=True)
            (pin / "skills" / skill / "SKILL.md").write_text(f"# {skill}\n")
    (pin / ".gitignore").write_text("seen/\n")
    git(pin, "add", "-A")
    git(pin, "commit", "-q", "--allow-empty", "-m", version)
    git(pin, "tag", f"v{version}")
    return pin


@dataclass
class World:
    root: Path
    meta: Path
    pin: Path
    gh: FakeGitHub

    def setup_text(self) -> str:
        return (self.meta / ".prayog" / f"setup-{ORG}.yaml").read_text()

    def write_setup(self, text: str, commit: bool = True) -> None:
        (self.meta / ".prayog" / f"setup-{ORG}.yaml").write_text(text)
        if commit:
            git(self.meta, "commit", "-qam", "setup")


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test", "GIT_COMMITTER_NAME": "t",
                 "GIT_COMMITTER_EMAIL": "t@example.test", "GIT_CONFIG_GLOBAL": str(tmp_path / "gitconfig"),
                 "GIT_ALLOW_PROTOCOL": "file"}.items():
        monkeypatch.setenv(k, v)
    (tmp_path / "gitconfig").write_text("[protocol \"file\"]\n\tallow = always\n[init]\n\tdefaultBranch = main\n")
    monkeypatch.setenv("LAUNCHPAD_CACHE", str(tmp_path / "cache"))
    from launchpad import pins
    monkeypatch.setattr(pins, "CACHE", tmp_path / "cache" / "prayog")


@pytest.fixture
def world(tmp_path, monkeypatch) -> World:
    remotes = tmp_path / "remotes"
    monkeypatch.setenv("LAUNCHPAD_GIT_BASE", f"file://{remotes}")
    pin = make_pin(tmp_path / "upstream", "3.0.0-rc.9.1")
    gh = FakeGitHub(remotes, ORG)
    # a person stored the App's key in each repo's environment (launchpad creates the environment)
    gh.env_secrets |= {(r, "prayog", "PRAYOG_APP_KEY") for r in ("example-meta", "example-api", "example-web")}
    gh.members.update({"pm-team": ["pm"], "pe-team": ["pe"]})
    files = {f".prayog/{p.name}": p.read_text() for p in (PRAYOG / ".prayog").iterdir()}
    files[f".prayog/setup-{ORG}.yaml"] = SETUP.replace("PIN", str(pin)).replace("REF", "v3.0.0-rc.9.1")
    gh.add_repo("example-meta", files=files, branch="develop")
    ws = tmp_path / "ws"
    ws.mkdir()
    git(ws, "clone", "-q", str(gh.bare("example-meta")), "example-meta")
    return World(tmp_path, ws / "example-meta", pin, gh)


def load(world: World):
    from launchpad import programme
    return programme.load(world.meta, world.gh)


@pytest.fixture
def real_prayog() -> Path:
    """The sibling prayog-skills checkout, for the end-to-end contract test (skipped without one)."""
    p = Path(__file__).resolve().parents[2] / "prayog-skills"
    if not (p / "bin" / "prayog").is_file():
        pytest.skip("no prayog-skills checkout beside launchpad")
    return p

