---
id: INIT-V3H-001
stamp:
  contract-version: 3
  skill: write-outline
  skill-version: 3.0.0-rc.1
  profile: github
  kind: initiative
  repo: drivestream-lab/v3human-meta
  role: product-manager
  model: claude-opus-5-5
---

# INIT-V3H-001 — Outline: github-profile live proof (recorded retry timeout)

## Brief as received

> github-profile dummy for rc.2 live proof. We need a recorded timeout on
> retries so operators can see one outline artifact. Profile is github, not
> Mandate.

## Challenge to the brief

The brief mixes two different asks. This outline separates them and commits to
only one.

1. **Two goals are joined as if one causes the other.** "A recorded timeout on
   retries" is a product behaviour. "Operators can see one outline artifact" is
   a harness proof. Adding a retry timeout does not make an outline visible;
   writing this file does. **Decision:** the initiative is the live proof. The
   retry timeout is the *dummy subject* used to give the proof real content. It
   is not a commitment to build retry behaviour.
2. **"Retries" of what?** The brief doesn't name a system, a call, or a failure
   mode. There's no service repo in this programme yet (only `docs/` in the
   meta repo). **Decision:** use a placeholder subject: "a delivery step that
   retries until `defaults.max-attempts` (3) and then escalates". The
   unanswered part ("what bounds the total time?") goes to `write-prd` as an
   open question. It is not decided here.
3. **"Recorded" where, and for whom?** A timeout that only exists in code is
   not "recorded" for an operator. **Decision:** "recorded" means written in a
   repo artifact at a contract path. Paperclip and Mandate links are optional,
   and they are never the only copy.
4. **rc.2 vs the pin.** The brief says rc.2. `.harness-pin.yaml` and
   `.launchpad/record.json` pin `v3.0.0-rc.1`. This skill's stamp reports
   `3.0.0-rc.1`. **Risk:** this outline proves the harness at rc.1, not rc.2.
   Either re-pin and re-run, or accept that this run is the rc.1 baseline.
   Flagged for the gate owner. Not resolved here.
5. **"Dummy" must stay dummy.** If this outline moves forward to a PRD without
   saying so, someone may plan real work against it. Every downstream artifact
   must keep the `dummy / live-proof` framing.

## job / problem

**Job to be done:** an operator running the v3 harness under the `github`
enforcement profile needs to see that `write-outline` produced a real,
stamped, standard-conformant artifact at the contract path. They need that
evidence before they trust the rest of the graph (`write-prd` →
`run-readiness` → `sign-gate`).

**Who hurts today:** operators. The meta repo has only `.gitkeep` files under
`docs/`. Nothing shows that a v3 skill writes to `docs/outline/{id}.md` with
the stamp fields from `delivery-contract.yaml`. Nothing shows the github
profile works without Mandate. Without one real artifact, a "rc.N live proof"
is a claim with no evidence behind it.

**Dummy subject (for content only):** a retrying step today has a cap on
attempts (`max-attempts: 3`, `on-exhausted: escalate`) but no recorded cap on
elapsed time. An operator can't tell from any artifact how long a step may
retry before it escalates.

## actors / users

| Actor | Can act? | What they do with this outline |
|---|---|---|
| Operator (harness / programme operator) | Yes — primary | Opens `docs/outline/INIT-V3H-001.md` on GitHub and checks path, sections and stamp |
| Product manager (role in stamp) | Yes | Owns the outline; runs `write-prd` next |
| Gate reviewer (per `REVIEWERS`, not authored here) | Yes, at the gate | Approves or rejects the outline/PRD PR under the github profile |
| Agent running `write-outline` | Yes | Same skill, same path, same stamp as a person |
| Mandate / Paperclip | No (not in this profile) | May link to this file later; never hold the only copy |

## outcome

One file at `docs/outline/INIT-V3H-001.md` in `drivestream-lab/v3human-meta`
that:

- holds every #50 section (`problem`, `users`, `outcome`, `out-of-scope`,
  `success-measure`) and every golden section (`job`, `actors`, `non-goals`)
- carries all eight `stamp.fields` with `profile: github`
- is visible to an operator through ordinary GitHub (commit / PR view), with no
  Mandate dependency

It's ready to hand to `write-prd`, with the retry-timeout question open.

## non-goals / out-of-scope

- **Building retry-timeout behaviour.** No code, config or service change.
  The timeout is the dummy subject only.
- **Picking a timeout value or policy.** Duration, backoff and per-step vs
  global budget all go to the PRD as open questions.
- **Writing the PRD** (`docs/prd/INIT-V3H-001.md`) or any readiness, spike or
  spec artifact.
- **Mandate profile.** No Mandate-only copy. No Mandate enforcement claims.
- **Proving rc.2.** This run is pinned at rc.1 (see challenge 4).
- **Authoring `REVIEWERS` or `CODEOWNERS`**, or applying any labels. v2
  labels are never used. v3 labels come later in the graph.
- **Opening a PR or committing.** The `commit-workspace` / `open-draft-pr`
  skills handle that.

## success-measure

The proof is met when every check below passes on the file as committed:

1. **Path:** the file exists at exactly `docs/outline/INIT-V3H-001.md`, and no
   other outline path exists for this id.
2. **Sections:** all 8 required section names are present (`job`, `problem`,
   `actors`, `users`, `outcome`, `non-goals`, `out-of-scope`,
   `success-measure`). If one is missing, the check fails and names that
   section.
3. **Stamp:** all 8 `stamp.fields` are present. `contract-version: 3`,
   `skill: write-outline` and `profile: github` match.
4. **Visibility:** an operator who isn't part of the run can find and read the
   file from the repo on GitHub in under 2 minutes, without Mandate access.
5. **Containment:** the run wrote no PRD and no other artifact
   (`git status` shows only this file as new under `docs/`).

Dummy-subject measure, for the PRD to sharpen and not to be gated here: an
operator can read the retry timeout for a step from a repo artifact, without
reading code.

## Open questions for `write-prd`

- Which real step or system do the retries belong to, or does it stay
  synthetic?
- Is the timeout per attempt, per step, or a total elapsed budget across
  `max-attempts`?
- On timeout, does `on-exhausted: escalate` apply unchanged?
- Re-pin to rc.2 before the PRD, or keep rc.1 as the baseline?

## Next

`write-prd` for INIT-V3H-001. Not started by this run.
