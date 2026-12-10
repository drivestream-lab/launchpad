"""The generated policy checks' evaluator (launchpad#125-#130, #140). Vendored into every governed repo.

launchpad copies this file verbatim to `.github/prayog/policy_eval.py`; the
generated workflows run it from the commit their own definition was loaded
from (pull_request_target, issue_comment and workflow_run: the default branch,
which launchpad makes the integration branch; the branch checks: the pull
request's base commit, or the default branch's when the base has no policy
files yet, e.g. the release branch before its first release). It never checks out or runs pull-request code, and
reads its configuration, `.github/prayog/policy.json`, from that same checkout
(the file next to it), so the evaluator and its configuration never come from
different harness versions. policy.json carries `schema_version`; on any other
version, or any error, the evaluator still posts a failure that names the fix
(re-run apply-harness and land its pull request), never crashes silently.

Modes (argv[1]):
  evaluate      policy.yml: posts the commit statuses policy-review, policy-gate and
                (into integration / release) policy-audit on the PR head, and removes
                task/verified in the same job when a push lands (synchronize). A task PR (into the feature
                branch, or a shortcut task PR into the integration branch) gets policy-review; a held PR or
                item ticket (the hold label) fails policy-review and policy-gate.
  audit         policy-audit.yml: a push to an integration or feature branch must come
                from a merged pull request whose policy statuses passed on its head and
                were posted by policy.yml on a trusted event (provenance). A finding
                posts policy-audit=failure and opens an issue with a NEXT line. The merge that
                first adds the policy files passes when its gate passes on its head.
  branch-name   policy-branch-name.yml: the head branch is a branch kind the base accepts.
  merge-source  policy-merge-source.yml: the head's branch kind may merge into the base, and the head meets
                its containment rules (an integrate branch contains the tip of feature/{id}: compare API).

A pull request leads to one gate, derived from its head branch (kind and item) and the repo's routes. A work
branch (`{kind}/{id}`) can lead to more than one gate on the same item (prd or closure on meta; spec or
closure on a service repo; a repair PR of either reuses the branch, sign-gate § Repair). The gate is then the
one whose signed files the pull request adds or changes, else the one its title names (`<gate>: {id}`,
`repair: <gate> {id}`) or its attestation on the head names, else the one whose papers it drops. When none of
these settles it, policy-gate fails and names the fix; it never falls back to a gate that signs nothing.

A gate that signs artifacts (its contract `signs` is not empty: prd, spec, wave, integrate) passes only
with a valid attestation: its digests are checked against the files at the pull request's head, read
through the API (git trees and blobs), never by checking the code out. A plain decider approval signs
only a gate that signs nothing (harness, closure, release).

Standard library only: the runner needs nothing installed. Everything that
decides a verdict is a pure function of the facts (unit-tested offline in
launchpad); the GitHub class only gathers facts and posts results.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sys
import traceback
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

POLICY_JSON = ".github/prayog/policy.json"
# The policy.json shape this evaluator reads. launchpad writes it into policy.json (policies.policy_config);
# bump it with any change to the shape the evaluator relies on.
SCHEMA_VERSION = 1
HARNESS_FIX = "re-run launchpad apply-harness --apply on this repo and land its pull request"
NA = "n/a"
BOOTSTRAP = "policy files not yet on the base branch: bootstrap PR"
STATUS_MAX = 140  # GitHub caps a commit status description at 140 characters


# ── branches ─────────────────────────────────────────────────────────────────


def _pattern_regex(pattern: str, cfg: dict[str, Any]) -> re.Pattern[str]:
    """A branch pattern (`{kind}/{id}-{task}`) as a regex with named groups."""
    item = cfg["item_id"].strip("^$")
    task = re.escape(cfg["task_id"]).replace(r"\{wave\}", r"(?P<twave>\d+)").replace(r"\{nn\}", r"\d+")
    out = re.escape(pattern)
    out = out.replace(r"\{kind\}", "(?P<kind>" + "|".join(re.escape(k) for k in cfg["kinds"]) + ")")
    out = out.replace(r"\{id\}", f"(?P<id>{item})")
    out = out.replace(r"\{task\}", f"(?P<task>{task})")
    out = out.replace(r"\{wave\}", r"(?P<wave>\d+)")
    lanes = cfg["branches"].get("lanes") or []  # rc.9: the lanes with paper pull requests of their own
    out = out.replace(r"\{lane\}", "(?P<lane>" + ("|".join(re.escape(x) for x in lanes) or "(?!)") + ")")
    out = out.replace(r"\{contract\}", r"(?P<contract>CTR-\d+)")
    return re.compile(f"^{out}$")


def classify(ref: str, cfg: dict[str, Any]) -> dict[str, str] | None:
    """What a branch is: {type: <a branch role or kind>, kind?, id?, task?, wave?}.

    The standing roles (integration, release) match by name; every other branch kind by its pattern, in
    policy.json branches.match_order (the most specific pattern first: `{kind}/{id}` would swallow a task,
    closeout or integrate branch)."""
    b = cfg["branches"]
    for role in b["accepts"]:
        if "{" not in b[role] and ref == b[role]:
            return {"type": role}
    for kind in b["match_order"]:
        m = _pattern_regex(b[kind], cfg).match(ref)
        if m:
            got = {k: v for k, v in m.groupdict().items() if v is not None}
            if "twave" in got:
                got["wave"] = got.pop("twave")
            return {"type": kind, **got}
    return None


def base_role(ref: str, cfg: dict[str, Any]) -> str | None:
    """The branch role of a pull request's base (integration, release, feature: branches.accepts), else None."""
    got = classify(ref, cfg)
    if not got:
        return None
    return got["type"] if got["type"] in cfg["branches"]["accepts"] else None


def is_shortcut(kind: str, cfg: dict[str, Any]) -> bool:
    flow = (cfg.get("kind_flows") or {}).get(kind) or {}
    return str(flow.get("flow") or "").startswith("shortcut")


def fill(pattern: str, head: dict[str, str]) -> str:
    """A branch pattern with the head's fields filled in (`feature/{id}` → `feature/INIT-SHOP-012`)."""
    for key, value in head.items():
        pattern = pattern.replace("{" + key + "}", value)
    return pattern


def containment(cfg: dict[str, Any], head: dict[str, str], role: str) -> list[dict[str, str]]:
    """The containment rules (policy.json gates.<gate>.contains) a head branch into `role` must meet: for each,
    {gate, branch (the branch whose tip the head must contain, filled in), refuses (the lock's text)}."""
    out = []
    for gate, rule in (cfg.get("gates") or {}).items():
        contains = rule.get("contains") or {}
        r = (cfg.get("routes") or {}).get(gate) or {}
        if not contains or contains.get("applies_to") != head.get("type") or r.get("into") != role:
            continue
        out.append({"gate": gate, "branch": fill(cfg["branches"][contains["branch"]], head),
                    "refuses": str(contains.get("refuses") or "")})
    return out


def accepted_heads(cfg: dict[str, Any], role: str) -> str:
    """The head branches a base role accepts, as both branch checks name them: its accepts, then its
    accepts_shortcut with the shortcut kinds (`{kind}/{id}, {kind}/{id}-integrate; {kind}/{id}-{task} for a
    shortcut kind: incident-fix`)."""
    b = cfg["branches"]
    out = ", ".join(b.get(a, a) for a in b["accepts"].get(role, []))
    shortcut = b["accepts_shortcut"].get(role, [])
    kinds = [k for k in cfg.get("kinds") or [] if is_shortcut(k, cfg)]
    if shortcut and kinds:
        out += f"; {', '.join(b.get(a, a) for a in shortcut)} for a shortcut kind: {', '.join(kinds)}"
    return out


def branch_name_verdict(head: str, base: str, cfg: dict[str, Any]) -> tuple[bool, str]:
    """policy-branch-name: the head is well formed as a branch kind the base role accepts, and the item id it
    carries matches its kind's id format (policy.json item_ids; the kind comes from the branch prefix)."""
    role = base_role(base, cfg)
    if role is None:
        return True, f"{NA}: {base} is not a governed branch"
    accepts = [*cfg["branches"]["accepts"].get(role, []), *cfg["branches"]["accepts_shortcut"].get(role, [])]
    got = classify(head, cfg)
    if not got or got["type"] not in accepts:
        return False, (f"{head} is not a branch {base} accepts ({accepted_heads(cfg, role)}) — "
                       f"rename the branch (git branch -m <new>) and open the pull request again")
    if got.get("kind") and got.get("id") and not item_id_matches(cfg, got["kind"], got["id"]):
        fmt = item_id_format(cfg, got["kind"])
        renamed = fill(cfg["branches"][got["type"]], {**got, "id": example_item_id(cfg, got["kind"], symbolic=True)})
        return False, (f"rename the branch: git branch -m {renamed}, then open the pull request again — "
                       f"{got['id']} is not a {got['kind']} id: the format is {fmt}")  # the fix first: 140 chars
    return True, f"{head} is a {got['type']} branch"


# ── item ids ─────────────────────────────────────────────────────────────────
# policy.json item_ids: the effective id format per kind ('*' for a kind with none of its own), with the
# placeholders the contract lists (item_id.placeholders): {prog} the programme code, {repo} the code of the
# repo that holds the intake issue (any programme repo), {issue} the intake issue number, a run of n ({nnn})
# the next free number zero-padded to that many digits (3 or more n), {KIND} the kind upper-cased.

ITEM_ID_PLACEHOLDERS = ("prog", "repo", "issue", "KIND")
_PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")


def known_placeholder(name: str) -> bool:
    """A placeholder this evaluator can check: one of ITEM_ID_PLACEHOLDERS or a run of 3 or more n."""
    return name in ITEM_ID_PLACEHOLDERS or re.fullmatch(r"n{3,}", name) is not None


def placeholders(fmt: str) -> list[str]:
    return _PLACEHOLDER_RE.findall(fmt)


def item_id_format(cfg: dict[str, Any], kind: str) -> str:
    """The kind's id format (its own, else '*'), or "" when policy.json carries no formats."""
    formats = cfg.get("item_ids") or {}
    return str(formats.get(kind) or formats.get("*") or "")


def _placeholder_regex(name: str, kind: str, cfg: dict[str, Any]) -> str:
    if name == "prog":
        return re.escape(str(cfg.get("programme_code") or "")) or "(?!)"
    if name == "repo":
        codes = sorted(set((cfg.get("repo_codes") or {}).values()))
        return "(?:" + "|".join(re.escape(c) for c in codes) + ")" if codes else "(?!)"
    if name == "issue":
        return r"[1-9]\d*"
    if name == "KIND":
        return re.escape(kind.upper())
    width = len(name)  # a run of n: zero-padded to its width, longer once the numbers outgrow it
    return rf"(?:\d{{{width}}}|[1-9]\d{{{width},}})"


def item_id_regex(fmt: str, kind: str, cfg: dict[str, Any]) -> re.Pattern[str]:
    parts = _PLACEHOLDER_RE.split(fmt)  # literal, name, literal, name, …
    return re.compile("^" + "".join(re.escape(p) if i % 2 == 0 else _placeholder_regex(p, kind, cfg)
                                    for i, p in enumerate(parts)) + "$")


