# Contract v3 (greenfield)

Launchpad on `contract-v3` pins **prayog-skills `v3.0.0-rc.7`**
(`sdd-delivery/v3`). Kit tag: **`v0.5.40-rc.7`**.

Knew the v0.5.x factory? [`v2-to-v3.md`](v2-to-v3.md). Human skill walk:
[prayog `docs/guide.md`](https://github.com/drivestream-lab/prayog-skills/blob/v3.0.0-rc.7/docs/guide.md).

## Day 0–1

```bash
pipx install "launchpad @ git+https://github.com/drivestream-lab/launchpad@v0.5.40-rc.7"

launchpad onboard interview
# set GITHUB_TOKEN in ~/.config/launchpad/env.d/<id>.env

launchpad --client <id> init-client --meta --apply
launchpad --client <id> apply-harness --meta --apply
launchpad --client <id> apply-gates --meta --apply
launchpad --client <id> apply-rulesets --meta --apply
launchpad --client <id> status --meta
```

App repo: same four apply commands with `--repo <name>`.

A programme that pins an rc tag sets `channel: pre-release` in
`harness-<org>.yaml`; the default `stable` channel refuses rc tags and branches.

`programme.yaml` has no `workspace:` key. Workspace lives in `clients.yaml`.
`init-client --force` is rejected with a hint — it is not `apply-scaffold --force`.

## Rulesets and governance

One ruleset per contract branch role (`sdd-governed-integration`, `-feature`,
`-release`) from the contract's `rulesets`: merge-commit only, native approvals
0, the role's policy checks, plus the repo's `required_checks` from governance.
Enforcement profiles are gone in rc.8: who signs, reviews, verifies and accepts
is governance `autonomy`, and the task-gate level is `task_gate` per repo (see
[SCHEMA.md](SCHEMA.md#governanceconfig)).

rc.8, in progress: launchpad generates the `policy-review`, `policy-gate` and
`policy-audit` checks (`.github/workflows/policy*.yml`, `.github/prayog/policy.json`).
On a **public** repo GitHub blocks `pull_request_target` unless a repo Actions
event policy allows it; launchpad will create that policy and `status` will
flag it when missing.

GitHub Free cannot enforce rulesets on **private** repos — use public, or Team;
launchpad refuses it with that fix.

## Skills after apply-harness

Open the **repo root**. Skills are gitignored until clone + apply.

| Runtime | Path | Invoke |
|---|---|---|
| Cursor / PI / OpenCode | `.agents/skills/<name>/` | `/<name>` |
| Claude Code | `.claude/skills/<name>/` | `/<name>` |

`CLAUDE.md` is seeded once. Meta: `/write-outline` … `/sign-gate`.
App: `/write-spec` … `/sign-gate`. Board: `/sync-board`.
Last gate `done`/`stopped` **closes** the GitHub issue.

The pin is a **clean slate**. Frozen v0.5.6 packages are not materialized;
they live on tag `v0.5.6`.

`apply-harness` seeds folders only. It does not resurrect folded `{id}` papers.

## Not this kit

- DORA dashboards (schema is on the prayog pin)
- Deleting leftover v2 GitHub labels (`apply-gates` never removes labels)
- Merging `contract-v3` to `main`
