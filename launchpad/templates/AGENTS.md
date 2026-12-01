# Agent guide ({{SERVICE_NAME}})

<!-- launchpad:harness-start -->
## Harness (managed by launchpad — do not edit)

Shared rules: **`.cursor/rules/*.mdc`** (git submodule, pinned at **{{RULES_PIN}}**).

Agent skills: **`prayog-skills/`** (git submodule at root, pinned at **{{AGENT_SKILLS_REF}}**) — {{AGENT_SKILLS_SLASH_LIST}}.

Runtimes: `.agents/skills/` (Cursor / PI / OpenCode) and `.claude/skills/` (Claude Code).
Open the **repo root**. Re-run `launchpad apply-harness --repo {{SERVICE_NAME}} --apply` after clone.

**Do not edit** `.cursor/rules/`. Skill changes go upstream in prayog-skills.
Pin record: [`.harness-pin.yaml`](.harness-pin.yaml) (`profile: {{PROFILE}}`).

### Delivery bootstrap

- Contract: **{{DELIVERY_CONTRACT}}**
- Workflow: `prayog-skills/workflow.yaml`
- Pin record: `.harness-pin.yaml`
- Human walk: `prayog-skills/docs/guide.md`

When asked “what next?”, read the pinned workflow and the current PR, then
name the stage, blockers, and next skill. Do not mutate git or GitHub unless
the user authorizes it.

App walk: `/ground-prd` → `/write-spec` → `/write-tests` → `/review-spec` → `/sign-gate` →
`/build-wave` → `/review-code` → `/close-wave` → `/sign-gate`.
Last `/sign-gate` on this repo folds `{id}` tests into
`tests/acceptance/{area}/` and drops walk-time papers. There is no `/purge`.

Forge: `/commit-workspace`, `/open-draft-pr` (ready PR; that asks the gate). Board: `/sync-tickets`.
Content skills must not apply labels, commit, or merge. Human `/sign-gate`
writes the attestation on the Approve review body.

**PRs:** use `.github/pull_request_template.md`.

### Programme board

Engineering work is tracked on **[{{BOARD_NAME}}]({{BOARD_URL}})** (org Project).

- SSOT: `{{META_REPO}}/config/governance-*.yaml` → `project_board`
- Resolve binding: `launchpad board-bind --client <id>`
- Project tickets with `/sync-tickets`. Last gate `done`/`stopped` closes the GitHub issue.
<!-- launchpad:harness-end -->

## Product (what to build)

Start here: [`docs/specification/README.md`](docs/specification/README.md)

| Layer | Entry point | Purpose |
|-------|-------------|---------|
| **Product specs** | [`docs/specification/product/`](docs/specification/product/) | What this service does |
| **As-built** | [`docs/specification/as-built/implementation-status.md`](docs/specification/as-built/implementation-status.md) | Live vs deferred |
| **ADRs** | [`docs/specification/adr/README.md`](docs/specification/adr/README.md) | Architecture decisions |

---

## Run and verify

- Setup/run source: [`README.md`](README.md)
- Canonical build/check/test commands: repository Makefile or package scripts
- Acceptance tests: `tests/acceptance/` (folded `{area}/` on `develop`; `{id}/` only while open)

Use the repository commands exactly as documented.

---

## Before changing behavior

1. Read `.cursor/rules/code-guidelines-index.mdc` (or the profile’s rule index).
2. Read the relevant product spec and accepted ADRs.
3. Resolve the current delivery stage from the pinned Prayog workflow.

Do not edit pinned rules or skill sources.
