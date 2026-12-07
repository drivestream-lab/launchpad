# Bootstrap a programme

Stand up a new programme: local config, the meta repo on GitHub, then each app
repo. Joining a programme that already exists is [join.md](join.md). Every
command and flag: `launchpad --help`. Every YAML key: [SCHEMA.md](SCHEMA.md).

## 1. Before you start

- **launchpad** installed at a release tag (see the [README](../README.md#install)).
- **GitHub org admin** on the org that will hold the programme.
- **Plan and visibility.** GitHub Free does not enforce rulesets on private
  repos, so every gate would be advisory. `init-client`, `apply-rulesets` and
  `status` refuse a private repo in a Free org and name the fix:
  `visibility: public` for that repo in governance, or a paid plan.
- **Org settings** (once, in the GitHub UI): default repository permission
  Read; two-factor authentication required for members.
- **A fine-grained factory PAT**, used by launchpad only (`gh auth` is separate
  and launchpad never reads it). GitHub → Settings → Developer settings →
  Fine-grained tokens → Generate. Resource owner: **the org**. Repository
  access: all repositories, or at least `<slug>-meta` and every app repo (a
  token without a repo gets 404 on it). Expiry per org policy.

  | Organization permission | Access | Repository permission | Access |
  |---|---|---|---|
  | Administration | Read and write | Administration | Read and write |
  | Issue types | Read and write | Contents | Read and write |
  | Members | Read and write | Issues | Read and write |
  | Projects | Read and write | Pull requests | Read and write |
  | | | Workflows | Read and write |

  Classic PAT fallback: `repo`, `admin:org`, `project`, `read:org`.

## 2. Day 0 — local config

```bash
launchpad onboard interview
```

The interview asks for the programme, org, workspace and prayog pin, binds a
team (and its members) to each decider, and asks every governance key the
contract declares, with options and a recommendation. It makes no GitHub call
and writes:

```text
<workspace>/<slug>-meta/config/      # the five YAML files
~/.config/launchpad/clients.yaml     # id, meta path, workspace (per machine)
~/.config/launchpad/env.d/<id>.env   # PAT stub (never commit)
```

Paste the PAT into the stub, `chmod 600` it, then
`launchpad --client <id> doctor`.

**Channel.** A programme that pins an rc tag (or a branch) sets
`channel: pre-release` in `harness-<org>.yaml`. The default `stable` channel
pins release tags only, and launchpad refuses anything else with the fix.

Without the interview: copy [examples/tenant-meta](../examples/tenant-meta/README.md),
rename `*-example-org.yaml` to `*-<org>.yaml`, edit, and add the programme to
`clients.yaml` by hand ([join.md](join.md#2-register-the-programme)).

## 3. Day 1 — the meta repo

Run each command without `--apply` first to see the plan. Every command ends
with a NEXT box naming the next one.

```bash
launchpad --client <id> init-client    --meta --apply   # teams, repo, main + develop, board
launchpad --client <id> apply-scaffold --meta --apply   # only if scaffold meta.enabled: true
launchpad --client <id> apply-harness  --meta --apply   # pin, skills, AGENTS.md, policy checks
#   land the apply-harness pull request (its NEXT gives the branch and gh command)
launchpad --client <id> apply-gates    --meta --apply   # contract labels; decider teams checked
launchpad --client <id> apply-rulesets --meta --apply   # rulesets, bypass, Actions event policies
launchpad --client <id> apply-forge-templates --meta --apply   # issue forms, PR template
launchpad --client <id> status         --meta
```

**Order matters: apply-harness, land its pull request, then apply-rulesets.**
`apply-harness` writes the generated policy checks into the clone
(`.github/workflows/policy*.yml`, `.github/prayog/policy.json` and the
evaluator) next to the pin. `policy.yml` runs on `pull_request_target`, which
GitHub loads from the **base branch**, so the checks post nothing until that
pull request has merged into the integration branch. Rulesets that require them
before then block every pull request, including the one that would add them.

`init-client` creates teams but not their members: add people in the GitHub UI.
Commit the pin file, `AGENTS.md`, `CLAUDE.md` and the submodule gitlinks through
that pull request. The skill symlinks are gitignored: every machine runs
`apply-harness` after cloning. Set `.launchpad-version` in the meta root to the
installed version.

## 4. What enforces the gates

The contract's gates are enforced by checks launchpad generates, not by native
approval counts:

| Check | Passes when |
|---|---|
| `policy-review` | a task pull request meets its repo's `task_gate` level |
| `policy-gate` | a gate pull request has a decider-team approval or an attestation that `autonomy` allows, and no audit finding is open |
| `policy-audit` | pushes to governed branches carry provenance; a finding opens an issue with its NEXT |

`apply-rulesets` writes one ruleset per contract branch role (integration,
feature, release): merge commits only, no native approvals, the role's policy
checks pinned to GitHub Actions (so a status someone posts by hand never
satisfies them), plus the repo's own `required_checks`. Bypass is empty unless
governance declares a `bypass:` list; launchpad writes that list on every run
and never drops it.

On a **public** repo GitHub blocks `pull_request_target` unless an Actions
event policy allows it. `apply-rulesets` creates two, by name:
`prayog-policy-check-events` lets `policy.yml` run on `pull_request_target`,
`issue_comment` and `workflow_run`; `prayog-no-prt-elsewhere` keeps
`pull_request_target` blocked for every other workflow.

`status` has a **Policy checks** section: what a task pull request, a closeout
pull request and each gate pull request need in this repo, with team names. It
flags drift in the generated files and in `policy.json`'s decider lists,
missing or unpinned checks, bypass actors (declared or not) and bypassed
pushes, and missing event policies. With a token it also lists each open pull
request's policy statuses. Each status names who satisfied it and whether that
identity is human or agent, for example `integrate: signed by rel (human,
approval)`. It warns about any bot account that reviewed, attested, set
`task/verified` or merged in a recent pull request without being listed under
`agents:`.

## 5. Day N — an app repo

1. Add the repo under `repos:` in `governance-<org>.yaml` (stack, role, teams,
   visibility, `task_gate`, `wave_signoff`, `required_checks`), and a block in
   `scaffold-<org>.yaml` if you scaffold it.
2. Run the Day 1 sequence with `--repo <name>` instead of `--meta`, with the
   same order: `init-client`, `apply-scaffold` (optional), `apply-harness`,
   land its pull request, `apply-gates`, `apply-rulesets`,
   `apply-forge-templates`, `status`.
3. Set the service live in `service-catalog-<org>.yaml`.

**Scaffold** is optional per repo: no block, or `enabled: false`, means
launchpad does not scaffold (a brownfield repo gets `apply-harness` only).
`apply-scaffold --repo <name> --apply --force` overlays the template on
existing code without deleting local files. Commit the output in the repo.
Template per stack: [SCHEMA.md](SCHEMA.md#scaffoldconfig).

## 6. Exit checklist

- [ ] `launchpad --client <id> doctor` green
- [ ] Meta: `status --meta` green; the apply-harness pull request merged before `apply-rulesets`
- [ ] Each decider team has its members; the board is live
- [ ] First app repo: `status --repo <name>` green, policy checks posting on a pull request
- [ ] `.launchpad-version` matches the installed version

Not needed to exit: every app repo enrolled, the first PRD. Board tickets come
from prayog's `/sync-board`, not from launchpad.

## Not this kit

- DORA dashboards (the schema is on the prayog pin).
- Removing labels: `apply-gates` creates the contract's labels and never deletes any.
