# Contract v3 (greenfield)

Launchpad on `contract-v3` pins **prayog-skills `v3.0.0-rc.4`**
(`sdd-delivery/v3`). Kit tag: **`v0.5.40-rc.4`**.

Knew the v0.5.x factory? [`v2-to-v3.md`](v2-to-v3.md). Human skill walk:
[prayog `docs/guide.md`](https://github.com/drivestream-lab/prayog-skills/blob/v3.0.0-rc.4/docs/guide.md).

## Day 0–1

```bash
pipx install "launchpad @ git+https://github.com/drivestream-lab/launchpad@v0.5.40-rc.4"

launchpad onboard interview
# set GITHUB_TOKEN in ~/.config/launchpad/env.d/<id>.env

launchpad --client <id> init-client --meta --apply
launchpad --client <id> apply-harness --meta --apply
launchpad --client <id> apply-gates --meta --apply
launchpad --client <id> apply-rulesets --meta --apply
launchpad --client <id> status --meta
```

App repo: same four apply commands with `--repo <name>`.

`programme.yaml` has no `workspace:` key. Workspace lives in `clients.yaml`.
`init-client --force` is rejected with a hint — it is not `apply-scaffold --force`.

## Profiles

| `governance` profile | Ruleset `sdd-governed` |
|---|---|
| `github` | CODEOWNERS + 1 approval, merge-commit only. Must **not** require `mandate/gate-decision`. |
| `mandate` | Same, plus Mandate App check `mandate/gate-decision` with the recorded App id. |

GitHub Free cannot attach rulesets to **private** repos — use public, or Team.

## Skills after apply-harness

Open the **repo root**. Skills are gitignored until clone + apply.

| Runtime | Path | Invoke |
|---|---|---|
| Cursor / PI / OpenCode | `.agents/skills/<name>/` | `/<name>` |
| Claude Code | `.claude/skills/<name>/` | `/<name>` |

`CLAUDE.md` is seeded once. Meta: `/write-outline` … `/sign-gate`.
App: `/write-spec` … `/sign-gate`. Board: `/sync-tickets`.
Last gate `done`/`stopped` **closes** the GitHub issue.

The pin is a **clean slate**. Frozen v0.5.6 packages are not materialized;
they live on tag `v0.5.6`.

`apply-harness` seeds folders only. It does not resurrect folded `{id}` papers.

## Not this kit

- DORA dashboards (schema is on the prayog pin)
- Deleting leftover v2 GitHub labels (`apply-gates` never removes labels)
- Merging `contract-v3` to `main`
- Re-pinning live mandate-sandbox until KD says so (stays on rc.1 through Mandate W2)
