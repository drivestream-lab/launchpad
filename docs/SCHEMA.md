# Launchpad Config Schema Reference

Every operator-facing configuration lives in YAML files inside your meta repo's
`config/` directory.  The CLI treats YAML as the **single source of truth** —
no runtime arguments, no hardcoded mappings.

---

## Five YAML kinds

| Kind | File | Required | Purpose |
|---|---|---|---|
| `Programme` | `config/programme.yaml` | Yes | Identity spine: name, org, forge |
| `GovernanceConfig` | `config/governance-<org>.yaml` | Yes | GitHub teams, repos, gitflow, board |
| `HarnessConfig` | `config/harness-<org>.yaml` | Yes | Constitution + skills per stack |
| `ScaffoldConfig` | `config/scaffold-<org>.yaml` | Yes | Cookiecutter sources per repo |
| `ServiceCatalog` | `config/service-catalog-<org>.yaml` | Yes | Service map (day-1 meta only) |

On Day 1 only the meta repo is live.  App repos are placed as YAML comments in
`governance.yaml`, `scaffold.yaml`, and `service-catalog.yaml` and promoted
incrementally.

---

## Programme

**File:** `config/programme.yaml`

```yaml
apiVersion: launchpad/v1
kind: Programme
programme: KOLA                # Human name of the programme
programme_slug: kola           # Lowercase machine id; auto-derived if omitted
org: apex-common               # GitHub org slug (exact spelling)
meta_repo: kola-meta           # Control-plane repo name
forge:
  provider: github             # only github is supported
```

**Rules:**
- `programme_slug` must match `~/.config/launchpad/clients.yaml` `id` field.
- `forge.provider: gitlab` is **rejected** with a clear error.
- **Do not** put `workspace` (or any machine path) in this file — use `clients.yaml`:

```yaml
# ~/.config/launchpad/clients.yaml (per machine)
clients:
  - id: kola
    path: ~/Workspace/kola/kola-meta      # meta clone
    workspace: ~/Workspace/kola           # parent for sibling repos (optional; default path.parent)
    forge: github
```

---

## GovernanceConfig

**File:** `config/governance-<org>.yaml`

```yaml
apiVersion: launchpad/v1
kind: GovernanceConfig
org: shop-co

stack_profiles:             # Declare every stack you use (YAML SSOT — kit merges nothing)
  meta-pm: Programme management meta repo
  python-backend: Python / FastAPI microservice
  nextjs-frontend: Next.js frontend

teams:
  - name: shop-eng
    description: "Signs: design-decider, release-decider"
    privacy: closed         # GitHub's value for a visible team; the contract wants visible teams
    members: [ana, raj]
  - name: shop-qa
    privacy: closed
    members: [lee]

repos:
  shop-meta:
    code: META              # The repo's short code: {repo} in the item id formats
    stack: meta-pm          # Required. Must be a key in stack_profiles.
    role: meta              # A contract repo role (repo_roles)
    teams: [shop-eng]       # Required. At least one team from teams[].
    visibility: public      # "private" | "public" | "internal"
  shop-api:
    code: API
    stack: python-backend
    role: service
    teams: [shop-eng]
    visibility: public
    task_gate: code-owner           # what a task PR into feature/{id} needs
    wave_signoff: label             # how a wave's closeout PR merges
    required_checks:                # your CI's check names, per branch role
      feature: [pytest, bandit]
      integration: [pytest]
    code_owners_extra:              # programme CODEOWNERS lines after the contract's
      - "src/payments/ @shop-qa"

# Programme-wide governance the contract declares
programme_code: SHOP        # {prog} in the item id formats
item_ids:                   # per kind over the contract's item_id.formats
  spike: SPK-{repo}-{issue}
agents:
  - {login: shop-agent[bot], type: app, model: <model id>}
autonomy:
  sign:
    prd: {'*': human}
    spec: {'*': agent}
    integrate: {'*': human, bug: agent}
  review: {'*': agent}
  verify: {'*': human}
  accept: {'*': human}
verifiers: shop-qa
verify_independent: true
kind_flows:
  chore: {integrate_decider: housekeeping-decider}
bypass:
  - {type: org-admin}

# launchpad mechanics
decider_source: {type: generated}

policy:
  release_branch: main
  integration_branch: develop

project_board:
  enabled: true
  name: Shop Board
  number: 3
  url: https://github.com/orgs/shop-co/projects/3
```

### Where the keys come from