def render_item_id(fmt: str, kind: str, *, prog: str, repo: str, issue: int | str = 1, number: int | str = 1) -> str:
    """An id from a format: the codes, the issue number and the number (zero-padded) filled in. A str number
    (`<nnn>`) is written as given."""
    def value(m: re.Match[str]) -> str:
        name = m.group(1)
        given = {"prog": prog, "repo": repo, "issue": str(issue), "KIND": kind.upper()}
        if name in given:
            return given[name]
        return number if isinstance(number, str) else str(number).zfill(len(name))
    return _PLACEHOLDER_RE.sub(value, fmt)


def example_item_id(cfg: dict[str, Any], kind: str, symbolic: bool = False) -> str:
    """An example id of the kind for this repo (its own code for {repo}). symbolic: the numbers stay
    placeholders (`HARNESS-SHOP-<nnn>`, `BUG-API-<issue>`), so a suggested rename never names an id another
    change already took (number 1 is the programme's first id)."""
    codes = cfg.get("repo_codes") or {}
    repo = str(codes.get(cfg.get("repo")) or next(iter(codes.values()), "") or "<repo code>")
    fmt = item_id_format(cfg, kind)
    if symbolic:
        runs = [p for p in placeholders(fmt) if re.fullmatch(r"n{3,}", p)]
        return render_item_id(fmt, kind, prog=str(cfg.get("programme_code") or "<programme code>"), repo=repo,
                              issue="<issue>", number=f"<{runs[0] if runs else 'nnn'}>")
    return render_item_id(fmt, kind, prog=str(cfg.get("programme_code") or "<programme code>"), repo=repo)


def item_id_fields(cfg: dict[str, Any], kind: str, item: str) -> dict[str, str]:
    """The repo code and intake issue number an item id carries ({repo: code, issue: n}) when its kind's format
    names them (BUG-{repo}-{issue}: BUG-API-32 → {repo: API, issue: 32}); {} when it names neither or the id
    does not match its format."""
    fmt = item_id_format(cfg, kind)
    if not fmt:
        return {}
    parts = _PLACEHOLDER_RE.split(fmt)
    seen: set[str] = set()
    rx = ""
    for i, p in enumerate(parts):
        if i % 2 == 0:
            rx += re.escape(p)
        elif p in ("repo", "issue") and p not in seen:
            seen.add(p)
            rx += f"(?P<{p}>{_placeholder_regex(p, kind, cfg)})"
        else:
            rx += f"(?:{_placeholder_regex(p, kind, cfg)})"
    m = re.fullmatch(rx, item)
    return {k: v for k, v in m.groupdict().items() if v} if m else {}


def item_id_matches(cfg: dict[str, Any], kind: str, item: str) -> bool:
    """The item id matches its kind's format; True when policy.json carries no formats (the outer rule only)."""
    fmt = item_id_format(cfg, kind)
    return not fmt or item_id_regex(fmt, kind, cfg).match(item) is not None


def merge_source_verdict(head: str, base: str, cfg: dict[str, Any],
                         tips: dict[str, tuple[str, bool]] | None = None) -> tuple[bool, str]:
    """policy-merge-source: the head's branch kind is in the base's accepts (or accepts_shortcut for a
    shortcut kind flow); a task or closeout branch merges into its own item's feature branch; and the head
    meets every containment rule for it (an integrate branch contains the tip of feature/{id}).

    tips: branch → (its tip sha, whether the head contains it), read through the compare API; a branch
    missing from it does not exist, and a rule on a branch that is gone passes (nothing left to contain: the
    repair of an integrate after feature/{id} was deleted)."""
    role = base_role(base, cfg)
    if role is None:
        return True, f"{NA}: {base} is not a governed branch"
    got = classify(head, cfg)
    accepts = cfg["branches"]["accepts"].get(role, [])
    shortcut = cfg["branches"]["accepts_shortcut"].get(role, [])
    kind = (got or {}).get("type", "")
    if not got or (kind not in accepts and not (kind in shortcut and is_shortcut(got.get("kind", ""), cfg))):
        return False, (f"{head} cannot merge into {base} — open the pull request from a branch {base} accepts: "
                       f"{accepted_heads(cfg, role)}")
    if "{" in cfg["branches"][role]:
        want = classify(base, cfg) or {}
        if got.get("id") != want.get("id"):
            return False, (f"{head} belongs to {got.get('id')}, not {want.get('id')} — open it into "
                           f"{fill(cfg['branches'][role], got)}")
    held = []
    for rule in containment(cfg, got, role):
        tip = (tips or {}).get(rule["branch"])
        if tip is None:  # gone (deleted after the integrate merge, then a repair): nothing to contain
            held.append(f"{rule['branch']} is gone: nothing to contain")
        elif not tip[1]:
            text = rule["refuses"] or f"{head} does not contain the tip of {rule['branch']} ({{sha}}) — merge it"
            return False, fill(text, {**got, "head": head, "sha": short(tip[0])})
        else:
            held.append(f"contains the tip of {rule['branch']}")
    contained = "; ".join(held)
    return True, f"{head} → {base}" + (f" ({contained})" if contained else "")


# ── facts ────────────────────────────────────────────────────────────────────


@dataclass
class Facts:
    """Everything a verdict reads, gathered from GitHub for one pull request."""
    number: int
    head_sha: str
    head_ref: str
    base_ref: str
    opener: str
    title: str = ""
    draft: bool = False
    labels: list[str] = field(default_factory=list)
    commits: list[dict[str, Any]] = field(default_factory=list)   # {sha, author, committer, parents}
    reviews: list[dict[str, Any]] = field(default_factory=list)   # {user, state, commit_id} in order
    files: list[dict[str, str]] = field(default_factory=list)     # {filename, status}
    label_events: list[dict[str, str]] = field(default_factory=list)  # {event, label, actor} in order
    notes: list[dict[str, Any]] = field(default_factory=list)     # attestation sources: {author, body, editor, url}
    open_findings: list[str] = field(default_factory=list)        # policy-audit issue titles on the head branch
    wave_accepted: bool = False                                   # wave/accepted on the wave ticket
    contents: dict[str, dict[str, str]] = field(default_factory=dict)  # commit → {path: content digest}, for the
    #                                                               files under an attestation's artifact-paths
    ancestors: set[str] = field(default_factory=set)  # facts-heads that are the head or an ancestor of it
    tips: dict[str, tuple[str, bool]] | None = None   # containment: branch → (tip, contained); None: not read
    held: dict[str, str] | None = None                # the item ticket's hold: {where, by}; None: not held / not read
    present: set[str] | None = None                   # the gates' drop paths (gates.<gate>.drops) that exist at the
    #                                                   head; None: not read


def authors(cfg: dict[str, Any], f: Facts) -> set[str]:
    """The change's authors (policy.json from the contract's independence block): the opener and every commit's
    author and committer, by their GitHub login. A merge commit counts too (merge_commits: count): its author may
    have resolved a conflict in it, and that is code. The exception is a merge whose committer is in
    merge_exempt_committers (login web-flow or GitHub's noreply email, with a signature GitHub verified:
    merge_exempt_requires; the "Update branch" button, or a pull request merged on the forge), which carries no
    hand-written change; an exempt committer is never itself an author. Co-Authored-By trailers never
    count: a co-author named in a commit message is not an identity that acted on the forge."""
    exempt = {str(e).lower() for e in cfg.get("merge_exempt_committers") or []}
    count_merges = cfg.get("merge_commits", "count") == "count"
    signed = str(cfg.get("merge_exempt_requires") or "github-signature") == "github-signature"
    out = {f.opener}
    for c in f.commits:
        if len(c.get("parents") or []) >= 2 and (not count_merges or exempt_merge(c, exempt, signed)):
            continue
        out |= {c[k] for k in ("author", "committer") if c.get(k) and c[k].lower() not in exempt}
    return out


def exempt_merge(c: dict[str, Any], exempt: set[str], signed: bool = True) -> bool:
    """A merge commit GitHub made: its committer is in merge_exempt_committers (lower-cased), by GitHub login
    (web-flow, as REST reports it) or by git committer email (GitHub's noreply identity), ignoring case; and, with
    merge_exempt_requires github-signature (the default, so an older policy.json fails closed), GitHub verified
    its signature (REST verification: verified, reason valid). A local merge that only names noreply@github.com
    as its committer, unsigned or unverified, is authorship."""
    named = bool((c.get("committer") and c["committer"].lower() in exempt)
                 or (c.get("committer_email") and c["committer_email"].lower() in exempt))
    return named and (not signed or bool(c.get("github_signed")))


def commit_facts(c: dict[str, Any]) -> dict[str, Any]:
    """A pull-request commit as Facts reads it: the author's and committer's GitHub logins (the API's
    `author` / `committer` users, never the message's Co-Authored-By trailers), the git committer email, whether
    GitHub verified its signature (verification.verified with reason valid) and its parents."""
    commit = c.get("commit") or {}
    verification = commit.get("verification") or {}
    return {"sha": c.get("sha"), "author": (c.get("author") or {}).get("login"),
            "committer": (c.get("committer") or {}).get("login"),
            "committer_email": (commit.get("committer") or {}).get("email"),
            "github_signed": verification.get("verified") is True and verification.get("reason") == "valid",
            "parents": c.get("parents") or []}


def latest_reviews(f: Facts) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for r in f.reviews:
        if r.get("state") not in ("COMMENTED", "PENDING"):
            latest[r["user"]] = r
    return latest


def fresh_approvers(f: Facts) -> list[str]:
    return [u for u, r in latest_reviews(f).items() if r["state"] == "APPROVED" and r.get("commit_id") == f.head_sha]


def blockers(f: Facts) -> list[str]:
    return [u for u, r in latest_reviews(f).items() if r["state"] == "CHANGES_REQUESTED"]


def allowed(cfg: dict[str, Any], act: str, kind: str, login: str, gate: str | None = None) -> bool:
    """An agent identity acts only where autonomy lets an agent do the act; people always may.

    sign is keyed by gate, then kind (autonomy.sign.<gate>.<kind>); the other acts by kind. '*' is the
    fallback at each level."""
    if login not in (cfg.get("agents") or []):
        return True
    rule = (cfg.get("autonomy") or {}).get(act) or {}
    if any(isinstance(v, dict) for v in rule.values()):
        rule = rule.get(gate or "*") or rule.get("*") or {}
    return str(rule.get(kind, rule.get("*", "human"))) == "agent"


def agent_refused(gates: list[str], login: str) -> str:
    return f"{'/'.join(gates)}: needs a human signer; {login} is an agent"


def is_bot(login: str) -> bool:
    return login.endswith("[bot]")


def actor_type(cfg: dict[str, Any], login: str) -> str:
    """agent when policy.json lists the login under agents; any other identity counts as human, an unlisted
    bot too (agents.unlisted). launchpad status warns about unlisted bots."""
    return "agent" if login in (cfg.get("agents") or []) else "human"


def named(cfg: dict[str, Any], logins: list[str], how: str = "") -> str:
    """Each login with whether it is a person or an agent identity: `alice (human)`, `bot[bot] (agent, attestation)`."""
    out = []
    for login in logins:
        kind = actor_type(cfg, login)
        tags = [kind] + (["unlisted bot"] if kind == "human" and is_bot(login) else []) + ([how] if how else [])
        out.append(f"{login} ({', '.join(tags)})")
    return ", ".join(out)


