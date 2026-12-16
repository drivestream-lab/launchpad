# Templates (launchpad kit)

What the factory commands write into a repo clone. The files in this folder
are the kit templates; the rest is generated from the pinned contract and the
programme's governance. Nothing here restates a delivery rule: the contract
lock owns those.

## `apply-harness`

| Writes | From |
|---|---|
| `.cursor/rules/` (submodule) | the stack's `constitution` in `harness-<org>.yaml` |
| `prayog-skills/` (submodule) and community skill submodules under `.harness/community/` | `skills[].ref` and `community_skills` |
| `.harness/skills/`, `.agents/skills/`, `.claude/skills/` | links to the pinned skills (gitignored; every machine re-runs `apply-harness`) |
| `.harness-pin.yaml` | generated from the harness profile (written once) |
| `.github/CODEOWNERS` | the contract's code owners for the repo role, then the repo's `code_owners_extra` |
| `.launchpad/labels.yaml`, `.launchpad/ruleset.yaml` | the contract's labels and rulesets |
| artifact folders (`docs/…`) | the contract's repo layout for the role |
| `.github/workflows/policy*.yml`, `.github/prayog/policy.json`, `.github/prayog/prayog/…` | the generated policy checks (contract + governance; the evaluator is the pinned prayog-skills' code, from the lock) |
| `.github/workflows/ci.yml` | `github/workflows/ci.yml`, a placeholder job named `ci` (a required check by default: governance `required_checks`); code repos only, never meta; skipped if the file exists |
| `AGENTS.md` (managed block) | `AGENTS.md` (app) or `AGENTS.meta.md` (meta) |
| `CLAUDE.md` | written once, never overwritten |
| `.gitignore` (managed blocks) | `gitignore.harness` (skill links), `gitignore.build` (build output: `status` never asks to commit it) |

`status` reports drift in every generated file; `apply-harness` rewrites it.
The seeded `ci.yml` runs on pull requests into `develop`, `main` and
`feature/**` (task, closeout, integrate and release pull requests), never on
push: a push trigger would run CI twice per change. A programme's own
`ci.yml` is never overwritten; `/setup-required-checks` (prayog) wires it to the
check names governance requires.

## `apply-forge-templates`

| Writes | From |
|---|---|
| `.github/ISSUE_TEMPLATE/*.yml` (one form per contract kind) | the contract's kinds, rendered with governance (org, meta repo, board, repo list) |
| `.github/ISSUE_TEMPLATE/config.yml` | `issues/config.yml` (meta) or `issues/config.app.yml` (app) |
| `.github/pull_request_template.md` | `pull_request_template.md` |

A changed governance repo list makes the forms stale; `status` says so and
`apply-forge-templates --apply --force` rewrites them.

Constitutions (`.mdc`) live in the `*-rules` repos pinned as submodules, not
here.
