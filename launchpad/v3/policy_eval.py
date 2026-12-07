"""The generated policy checks' evaluator (launchpad#125-#130, #140). Vendored into every governed repo.

launchpad copies this file verbatim to `.github/prayog/policy_eval.py`; the
generated workflows run it from the commit their own definition was loaded
from (pull_request_target, issue_comment and workflow_run: the default branch,
which launchpad makes the integration branch). It never checks out or runs
pull-request code, and reads its configuration, `.github/prayog/policy.json`,
at the pull request's BASE ref (at the default branch when the base has none
yet: a release branch before its first release).

Modes (argv[1]):
  evaluate      policy.yml: posts the commit statuses policy-review, policy-gate and
                (into integration / release) policy-audit on the PR head, and removes
                task/verified in the same job when a push lands (synchronize).
  audit         policy-audit.yml: a push to an integration or feature branch must come
                from a merged pull request whose policy statuses passed on its head and
                were posted by policy.yml on a trusted event (provenance). A finding
                posts policy-audit=failure and opens an issue with a NEXT line. The merge that
                first adds the policy files passes when its gate passes on its head.
  branch-name   policy-branch-name.yml: the head branch is a branch kind the base accepts.
  merge-source  policy-merge-source.yml: the head's branch kind may merge into the base.

Standard library only: the runner needs nothing installed. Everything that
decides a verdict is a pure function of the facts (unit-tested offline in
launchpad); the GitHub class only gathers facts and posts results.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

POLICY_JSON = ".github/prayog/policy.json"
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
    return re.compile(f"^{out}$")


def classify(ref: str, cfg: dict[str, Any]) -> dict[str, str] | None:
    """What a branch is: {type: integration|release|feature|task|closeout|work, kind?, id?, task?, wave?}.

    Task and closeout branches are matched before work branches (`{kind}/{id}` would swallow them)."""
    b = cfg["branches"]
    if ref == b["integration"]:
        return {"type": "integration"}
    if ref == b["release"]:
        return {"type": "release"}
    for kind in ("feature", "task", "closeout", "work"):
        m = _pattern_regex(b[kind], cfg).match(ref)
        if m:
            got = {k: v for k, v in m.groupdict().items() if v is not None}
            if "twave" in got:
                got["wave"] = got.pop("twave")
            return {"type": kind, **got}
    return None


def base_role(ref: str, cfg: dict[str, Any]) -> str | None:
    """The branch role of a pull request's base: integration, release or feature (None: not governed)."""
    got = classify(ref, cfg)
    if not got:
        return None
    return got["type"] if got["type"] in ("integration", "release", "feature") else None


def is_shortcut(kind: str, cfg: dict[str, Any]) -> bool:
    flow = (cfg.get("kind_flows") or {}).get(kind) or {}
    return str(flow.get("flow") or "").startswith("shortcut")


def branch_name_verdict(head: str, base: str, cfg: dict[str, Any]) -> tuple[bool, str]:
    """policy-branch-name: the head is well formed as a branch kind the base role accepts."""
    role = base_role(base, cfg)
    if role is None:
        return True, f"{NA}: {base} is not a governed branch"
    accepts = [*cfg["branches"]["accepts"].get(role, []), *cfg["branches"]["accepts_shortcut"].get(role, [])]
    got = classify(head, cfg)
    shapes = ", ".join(cfg["branches"].get(a, a) for a in accepts)
    if not got or got["type"] not in accepts:
        return False, (f"{head} is not a branch {base} accepts ({shapes}); kinds: {', '.join(cfg['kinds'])} — "
                       f"rename the branch (git branch -m <new>) and open the pull request again")
    return True, f"{head} is a {got['type']} branch"