def unattributed(cfg: dict[str, Any], f: Facts) -> list[str]:
    """Non-exempt commits whose git author has no GitHub login (#178, fail closed): independence cannot tell who
    wrote them — the signer or verifier included — so the policy checks refuse instead of skipping them."""
    exempt = {str(e).lower() for e in cfg.get("merge_exempt_committers") or []}
    signed = str(cfg.get("merge_exempt_requires") or "github-signature") == "github-signature"
    return [short(str(c.get("sha") or "")) for c in f.commits
            if not (len(c.get("parents") or []) >= 2 and exempt_merge(c, exempt, signed)) and not c.get("author")]


def unattributed_verdict(cfg: dict[str, Any], f: Facts, ctx: str) -> "Verdict | None":
    lost = unattributed(cfg, f) if cfg.get("independent", True) else []
    if not lost:
        return None
    why = (f"unattributed commits {', '.join(lost)}: no GitHub author — set git user.email to an address linked "
           f"to the committing account, re-make the commits and push")
    return Verdict(ctx, False, why, [why])


def independent(cfg: dict[str, Any], f: Facts, login: str) -> bool:
    return not cfg.get("independent", True) or login not in authors(cfg, f)


def short(sha: str) -> str:
    return sha[:7]


# ── code owners (CODEOWNERS globbing, last match wins) ─────────────────────────


def _glob_regex(pattern: str) -> re.Pattern[str]:
    """A CODEOWNERS / gitignore-style pattern as a regex over a repo-relative path."""
    anchored = pattern.startswith("/") or "/" in pattern.rstrip("/")
    pat = pattern.strip("/")
    directory = pattern.endswith("/")
    out, i = "", 0
    while i < len(pat):
        c = pat[i]
        if pat.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
            continue
        if pat.startswith("/**", i) and i + 3 == len(pat):
            out += "/.*"
            i += 3
            continue
        if pat.startswith("**", i):
            out += ".*"
            i += 2
            continue
        out += {"*": "[^/]*", "?": "[^/]"}.get(c, re.escape(c))
        i += 1
    prefix = "^" if anchored else "^(?:.*/)?"
    suffix = "/.*$" if directory else "(?:/.*)?$"
    return re.compile(prefix + out + suffix)


def path_matches(path: str, pattern: str) -> bool:
    if pattern == "*":
        return True
    return bool(_glob_regex(pattern).match(path))


