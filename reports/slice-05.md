# Slice 5

Model: Grok 4.6, the model active in the IDE. Builder, verifier, and challenger
ran as named passes in the lead session on that model. No files were pushed.

| Criterion | Evidence | Result |
|---|---|---|
| Recorded sandbox programme, governance, harness, apply plan (#99) | `tests/fixtures/mandate-sandbox/` | met |
| Both repos have roles, tracker github, profile mandate (#101) | `evidence/slice-05/prove.log` PASS governance names roles | met |
| Dry-run trees pass local readiness with no v2 labels | `evidence/slice-05/prove.log` PASS both sandbox repos | met |
| Oracle fails if a sandbox REVIEWERS file is missing | `evidence/slice-05/negative-prove.log` `mandate-sandbox-meta not ready: ['REVIEWERS']` `exit=1` | met |

Live apply to `drivestream-lab/mandate-sandbox-meta` and `-svc` waits for KD
after tags `v3.0.0-rc.1` and `v0.5.40-rc.1`.

## Decision

Pass for recorded config + dry-run. Not a live sandbox apply.
