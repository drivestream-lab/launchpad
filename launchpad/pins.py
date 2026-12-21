"""Each repo's prayog-skills pin: fetched once per commit into a cache, then its own renderer, run as a separate
process (`bin/prayog render-setup`), turns the setup facts and the meta repo's delivery files into that repo's
manifest. Launchpad never imports prayog and never interprets what the manifest says."""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from launchpad.setup_file import Pin, Setup, SetupError

# The manifest_schema versions this launchpad applies.
SUPPORTED_MANIFEST_SCHEMAS = (2,)
LOCK_FILE = "delivery-contract.lock.json"
# The manifest keys launchpad applies; a pin whose manifest lacks one is refused, naming them.
MANIFEST_KEYS = ("files", "owned", "skills", "protected_branches", "default_branch", "labels", "board", "github",
                 "evaluator", "change_request", "manual_steps")
# The credential kinds this launchpad provisions, and the access levels it compares (each covers those below it).
CREDENTIAL_KINDS = ("app", "token")
ACCESS_LEVELS = ("read", "write", "admin")
CACHE = Path(os.environ.get("LAUNCHPAD_CACHE", Path.home() / ".cache" / "launchpad")) / "prayog"


class RenderError(RuntimeError):
    pass


def _git(*args: str, cwd: Path | None = None) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RenderError(f"git {' '.join(args)}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


@dataclass
class Checkout:
    """A pin checked out at one commit."""
    pin: Pin
    sha: str
    path: Path

    @property
    def version(self) -> str:
        return (self.path / "VERSION").read_text(encoding="utf-8").strip()

    @property
    def manifest_schema(self) -> int:
        """The one key launchpad reads from the pin's lock (prayog docs/setup-interface.md)."""
        lock = json.loads((self.path / LOCK_FILE).read_text(encoding="utf-8"))
        return int(lock.get("manifest_schema") or 0)


def fetch(pin: Pin, cache: Path = CACHE) -> Checkout:
    """The pin at its commit, checked out once per commit under the cache (a local path works as a source)."""
    src = cache / ("src-" + hashlib.sha256(pin.source.encode()).hexdigest()[:16])
    if not (src / "HEAD").is_file():
        src.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "-q", "--bare", pin.source, str(src))
    _git("fetch", "-q", "--tags", "--force", pin.source, "+refs/heads/*:refs/heads/*", cwd=src)
    try:
        sha = _git("rev-parse", "--verify", f"{pin.ref}^{{commit}}", cwd=src)
    except RenderError:
        raise SetupError(f"prayog pin {pin.ref}", f"is not a tag, branch or commit of {pin.source}",
                         "set prayog.ref to a release of prayog-skills") from None
    dest = cache / sha
    if not (dest / "bin" / "prayog").is_file():
        dest.mkdir(parents=True, exist_ok=True)
        tar = subprocess.run(["git", "archive", sha], cwd=src, capture_output=True, check=True).stdout
        subprocess.run(["tar", "-x", "-C", str(dest)], input=tar, check=True)
    return Checkout(pin, sha, dest)


def check_schemas(checkouts: dict[str, Checkout]) -> None:
    """Every pin speaks a manifest_schema this launchpad applies, and the programme does not mix them."""
    for repo, co in checkouts.items():
        if co.manifest_schema not in SUPPORTED_MANIFEST_SCHEMAS:
            raise SetupError(f"repos.{repo}.prayog", f"its pin {co.pin.ref} speaks manifest_schema {co.manifest_schema}",
                             f"this launchpad applies {', '.join(map(str, SUPPORTED_MANIFEST_SCHEMAS))}: "
                             f"upgrade launchpad, or pin a prayog release of a supported schema")
    schemas = {co.manifest_schema for co in checkouts.values()}
    if len(schemas) > 1:
        by = ", ".join(f"{r} {c.manifest_schema}" for r, c in sorted(checkouts.items()))
        raise SetupError("repos.*.prayog", f"the pins mix manifest_schema ({by})",
                         "move every repo to pins of one manifest_schema")


@dataclass
class Rendered:
    manifest: dict[str, Any]
    warnings: list[str] = field(default_factory=list)