def owners_of(path: str, owners: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The owners entry for a path: the last matching line wins (CODEOWNERS semantics)."""
    hit = None
    for entry in owners:
        if path_matches(path, entry["path"]):
            hit = entry
    return hit


# ── attestations ─────────────────────────────────────────────────────────────

_FENCE = re.compile(r"```ya?ml[ \t]*\n(.*?)```", re.S)


def _scalar(value: str) -> Any:
    value = value.strip()
    if value in ("[]", "{}"):
        return [] if value == "[]" else {}
    return value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"" else value


def parse_attestation(body: str) -> dict[str, Any] | None:
    """A fenced yaml `attestation:` block (records.attestation): its fields, with `artifact-paths` and
    `upstream-heads` as lists and `digests` and `stamp` as maps (the shape attest.py prints)."""
    for block in _FENCE.findall(body or ""):
        lines = [ln.rstrip() for ln in block.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
        if not lines or lines[0] != "attestation:":
            continue
        fields: dict[str, Any] = {}
        top, key = None, ""
        for ln in lines[1:]:
            lead = len(ln) - len(ln.lstrip(" "))
            if lead == 0:
                break
            top = lead if top is None else top
            text = ln.strip()
            if lead == top:
                key, _, value = text.partition(":")
                key = key.strip()
                fields[key] = _scalar(value) if value.strip() else None
                continue
            if lead < top or not key:
                continue
            if text.startswith("- "):
                if not isinstance(fields.get(key), list):
                    fields[key] = []
                k, sep, v = text[2:].partition(": ")
                fields[key].append({k.strip(): _scalar(v)} if sep else _scalar(text[2:]))
                continue
            k, sep, v = text.partition(": ")
            k, v = (k, v) if sep else (text.rstrip(":"), "")
            cur = fields.get(key)
            if isinstance(cur, list) and cur and isinstance(cur[-1], dict):
                cur[-1][k.strip()] = _scalar(v)
            else:
                if not isinstance(cur, dict):
                    cur = fields[key] = {}
                cur[k.strip()] = _scalar(v)
        return fields
    return None


def algorithm(cfg: dict[str, Any] | None = None) -> str:
    """The digest algorithm (policy.json attestation_digest.algorithm, from the lock's attestation_digest)."""
    return str(((cfg or {}).get("attestation_digest") or {}).get("algorithm") or "sha256")


def version_key(v: Any) -> tuple | None:
    """A skill-version as a sortable key: 3.0.0-rc.7 < 3.0.0-rc.8 < 3.0.0; None when it is not one."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:-rc\.(\d+))?", str(v or "").strip())
    if not m:
        return None
    a, b, c, rc = m.groups()
    return int(a), int(b), int(c), int(rc) if rc else float("inf")


def since(cfg: dict[str, Any], name: str) -> str:
    """The skill-version that made an attestation field required (policy.json attestation_since, from the
    lock's stamp_since `attestation.<field>`), or ''."""
    return str((cfg.get("attestation_since") or {}).get(name) or "")


def stamped_before(cfg: dict[str, Any], fields: dict[str, Any], name: str) -> bool:
    """The attestation's stamp skill-version is before the version that made the field required (stamp.since):
    a skill bump never refuses an attestation signed before it."""
    stamp = fields.get("stamp") if isinstance(fields.get("stamp"), dict) else {}
    have, want = version_key(stamp.get("skill-version")), version_key(since(cfg, name))
    return have is not None and want is not None and have < want


def content_digest(data: bytes, algo: str = "sha256") -> str:
    """attestation_digest for a file: the hex digest of its raw bytes."""
    return hashlib.new(algo, data).hexdigest()


def path_digest(files: dict[str, str], path: str, algo: str = "sha256") -> str | None:
    """attestation_digest for a repo-relative path: a file's content digest, or for a folder the digest of
    the UTF-8 text of its files' sorted `{path} {file-digest}` lines joined by \\n with a trailing \\n.
    None when absent. files: path → content digest, for the files at one commit."""
    if path in files:
        return files[path]
    prefix = path.rstrip("/") + "/"
    lines = sorted(f"{p} {d}" for p, d in files.items() if p.startswith(prefix))
    if not lines:
        return None
    return hashlib.new(algo, ("\n".join(lines) + "\n").encode("utf-8")).hexdigest()


def signs(cfg: dict[str, Any], gate: str) -> list[str]:
    """The path templates of the artifacts a gate signs (policy.json gates.<gate>.signs)."""
    return list(((cfg.get("gates") or {}).get(gate) or {}).get("signs") or [])


def _template_regex(template: str, item: str) -> re.Pattern[str] | None:
    """An artifact path template as a regex over repo paths; None for one rooted at a layout key ({adr_dir})."""
    if template.startswith("{"):
        return None
    out = re.escape(template).replace(re.escape("{id}"), re.escape(item))
    out = re.sub(r"\\\{[a-z_]+\\\}", "[^/]+", out)
    return re.compile("^" + out + ("" if template.endswith("/") else "(?:/.*)?$"))


def unsigned_changes(cfg: dict[str, Any], f: Facts, gate: str, item: str, paths: list[str]) -> list[str]:
    """Files this pull request adds or changes under the gate's signed artifacts that the attestation's
    artifact-paths do not cover."""
    pats = [r for r in (_template_regex(t, item) for t in signs(cfg, gate)) if r is not None]
    out = []
    for x in f.files:
        name = x["filename"]
        if x.get("status") == "removed" or not any(r.match(name) for r in pats):
            continue
        if not any(name == p or name.startswith(p.rstrip("/") + "/") for p in paths):
            out.append(name)
    return out


def digest_problem(cfg: dict[str, Any], f: Facts, fields: dict[str, Any], gate: str, item: str) -> str:
    """'' when the attestation's digests hold ('digests'), else why: digest-algorithm is the contract's;
    artifact-paths are exactly the keys of digests; facts-head is the head or an ancestor of it; each path's
    digest at facts-head is the recorded one, and where the path still exists at the head it is the same
    there (a path the gate drops after signing, e.g. integrate's closeouts, may be absent at the head)."""
    paths = fields.get("artifact-paths")
    digests = fields.get("digests")
    algo = algorithm(cfg)
    given = str(fields.get("digest-algorithm") or "")
    if not given and not stamped_before(cfg, fields, "digest-algorithm"):
        return f"it lacks digest-algorithm (records.attestation; required since {since(cfg, 'digest-algorithm')})"
    if given and given != algo:  # absent on an attestation stamped before the field: the contract's algorithm
        return f"digest-algorithm {given} is not {algo}"
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) for p in paths):
        return "it lists no artifact-paths"
    if not isinstance(digests, dict) or set(digests) != set(paths):
        return "its artifact-paths are not the paths of its digests"
    facts_head = str(fields.get("facts-head") or "")
    if facts_head not in f.ancestors:
        return f"facts-head {short(facts_head) or '?'} is not {short(f.head_sha)} or an ancestor of it"
    at_facts, at_head = f.contents.get(facts_head), f.contents.get(f.head_sha)
    if at_facts is None or at_head is None:
        return f"the signed files at {short(facts_head)} could not be read"
    for p in paths:
        want = str(digests.get(p) or "")
        signed_at = path_digest(at_facts, p, algo)
        if signed_at is None:
            return f"{p} is not in the repo at facts-head {short(facts_head)}"
        if signed_at != want:
            return f"digest mismatch: {p} at {short(facts_head)} is not the signed content"
        now = path_digest(at_head, p, algo)
        if now is not None and now != want:
            return f"digest mismatch: {p} changed after signing (at {short(f.head_sha)})"
    loose = unsigned_changes(cfg, f, gate, item, paths)
    if loose:
        return f"{loose[0]} is changed but not in its artifact-paths"
    return ""


def head_item(cfg: dict[str, Any], f: Facts) -> str:
    return (classify(f.head_ref, cfg) or {}).get("id", "")


def accepted_attestations(cfg: dict[str, Any], f: Facts, gates: list[str], kind: str) -> tuple[list[str], list[str]]:
    """(attesters, why-ignored) for attestations that pass records.attestation.accept: gate, item, head,
    signer (a decider of the gate, or an agent identity, that autonomy.sign lets sign it for this kind),
    independent, unedited; and, for a gate that signs artifacts, digests that match the files at the head."""
    ok: list[str] = []
    ignored: list[str] = []
    item = head_item(cfg, f)
    for note in f.notes:
        fields = parse_attestation(note.get("body") or "")
        if fields is None:
            continue
        who = note.get("author") or ""
        gate = str(fields.get("gate") or "")
        rule = gate_rule(cfg, gate, kind) if gate in gates else None
        named_item = str(fields.get("item") or "")
        why = (f"gate {gate or '?'} is not {'/'.join(gates)}" if rule is None
               else f"item {named_item or '?'} is not {item}" if item and named_item != item
               else f"head {short(str(fields.get('head') or '')) or '?'} is not {short(f.head_sha)}"
               if fields.get("head") != f.head_sha
               else f"{gate} needs a human signer; {who} is an agent" if not allowed(cfg, "sign", kind, who, gate)
               else f"{who} is not a {rule['decider_team'] or gate} decider" if who not in rule["deciders"]
               and who not in rule["attesters"]
               else f"edited by {note['editor']}" if note.get("editor") and note["editor"] != who
               else f"{who} is an author" if not independent(cfg, f, who)
               else digest_problem(cfg, f, fields, gate, item or named_item) if signs(cfg, gate)
               else "")
        if why:
            ignored.append(f"{who or note.get('url') or '?'}: {why}")
        else:
            ok.append(who)
    return ok, ignored


# ── verdicts ─────────────────────────────────────────────────────────────────


@dataclass
class Verdict:
    context: str
    ok: bool
    why: str
    needs: list[str] = field(default_factory=list)  # what is still needed, each naming who acts

    @property
    def state(self) -> str:
        return "success" if self.ok else "failure"


def description(why: str) -> str:
    """A commit status description within GitHub's 140 characters: cut at a word boundary and marked with …
    (the run summary keeps the full text)."""
    if len(why) <= STATUS_MAX:
        return why
    cut = why[:STATUS_MAX - 1]
    space = cut.rfind(" ")
    return (cut[:space] if space > STATUS_MAX // 2 else cut).rstrip(" ,;:") + "…"


def gate_rule(cfg: dict[str, Any], gate: str, kind: str) -> dict[str, Any]:
    """policy.json gates.<gate>, with the kind's own decider / attesters when they differ."""
    base = dict((cfg.get("gates") or {}).get(gate) or {})
    over = (base.pop("kinds", None) or {}).get(kind) or {}
    rule = {"decider_team": "", "deciders": [], "attesters": [], **base, **over}
    rule["deciders"], rule["attesters"] = list(rule["deciders"]), list(rule["attesters"])
    return rule


def signed_paths(cfg: dict[str, Any], gate: str, item: str) -> list[str]:
    return [p.replace("{id}", item) for p in (cfg.get("gates") or {}).get(gate, {}).get("signs", [])
            if "{" not in p.replace("{id}", "")]


def drop_paths(cfg: dict[str, Any], gate: str, item: str) -> list[str]:
    """The paths of the papers a gate drops for an item (policy.json gates.<gate>.drops, from artifacts.drop-at)."""
    return [p.replace("{id}", item) for p in ((cfg.get("gates") or {}).get(gate) or {}).get("drops", [])
            if "{" not in p.replace("{id}", "")]


def _under(name: str, paths: list[str]) -> bool:
    return any(name == p or name.startswith(p.rstrip("/") + "/") for p in paths)


_TITLE = re.compile(r"^\s*(?:repair:\s*(?P<repair>[\w-]+)\s+(?P<rid>\S+)|(?P<gate>[\w-]+):\s*(?P<id>\S+))")


def declared_gates(cfg: dict[str, Any], f: Facts, found: list[str], item: str) -> list[str]:
    """The gates among `found` that the pull request names for its item: its title (`<gate>: {id}`, or
    `repair: <gate> {id}` for a sign-gate repair) and the attestations on its head (their `gate`)."""
    out: list[str] = []
    m = _TITLE.match(f.title or "")
    if m:
        gate, named_item = (m["repair"], m["rid"]) if m["repair"] else (m["gate"], m["id"])
        if gate in found and named_item == item:
            out.append(gate)
    for note in f.notes:
        fields = parse_attestation(note.get("body") or "") or {}
        gate = str(fields.get("gate") or "")
        if gate in found and str(fields.get("item") or "") == item and fields.get("head") == f.head_sha:
            out.append(gate)
    return list(dict.fromkeys(out))


def route(cfg: dict[str, Any], f: Facts, role: str, head: dict[str, str]) -> tuple[list[str], str]:
    """(the gate(s) a pull request into `role` from this head leads to, why none when it cannot be told).

    From policy.json routes, filtered for a work branch by its kind's path. When a work branch could lead to
    more than one gate: the gate whose signed files it adds or changes; else the one its title or its
    attestation names (declared_gates); else the one whose papers it drops. Never a fallback to a gate that
    signs nothing: an undecided pull request gets [] and the fix."""
    kind = head.get("kind", "")
    if role == "feature" and head["type"] == "closeout":
        return ([cfg["wave_gate"]] if cfg.get("wave_signoff") == "gate" else []), ""
    if head["type"] in cfg["branches"]["accepts_shortcut"].get(role, []):
        # a shortcut task branch carries the task and the gate its kind's path merges into this role from a
        # branch other than a work branch (integrate)
        return [g for g, r in cfg["routes"].items() if r["into"] == role and r["from"] != "work"
                and g in (cfg.get("kind_gates") or {}).get(kind, [])], ""
    found = [g for g, r in cfg["routes"].items() if r["into"] == role and r["from"] == head["type"]
             and (head["type"] != "work" or g in (cfg.get("kind_gates") or {}).get(kind, []))]
    if head.get("lane"):  # a lane branch leads to its own lane's gate
        found = [g for g in found if cfg["routes"][g].get("lane") == head["lane"]]
    if head["type"] != "work" or len(found) < 2:
        return found, ""
    item = head.get("id", "")
    changed = [x["filename"] for x in f.files if x.get("status") != "removed"]
    signing = [g for g in found if any(_under(c, signed_paths(cfg, g, item)) for c in changed)]
    if signing:
        return signing, ""
    declared = declared_gates(cfg, f, found, item)
    if len(declared) == 1:
        return declared, ""
    either = " or ".join(found)
    if declared:
        return [], (f"its title and attestation name different gates ({' and '.join(declared)}) for {item}: "
                    f"make them name the one gate this pull request signs")
    removed = [x["filename"] for x in f.files if x.get("status") == "removed"]
    dropping = [g for g in found if any(_under(r, drop_paths(cfg, g, item)) for r in removed)]
    if len(dropping) == 1:
        return dropping, ""
    return [], (f"cannot tell which gate ({either}) {f.head_ref} leads to: it changes none of their signed files "
                f"— title the pull request `<gate>: {item}` (a repair: `repair: <gate> {item}`, as "
                f"/sign-gate <gate> {item} --repair opens it), then comment on it")


def candidate_gates(cfg: dict[str, Any], f: Facts, role: str, head: dict[str, str]) -> list[str]:
    """The gate(s) a pull request into `role` from this head leads to ([] when it cannot be told; see route)."""
    return route(cfg, f, role, head)[0]


def guard_verdict(cfg: dict[str, Any], f: Facts, gates: list[str] | None = None,
                  kind: str = "") -> tuple[bool, list[str]]:
    """guarded_paths: a change under a guarded path (.github/) needs a fresh, independent approval by its
    decider at every level, whatever else passes. An agent's approval counts only where autonomy lets an
    agent sign the pull request's gate. Returns (ok, the unmet needs, each naming who acts): the caller lists
    them with its own, so one refusal names everything still missing."""
    gates = gates or ["*"]
    approvers = [a for a in fresh_approvers(f) if independent(cfg, f, a)]
    needs: list[str] = []
    for guard in cfg.get("guarded_paths") or []:
        hit = [x["filename"] for x in f.files if path_matches(x["filename"], guard["path"])]
        if not hit:
            continue
        deciders = [a for a in approvers if a in guard["deciders"]]
        if any(all(allowed(cfg, "sign", kind, a, g) for g in gates) for a in deciders):
            continue
        team = guard.get("decider_team") or "the decider team"
        if deciders:
            needs.append(f"a human {team} approval on {short(f.head_sha)} (it changes {guard['path']}; "
                         f"{deciders[0]} is an agent)")
        else:
            needs.append(f"a {team} approval on {short(f.head_sha)} (it changes {guard['path']})")
    return not needs, needs


def known_identities(cfg: dict[str, Any]) -> list[str]:
    """Every identity policy.json names (deciders and attesters of each gate, code owners, guard deciders,
    verifiers, agents): the people and agents who may act on a pull request, as far as the evaluator knows."""
    out: set[str] = set(cfg.get("verifiers") or []) | set(cfg.get("agents") or [])
    for rule in (cfg.get("gates") or {}).values():
        for r in [rule, *(rule.get("kinds") or {}).values()]:
            out |= set(r.get("deciders") or []) | set(r.get("attesters") or [])
    for entry in [*(cfg.get("owners") or []), *(cfg.get("guarded_paths") or [])]:
        out |= {d for d in entry.get("deciders") or [] if not d.startswith("@")}
    return sorted(out)


def may_act(cfg: dict[str, Any], f: Facts, act: str, kind: str, pool: list[str]) -> list[str]:
    """Who in the pool may still do the act on this pull request: not an author (independence) and allowed
    the act by autonomy (an agent only where autonomy gives agents the act)."""
    return sorted(p for p in pool if independent(cfg, f, p) and allowed(cfg, act, kind, p))


def one_of(names: list[str]) -> str:
    """`ana`, `ana or raj`, `ana, raj or rel`, `ana, raj, rel or 2 more`."""
    if len(names) <= 3:
        return " or ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
    return f"{', '.join(names[:3])} or {len(names) - 3} more"


# a task has one branch name ({kind}/{id}-{task}), so the redo closes the old PR and deletes its branch first
REDO = "the agent redoes the change in a new PR (close this one and delete its branch first)"


def no_one_left(cfg: dict[str, Any], f: Facts, who: str, team: str) -> str:
    """The way out when every identity allowed to verify / review / sign is an author of the change."""
    return (f"no independent {who} left (authors: {', '.join(sorted(authors(cfg, f)))}) — add a {who} to {team}, "
            f"or {REDO}")


def review_verdict(cfg: dict[str, Any], f: Facts) -> Verdict:
    """policy-review on a task PR (into the feature branch, or a shortcut task PR into the integration branch):
    the repo's task-gate level's needs on the head.

    The description leads with what is missing and who may still act (not an author, allowed by autonomy),
    then the detail; when nobody independent remains it names the fix instead (add a verifier to the team,
    or the agent redoes the change in a new PR)."""
    ctx = "policy-review"
    lost = unattributed_verdict(cfg, f, ctx)
    if lost:
        return lost
    head = classify(f.head_ref, cfg) or {}
    kind = head.get("kind", "")
    needs = list(cfg.get("task_gate_needs") or [])
    wanted: list[tuple[str, list[str] | None, str]] = []  # (what is missing, who may act or None, the detail)
    passed: list[str] = []
    who = authors(cfg, f)
    label = cfg["verified_label"]
    known = known_identities(cfg)
    verifiers_team = str(cfg.get("verifiers_team") or "")
    team = verifiers_team or "the verifiers team (governance verifiers:)"
    owner_team = team
    if "verified" in needs:
        by = next((e["actor"] for e in reversed(f.label_events) if e["event"] == "labeled" and e["label"] == label), "")
        pool = may_act(cfg, f, "verify", kind, cfg.get("verifiers") or known)
        if label not in f.labels or not by:
            wanted.append((label, pool, f"someone who verified the change (not an author) adds {label}"))
        elif not independent(cfg, f, by):
            wanted.append((f"{label} again", pool, f"{label} was set by an author ({by}); a non-author who "
                                                   f"verified it sets it again"))
        elif not allowed(cfg, "verify", kind, by):
            wanted.append((f"{label} by a person", pool,
                           f"{label} was set by the agent {by}, but verify is human for {kind}; a person sets it"))
        elif cfg.get("verifiers") and by not in cfg["verifiers"]:
            wanted.append((f"{label} by the verifier team", pool,
                           f"{label} was set by {by}, who is not in the verifier team {verifiers_team}"))
        else:
            passed.append(f"verified by {named(cfg, [by])}")
    approvers = [a for a in fresh_approvers(f) if independent(cfg, f, a) and allowed(cfg, "review", kind, a)]
    if "approval" in needs:
        if approvers:
            passed.append(f"approved by {named(cfg, approvers)}")
        else:
            wanted.append((f"an approval on {short(f.head_sha)}", may_act(cfg, f, "review", kind, known),
                           f"an approval on {short(f.head_sha)} by a non-author (authors: {', '.join(sorted(who))})"))
    if "code-owner-approval" in needs:
        uncovered = []
        for x in f.files:
            entry = owners_of(x["filename"], cfg.get("owners") or [])
            if not entry or not any(a in entry["deciders"] for a in approvers):
                uncovered.append((x["filename"], (entry or {}).get("decider_team") or "no owner", entry))
        if uncovered:
            teams = sorted({t for _, t, _ in uncovered})
            owners = sorted({d for _, _, e in uncovered for d in (e or {}).get("deciders") or []})
            owner_team = " or ".join(teams)
            wanted.append((f"a code-owner approval on {short(f.head_sha)}", may_act(cfg, f, "review", kind, owners),
                           f"a code-owner approval on {short(f.head_sha)} from {', '.join(teams)} "
                           f"({len(uncovered)} file(s), e.g. {uncovered[0][0]})"))
        else:
            passed.append(f"code-owner approval by {named(cfg, approvers)}")
    if ("approval" in needs or "code-owner-approval" in needs) and blockers(f):
        text = f"changes requested by {', '.join(blockers(f))} are resolved (they approve or dismiss)"
        wanted.append((text, None, text))
    wanted += [(g, None, g) for g in guard_verdict(cfg, f)[1]]
    if not wanted:
        return Verdict(ctx, True, f"{cfg['task_gate']}: " + ("; ".join(passed) or "nothing required"))
    level = cfg["task_gate"]
    missing = [detail for _, _, detail in wanted]
    stuck = next((what for what, pool, _ in wanted if pool == []), None)
    if stuck is not None:
        role = "verifier" if stuck.startswith(label) else "reviewer"
        team = owner_team if stuck.startswith("a code-owner") else team
        lead = f"{level}: {no_one_left(cfg, f, role, team)}"
        return Verdict(ctx, False, f"{lead}; needs " + "; ".join(missing),
                       [f"add a {role} to {team} (not an author of this change), or {REDO}", *missing])
    groups: list[tuple[list[str], list[str] | None]] = []
    for what, pool, _ in wanted:
        if groups and pool and groups[-1][1] == pool:
            groups[-1][0].append(what)
        else:
            groups.append(([what], pool))
    lead = "; ".join(" and ".join(acts) + (f" by {one_of(pool)}" if pool else "") for acts, pool in groups)
    details = [d for what, _, d in wanted if d != what]
    return Verdict(ctx, False, f"{level}: needs {lead}" + (f" — {'; '.join(details)}" if details else ""), missing)


def sign_command(cfg: dict[str, Any], gate: str, item: str) -> str:
    """The command that signs a gate for an item (policy.json gates.<gate>.sign, from the contract's gate node)."""
    cmd = str(((cfg.get("gates") or {}).get(gate) or {}).get("sign") or "")
    return cmd.replace("{id}", item or "{id}")


def containment_needs(cfg: dict[str, Any], f: Facts) -> list[str]:
    """The containment rules the head fails now (policy-merge-source ran when the pull request opened; the
    feature branch may have moved since): each as its fix. Nothing when the tips were not read."""
    if f.tips is None:
        return []
    out = []
    head = classify(f.head_ref, cfg) or {}
    for rule in containment(cfg, head, base_role(f.base_ref, cfg) or ""):
        tip = f.tips.get(rule["branch"])
        if tip is not None and not tip[1]:
            out.append(f"{f.head_ref} to contain the tip of {rule['branch']} ({short(tip[0])}): merge {rule['branch']} "
                       f"into {f.head_ref} and push")
    return out


def gate_verdict(cfg: dict[str, Any], f: Facts, gates: list[str], kind: str) -> Verdict:
    """policy-gate: the gate is signed on the current head, the guarded paths are met, nothing requested
    changes, and the head branch has no open policy-audit finding.

    Signed means a valid attestation (accepted_attestations) by a decider or an allowed agent. For a gate
    that signs nothing (signs: [], e.g. harness) a fresh, independent approval by its decider also signs."""
    ctx = "policy-gate"
    lost = unattributed_verdict(cfg, f, ctx)
    if lost:
        return lost
    rules = {g: gate_rule(cfg, g, kind) for g in gates}
    plain = [g for g in gates if not signs(cfg, g)]
    approvers = [a for a in fresh_approvers(f) if independent(cfg, f, a)]
    signers: list[str] = []
    unattested: list[str] = []
    refused: list[str] = []
    for a in approvers:
        own = [g for g, r in rules.items() if a in r["deciders"]]
        may = [g for g in own if allowed(cfg, "sign", kind, a, g)]
        if any(g in plain for g in may):
            signers.append(a)
        elif may:
            unattested.append(a)
        elif own or (a in (cfg.get("agents") or []) and not any(allowed(cfg, "sign", kind, a, g) for g in gates)):
            refused.append(agent_refused(own or gates, a))  # an agent where autonomy keeps agents from signing
    attested, ignored = accepted_attestations(cfg, f, gates, kind)
    teams = sorted({r["decider_team"] for r in rules.values() if r["decider_team"]}) or ["the decider team"]
    # who may act never lists an author (independence) or an agent autonomy keeps from signing
    attesters = sorted({a for g, r in rules.items() for a in r["attesters"]
                        if independent(cfg, f, a) and allowed(cfg, "sign", kind, a, g)})
    label = "/".join(gates)
    item = head_item(cfg, f)
    cmd = " or ".join(dict.fromkeys(c for c in (sign_command(cfg, g, item) for g in gates if g not in plain) if c))
    missing: list[str] = []
    pool = sorted({a for g, r in rules.items() for a in [*r["deciders"], *r["attesters"]]
                   if independent(cfg, f, a) and allowed(cfg, "sign", kind, a, g)})
    stuck = not signers and not attested and not pool
    if not signers and not attested:
        member = f"a member of {' or '.join(teams)}"
        by = member + (f" or {' / '.join(attesters)}" if attesters else "")
        who_may = f" (who may act: {one_of(pool)})" if pool else ""
        if plain:
            how = f"needs an approval by {member} on {short(f.head_sha)}"
            if attesters:
                how += f", or an attestation for {label} by {' / '.join(attesters)}"
            how += who_may
        elif ignored:
            how = f"attestation ignored ({ignored[0]})" + (f"; sign again with {cmd}" if cmd else "")
        elif unattested:
            how = "approval without attestation" + (f"; sign with {cmd}" if cmd else "")
        else:
            how = (f"needs an attestation by {by} on {short(f.head_sha)}{who_may}"
                   + (f"; sign with {cmd}" if cmd else ""))
        missing.append(how)
    for g, r in rules.items():  # rc.9 (#184): a contract gate is signed by its provider and every consumer
        cs = r.get("consumer_signers") or {}
        if not cs or not attested:
            continue
        if not set(attested) & set(r["deciders"]):
            missing.append(f"needs {g} signed by the provider's {r['decider_team'] or 'decider team'} "
                           f"(one of: {', '.join(r['deciders']) or 'nobody'})")
        for consumer, logins in cs.items():
            if not set(attested) & set(logins):
                missing.append(f"needs {g} signed for consumer {consumer} by its owner (one of: "
                               f"{', '.join(logins) or 'nobody in its owner team'})")
    if blockers(f):
        missing.append(f"needs changes requested by {', '.join(blockers(f))} resolved")
    if f.open_findings:
        missing.append(f"needs the policy-audit finding on {audited_branch(cfg, f.head_ref) or f.head_ref} repaired "
                       f"and its issue closed ({f.open_findings[0]}), then a comment on this pull request")
    missing += [f"needs {m}" for m in guard_verdict(cfg, f, gates, kind)[1]]
    missing += [f"needs {m}" for m in containment_needs(cfg, f)]
    undropped = undropped_papers(cfg, f, gates)
    if undropped:
        missing.insert(0, f"papers not dropped: {', '.join(undropped)} — commit the drop (the PR's opener or "
                          f"agent), then sign")
    if missing:
        detail = "; ".join(missing)
        if ignored and plain:
            detail += f" (ignored: {ignored[0]})"
        if stuck:  # every decider who may sign is an author: name the way out first
            team = " or ".join(teams)
            # an agent that tried to sign where autonomy keeps it from signing: that reason leads
            why = refused[0] if refused else next((i.split(": ", 1)[1] for i in ignored if "needs a human signer" in i),
                                                   "")
            lead = f"{why} — {no_one_left(cfg, f, 'human signer' if why else 'signer', team)}" if why else (
                f"{label}: {no_one_left(cfg, f, 'signer', team)}")
            return Verdict(ctx, False, f"{lead}; {detail}",
                           [f"add a signer to {team} (not an author of this change), or {REDO}", *missing])
        if refused and not signers and not attested:
            return Verdict(ctx, False, f"{refused[0]} — {detail}", missing)
        return Verdict(ctx, False, f"{label}: {detail}", missing)
    by = named(cfg, signers, "approval") if signers else named(cfg, attested, "attestation")
    return Verdict(ctx, True, f"{label}: signed by {by}")


def undropped_papers(cfg: dict[str, Any], f: Facts, gates: list[str]) -> list[str]:
    """The gates' drop paths (policy.json gates.<gate>.drops, from artifacts.drop-at) that still exist at the head:
    a gate's papers go in the pull request that passes it, before it is signed."""
    if f.present is None:
        return []
    item = head_item(cfg, f)
    return [p for p in dict.fromkeys(p for g in gates for p in drop_paths(cfg, g, item)) if p in f.present]


def wave_label_verdict(cfg: dict[str, Any], f: Facts, head: dict[str, str]) -> Verdict:
    label = cfg["wave_label"]
    ticket = f"{head.get('id')} wave {head.get('wave')}"
    if f.wave_accepted:
        return Verdict("policy-gate", True, f"wave {head.get('wave')}: {label} on the wave ticket")
    need = f"the tech lead adds {label} to the wave ticket ({ticket}), then comments on this pull request"
    return Verdict("policy-gate", False, f"wave sign-off label: needs {need}", [need])


def audited_branch(cfg: dict[str, Any], head_ref: str) -> str:
    """The audited branch whose findings a pull request from head_ref answers for: the head itself when it is
    an audited branch; for a head bound by a containment rule (an integrate branch), the branch it contains
    (feature/{id}); else '' (nothing audited)."""
    head = classify(head_ref, cfg) or {}
    audited = cfg.get("audited", [])
    if head.get("type") in audited:
        return head_ref
    for rule in (cfg.get("gates") or {}).values():
        contains = rule.get("contains") or {}
        if contains and contains.get("applies_to") == head.get("type") and contains.get("branch") in audited:
            return fill(cfg["branches"][contains["branch"]], head)
    return ""


def audit_status(cfg: dict[str, Any], f: Facts) -> Verdict:
    """policy-audit on a PR into integration / release: the audit result of the head branch (of the feature
    branch an integrate head contains)."""
    branch = audited_branch(cfg, f.head_ref)
    if not branch:
        return Verdict("policy-audit", True, f"{NA}: {f.head_ref} is not an audited branch")
    if f.open_findings:
        need = f"repair or revert, close the finding ({f.open_findings[0]}), then comment on this pull request"
        return Verdict("policy-audit", False, f"open finding on {branch}: {need}", [need])
    return Verdict("policy-audit", True, f"no open finding on {branch}")


def hold_on(cfg: dict[str, Any], f: Facts) -> dict[str, str] | None:
    """The hold on this pull request ({where, by}): the hold label on the pull request itself (who added it, from
    its label events), else the item ticket's (Facts.held, read by the GitHub class); None when not held."""
    label = str(cfg.get("hold_label") or "")
    if label and label in f.labels:
        by = next((e["actor"] for e in reversed(f.label_events) if e["event"] == "labeled" and e["label"] == label), "")
        return {"where": "this pull request", "by": by}
    return f.held


def held_verdict(context: str, hold: dict[str, str], then: Verdict) -> Verdict:
    """A held pull request fails policy-review and policy-gate whatever else passes: the description names who
    added hold and the fix; the verdict it would have had otherwise follows (the run summary keeps it)."""
    where, by = hold["where"], hold.get("by") or "someone"
    need = f"remove the hold label from {where}" + (
        "" if where == "this pull request" else ", then comment on this pull request to run the checks again")
    rest = f"; then {then.why}" if not then.ok else ""
    return Verdict(context, False, f"held: {by} added hold to {where} — remove the hold label to resume{rest}",
                   [need, *then.needs])


def shortcut_task(cfg: dict[str, Any], role: str, head: dict[str, str], kind: str) -> bool:
    """A shortcut task pull request: a task branch into a role that accepts it only for a shortcut kind flow
    (policy.json kind_flows: shortcut, or shortcut-if-single-task, which policy-merge-source lets in with one
    task). It carries the task gate (policy-review) and its kind's integrate gate (policy-gate)."""
    return (head.get("type") == "task" and head["type"] in cfg["branches"]["accepts_shortcut"].get(role, [])
            and is_shortcut(kind, cfg))


def pr_kind(f: Facts, cfg: dict[str, Any]) -> str:
    """The item kind of a pull request whose branch does not carry it (feature/{id}): its kind/<k> label."""
    return next((lb.split("/", 1)[1] for lb in f.labels if lb.startswith("kind/") and lb.split("/", 1)[1]
                 in cfg.get("kinds", [])), "")


def evaluate(cfg: dict[str, Any], f: Facts) -> list[Verdict]:
    """Every status policy.yml posts for this pull request (each passes n/a where it does not apply)."""
    role = base_role(f.base_ref, cfg)
    if role is None:
        return []
    posts = cfg["role_checks"].get(role, [])
    head = classify(f.head_ref, cfg) or {"type": "unknown"}
    kind = head.get("kind") or pr_kind(f, cfg)
    out: dict[str, Verdict] = {}
    if role == "feature" and head["type"] == "task":
        out["policy-review"] = review_verdict(cfg, f)
        out["policy-gate"] = Verdict("policy-gate", True, f"{NA}: a task pull request (policy-review applies)")
    elif shortcut_task(cfg, role, head, kind):
        out["policy-review"] = review_verdict(cfg, f)
        gates = route(cfg, f, role, head)[0]
        out["policy-gate"] = (gate_verdict(cfg, f, gates, kind) if gates else Verdict(
            "policy-gate", False, f"no gate of {kind} leads from {f.head_ref} into {f.base_ref}: {HARNESS_FIX}",
            [HARNESS_FIX]))
    elif role == "feature" and head["type"] == "closeout":
        setting = cfg.get("wave_signoff", "none")
        out["policy-review"] = Verdict("policy-review", True, f"{NA}: a closeout pull request")
        if setting == "label":
            out["policy-gate"] = wave_label_verdict(cfg, f, head)
        elif setting == "gate":
            out["policy-gate"] = gate_verdict(cfg, f, candidate_gates(cfg, f, role, head), kind)
        else:
            out["policy-gate"] = Verdict("policy-gate", True, f"{NA}: wave sign-off none (required checks only)")
    else:
        gates, undecided = route(cfg, f, role, head) if head["type"] != "unknown" else ([], "")
        if head["type"] == "task":
            gates = []  # a task branch into this role only for a shortcut kind flow (above)
        out["policy-review"] = Verdict("policy-review", True, f"{NA}: not a task pull request into a feature branch")
        if gates:
            out["policy-gate"] = gate_verdict(cfg, f, gates, kind)
        elif undecided:
            need = undecided.split(" — ", 1)[-1]
            out["policy-gate"] = Verdict("policy-gate", False, undecided, [need])
        else:
            need = f"open it from a branch {f.base_ref} accepts (see policy-merge-source)"
            out["policy-gate"] = Verdict("policy-gate", False, f"no gate leads from {f.head_ref} into {f.base_ref}: "
                                                               f"{need}", [need])
    hold = hold_on(cfg, f)
    if hold:
        for c in ("policy-review", "policy-gate"):
            out[c] = held_verdict(c, hold, out[c])
    out["policy-audit"] = audit_status(cfg, f)
    return [out[c] for c in posts if c in out]


# ── audit (push) ─────────────────────────────────────────────────────────────


def audit_push(cfg: dict[str, Any], branch: str, sha: str, actor: str, pr: dict[str, Any] | None,
               statuses: dict[str, dict[str, Any]], runs: dict[str, dict[str, Any]]) -> str:
    """'' when the push is gated, else the finding. statuses: context → newest status on the merged PR head
    ({state, creator, run_id}); runs: run_id → {path, event}."""
    if pr is None:
        return f"push {short(sha)} to {branch} by {actor} without a merged pull request"
    role = base_role(branch, cfg) or ""
    by = pr.get("merged_by") or actor
    prov = cfg["provenance"]
    for ctx in cfg["role_checks"].get(role, []):
        if ctx == "policy-audit":
            continue
        s = statuses.get(ctx)
        if not s or s.get("state") != "success":
            return f"PR #{pr['number']} merged by {by} with {ctx}={(s or {}).get('state', 'missing')} on {short(pr['head'])}"
        run = runs.get(str(s.get("run_id") or "")) or {}
        if not (s.get("creator") == prov["creator"] and run.get("path") == prov["workflow"]
                and run.get("event") in prov["events"]):
            src = f"from {run.get('path')} on {run.get('event')}" if run else "outside the policy workflow"
            return (f"PR #{pr['number']} merged by {by}: {ctx}=success was posted by {s.get('creator')} {src} "
                    f"(untrusted)")
    return ""


def bootstrap_finding(cfg: dict[str, Any], f: Facts) -> str:
    """The merge that first adds the policy files cannot be gated by them (they are not on the base yet).
    '' when its gate and guards pass on the merged head now (a decider approved it), else the finding."""
    failed = [v for v in evaluate(cfg, f) if v.context != "policy-audit" and not v.ok]
    if not failed:
        return ""
    return f"PR #{f.number} added the policy files without a decider approval on {short(f.head_sha)}: {failed[0].why}"


def repair_hint(cfg: dict[str, Any], branch: str, f: Facts | None) -> str:
    """The repair command for a finding, with the gate and item filled in from the merged pull request."""
    repair = str(cfg.get("repair") or "/sign-gate {gate} {id} --repair")
    if f is None:
        return repair
    head = classify(f.head_ref, cfg) or {}
    role = base_role(branch, cfg) or ""
    gates = candidate_gates(cfg, f, role, head) if head and role else []
    if head.get("id"):
        repair = repair.replace("{id}", head["id"])
    if len(gates) == 1:
        repair = repair.replace("{gate}", gates[0])
    return repair


def repair_pool(cfg: dict[str, Any], branch: str, f: Facts) -> tuple[list[str], list[str]]:
    """(who may sign the repair of the merged pull request f, the decider teams of its gate): a decider of the
    gate, or an agent identity autonomy lets sign it, who is not among the change's authors (independence)."""
    head = classify(f.head_ref, cfg) or {}
    role = base_role(branch, cfg) or ""
    gates = candidate_gates(cfg, f, role, head) if head and role else []
    kind = head.get("kind") or pr_kind(f, cfg)
    pool: set[str] = set()
    teams: list[str] = []
    for g in gates:
        rule = gate_rule(cfg, g, kind)
        teams.append(rule["decider_team"] or f"{g} decider")
        pool |= {a for a in [*rule["deciders"], *rule["attesters"]]
                 if allowed(cfg, "sign", kind, a, g) and independent(cfg, f, a)}
    return sorted(pool), list(dict.fromkeys(teams))


def audit_next(cfg: dict[str, Any], branch: str, sha: str, f: Facts | None) -> str:
    """The NEXT line of a policy-audit finding: repair or revert; or, when nobody may sign the repair (every
    decider of the gate is an author of the change), add a second human to the decider team."""
    repair = repair_hint(cfg, branch, f)
    if f is not None:
        pool, teams = repair_pool(cfg, branch, f)
        if teams and not pool:
            team = " or ".join(teams)
            return (f"NEXT: add a second human to the {team} team. Every decider who may sign this repair is among "
                    f"PR #{f.number}'s authors ({', '.join(sorted(authors(cfg, f)))}), and the signer must not be an "
                    f"author (independence). Declare the person under the team's members in the governance config, "
                    f"run launchpad init-client --meta --apply and apply-harness, and land the regenerated "
                    f"policy.json; then they repair it with `{repair}` and close this issue.")
    return (f"NEXT: repair it with `{repair}` (the gate's decider signs the change after the fact), or revert "
            f"{short(sha)} through a pull request; then close this issue.")


def audit_title(branch: str, sha: str) -> str:
    return f"policy-audit: ungated change on {branch} ({short(sha)})"


def audit_prefix(branch: str) -> str:
    return f"policy-audit: ungated change on {branch} ("


# ── configuration ────────────────────────────────────────────────────────────


class ConfigError(Exception):
    """policy.json is unreadable or of a schema this evaluator does not read; the message names the fix."""


def check_config(cfg: Any) -> dict[str, Any]:
    """The parsed policy.json when its schema_version is the one this evaluator reads, else ConfigError."""
    if not isinstance(cfg, dict):
        raise ConfigError(f"{POLICY_JSON} is not a JSON object — {HARNESS_FIX}")
    got = cfg.get("schema_version")
    if got != SCHEMA_VERSION:
        older = "an older" if got is None or (isinstance(got, int) and got < SCHEMA_VERSION) else "an unknown"
        raise ConfigError(f"{POLICY_JSON} has {older} schema ({got if got is not None else 'no schema_version'}; "
                          f"this evaluator reads {SCHEMA_VERSION}) — {HARNESS_FIX}")
    return cfg


def load_config(path: str) -> dict[str, Any] | None:
    """policy.json from the evaluator's own checkout, checked; None when it is not there (the bootstrap PR)."""
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ConfigError(f"{POLICY_JSON} is unreadable ({exc}) — {HARNESS_FIX}") from exc
    return check_config(cfg)


def failure_text(exc: BaseException) -> str:
    """A failure status for an evaluator that could not decide: the fix first, so the 140-character cut keeps it."""
    if isinstance(exc, ConfigError):
        return str(exc)
    return f"policy evaluator failed — {HARNESS_FIX} ({type(exc).__name__}: {exc})"


# ── GitHub I/O ───────────────────────────────────────────────────────────────


class GitHub:
    def __init__(self, token: str, repo: str, api: str = "https://api.github.com",
                 policy_path: str = os.path.join(os.path.dirname(os.path.abspath(__file__)), "policy.json")) -> None:
        self.token, self.repo, self.api = token, repo, api.rstrip("/")
        self.policy_path = policy_path

    def req(self, method: str, path: str, body: Any = None, params: dict[str, Any] | None = None) -> Any:
        url = self.api + path + ("?" + urllib.parse.urlencode(params) if params else "")
        data = json.dumps(body).encode() if body is not None else None
        rq = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "prayog-policy"})
        with urllib.request.urlopen(rq, timeout=30) as resp:
            raw = resp.read()
        return json.loads(raw) if raw else {}

    def paginate(self, path: str, params: dict[str, Any] | None = None) -> list[Any]:
        out: list[Any] = []
        page = 1
        while True:
            got = self.req("GET", path, params={**(params or {}), "per_page": 100, "page": page})
            items = got if isinstance(got, list) else []
            out += items
            if len(items) < 100:
                return out
            page += 1

    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        return self.req("POST", "/graphql", {"query": query, "variables": variables}).get("data") or {}

    def r(self, tail: str) -> str:
        return f"/repos/{self.repo}{tail}"

    def config(self, ref: str) -> dict[str, Any]:
        got = self.req("GET", self.r(f"/contents/{POLICY_JSON}"), params={"ref": ref})
        return json.loads(base64.b64decode(got["content"]).decode("utf-8"))

    def has_config(self, ref: str) -> bool:
        try:
            self.config(ref)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return False
            raise
        return True

    def trusted_config(self) -> dict[str, Any] | None:
        """policy.json from the commit the evaluator itself runs from (the file next to it in the sparse
        checkout): never the pull request's base or head, so a branch cut before a harness bump cannot pair
        a new evaluator with an old configuration. None before the policy files exist (the bootstrap PR)."""
        return load_config(self.policy_path)

    def open_findings(self, branch: str) -> list[str]:
        prefix = audit_prefix(branch)
        return [i["title"] for i in self.paginate(self.r("/issues"), {"state": "open"})
                if "pull_request" not in i and str(i.get("title", "")).startswith(prefix)]

    def file_digests(self, sha: str, paths: list[str], algo: str = "sha256") -> dict[str, str] | None:
        """path → content digest for the files at a commit under the given paths, read through the API (one
        recursive tree, then each blob); None when the tree is too large to list in one read."""
        tree = self.req("GET", self.r(f"/git/trees/{sha}"), params={"recursive": "1"})
        if tree.get("truncated"):
            return None
        out: dict[str, str] = {}
        for e in tree.get("tree") or []:
            path = e.get("path", "")
            if e.get("type") != "blob" or not any(path == p or path.startswith(p.rstrip("/") + "/") for p in paths):
                continue
            blob = self.req("GET", self.r(f"/git/blobs/{e['sha']}"))
            out[path] = content_digest(base64.b64decode(blob.get("content") or ""), algo)
        return out

    def exists(self, path: str, ref: str) -> bool:
        """A file or folder is in the repo at a commit (contents API: 404 when it is not)."""
        try:
            self.req("GET", self.r(f"/contents/{urllib.parse.quote(path.rstrip('/'))}"), params={"ref": ref})
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return False
            raise
        return True

    def is_ancestor(self, sha: str, head: str) -> bool:
        """sha is head or an ancestor of it (compare API: identical or ahead)."""
        if sha == head:
            return True
        try:
            got = self.req("GET", self.r(f"/compare/{sha}...{head}"))
        except urllib.error.HTTPError:
            return False
        return got.get("status") in ("identical", "ahead")

    def tip_contained(self, branch: str, head: str) -> tuple[str, bool] | None:
        """(the branch's tip sha, whether head contains it: the tip is head or an ancestor of it), or None when
        the branch does not exist."""
        try:
            tip = self.req("GET", self.r(f"/branches/{urllib.parse.quote(branch, safe='')}"))["commit"]["sha"]
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise
        return tip, self.is_ancestor(tip, head)

    def signed_contents(self, f: Facts, algo: str) -> None:
        """Read the files each attestation on the current head signs, at the head and at its facts-head (when
        that is the head or an ancestor of it), into f.contents; the facts-heads that are, into f.ancestors."""
        wanted: dict[str, set[str]] = {}
        for note in f.notes:
            got = parse_attestation(note.get("body") or "")
            paths = (got or {}).get("artifact-paths")
            if not got or got.get("head") != f.head_sha or not isinstance(paths, list):
                continue
            facts_head = str(got.get("facts-head") or "")
            if not re.fullmatch(r"[0-9a-f]{40}", facts_head) or not (
                    facts_head in f.ancestors or self.is_ancestor(facts_head, f.head_sha)):
                continue
            f.ancestors.add(facts_head)
            for ref in (f.head_sha, facts_head):
                wanted.setdefault(ref, set()).update(str(p) for p in paths)
        for ref, paths in wanted.items():
            read = self.file_digests(ref, sorted(paths), algo)
            if read is not None:
                f.contents[ref] = read

    def item_ticket(self, cfg: dict[str, Any], kind: str, item: str) -> dict[str, Any] | None:
        """The item ticket of an item ({repo, number, labels}), or None when there is none to be found. An id whose
        format names the repo and the intake issue (BUG-{repo}-{issue}) is that issue; any other id is the issue
        in a programme repo whose body carries the whole board marker (policy.json board_marker). The id is a
        well-formed item id (the branch pattern matched it), and is sent as a query parameter only."""
        org = str(cfg.get("org") or "")
        repos = set((cfg.get("repo_codes") or {}).keys())
        fields = item_id_fields(cfg, kind, item)
        if fields.get("repo") and fields.get("issue"):
            name = next((n for n, c in (cfg.get("repo_codes") or {}).items() if c == fields["repo"]), "")
            if not name:
                return None
            got = self.req("GET", f"/repos/{org}/{name}/issues/{int(fields['issue'])}")
            if got.get("pull_request"):
                return None
            return {"repo": name, "number": got["number"], "labels": [lb["name"] for lb in got.get("labels") or []]}
        marker = str(cfg.get("board_marker") or "").replace("{key}", item)
        if not marker:
            return None
        quoted = marker.removeprefix("<!--").strip()
        got = self.req("GET", "/search/issues", params={"q": f'"{quoted}" in:body org:{org} is:issue', "per_page": 20})
        for hit in got.get("items") or []:
            name = str(hit.get("repository_url") or "").rsplit("/", 1)[-1]
            if marker in str(hit.get("body") or "") and (not repos or name in repos):
                return {"repo": name, "number": hit["number"], "labels": [lb["name"] for lb in hit.get("labels") or []]}
        return None

    def ticket_hold(self, cfg: dict[str, Any], head: dict[str, str], kind: str) -> dict[str, str] | None:
        """The hold on the pull request's item ticket ({where, by}: who added the hold label, from the ticket's
        events), or None when the ticket carries no hold or cannot be read (the run log says which)."""
        label = str(cfg.get("hold_label") or "")
        item = head.get("id", "")
        if not label or not item:
            return None
        try:
            ticket = self.item_ticket(cfg, kind, item)
            if not ticket or label not in ticket["labels"]:
                return None
            where = f"{cfg.get('org')}/{ticket['repo']}#{ticket['number']}"
            events = self.paginate(f"/repos/{cfg.get('org')}/{ticket['repo']}/issues/{ticket['number']}/events")
        except (urllib.error.URLError, KeyError, ValueError) as exc:
            print(f"item ticket of {item} not read ({exc}): its hold is not checked")
            return None
        by = next(((e.get("actor") or {}).get("login", "") for e in reversed(events)
                   if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == label), "")
        return {"where": where, "by": by}

    def facts(self, number: int, cfg: dict[str, Any]) -> Facts:
        pr = self.req("GET", self.r(f"/pulls/{number}"))
        commits = self.paginate(self.r(f"/pulls/{number}/commits"))
        reviews = self.paginate(self.r(f"/pulls/{number}/reviews"))
        files = self.paginate(self.r(f"/pulls/{number}/files"))
        events = self.paginate(self.r(f"/issues/{number}/events"))
        owner, name = self.repo.split("/", 1)
        q = ("query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){"
             "comments(last:100){nodes{author{login} body editor{login} url}}"
             "reviews(last:100){nodes{author{login} body state editor{login} url}}}}}")
        d = ((self.graphql(q, {"o": owner, "r": name, "n": number}).get("repository") or {}).get("pullRequest") or {})
        notes = [*((d.get("comments") or {}).get("nodes") or []),
                 *[n for n in ((d.get("reviews") or {}).get("nodes") or []) if n.get("state") == "APPROVED"]]
        f = Facts(
            number=number, head_sha=pr["head"]["sha"], head_ref=pr["head"]["ref"], base_ref=pr["base"]["ref"],
            opener=pr["user"]["login"], title=str(pr.get("title") or ""), draft=bool(pr.get("draft")),
            labels=[lb["name"] for lb in pr.get("labels") or []],
            commits=[commit_facts(c) for c in commits],
            reviews=[{"user": (r.get("user") or {}).get("login"), "state": r.get("state"),
                      "commit_id": r.get("commit_id")} for r in reviews],
            files=[{"filename": x["filename"], "status": x.get("status", "")} for x in files],
            label_events=[{"event": e.get("event"), "label": (e.get("label") or {}).get("name"),
                           "actor": (e.get("actor") or {}).get("login")} for e in events
                          if e.get("event") in ("labeled", "unlabeled")],
            notes=[{"author": (n.get("author") or {}).get("login"), "body": n.get("body") or "",
                    "editor": (n.get("editor") or {}).get("login"), "url": n.get("url")} for n in notes],
        )
        self.signed_contents(f, algorithm(cfg))
        head = classify(f.head_ref, cfg) or {}
        rules = containment(cfg, head, base_role(f.base_ref, cfg) or "")
        if rules:
            f.tips = {r["branch"]: tip for r in rules if (tip := self.tip_contained(r["branch"], f.head_sha))}
        item = head.get("id", "")
        drops = sorted({p for g in (cfg.get("gates") or {}) for p in drop_paths(cfg, g, item)}) if item else []
        if drops:
            f.present = {p for p in drops if self.exists(p, f.head_sha)}
        audited = audited_branch(cfg, f.head_ref)
        if audited:
            f.open_findings = self.open_findings(audited)
        if cfg.get("hold_label") not in f.labels:
            f.held = self.ticket_hold(cfg, head, head.get("kind") or pr_kind(f, cfg))
        if head.get("type") == "closeout" and cfg.get("wave_signoff") == "label":
            title = f"{head.get('id')} wave {head.get('wave')}: {cfg['repo']}"
            issues = self.paginate(self.r("/issues"), {"state": "all", "labels": cfg["wave_label"]})
            f.wave_accepted = any(str(i.get("title", "")).startswith(title) for i in issues)
        return f

    def status(self, sha: str, v: Verdict, run_url: str) -> None:
        self.req("POST", self.r(f"/statuses/{sha}"), {"state": v.state, "context": v.context,
                                                      "description": description(v.why), "target_url": run_url})