The pinned delivery contract declares the governance keys in its lock
(`governance:` in `delivery-contract.lock.json`): each key's scope (repo or
programme), its values or shape, and its default. launchpad validates the file
against that block and lists none of the delivery keys itself: a key the
contract adds is read from the lock, and a contract key this launchpad cannot
check refuses to load (install a newer launchpad release).
Unknown keys are refused with the list of keys launchpad reads. A repo key at
programme level is refused with "move it under repos.<name>".

`launchpad onboard interview` asks every key below with its options and a
recommendation, and writes each answer, even one equal to the default.

### Per repo (`repos.<name>.…`)

| Key | Options (from the lock) | Default | Meaning |
|---|---|---|---|
| `task_gate` | `task_gates.levels`: open, verified, reviewed, code-owner | reviewed | What a task PR into the feature branch needs (cumulative: verified = `task/verified` after the last push; reviewed = verified + an approval by a non-author person or an allowed agent; code-owner = verified + code-owner approval of every touched path). Enforced by the generated `policy-review` check. A meta repo has no task PRs. |
| `wave_signoff` | `wave_signoff.options`: none, label, gate | none | How a wave's closeout PR (`{kind}/{id}-W{wave}` into feature) merges: none = required checks only; label = `wave/accepted` on the wave ticket; gate = the wave gate signs it. Never task rules. |
| `required_checks` | `{branch-role: [check-name]}`, roles from `branches.roles` | the seeded `ci.yml` jobs (`ci`) on every role its pull requests run on | The programme's own CI checks that rulesets require on top of the contract's policy checks. Unset, the `ci` job launchpad seeds is required on integration, feature and release; set it to the checks your CI posts, or `{}` to require none. |
| `code` | a code matching `item_id.code_pattern` (`^[A-Z][A-Z0-9]{1,9}$`) | none | The repo's short code, `{repo}` in the item id formats (the repo that holds the intake issue). Required on every repo once an effective format names `{repo}` (the default bug, chore and incident-fix formats do); codes are unique in the programme. The interview recommends one from the repo name without the programme prefix (`shop-api` → API). |
| `check_apps` | `{check-name: GitHub App slug}` | {} | launchpad mechanics. Every required check is pinned to GitHub Actions (`integration_id` 15368), the seeded `ci` job included, so a status posted by hand never satisfies it. Name a check here only when another GitHub App posts it (e.g. `{sonarcloud: sonarcloud}`); `apply-rulesets` resolves the slug to the App's id and pins the check to it. |
| `code_owners_extra` | CODEOWNERS lines `path @owner` | [] | launchpad mechanics. Rendered after the contract's lines under a `# programme` marker; an owner that names a declared team becomes `@org/team`. A path the contract already owns is refused (the contract's line wins). The owners approve a task pull request at the `code-owner` task gate level. |

### Programme

| Key | Options | Default | Meaning |
|---|---|---|---|
| `agents` | `[{login, type, model}]`, type from `agents.types` (app, machine-user) | [] | The agent identities. Unlisted logins count as people (`agents.unlisted`); each policy status names who acted as human or agent, and `status` warns about a bot that acted in a recent pull request without being listed. Agents never hold admin or bypass (`agents.forbidden_rights`); `status` checks both and that each identity exists. |
| `autonomy` | `{sign: {<gate>\|'*': {<kind>\|'*': human\|agent}}, review\|verify\|accept: {<kind>\|'*': human\|agent}}` | `autonomy.default`: sign human, review agent, verify human, accept human | Who may do each act. human = only a person of the owning team; agent = a listed agent may also act. The most specific rule wins (gate, then kind, before `*`); unset acts fall back to the contract default. **With the default `verify: human` and `task_gate: reviewed`, every task PR waits for a person's `task/verified`;** an agent-only programme sets `verify: {'*': agent}`. The policy checks apply it: an agent's approval or attestation signs a gate (or a `.github/` change) only where `sign` for that gate and kind is agent; otherwise the status says why, e.g. `prd: needs a human signer; <login> is an agent`. The interview always asks this (`governance.autonomy.interview: ask`), `sign` for every gate or per gate. |
| `item_ids` | `{<kind>\|'*': format}`; placeholders from `item_id.placeholders`: `{prog}`, `{repo}`, `{issue}`, `{nnn}` (3 or more n), `{KIND}` | `item_id.formats`: initiative `INIT-{prog}-{nnn}`, enhancement `ENH-{prog}-{nnn}`, bug `BUG-{repo}-{issue}`, chore `CHR-{repo}-{issue}`, incident-fix `INC-{repo}-{issue}`, `'*'` `{KIND}-{prog}-{nnn}` | The item id format per kind, merged key by key over the contract's formats (a kind without one takes `'*'`). Each format, rendered with sample values, must be an item id (`item_id.pattern`, `max_length`). launchpad writes the effective formats with the codes into `policy.json`; `policy-branch-name` refuses a work, task, closeout or integrate branch whose id does not match its kind's format (kind from the branch prefix), naming the format and a renamed branch. |
| `programme_code` | a code matching `item_id.code_pattern` | none | `{prog}` in the item id formats. Required once an effective format names `{prog}` (the defaults do). The interview recommends the programme's initials (`shop-search` → SS). |
| `verifiers` | a team from `teams:`, or none | none | A team that verifies task PRs. |
| `verify_independent` | true, false | true | The verifier is never an author of the task. |
| `gate_self_sign` | true, false | false | A gate's decider may sign papers they authored (a one-person team); the attestation says `self-signed: true`. |