def merge_source_verdict(head: str, base: str, cfg: dict[str, Any]) -> tuple[bool, str]:
    """policy-merge-source: the head's branch kind is in the base's accepts (or accepts_shortcut for a
    shortcut kind flow); a task or closeout branch merges into its own item's feature branch."""
    role = base_role(base, cfg)
    if role is None:
        return True, f"{NA}: {base} is not a governed branch"
    got = classify(head, cfg)
    accepts = cfg["branches"]["accepts"].get(role, [])
    shortcut = cfg["branches"]["accepts_shortcut"].get(role, [])
    kind = (got or {}).get("type", "")
    names = ", ".join(cfg["branches"].get(a, a) for a in accepts)
    if not got or (kind not in accepts and not (kind in shortcut and is_shortcut(got.get("kind", ""), cfg))):
        extra = (f" (a {kind} branch merges into {base} only for a shortcut kind flow)" if kind in shortcut else "")
        return False, f"{base} accepts {names}, not {head}{extra} — open the pull request from an accepted branch"
    if role == "feature":
        want = classify(base, cfg) or {}
        if got.get("id") != want.get("id"):
            return False, (f"{head} belongs to {got.get('id')}, not {want.get('id')} — open it into "
                           f"{cfg['branches']['feature'].replace('{id}', got.get('id', '{id}'))}")
    return True, f"{head} → {base}"


# ── facts ────────────────────────────────────────────────────────────────────


@dataclass
class Facts:
    """Everything a verdict reads, gathered from GitHub for one pull request."""
    number: int
    head_sha: str
    head_ref: str
    base_ref: str
    opener: str
    draft: bool = False
    labels: list[str] = field(default_factory=list)
    commits: list[dict[str, Any]] = field(default_factory=list)   # {author, parents}
    reviews: list[dict[str, Any]] = field(default_factory=list)   # {user, state, commit_id} in order
    files: list[dict[str, str]] = field(default_factory=list)     # {filename, status}
    label_events: list[dict[str, str]] = field(default_factory=list)  # {event, label, actor} in order
    notes: list[dict[str, Any]] = field(default_factory=list)     # attestation sources: {author, body, editor, url}
    open_findings: list[str] = field(default_factory=list)        # policy-audit issue titles on the head branch
    wave_accepted: bool = False                                   # wave/accepted on the wave ticket


def authors(f: Facts) -> set[str]:
    """The change's authors: the opener and every non-merge commit author (independence.authors)."""
    out = {f.opener}
    out |= {c["author"] for c in f.commits if c.get("author") and len(c.get("parents") or []) < 2}
    return out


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


def independent(cfg: dict[str, Any], f: Facts, login: str) -> bool:
    return not cfg.get("independent", True) or login not in authors(f)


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


