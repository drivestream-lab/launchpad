# Agent guide ({{SERVICE_NAME}})

<!-- launchpad:harness-start -->
## Harness (managed by launchpad — do not edit)

Shared rules: **`.cursor/rules/*.mdc`** (git submodule, pinned at **{{RULES_PIN}}**).

Agent skills: **`prayog-skills/`** (git submodule at root, pinned at **{{AGENT_SKILLS_REF}}**) — {{AGENT_SKILLS_SLASH_LIST}}.

Runtimes: {{SKILL_RUNTIMES}}.
Open the **repo root**. Re-run `launchpad apply-harness --repo {{SERVICE_NAME}} --apply` after clone.

**Do not edit** `.cursor/rules/`.
**Do not edit** `prayog-skills/`, `.harness/` or `.cursor/rules/`: they are the harness launchpad sets up.
A defect in it (a wrong check, two scripts that disagree, a wrong profile) is a stop, fixed through
launchpad or upstream in prayog-skills; every check refuses `harness-modified` until it is restored. Only
`launchpad apply-harness` changes it.
Pin record: [`.harness-pin.yaml`](.harness-pin.yaml) (`profile: {{PROFILE}}`).

### Delivery bootstrap

- Contract: **{{DELIVERY_CONTRACT}}**
- Workflow: `prayog-skills/workflow.yaml`
- Pin record: `.harness-pin.yaml`
- Human walk: `prayog-skills/docs/guide.md`

When asked “what next?”, read the pinned workflow and the current PR, then
name the stage, blockers, and next skill. Do not mutate git or GitHub unless
the user authorizes it.

The walk, the forge skills and what each gate drops are defined by
prayog-skills (`prayog-skills/docs/guide.md`, `prayog-skills/workflow.yaml`):
every skill ends with the `Next:` line its validator prints. Content skills
never apply labels, commit or merge; forge skills do, when you authorize them.
Anyone can re-check a step or gate the agent says passed: guide § Checking a step.

**PRs:** use `.github/pull_request_template.md`.

### Programme board

Engineering work is tracked on **[{{BOARD_NAME}}]({{BOARD_URL}})** (org Project).

- SSOT: `{{META_REPO}}/.prayog/governance-*.yaml` → `project_board`
- Resolve binding: `launchpad board-bind --client <id>`
- Tickets are a one-way projection of the validated artifacts; the prayog
  workflow says when the board syncs.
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