def render(checkout: Checkout, setup: Setup, repo: str) -> Rendered:
    """The repo's manifest from its own pin's renderer, run as a separate process."""
    with tempfile.TemporaryDirectory() as d:
        facts = Path(d) / "facts.json"
        facts.write_text(json.dumps(setup.facts()), encoding="utf-8")
        r = subprocess.run([sys.executable, str(checkout.path / "bin" / "prayog"), "render-setup", "--facts", str(facts),
                            "--meta", str(setup.meta_dir), "--repo", repo], capture_output=True, text=True)
    lines = [re.sub(r"^(WARN|FAIL)\s+", "", line) for line in r.stderr.splitlines() if line.strip()]
    if r.returncode != 0:
        raise RenderError(f"{repo}: the renderer of prayog {checkout.pin.ref} refused — " + ("; ".join(lines) or r.stdout))
    manifest = json.loads(r.stdout)
    if manifest.get("manifest_schema") not in SUPPORTED_MANIFEST_SCHEMAS:
        raise RenderError(f"{repo}: manifest_schema {manifest.get('manifest_schema')} is not supported")
    missing = [k for k in MANIFEST_KEYS if k not in manifest]
    if missing:
        raise RenderError(f"{repo}: the manifest of prayog {checkout.pin.ref} has no {', '.join(missing)} — "
                          f"raise repos.{repo}.prayog.ref to a release that declares it")
    problem = manifest_problem(manifest)
    if problem:
        raise RenderError(f"{repo}: the manifest of prayog {checkout.pin.ref} {problem}")
    return Rendered(manifest, list(manifest.get("warnings") or []))


def owned(manifest: dict[str, Any], path: str) -> bool:
    """The render owns the path: one of the manifest's `owned` globs matches it (`*` crosses `/`)."""
    return any(fnmatch.fnmatchcase(path, g) for g in manifest["owned"])


def manifest_problem(m: dict[str, Any]) -> str:
    """What makes the manifest's promises unappliable ("" when none): a file no `owned` glob covers (it could never
    be retired), a credential this launchpad cannot provision, or the evaluator's check not pinned to the identity
    that posts it (an App: that App; a token: none — GitHub pins a check to an App only)."""
    stray = [f for f in m["files"] if not owned(m, f)]
    if stray:
        return f"writes {', '.join(stray)}, which no owned glob covers — a pin defect: report it to prayog-skills"
    ev = m["evaluator"]
    cred = ev.get("credential") or {}
    kind = cred.get("kind")
    if kind not in CREDENTIAL_KINDS:
        return f"declares an evaluator credential {kind!r} — upgrade launchpad"
    needs = ["environment", "secrets", "permissions"] + (["app", "app_id_variable"] if kind == "app" else [])
    missing = [k for k in needs if not cred.get(k)]
    if missing or not ev.get("check"):
        return (f"declares an evaluator without {', '.join(missing or ['check'])} — a pin defect: report it to "
                f"prayog-skills")
    unknown = sorted({v for v in cred["permissions"].values() if v not in ACCESS_LEVELS})
    if unknown:
        return f"asks the evaluator's credential for {', '.join(unknown)} access — upgrade launchpad"
    want = cred.get("app") if kind == "app" else None
    for rs in m["github"]["rulesets"]:
        for rule in rs["rules"]:
            if rule["type"] != "required_status_checks":
                continue
            for c in rule["parameters"]["required_status_checks"]:
                if c["context"] == ev["check"] and c.get("app") != want:
                    by = f"App {c['app']}" if c.get("app") else "any identity"
                    return (f"requires {ev['check']} in {rs['name']} from {by}, not from the {kind} that posts it — "
                            f"a pin defect: report it to prayog-skills")
    return ""


def propose_id(checkout: Checkout, setup: Setup, kind: str, in_use: str, taken: list[str]) -> str:
    """The next item id of `kind`, from the pin's own `prayog ids propose`: `in_use` is the programme's text that
    holds ids (branches, pull request heads, board markers), `taken` the ids this run already gave."""
    r = subprocess.run([sys.executable, str(checkout.path / "bin" / "prayog"), "ids", "propose", "--kind", kind,
                        "--meta", str(setup.meta_dir), "--existing-text", "-", *[a for t in taken for a in ("--existing", t)],
                        "--json"], input=in_use, capture_output=True, text=True)
    if r.returncode != 0:
        raise RenderError(f"prayog {checkout.pin.ref} ids propose --kind {kind} refused — {r.stderr.strip() or r.stdout.strip()}")
    return str(json.loads(r.stdout)["id"])


def newest(pin: Pin, cache: Path = CACHE) -> str:
    """The newest release tag of the pin's channel (pre-release takes rc tags too)."""
    tags = [t.rsplit("/", 1)[-1] for t in _git("ls-remote", "--tags", "--refs", pin.source).split()[1::2]]
    keyed = [(version_key(t), t) for t in tags if version_key(t) and (pin.channel == "pre-release" or "-rc" not in t)]
    return max(keyed)[1] if keyed else ""


def version_key(tag: str) -> tuple | None:
    """v3.0.0-rc.9 < v3.0.0-rc.9.1 < v3.0.0-rc.10 < v3.0.0."""
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)(?:-rc\.(\d+)(?:\.(\d+))?)?$", tag)
    if not m:
        return None
    a, b, c, rc, lane = m.groups()
    return (int(a), int(b), int(c), 0 if rc else 1, int(rc or 0), int(lane or 0))