A programme key whose values the contract lists literally (`verify_independent`, `gate_self_sign`, and any the
contract adds) needs no launchpad code: the interview asks it with the contract's `ask:` / `explain:` /
`recommend:` text (the key's name when there is none), governance checks it against those values, and
`policy.json` carries it in every field the contract's `policy_json.shape` sources from `governance <key>`.
| `kind_flows` | `{kind: {flow, integrate_decider}}` | `kind_flows` | Override the flow (feature, shortcut, shortcut-if-single-task) or the integrate decider per building kind. Kinds that build nothing (flow none) cannot be overridden; the integrate gate always stays. |
| `bypass` | `[{actor, type: team\|repository-role\|integration\|org-admin, mode: always\|pull-request}]` (types and modes from the contract's shape) | [] | Declared ruleset bypass actors that `apply-rulesets` resolves to actor ids, writes on every run and never drops. A team must be declared; org-admin takes no actor; an agent identity is refused. GitHub repo rulesets take no single user, so a user entry is refused with the fix (use a team). Launchpad's own pin move needs none: it goes through the `harness` gate as a work branch `harness/<id>`, the id the next free one of the harness kind's id format (e.g. `harness/HARNESS-SHOP-004`), counted over the programme's repos; `apply-harness --apply` creates that branch locally at once, so another repo applied before anyone pushes takes the next id. |
| `repo_visibility` | — (`preflight: launchpad`) | required | Not a setting: launchpad checks the requirement (public-repo-or-paid-plan) in `init-client`, `apply-rulesets` and `status`. |
| `decider_source` | `{type: generated}` or `{type: app-token, secret: <NAME>}` | generated | launchpad mechanics. How the generated policy checks know decider team members: a list launchpad writes into `.github/prayog/policy.json` (drift-checked by `status`), or a GitHub App token kept in a repo secret. |

### Checks

- `repos.<name>.stack` must exist in `stack_profiles`; `repos.<name>.teams` must reference declared team names.
- Teams are visible (`teams.visibility` in the lock): `privacy: secret` is refused, and `status` flags a secret team on GitHub with the `gh api` fix.
- `init-client`, `apply-rulesets` and `status` refuse a private repo in an org on GitHub Free: rulesets are not enforced there, so every gate would be advisory. Fix: `visibility: public`, or upgrade the org.
- `policy` names the branches of the contract's standing roles: `integration_branch` (default `develop`) and `release_branch` (default `main`). The integration branch is each repo's GitHub default branch (GitHub loads the policy workflows from it); `init-client`, `apply-harness` and `apply-rulesets` set it, and `status` flags a different one.
- `status` shows each repo's task-gate level and what a task PR needs, its wave sign-off and required checks, the flow per kind, the item id formats with the programme and repo codes, autonomy, agents, verifiers, bypass and the decider source.

---

## Stacks

A **stack** is a named technology profile. It picks the harness: constitution
and prayog profile (skill lists and repo layout). The kit ships no stack list;
you declare each one. One string names it everywhere:

```text
governance stack_profiles key == repos.<name>.stack == harness profiles.<key>
  == .harness-pin.yaml profile == prayog-skills profiles/<key>.yaml
```

Profile aliases are refused. A stack is not a team (one team may own many
stacks), and a scaffold flavour is not a stack. A repo has one stack.
CODEOWNERS is not per stack: `apply-harness` renders it from the contract's
code owners (`github.code_owners`) plus the repo's `code_owners_extra`.

Add a stack only when it needs a different constitution, a different repo
layout (source roots, ADR folder) or a different skill lane. To add one:

1. Add it to `stack_profiles` in governance.
2. Add `profiles.<key>` in harness (constitution and skills).
3. Make sure the pinned prayog-skills ships `profiles/<key>.yaml`.
4. Optionally, a scaffold block.

`apply-harness --repo <name>` resolves the profile from `harness.repos.<name>`,
else the repo's `stack`; with neither it says so and exits cleanly. `stack`
drives the harness only, never which template scaffolds the repo.

Common stacks:

| Stack | Constitution | Foundation template |
|---|---|---|
| `meta-pm` | none | `tenant-meta-foundation` |
| `python-backend` | `python-services-rules` | `python-fastapi-foundation` |
| `nextjs-frontend` | `nextjs-bff-rules` | `nextjs-bff-foundation` |
| `terraform-iac` | `terraform-infra-rules` | `terraform-*-foundation` |
| `flink` | `data-platform-rules` | none yet (brownfield) |
| `edge-agent` | `edge-agent-rules` | `edge-agent-foundation` |
| `edge-inference-engine` | `edge-inference-engine-rules` | `edge-pytorch-inference-foundation` |
| `rust-device` | `rust-device-rules` | `rust-device-foundation` |
| `android-kotlin` | `android-kotlin-rules` | `android-kotlin-foundation` |
| `ios-swift` | `ios-swift-rules` | `ios-swift-foundation` |
| `platform-tooling` | none | none |

---

## HarnessConfig

**File:** `config/harness-<org>.yaml`

```yaml
apiVersion: launchpad/v1
kind: HarnessConfig
org: apex-common
delivery_contract: sdd-delivery/v3
channel: pre-release            # required to pin an rc tag (default: stable)
delivery_roles:
  intent-decider: pm-team
  design-decider: tech-leads
  release-decider: release-managers
  housekeeping-decider: tech-leads

profiles:
  meta-pm:
    skills:
      - repo: prayog-skills
        # illustrative — tenant chooses the tag
        ref: v3.0.0-rc.9
    skill_runtimes:
      - .agents/skills
      - .claude/skills
    # PM skills come from prayog profiles/meta-pm.yaml

  python-backend:
    constitution:
      repo: python-services-rules
      ref: v2.1.0
    skills:
      - repo: prayog-skills
        ref: v3.0.0-rc.9
    skill_runtimes:
      - .agents/skills
      - .claude/skills

  nextjs-frontend:
    constitution:
      repo: nextjs-bff-rules
      ref: v0.1.5
    skills:
      - repo: prayog-skills
        ref: v3.0.0-rc.9

  flink:
    constitution:
      repo: data-platform-rules   # Flink constitution repo
      ref: v0.3.1
    skills:
      - repo: prayog-skills
        ref: v3.0.0-rc.9

  edge-agent:
    constitution:
      repo: edge-agent-rules
      ref: v0.1.0
    skills:
      - repo: prayog-skills
        ref: v3.0.0-rc.9

repos:
  special-repo: python-backend
```

`skills[].ref` is **tenant-owned**. Launchpad pins the declared ref only; it does
not choose a prayog-skills version. When `delivery_contract` is set, the pin must
ship `delivery-contract.yaml` whose `{id}/v{version}` matches.

**`channel`** (optional, top level): `stable` (default) or `pre-release`. A
stable programme pins release tags only (`vX.Y.Z`); launchpad refuses an rc tag
or a branch on it (the onboarding interview, `apply-harness` before anything
changes, and `status`), and the refusal names the fix. `pre-release` opts into
rc tags and branches to try work in progress. The interview offers prayog's
newest release on the channel whose contract this launchpad sets up, and
`status` says when a newer one is out. `launchpad doctor` checks that a stable
programme runs a stable launchpad build, and that every prayog ref pinned
carries a contract this launchpad sets up (contract id and lock schema).

**Identity equality:** skill names resolve from prayog `profiles/{stack_key}.yaml`
(same string as the harness profile name). Profile aliases are **rejected**.
The profile's one `skills:` list names every skill the repo mounts (lane skills, forge skills and
enablers alike); each must be a package on the pin (`skills/{name}/` or `skills/forge/{name}/`), or
apply-harness refuses. Enabler skills help a programme set up its own tooling against the contract, sit on
no lane and sign nothing. They mount and update exactly like lane skills, and the
prayog skills catalog says which skills are enablers.

**`community_skills`** (optional, per profile): `{source: org/repo, ref, skill}`.
A tag can move, so `apply-harness` checks each pin before anything changes:

| `ref` | What launchpad checks | What it pins |
|-------|----------------------|--------------|
| a full 40-char commit sha | nothing (a commit cannot move) | that commit |
| the curated copy (`source` = the profile's prayog-skills repo) | `ref` is the core pin's ref, and `skill` is an active entry in `skills/community/registry.yaml` at that release | the core pin's ref |
| an upstream tag | the core pin's `skills/community/registry.yaml` has an active entry for that repo, tag and skill, and the tag still points at the entry's `commit` | the reviewed commit |

Anything else is refused and nothing changes: a moved tag (the refusal names the
reviewed commit to pin, or the curated copy to mount), a tag or branch prayog
has not reviewed (pin a full commit after your own review), or a curated copy at
a different release from the core pin.

**Resolution order:** `repos.<name>` → `repo.stack` from governance → no harness.

---

## ScaffoldConfig

**File:** `config/scaffold-<org>.yaml`

Scaffold is **optional** and entirely **YAML-driven**.  The kit passes `context`
fields free-form to cookiecutter — no allowlists, no kit-owned key validation.
Template owners evolve their `cookiecutter.json` without Launchpad changes.

```yaml
apiVersion: launchpad/v1
kind: ScaffoldConfig
org: apex-common

meta:
  enabled: true
  engine: cookiecutter
  template: gh:drivestream-lab/tenant-meta-foundation  # gh: | git+https:// | /local/path
  ref: v1.0.0
  context:                          # Free-form — passed directly to cookiecutter
    project_name: KOLA
    programme_slug: kola
    github_org: apex-common

repos:
  kola-platform-core:
    enabled: true
    engine: cookiecutter
    template: gh:drivestream-lab/python-fastapi-foundation
    ref: v2.0.0
    context:
      project_name: kola-platform-core
      has_kafka: true
      has_postgres: true
```

**Template shorthand:**
- `gh:<org>/<repo>` → `https://github.com/<org>/<repo>`
- `git+https://...` → arbitrary git URL
- `/absolute/path` → local template directory

**Rules:**
- `enabled: true` requires both `template` and `ref`.
- `enabled: false` (or omitted): all other fields are ignored and scaffold is skipped.
- `apply-scaffold` writes a `.launchpad-scaffold` marker; `status` reads it.
  The foundation template for each common stack is in [Stacks](#stacks).

---

## ServiceCatalog

**File:** `config/service-catalog-<org>.yaml`

The catalog is **required**.  On Day 1 only the meta repo is a `live` entry.

```yaml
apiVersion: launchpad/v1
kind: ServiceCatalog
org: apex-common

services:
  kola-meta:
    stack: meta-pm
    description: Control-plane for KOLA
    status: live              # "live" | "planned" | "deprecated"
    teams: [platform-core]
    links:
      repo: https://github.com/apex-common/kola-meta

  # ─── Day-N examples (uncomment when the repo is live) ───────────────────
  #
  # kola-platform-core:
  #   stack: python-backend
  #   description: Core platform microservice
  #   status: planned
  #   teams: [platform-core]
```

**rc.9 — the Backstage entity model.** Each service also names `owner` (its
team; required for a live repo, defaulting to its first team), `type` (`service`,
`meta`, `library` or `infra`), `kind` (`backend`, `frontend`, …), `domain`, and
the contracts it `providesApis` and `consumesApis` (ids like `ctr-01`) and what it
`dependsOn` — Backstage's names, so a programme with Backstage reuses its
catalog. This is setup: the solution lane (`/map-impact`, the solution gate)
reads it to find the repos a change touches; launchpad validates it and does
nothing with an item.

```yaml
  kola-orders:
    stack: python-backend
    status: live
    owner: orders-design
    kind: backend
    providesApis: [ctr-01]
    consumesApis: [ctr-05]
```

---

## Forge providers

| Provider | Status |
|---|---|
| `github` | Supported |
| `gitlab` | Planned — rejected with a clear error if used |

All provider-specific logic lives in `launchpad/forge/providers/`.  Adding a
new provider requires only implementing the `ForgeProvider` protocol there.

---

## Naming contract

| Concept | Example | Notes |
|---|---|---|
| `programme` | `KOLA` | Human name — used in board titles, docs |
| `programme_slug` | `kola` | Machine id — must be `[a-z][a-z0-9-]+` |
| `org` | `apex-common` | GitHub org — exact spelling |
| `meta_repo` | `kola-meta` | Control-plane repo in the org |
| `stack` | `python-backend` | Key in `stack_profiles`; drives harness profile |
| repo slug | `kola-platform-core` | GitHub repo name in the org |