def live_deciders(gh: GitHub, cfg: dict[str, Any], token: str) -> None:
    """decider_source app-token: replace the generated decider lists with live team membership."""
    teams: dict[str, list[str]] = {}

    def members(team: str) -> list[str]:
        if team not in teams:
            got = gh.__class__(token, gh.repo, gh.api).paginate(f"/orgs/{cfg['org']}/teams/{team}/members")
            teams[team] = [m["login"] for m in got]
        return teams[team]

    for entry in [*cfg.get("guarded_paths", []), *cfg.get("owners", []), *cfg.get("gates", {}).values(),
                  *[k for g in cfg.get("gates", {}).values() for k in (g.get("kinds") or {}).values()]]:
        if entry.get("decider_team"):
            entry["deciders"] = members(entry["decider_team"])
    if cfg.get("verifiers_team"):
        cfg["verifiers"] = members(cfg["verifiers_team"])


def _summary(lines: list[str]) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    print("\n".join(lines))
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")


def _pr_number(gh: GitHub, event_name: str, event: dict[str, Any]) -> int | None:
    if event_name == "workflow_run":
        wr = event.get("workflow_run") or {}
        prs = wr.get("pull_requests") or []
        if prs:
            return int(prs[0]["number"])
        owner = ((wr.get("head_repository") or {}).get("owner") or {}).get("login", "")
        listed = gh.paginate(gh.r("/pulls"), {"state": "open", "head": f"{owner}:{wr.get('head_branch')}"})
        hit = next((p for p in listed if p["head"]["sha"] == wr.get("head_sha")), listed[0] if listed else None)
        return int(hit["number"]) if hit else None
    if event_name == "issue_comment":
        issue = event.get("issue") or {}
        return int(issue["number"]) if issue.get("pull_request") else None
    pr = event.get("pull_request") or {}
    return int(pr["number"]) if pr else None


