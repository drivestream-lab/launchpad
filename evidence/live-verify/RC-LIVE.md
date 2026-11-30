# RC live pack (2026-11-30)

Dummy `v3live-*` deleted after this pack. Tags stay `v3.0.0-rc.1` / `v0.5.40-rc.1`.
`contract-v3` after the dummy: prayog-skills `974754f`, launchpad `e4c0781` (unreleased rc.2 heads).

## Proof 3 — apply-rulesets after PR #3

CLI (local launchpad `v0.5.40-rc.1` / `c238676`, `--client v3live apply-rulesets --meta --apply`):

```
apply-rulesets  →  drivestream-lab/v3live-meta  [profile: mandate]
  merge methods: ['merge']
  Merge method: drivestream-lab/v3live-meta merge-commit-only
  ✔  merge-commit-only: drivestream-lab/v3live-meta
  Updating ruleset: drivestream-lab/v3live-meta 'sdd-governed' (id=28379845)
  ✔  ruleset updated: sdd-governed
```

GET `/repos/drivestream-lab/v3live-meta/rulesets/28379845` after restore:

```
updated_at: 2026-11-30T16:16:11.259+05:30
checks: [{context: mandate/gate-decision, integration_id: 5832609}]
bypass: []
merge: [merge]
```

A byte-identical PUT does not bump `updated_at` (still 09:41 UTC). The 16:16 IST / 10:46 UTC stamp is a dismiss-stale toggle then restore to the same mandate body, then the CLI apply above. Bind remained `5832609`.

## Sign-gate as written (v3live-meta #4, then deleted)

- Document: `docs/prd/INIT-RC-001.md` (prd sections). Not an outline, not the spoof workflow.
- REVIEWERS read from `develop`.
- Draft + `prd/revised` → ready → Approve by `0xbeefdead` on `a1a37c9c5dc080a6768cafdc8caded6d78714b09` → `prd/approved`.
- Merge blocked (`mergeStateStatus: BLOCKED`).

```yaml
attestation:
  initiative: INIT-RC-001
  gate: prd
  repo: drivestream-lab/v3live-meta
  pull-request: 4
  head: a1a37c9c5dc080a6768cafdc8caded6d78714b09
  artifact-paths:
    - docs/prd/INIT-RC-001.md
  digests:
    docs/prd/INIT-RC-001.md: e83576bdac9821979ca5f5cbd51f59a8a7370cef7a46521d03b203ce76d0b93e
  upstream-heads: []
  stamp:
    contract-version: "3"
    skill: sign-gate
    skill-version: 3.0.0-rc.1
    profile: mandate
    kind: initiative
    repo: drivestream-lab/v3live-meta
    role: intent-decider
    model: cursor-grok-4.6
```

## Teardown

Deleted `drivestream-lab/v3live-meta`, `drivestream-lab/v3live-svc`, team `v3live-owners`, local `~/workspace/drivestream-lab/v3live`, launchpad client `v3live`. Project board listing needed `read:project` (not on this token).
