# Skills matrix

Skill names come from the pinned Prayog profile. Transitions come from
`workflow.yaml`. This page does not fork them.

Greenfield: [`docs/contract-v3.md`](../../docs/contract-v3.md).
Delta: [`docs/v2-to-v3.md`](../../docs/v2-to-v3.md).

## Two workspaces

| Who | Open | Skills |
|-----|------|--------|
| **PM** | `<client>-meta` | `/write-outline`, `/write-prd`, `/run-readiness`, `/sign-gate`, `/triage-item`, `/sync-tickets` |
| **PE / TL** | app repo | `/ground-prd`, `/write-spec`, `/review-spec`, `/sign-gate` |
| **Developer** | app repo | `/write-tests`, `/build-wave`, `/review-code`, `/close-wave`, `/sign-gate` |

Forge (both): `/commit-workspace`, `/open-draft-pr`.
Helpers: `/check-stale`, `/eval-skill`, `/review-learnings`.

Cursor / PI / OpenCode: `.agents/skills/<name>/`.
Claude Code: `.claude/skills/<name>/`. Apply-harness after every clone.

```bash
launchpad apply-harness --meta --apply
launchpad apply-harness --repo <name> --apply
```