def run_evaluate(gh: GitHub, event_name: str, event: dict[str, Any], run_url: str) -> int:
    number = _pr_number(gh, event_name, event)
    if number is None:
        print("no pull request for this event")
        return 0
    pr = gh.req("GET", gh.r(f"/pulls/{number}"))
    cfg: dict[str, Any] | None = None
    try:
        cfg = gh.trusted_config()
        return _evaluate_pr(gh, event_name, event, run_url, number, pr, cfg)
    except Exception as exc:  # never end without a status: post the failure and its fix, then fail the job
        traceback.print_exc()
        why = failure_text(exc)
        role = base_role(pr["base"]["ref"], cfg) if cfg and not isinstance(exc, ConfigError) else None
        contexts = (cfg or {}).get("role_checks", {}).get(role) if role else None
        for context in contexts or ["policy-gate"]:
            gh.status(pr["head"]["sha"], Verdict(context, False, why, [HARNESS_FIX]), run_url)
        _summary([f"## policy on #{number}: failure — {why}", f"  - NEXT: {HARNESS_FIX}"])
        return 1


def _evaluate_pr(gh: GitHub, event_name: str, event: dict[str, Any], run_url: str, number: int,
                 pr: dict[str, Any], cfg: dict[str, Any] | None) -> int:
    if cfg is None:
        print(f"{BOOTSTRAP}: no {POLICY_JSON} on the default branch yet")
        return 0
    if base_role(pr["base"]["ref"], cfg) is None:
        print(f"base {pr['base']['ref']}: not a governed branch")
        return 0
    if event_name == "pull_request_target" and event.get("action") == "synchronize":
        names = {lb["name"] for lb in pr.get("labels") or []}
        for label in cfg.get("remove_on_push") or []:
            if label in names:
                gh.req("DELETE", gh.r(f"/issues/{number}/labels/{urllib.parse.quote(label)}"))
                print(f"removed {label}: new push {short(pr['head']['sha'])}")
    token = os.environ.get("POLICY_TOKEN", "")
    if cfg.get("decider_source", {}).get("type") == "app-token" and token:
        live_deciders(gh, cfg, token)
    f = gh.facts(number, cfg)
    verdicts = evaluate(cfg, f)
    lines = [f"## policy on #{number} ({f.head_ref} → {f.base_ref}, head {short(f.head_sha)})"]
    for v in verdicts:
        gh.status(f.head_sha, v, run_url)
        lines.append(f"- **{v.context}**: {v.state} — {v.why}")
        lines += [f"  - NEXT: {n}" for n in v.needs]
    _summary(lines)
    return 0


