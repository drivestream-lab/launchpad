# What changed: launchpad v0.5.x → v0.5.40-rc.7

Greenfield: [`contract-v3.md`](contract-v3.md). This page is the factory delta.

| Topic | v0.5.x + prayog `v0.5.6` | `v0.5.40-rc.7` + prayog `v3.0.0-rc.7` |
|---|---|---|
| Pin | `sdd-delivery/v2`, skill path `skills/{lane}/<name>/` | `sdd-delivery/v3`, `skills/{name}/` |
| Slash list | `/prd-think`, `/spec-draft`, `/pre-implement`, `/create-board-tickets` | `/write-outline`, `/write-spec`, `/build-wave`, `/sync-tickets` |
| AGENTS.md | v2 Pass-1/Pass-2 + `/purge-…` + `wave-accepted` | v3 walk; last `/sign-gate` folds papers |
| Claude Code | not seeded | `CLAUDE.md` once; `.claude/skills/` |
| Ruleset | classic protection / mixed | `apply-rulesets` upserts `sdd-governed` |
| Profiles | one Mandate-shaped path | `github` vs `mandate` (github fails if Mandate check is required) |
| `programme.yaml` `workspace:` | sometimes committed | **rejected**; path is `clients.yaml` |
| `init-client --force` | raw argparse error | rejected with a hint |
| Board close | issues stayed open | `done`/`stopped` → GitHub **closed** |
| Re-apply harness | could look like restoring papers | seed dirs only; no `{id}` resurrection |
| Closure | `/purge-initiative-artifacts-*` | no purge command in the pin |

The v3 pin is a **clean slate**: frozen `skills/{requirements,development,engg-reviews}/`
are not on `v3.0.0-rc.7`. They remain on tag `v0.5.6`. In-flight v0.5.6
programmes stay on that pin. New programmes take rc.6. Mandate and
mandate-sandbox are re-applied with rc.7 through `launchpad apply-harness`.
