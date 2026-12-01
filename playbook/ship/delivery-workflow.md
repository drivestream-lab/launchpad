# Delivery workflow

Launchpad binds repos, roles, GitHub, and pins. Stage graph is the pinned
Prayog `workflow.yaml` (`sdd-delivery/v3`).

Greenfield walk: [prayog guide](https://github.com/drivestream-lab/prayog-skills/blob/v3.0.0-rc.5/docs/guide.md).
Factory: [`docs/contract-v3.md`](../../docs/contract-v3.md).
Knew v0.5.6? [`docs/v2-to-v3.md`](../../docs/v2-to-v3.md).

## Bindings

| Surface | Who | Skill |
|---------|-----|-------|
| Meta outline / PRD | product-manager | `/write-outline`, `/write-prd` |
| Readiness | product-manager | `/run-readiness` |
| Sign prd / spec / wave / closure | named decider | `/sign-gate` |
| Ground PRD on this repo | principal-engineer | `/ground-prd` |
| App spec + manifest | tech-lead | `/write-spec` |
| Acceptance tests | quality-engineer | `/write-tests` |
| Spec review | tech-lead (not producer) | `/review-spec` |
| Wave | software-engineer | `/build-wave`, `/close-wave` |
| Code review | code-reviewer (not author) | `/review-code` |
| Board | github profile | `/sync-tickets` |

Labels are v3 only (`prd/approved`, `spec/approved`, `wave/approved`, …).
Do not use `impact-map-lgtm`, `spec-lgtm`, or `wave-accepted`.

## Initiative

Outline → PRD → readiness → **sign prd** (meta merges to `develop`) → per
app repo: spec + tests → review-spec → **sign spec** → build-wave →
review-code → close-wave → **sign wave**.

Last `/sign-gate` on a **touched** repo folds `tests/acceptance/{id}/` into
`tests/acceptance/{area}/` and drops `{id}` papers. PRD leaves at initiative
closure on meta. No `/purge` skill.

Daily kinds skip PRD: `/triage-item`, then enhancement / bug / chore / spike
(spike does not merge).

## Attestation

`/sign-gate` writes YAML `attestation` on the Approve review body.
`stamp.repo` and `attestation.repo` are `owner/name`. REVIEWERS is read from
`develop`. Catch-all `* @x blocking` is rejected.

## Board

`/sync-tickets` projects the work-manifest one-way. Derived `done` or
`stopped` **closes** the GitHub issue. Other states stay open.

## Factory commands

```bash
launchpad apply-harness --meta --apply    # skills + CLAUDE.md
launchpad apply-gates --meta --apply      # v3 labels + REVIEWERS
launchpad apply-rulesets --meta --apply   # sdd-governed
launchpad status --meta
```

Same with `--repo <name>` for an app. `apply-harness` does not resurrect
folded papers. Leftover v2 GitHub labels are removed by hand — Launchpad
never deletes labels.