def run_audit(gh: GitHub, event: dict[str, Any], actor: str, run_url: str) -> int:
    branch = str(event.get("ref", "")).removeprefix("refs/heads/")
    sha = event.get("after") or os.environ.get("GITHUB_SHA", "")
    try:
        cfg = gh.trusted_config()
        if cfg is None:
            raise ConfigError(f"no {POLICY_JSON} next to the evaluator — {HARNESS_FIX}")
        return _audit_push(gh, cfg, branch, sha, actor, run_url)
    except Exception as exc:  # never end without a status
        traceback.print_exc()
        why = failure_text(exc)
        gh.status(sha, Verdict("policy-audit", False, why, [HARNESS_FIX]), run_url)
        _summary([f"## policy-audit {branch} {short(sha)}: failure — {why}", f"  - NEXT: {HARNESS_FIX}"])
        return 1


def _audit_push(gh: GitHub, cfg: dict[str, Any], branch: str, sha: str, actor: str, run_url: str) -> int:
    prs = gh.req("GET", gh.r(f"/commits/{sha}/pulls"))
    pr = next((p for p in prs if p.get("merged_at") and p["base"]["ref"] == branch and p.get("merge_commit_sha") == sha),
              None)
    statuses: dict[str, dict[str, Any]] = {}
    runs: dict[str, dict[str, Any]] = {}
    info = None
    if pr:
        info = {"number": pr["number"], "head": pr["head"]["sha"], "merged_by": (pr.get("merged_by") or {}).get("login")}
        for s in gh.paginate(gh.r(f"/commits/{pr['head']['sha']}/statuses")):  # newest first
            statuses.setdefault(s["context"], {"state": s["state"], "creator": (s.get("creator") or {}).get("login"),
                                               "run_id": (re.search(r"/actions/runs/(\d+)", s.get("target_url") or "")
                                                          or [None, None])[1]})
        for s in statuses.values():
            rid = s.get("run_id")
            if rid and rid not in runs:
                try:
                    run = gh.req("GET", gh.r(f"/actions/runs/{rid}"))
                    runs[rid] = {"path": run.get("path"), "event": run.get("event")}
                except urllib.error.HTTPError:
                    pass
    finding = audit_push(cfg, branch, sha, actor, info, statuses, runs)
    f = gh.facts(pr["number"], cfg) if finding and pr else None
    if f and not gh.has_config(pr["base"]["sha"]):
        finding = bootstrap_finding(cfg, f)
        if not finding:
            print(f"PR #{pr['number']} first added the policy files; its gate passes on {short(f.head_sha)}")
    token = os.environ.get("POLICY_TOKEN", "")
    if not finding and token:  # rule-suites need an admin-read token; GITHUB_TOKEN cannot read them
        try:
            suites = GitHub(token, gh.repo, gh.api).req("GET", gh.r("/rulesets/rule-suites"),
                                                        params={"ref": f"refs/heads/{branch}", "rule_suite_result": "bypass"})
            hit = next((s for s in suites if s.get("after_sha") == sha), None)
            if hit:
                finding = f"push {short(sha)} to {branch} bypassed the rulesets (by {hit.get('actor_name')})"
        except urllib.error.HTTPError as exc:
            print(f"rule-suites unreadable ({exc.code})")
    v = Verdict("policy-audit", not finding, finding or f"{branch} {short(sha)}: arrived through a gated pull request")
    gh.status(sha, v, run_url)
    if finding:
        gh.req("POST", gh.r("/issues"), {"title": audit_title(branch, sha), "body": (
            f"{finding}\n\nRun: {run_url}\n\n{audit_next(cfg, branch, sha, f)} policy-gate refuses pull requests "
            f"from {branch} while this issue is open.")})
    _summary([f"## policy-audit {branch} {short(sha)}: {v.state} — {v.why}"])
    return 0


