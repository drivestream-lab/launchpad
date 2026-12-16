# Agent guide ({{DISPLAY_NAME}} meta)

PM workspace for **{{ORG}}** (`{{META_REPO}}`).

<!-- launchpad:harness-start -->
## Harness (managed by launchpad — do not edit)

Installed under **`.harness/skills/<skill>/`** (hub) mirrored to {{SKILL_RUNTIMES}}:

- Prayog PM bundle @ **{{AGENT_SKILLS_REF}}**: {{AGENT_SKILLS_SLASH_LIST}}
- Walk: `/write-outline` → `/write-prd` → `/run-readiness` (PM, in a fresh chat; it asks the promote question) → `/write-prd` promote → `/sign-gate`. `/ground-prd` is on the service repo.
- Daily kinds: `/triage-item` then the kind graph (spike does not merge)

Pin record: [`.harness-pin.yaml`](.harness-pin.yaml) (`profile: meta-pm`).
Human walk: `prayog-skills/docs/guide.md`.

Re-sync after clone: `launchpad apply-harness --meta --apply`

**Do not edit** `prayog-skills/`, `.harness/` or `.cursor/rules/`: they are the harness launchpad sets up.
A defect in it (a wrong check, two scripts that disagree, a wrong profile) is a stop, fixed through
launchpad or upstream in prayog-skills; every check refuses `harness-modified` until it is restored. Only
`launchpad apply-harness` changes it.

### Delivery bootstrap

- Contract: **{{DELIVERY_CONTRACT}}**
- Workflow: `prayog-skills/workflow.yaml`
- Pin record: `.harness-pin.yaml`
- Skill hub: `.harness/skills/`

When asked “what next?”, read the pinned workflow and the current PR. Do not
mutate git or GitHub unless the user authorizes it.

PM content skills only change the local workspace. Branch, commit, pull
request, board and merge happen through the forge skills prayog-skills names
(`prayog-skills/docs/guide.md`); every skill ends with its `Next:` line.
Anyone can re-check a step or gate the agent says passed: guide § Checking a step.
<!-- launchpad:harness-end -->

## Repository truth

- Outline / PRD: `docs/outline/`, `docs/prd/` (walk-time; see pin lifecycle)
- Service ownership: `.prayog/service-catalog*.yaml`
- Programme/harness configuration: `.prayog/`

Product decisions must be committed into PRD artifacts. Engineering decisions
are routed to app repos. Check existing branches and PRs before proposing a
new initiative.
