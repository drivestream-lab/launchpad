# rc.2 slice 8 — v3human live proof (github profile)

Independent of Mandate. Dummy deleted after this pack.

## What ran

| Step | Result |
|---|---|
| `init-client --meta --apply` | public `v3human-meta`; team `platform-engineer`; board **V3 human #9** written into governance |
| `init-client --repo v3human-svc --apply` | public `v3human-svc` |
| `apply-harness --apply` | pin `v3.0.0-rc.1`; `.claude/skills/` + `.agents/skills/`; **CLAUDE.md** seeded |
| `apply-gates --apply` | 32 profile-scoped labels; no v2 names |
| `apply-rulesets --apply` | `sdd-governed` meta **28389805** / svc **28389808** |
| Claude Code `/write-outline INIT-V3H-001` | `docs/outline/INIT-V3H-001.md` with all 8 sections and stamp `repo: drivestream-lab/v3human-meta` |

## Challenger

- Live rulesets: `deletion`, `non_fast_forward`, `pull_request` only. **No** `required_status_checks`, **no** `mandate/gate-decision`.
- Cursor runtime still present (`.agents/skills/write-outline`).
- Spike must not merge: enforced in `workflow.yaml` kinds.spike + `prove_contract.py` (rc.2 pin, not this dummy pin).
- Live pin is **rc.1** until KD tags rc.2. Kinds / triage-item / records live on the uncommitted pin and oracles, not on this dummy.

## Not done

- No tag. No merge to main. Mandate-sandbox untouched. No App PEMs.