BRANCH_CHECK_NAMES = {"branch-name": "policy-branch-name", "merge-source": "policy-merge-source"}


def _workflow_escape(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def report_branch_check(mode: str, ok: bool, text: str) -> None:
    """A branch check's verdict where the pull request shows it: an annotation on the check run (the description,
    cut to GitHub's 140 characters), the job summary (in full) and the log."""
    check = BRANCH_CHECK_NAMES.get(mode, mode)
    level = "notice" if ok else "error"
    print(f"::{level} title={check}::{_workflow_escape(description(text))}")
    _summary([f"## {check}: {'success' if ok else 'failure'} — {text}"])
    print(("OK: " if ok else "REFUSED: ") + text)


def run_branch_check(mode: str, gh: GitHub, event: dict[str, Any]) -> int:
    """policy-branch-name / policy-merge-source. A check run belongs to the head commit, and every pull request
    with that head shows it, so the verdict names the pull request and head branch it was computed for."""
    pr = event.get("pull_request") or {}
    head, base = pr["head"]["ref"], pr["base"]["ref"]
    try:
        cfg = gh.trusted_config()
        if cfg is None:
            print(f"OK: {BOOTSTRAP}")
            return 0
        if mode == "branch-name":
            ok, why = branch_name_verdict(head, base, cfg)
        else:
            role = base_role(base, cfg)
            got = classify(head, cfg) or {}
            rules = containment(cfg, got, role) if role else []
            tips = {r["branch"]: tip for r in rules if (tip := gh.tip_contained(r["branch"], pr["head"]["sha"]))}
            ok, why = merge_source_verdict(head, base, cfg, tips)
    except Exception as exc:  # never a bare failure: name the fix
        traceback.print_exc()
        ok, why = False, failure_text(exc)
    number = f"#{pr.get('number', '?')}"
    report_branch_check(mode, ok, f"{number} {why}" if why.startswith(head) else f"{number} {head}: {why}")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    mode = argv[1] if len(argv) > 1 else ""
    if mode not in ("evaluate", "audit", "branch-name", "merge-source"):
        print("usage: policy_eval.py evaluate|audit|branch-name|merge-source", file=sys.stderr)
        return 2
    gh = GitHub(os.environ["GITHUB_TOKEN"], os.environ["GITHUB_REPOSITORY"],
                os.environ.get("GITHUB_API_URL", "https://api.github.com"))
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
        event = json.load(fh)
    run_url = (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{gh.repo}/actions/runs/"
               f"{os.environ.get('GITHUB_RUN_ID', '')}")
    if mode == "evaluate":
        return run_evaluate(gh, os.environ.get("GITHUB_EVENT_NAME", ""), event, run_url)
    if mode == "audit":
        return run_audit(gh, event, os.environ.get("GITHUB_ACTOR", ""), run_url)
    return run_branch_check(mode, gh, event)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