def parse_attestation(body: str) -> dict[str, str] | None:
    """The top-level scalar fields of a fenced yaml `attestation:` block (records.attestation)."""
    for block in _FENCE.findall(body or ""):
        lines = [ln for ln in block.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
        if not lines or lines[0].rstrip() != "attestation:":
            continue
        fields: dict[str, str] = {}
        indent = None
        for ln in lines[1:]:
            lead = len(ln) - len(ln.lstrip(" "))
            if lead == 0:
                break
            indent = lead if indent is None else indent
            if lead != indent:
                continue  # nested values (digests, stamp) are for the gate scripts
            key, _, value = ln.strip().partition(":")
            fields[key.strip()] = value.strip().strip("'\"")
        return fields
    return None


def accepted_attestations(cfg: dict[str, Any], f: Facts, gates: list[str], kind: str) -> tuple[list[str], list[str]]:
    """(attesters, why-ignored) for attestations that pass records.attestation.accept:
    attester, gate, head, independent, unedited."""
    ok: list[str] = []
    ignored: list[str] = []
    for note in f.notes:
        fields = parse_attestation(note.get("body") or "")
        if fields is None:
            continue
        who = note.get("author") or ""
        gate = fields.get("gate", "")
        rule = gate_rule(cfg, gate, kind) if gate in gates else None
        why = (f"gate {gate or '?'} is not {'/'.join(gates)}" if rule is None
               else f"{who} may not attest {gate} for {kind or 'this kind'}" if who not in rule["attesters"]
               else f"head {short(fields.get('head', '')) or '?'} is not {short(f.head_sha)}"
               if fields.get("head") != f.head_sha
               else f"edited by {note['editor']}" if note.get("editor") and note["editor"] != who
               else f"{who} is an author" if not independent(cfg, f, who)
               else "")
        if why:
            ignored.append(f"{note.get('url') or who}: {why}")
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


def candidate_gates(cfg: dict[str, Any], f: Facts, role: str, head: dict[str, str]) -> list[str]:
    """The gate(s) a pull request into `role` from this head leads to (policy.json routes)."""
    kind = head.get("kind", "")
    if role == "feature" and head["type"] == "closeout":
        return [cfg["wave_gate"]] if cfg.get("wave_signoff") == "gate" else []
    if role == "integration" and head["type"] == "task":
        return [g for g in cfg["routes"] if cfg["routes"][g]["from"] == "feature" and cfg["routes"][g]["into"] == role]
    found = [g for g, r in cfg["routes"].items() if r["into"] == role and r["from"] == head["type"]
             and (head["type"] != "work" or g in (cfg.get("kind_gates") or {}).get(kind, []))]
    if head["type"] != "work" or len(found) < 2:
        return found
    changed = {x["filename"] for x in f.files if x.get("status") != "removed"}
    signing = [g for g in found if any(p in changed or any(c.startswith(p.rstrip("/") + "/") for c in changed)
                                       for p in signed_paths(cfg, g, head.get("id", "")))]
    if len(signing) == 1:
        return signing
    unsigned = [g for g in found if not cfg["gates"].get(g, {}).get("signs")]
    return unsigned if not signing and unsigned else (signing or found)


def guard_verdict(cfg: dict[str, Any], f: Facts, gates: list[str] | None = None,
                  kind: str = "") -> tuple[bool, str, list[str]]:
    """guarded_paths: a change under a guarded path (.github/) needs a fresh, independent approval by its
    decider at every level, whatever else passes. An agent's approval counts only where autonomy lets an
    agent sign the pull request's gate."""
    gates = gates or ["*"]
    approvers = [a for a in fresh_approvers(f) if independent(cfg, f, a)]
    for guard in cfg.get("guarded_paths") or []:
        hit = [x["filename"] for x in f.files if path_matches(x["filename"], guard["path"])]
        if not hit:
            continue
        deciders = [a for a in approvers if a in guard["deciders"]]
        if any(all(allowed(cfg, "sign", kind, a, g) for g in gates) for a in deciders):
            continue
        team = guard.get("decider_team") or "the decider team"
        why = f"changes {guard['path']} ({len(hit)} file(s)): needs a {team} approval on {short(f.head_sha)}"
        if deciders:
            why = f"changes {guard['path']}: needs a human {team} signer; {deciders[0]} is an agent"
        return False, why, [f"a member of {team} approves (it changes {guard['path']})"]
    return True, "", []


def review_verdict(cfg: dict[str, Any], f: Facts) -> Verdict:
    """policy-review on a task PR into the feature branch: the repo's task-gate level's needs on the head."""
    ctx = "policy-review"
    head = classify(f.head_ref, cfg) or {}
    kind = head.get("kind", "")
    needs = list(cfg.get("task_gate_needs") or [])
    missing: list[str] = []
    passed: list[str] = []
    who = authors(f)
    label = cfg["verified_label"]
    if "verified" in needs:
        by = next((e["actor"] for e in reversed(f.label_events) if e["event"] == "labeled" and e["label"] == label), "")
        verifiers = cfg.get("verifiers") or []
        if label not in f.labels or not by:
            missing.append(f"someone who verified the change (not an author) adds {label}")
        elif not independent(cfg, f, by):
            missing.append(f"{label} was set by an author ({by}); a non-author who verified it sets it again")
        elif not allowed(cfg, "verify", kind, by):
            missing.append(f"{label} was set by the agent {by}, but verify is human for {kind}; a person sets it")
        elif verifiers and by not in verifiers:
            missing.append(f"{label} was set by {by}, who is not in the verifier team {cfg.get('verifiers_team')}")
        else:
            passed.append(f"verified by {named(cfg, [by])}")
    approvers = [a for a in fresh_approvers(f) if independent(cfg, f, a) and allowed(cfg, "review", kind, a)]
    if "approval" in needs:
        if approvers:
            passed.append(f"approved by {named(cfg, approvers)}")
        else:
            missing.append(f"an approval on {short(f.head_sha)} by a non-author (authors: {', '.join(sorted(who))})")
    if "code-owner-approval" in needs:
        uncovered = []
        for x in f.files:
            entry = owners_of(x["filename"], cfg.get("owners") or [])
            if not entry or not any(a in entry["deciders"] for a in approvers):
                uncovered.append((x["filename"], (entry or {}).get("decider_team") or "no owner"))
        if uncovered:
            teams = sorted({t for _, t in uncovered})
            missing.append(f"a code-owner approval on {short(f.head_sha)} from {', '.join(teams)} "
                           f"({len(uncovered)} file(s), e.g. {uncovered[0][0]})")
        else:
            passed.append(f"code-owner approval by {named(cfg, approvers)}")
    if ("approval" in needs or "code-owner-approval" in needs) and blockers(f):
        missing.append(f"changes requested by {', '.join(blockers(f))} are resolved (they approve or dismiss)")
    ok, why, more = guard_verdict(cfg, f)
    if not ok:
        missing += more
    if missing:
        return Verdict(ctx, False, why or f"{cfg['task_gate']}: needs " + "; ".join(missing), missing)
    return Verdict(ctx, True, f"{cfg['task_gate']}: " + ("; ".join(passed) or "nothing required"))


def gate_verdict(cfg: dict[str, Any], f: Facts, gates: list[str], kind: str) -> Verdict:
    """policy-gate: a decider of the gate approved the head, or an allowed agent attested it; the guarded
    paths are met; nothing requested changes; the head branch has no open policy-audit finding."""
    ctx = "policy-gate"
    rules = {g: gate_rule(cfg, g, kind) for g in gates}
    approvers = [a for a in fresh_approvers(f) if independent(cfg, f, a)]
    signers: list[str] = []
    refused: list[str] = []
    for a in approvers:
        own = [g for g, r in rules.items() if a in r["deciders"]]
        if any(allowed(cfg, "sign", kind, a, g) for g in own):
            signers.append(a)
        elif own:
            refused.append(agent_refused(own, a))
    attested, ignored = accepted_attestations(cfg, f, gates, kind)
    teams = sorted({r["decider_team"] for r in rules.values() if r["decider_team"]}) or ["the decider team"]
    attesters = sorted({a for r in rules.values() for a in r["attesters"]})
    missing: list[str] = []
    if not signers and not attested:
        how = f"a member of {' or '.join(teams)} approves {short(f.head_sha)}"
        if attesters:
            how += f", or {' / '.join(attesters)} posts an attestation for {'/'.join(gates)} on {short(f.head_sha)}"
        missing.append(how)
    if blockers(f):
        missing.append(f"changes requested by {', '.join(blockers(f))} are resolved")
    if f.open_findings:
        missing.append(f"the policy-audit finding on {f.head_ref} is repaired and its issue closed "
                       f"({f.open_findings[0]}), then comment on this pull request")
    ok, why, more = guard_verdict(cfg, f, gates, kind)
    missing += more
    label = "/".join(gates)
    if missing:
        detail = "; ".join(missing)
        if ignored:
            detail += f" (ignored: {ignored[0]})"
        if refused and not signers and not attested:
            return Verdict(ctx, False, f"{refused[0]} — {detail}", missing)
        return Verdict(ctx, False, why or f"{label}: needs {detail}", missing)
    by = named(cfg, signers, "approval") if signers else named(cfg, attested, "attestation")
    return Verdict(ctx, True, f"{label}: signed by {by}")


def wave_label_verdict(cfg: dict[str, Any], f: Facts, head: dict[str, str]) -> Verdict:
    label = cfg["wave_label"]
    ticket = f"{head.get('id')} wave {head.get('wave')}"
    if f.wave_accepted:
        return Verdict("policy-gate", True, f"wave {head.get('wave')}: {label} on the wave ticket")
    need = f"the tech lead adds {label} to the wave ticket ({ticket}), then comments on this pull request"
    return Verdict("policy-gate", False, f"wave sign-off label: needs {need}", [need])


def audit_status(cfg: dict[str, Any], f: Facts) -> Verdict:
    """policy-audit on a PR into integration / release: the head branch's audit result."""
    head = classify(f.head_ref, cfg) or {}
    if head.get("type") not in cfg.get("audited", []):
        return Verdict("policy-audit", True, f"{NA}: {f.head_ref} is not an audited branch")
    if f.open_findings:
        need = f"repair or revert, close the finding ({f.open_findings[0]}), then comment on this pull request"
        return Verdict("policy-audit", False, f"open finding on {f.head_ref}: {need}", [need])
    return Verdict("policy-audit", True, f"no open finding on {f.head_ref}")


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
        gates = candidate_gates(cfg, f, role, head) if head["type"] != "unknown" else []
        if head["type"] == "task" and not is_shortcut(kind, cfg):
            gates = []
        out["policy-review"] = Verdict("policy-review", True, f"{NA}: not a task pull request into a feature branch")
        if gates:
            out["policy-gate"] = gate_verdict(cfg, f, gates, kind)
        else:
            need = f"open it from a branch {f.base_ref} accepts (see policy-merge-source)"
            out["policy-gate"] = Verdict("policy-gate", False, f"no gate leads from {f.head_ref} into {f.base_ref}: "
                                                               f"{need}", [need])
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


def audit_title(branch: str, sha: str) -> str:
    return f"policy-audit: ungated change on {branch} ({short(sha)})"


def audit_prefix(branch: str) -> str:
    return f"policy-audit: ungated change on {branch} ("


# ── GitHub I/O ───────────────────────────────────────────────────────────────


class GitHub:
    def __init__(self, token: str, repo: str, api: str = "https://api.github.com") -> None:
        self.token, self.repo, self.api = token, repo, api.rstrip("/")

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
        import base64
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

    def config_for(self, base: str, default: str) -> dict[str, Any] | None:
        """policy.json at the base, else at the default branch (the integration branch: a release branch
        has no policy files before its first release); None when neither has it (the bootstrap PR)."""
        for ref in dict.fromkeys(r for r in (base, default) if r):
            try:
                return self.config(ref)
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    raise
        return None

    def open_findings(self, branch: str) -> list[str]:
        prefix = audit_prefix(branch)
        return [i["title"] for i in self.paginate(self.r("/issues"), {"state": "open"})
                if "pull_request" not in i and str(i.get("title", "")).startswith(prefix)]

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
            opener=pr["user"]["login"], draft=bool(pr.get("draft")),
            labels=[lb["name"] for lb in pr.get("labels") or []],
            commits=[{"author": (c.get("author") or {}).get("login"), "parents": c.get("parents") or []}
                     for c in commits],
            reviews=[{"user": (r.get("user") or {}).get("login"), "state": r.get("state"),
                      "commit_id": r.get("commit_id")} for r in reviews],
            files=[{"filename": x["filename"], "status": x.get("status", "")} for x in files],
            label_events=[{"event": e.get("event"), "label": (e.get("label") or {}).get("name"),
                           "actor": (e.get("actor") or {}).get("login")} for e in events
                          if e.get("event") in ("labeled", "unlabeled")],
            notes=[{"author": (n.get("author") or {}).get("login"), "body": n.get("body") or "",
                    "editor": (n.get("editor") or {}).get("login"), "url": n.get("url")} for n in notes],
        )
        head = classify(f.head_ref, cfg) or {}
        if head.get("type") in cfg.get("audited", []):
            f.open_findings = self.open_findings(f.head_ref)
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
    cfg = gh.config_for(pr["base"]["ref"], (event.get("repository") or {}).get("default_branch", ""))
    if cfg is None:
        print(f"{BOOTSTRAP}: no {POLICY_JSON} on {pr['base']['ref']} or the default branch yet")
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
    cfg = gh.config(sha)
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
        repair = repair_hint(cfg, branch, f)
        gh.req("POST", gh.r("/issues"), {"title": audit_title(branch, sha), "body": (
            f"{finding}\n\nRun: {run_url}\n\n"
            f"NEXT: repair it with `{repair}` (the gate's decider signs the change after the fact), or revert "
            f"{short(sha)} through a pull request; then close this issue. policy-gate refuses pull requests from "
            f"{branch} while this issue is open.")})
    _summary([f"## policy-audit {branch} {short(sha)}: {v.state} — {v.why}"])
    return 0


def run_branch_check(mode: str, gh: GitHub, event: dict[str, Any]) -> int:
    pr = event.get("pull_request") or {}
    head, base = pr["head"]["ref"], pr["base"]["ref"]
    cfg = gh.config_for(base, (event.get("repository") or {}).get("default_branch", ""))
    if cfg is None:
        print(f"OK: {BOOTSTRAP}")
        return 0
    ok, why = (branch_name_verdict if mode == "branch-name" else merge_source_verdict)(head, base, cfg)
    print(("OK: " if ok else "REFUSED: ") + why)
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
