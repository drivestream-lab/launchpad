# Contract v3 walking skeleton

**Current pin:** `v0.5.40-rc.4` / prayog `v3.0.0-rc.4`. This file is the rc.1
wave log. User docs: [`docs/contract-v3.md`](docs/contract-v3.md),
[`docs/v2-to-v3.md`](docs/v2-to-v3.md).

Read-only product: GitHub epics
[prayog-skills#45](https://github.com/drivestream-lab/prayog-skills/issues/45) and
[launchpad#100](https://github.com/drivestream-lab/launchpad/issues/100).
This file does not replace those tickets.

Wave done: sandbox can start one walking-skeleton initiative on candidate tags
`v3.0.0-rc.1` (prayog-skills) and `v0.5.40-rc.1` (this repo). Programme certificate
and Mandate journeys are out of this wave. `main` and frozen `v0.5.x` tags are
not moved.

This repo owns slices 4-5. prayog-skills owns slices 1-3. Slice 0 is both.

## Roles

Every role uses the default model active in the IDE. No role names a model.
The report names the model that answered.

| Call | Session | Does |
|---|---|---|
| Builder | Separate | One slice in the repo the PLAN names. May edit. |
| Verifier | Separate | Runs `scripts/prove.sh`. Recommends pass or fail with the exit code and the evidence paths. Does not edit. |
| Challenger | Separate | Reads the named tickets, then the diff, then the verifier evidence. Recommends accept or fix. Does not edit. Runs every slice. |
| Lead | This wave | Starts the three in order. Writes `reports/slice-<n>.md` and `decisions/slice-<n>.md`. A pass requires `prove.sh` exit 0, every evidence path the verifier opened marked met, and challenger accept. Does not write product code. |

Three red rounds on one slice stop the wave. A contradiction with a ticket
stops the wave.

Do not push until that slice has verifier and challenger evidence on disk.
The lead opens a PR per slice onto `contract-v3` when asked; KD merges. KD
cuts GitHub pre-release tags. KD runs Launchpad on sandbox.

## Locked defaults

| Topic | Choice |
|---|---|
| Merge method | Merge commit only |
| Bypass on `develop` and `main` | Empty |
| `.github/workflows/` code owner | Blocking `@platform-engineer` |
| Candidate-1 deploy pipeline | Stub that writes a deployment record (so `#98` can pass) |
| Skills candidate tag | `v3.0.0-rc.1` |
| Launchpad candidate tag | `v0.5.40-rc.1` |
| Sandbox apply | KD on the lab machine after the tags exist |

## Report

`reports/slice-<n>.md` is the file to read. For each exit criterion:

- Criterion
- Evidence path
- Met or not met
- Decision and why

`decisions/slice-<n>.md` holds the verifier recommendation, the challenger
recommendation, the choice, and the why.

## Slices

| Slice | Repo | Tickets | Delivers | Exit |
|---|---|---|---|---|
| 0 | both | bootstrap | `contract-v3`, `scripts/prove.sh`, `reports/` | `scripts/prove.sh` exits 0 |
| 1 | prayog-skills | #38 #40 #42 #44; initiative path of #39 | Contract YAML, artifact paths, stamps, initiative workflow | `prove.sh` validates YAML and paths |
| 2 | prayog-skills | #52 golden cases | Evals for walking-skeleton skills; mapping note for #47 | those evals run under `prove.sh` |
| 3 | prayog-skills | #46 #47 #50 #51; #41 as consumed by skills | Walking-skeleton skills + `manifest.yaml` + `sync-tickets` | evals + v2-grep clean on the new tree |
| 4 | launchpad | #95 #96 #97 #98 #101 | Pin, 32 labels, REVIEWERS/CODEOWNERS, folders, verify caller, stub deploy, ruleset defaults | Launchpad tests + `prove.sh` on a fixture |
| 5 | launchpad | #99 | Seed sandbox (apply after tags; this slice prepares the recorded config and dry-run) | readiness subset + `prove.sh` |

Held for a later wave: rest of `#39`/`#48`, full `#43`, `#49` incident records,
full `#52`, Conduit. `#43` is the challenger checklist for the walking-skeleton
scenarios that apply, not a slice.

`prove.sh` only gains checks. Undoing a previous slice must make it fail.
