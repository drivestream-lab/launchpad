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

  Classic PAT fallback: `repo`, `admin:org`, `workflow`, `project`.

## 2. Day 0 — local config

```bash
launchpad onboard interview
```

The interview asks setup facts only: the programme, org, workspace and prayog
pin, a team for each decider, repo visibility, the programme and meta repo
codes, and the agents' GitHub logins. Every delivery rule keeps the pinned
contract's default; change one in the governance file later
([SCHEMA.md](SCHEMA.md)). It makes no GitHub call and writes:

```text
<workspace>/<slug>-meta/.prayog/      # the five YAML files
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

This is the one sequence (the README links here). Run each command without
`--apply` first to see the plan. Every command ends with a NEXT box naming the
next one.

```bash
launchpad --client <id> init-client    --meta --apply   # teams, repo, main + develop (default), board; then add people to the teams in GitHub
launchpad --client <id> apply-scaffold --meta --apply   # only if scaffold meta.enabled: true
launchpad --client <id> apply-harness  --meta --apply   # pin, skills, AGENTS.md, policy checks
#   land the apply-harness pull request (its NEXT gives the branch and gh command)
launchpad --client <id> apply-gates    --meta --apply   # contract labels; decider teams checked
launchpad --client <id> apply-rulesets --meta --apply   # rulesets, bypass, Actions event policies
launchpad --client <id> apply-forge-templates --meta --apply   # issue forms, PR template
#   land the apply-forge-templates pull request
launchpad --client <id> status         --meta
```

**Order matters: apply-harness, land its pull request, then apply-rulesets.**
GitHub loads `pull_request_target`, `issue_comment` and `workflow_run`
workflows from the **default branch**, whatever the pull request's base.
`policy.yml` (which posts `policy-gate`, `policy-review` and `policy-audit`)
runs on those events, so launchpad makes the integration branch (`develop`)
the default branch of every governed repo: `init-client` sets it, and
`apply-harness` and `apply-rulesets` set it again on a repo where it differs.
The release branch (`main`) stays protected by its ruleset. The checks post
nothing until the apply-harness pull request has merged into `develop`, and
rulesets that require them before then would block every pull request,
including the one that adds them.

**The bootstrap pull request** (the first one, which adds `.github/prayog/`)
cannot be gated by checks that are not on its base yet: `policy-branch-name`
and `policy-merge-source` pass with the notice "policy files not yet on the
base branch: bootstrap PR". That holds only while the default branch has no
policy files either: a pull request into a base without them (`main` before
its first release) is judged with the default branch's files, never passed as
a bootstrap pull request. Have a member of the housekeeping decider team
approve its head, and a member of the release decider team too (it changes
`.github/`): the push audit then accepts the merge. Without those approvals it
opens a `policy-audit` issue whose NEXT names the repair.
Re-applying on an existing programme whose bootstrap pull request the only human decider opened: nobody may sign the repair (independence), so add a second human to the decider team first; the issue's NEXT says so.

**Who opens launchpad's pull requests.** With `verify_independent: true` the
signer may not open the pull request or commit to it. So an agent identity or
a second person opens it, and a decider signs. Put at least two people in each
decider team so a person can always sign.

Commit the pin file, `AGENTS.md`, `CLAUDE.md`, the submodule gitlinks and
`.launchpad-version` (apply-harness writes the installed version, e.g.
`0.5.40rc8`, when the meta root has none) through that pull request. The skill
symlinks are gitignored: every machine runs `apply-harness` after cloning.

## 4. What enforces the gates

The contract's gates are enforced by checks launchpad generates, not by native
approval counts:

| Check | Passes when |
|---|---|
| `policy-branch-name` | the head branch is a branch kind the base accepts (into `develop`: a work branch `{kind}/{id}` or the integrate branch `{kind}/{id}-integrate`) |
| `policy-merge-source` | the head's branch kind may merge into the base; an integrate branch also contains the tip of `feature/{id}` (read through the compare API), else it fails with `merge feature/{id} into <head>, push, and re-run` |
| `policy-review` | a task pull request meets its repo's `task_gate` level: into `feature/{id}`, and a shortcut task pull request into `develop` (a kind whose flow is `shortcut` or `shortcut-if-single-task`), which also needs `policy-gate` (its kind's integrate gate) |
| `policy-gate` | the gate's papers are dropped (no path in its `drops`, from the contract's `artifacts.drop-at`, is left at the head: else `papers not dropped: <paths> — commit the drop (the PR's opener or agent), then sign`); a gate that signs artifacts (prd, spec, wave, integrate) has a valid attestation (`/sign-gate`): right gate and item, the current head, a decider `autonomy` allows, not an author, unedited, and digests that match the files at the head (read through the API); a gate that signs nothing (harness, closure, release) also passes on a decider-team approval; and no audit finding is open (for an integrate pull request: on the `feature/{id}` it contains). A work branch that could lead to two gates (prd or closure on meta, spec or closure on a service repo, and a `/sign-gate --repair` pull request from that branch) is judged as the gate whose signed files it changes, else the gate its title (`<gate>: <id>`, `repair: <gate> <id>`) or attestation names, else the gate whose papers it drops; otherwise it fails and says how to title it, never falling back to a gate that signs nothing |
| `policy-audit` | pushes to governed branches carry provenance; a finding opens an issue with its NEXT |

While the pull request or its item ticket carries the `hold` label, `policy-review` and `policy-gate` fail with `held: <who added hold> … — remove the hold label to resume`. The evaluator finds the item ticket from the head branch's item id: the intake issue an id like `BUG-API-32` names, else the programme issue whose body carries the board marker `<!-- prayog-board: <id> -->`. Labelling the pull request re-runs the checks; after removing `hold` from the ticket, comment on the pull request. The board shows what is held.

Each status description leads with what is missing and who may still act (not an author, allowed by `autonomy`), then the detail, cut to GitHub's 140 characters at a word boundary; the run summary (the status's link) has the full text. When every identity who may verify, review or sign is an author of the change, the description names the way out instead: add a verifier to the team, or the agent redoes the change in a new PR. `status` warns when only one identity may verify task pull requests.

To redo a task in a new PR: a task has one branch name (`{kind}/{id}-{task}`, no suffix), so close the old PR and delete its branch first; the agent then re-creates the branch from `feature/{id}` with only its own commits and opens the new PR.

Independence counts a merge commit's author too (a hand-resolved conflict is code); only a merge GitHub commits (the contract's `merge_exempt_committers`: login `web-flow` or GitHub's noreply committer email, any case, with a signature GitHub verified; an unsigned merge naming them counts; e.g. the "Update branch" button or a pull request merged on GitHub) is not counted. `policy-branch-name` and `policy-merge-source` run the pull request's base branch's policy files, so an open feature branch whose policy files are older than the integration branch's keeps the old branch checks for its task pull requests (`policy-review` and `policy-gate` already run the integration branch's).

Statuses and check runs belong to a commit, not a pull request: two pull requests with the same head show the same results, so `policy-branch-name` and `policy-merge-source` name the pull request and head branch they were computed for (`#24 feature/<id>: …`, the refusal as the check's annotation, cut to 140 characters; the job summary has it in full).

`policy.yml` runs the evaluator from the default branch and reads `policy.json` from that same checkout, never from the pull request's base, so a feature branch cut before a harness bump still gets the new evaluator with its own configuration. `policy.json` carries a `schema_version`; if it is older or unknown, or the evaluator fails, `policy-gate` (and `policy-audit` on a push) fails with the fix: re-run `apply-harness --apply` and land its pull request.

`apply-rulesets` writes one ruleset per contract branch role (integration,
feature, release): merge commits only, no native approvals, the role's policy
checks plus the repo's own `required_checks` (by default the seeded `ci` job,
in a code repo only: meta gets no seeded `ci.yml`, so it requires none), every
check pinned to GitHub Actions (so a status someone posts by hand never
satisfies them; a check another GitHub App posts is pinned to the App the
repo's `check_apps` names). Bypass is empty unless
governance declares a `bypass:` list; launchpad writes that list on every run
and never drops it.

On a **public** repo GitHub blocks `pull_request_target` unless an Actions
event policy allows it. `apply-rulesets` creates two, by name:
`prayog-policy-check-events` lets `policy.yml` run on `pull_request_target`,
`issue_comment` and `workflow_run`; `prayog-no-prt-elsewhere` keeps
`pull_request_target` blocked for every other workflow.

`status` has a **Policy checks** section: what a task pull request, a closeout
pull request and each gate pull request need in this repo, with team names. It
flags drift in the generated files on the integration branch (whatever branch
the clone has checked out; the evaluator is the pinned prayog-skills' code, and
`policy.json` names teams, whose people the evaluator reads live),
missing or unpinned checks, bypass actors (declared or not) and bypassed
pushes, missing event policies, a default branch other than the integration
branch or without `policy.yml`, and open `policy-audit` findings. The board
row checks its Status options against the contract's states. It warns about
any bot account that reviewed, attested, set `task/verified` or merged in a
recent pull request without being listed under `agents:`.

`status` reports **setup health only**. Where an item stands — its open pull
requests, what each still needs, held items, feature branches — is delivery:
every skill ends with the item's NEXT box, and the board shows it for everyone.
On a pull request itself, each policy status names who satisfied it and
whether that identity is human or agent (`integrate: signed by rel (human,
attestation)`).

## 5. Day N — an app repo

1. Add the repo under `repos:` in `governance-<org>.yaml` (stack, role, teams,
   visibility, `code`, `task_gate`, `wave_signoff`, `required_checks`), its
   stack's profile in `harness-<org>.yaml` (constitution and skills), and a
   block in `scaffold-<org>.yaml` if you scaffold it.
2. Re-apply meta: `launchpad --client <id> apply-harness --meta --apply`. Every
   repo's `policy.json` carries the programme's repo codes (`repo_codes`), so
   adding a repo changes meta's too (`status --meta` flags it). `develop` takes
   pull requests only, so land `.prayog/` with it: the NEXT box names the work
   branch (`harness/<the next free harness id in this repo>`, e.g.
   `harness/HARNESS-SHOP-004`) and the `gh`
   command; the housekeeping decider team signs. Re-apply every other app repo
   the same way once the new one is enrolled.
3. Run the Day 1 sequence with `--repo <name>` instead of `--meta`, with the
   same order: `init-client`, `apply-scaffold` (optional), `apply-harness`,
   land its pull request, `apply-gates`, `apply-rulesets`,
   `apply-forge-templates`, `status`.
4. Set the service live in `service-catalog-<org>.yaml`.

**Scaffold** is optional per repo: no block, or `enabled: false`, means
launchpad does not scaffold (a brownfield repo gets `apply-harness` only).
`apply-scaffold --repo <name> --apply --force` overlays the template on
existing code without deleting local files. Commit the output in the repo.
Template per stack: [SCHEMA.md](SCHEMA.md#scaffoldconfig).

## 6. Exit checklist

- [ ] `launchpad --client <id> doctor` green
- [ ] Meta: `status --meta` green; the apply-harness pull request merged before `apply-rulesets`; `develop` is the default branch
- [ ] Each decider team has at least two people; the board is live with the contract's states as its Status options
- [ ] First app repo: `status --repo <name>` green, policy checks posting on a pull request
- [ ] `.launchpad-version` matches the installed version

Not needed to exit: every app repo enrolled, the first PRD. Board tickets come
from prayog's `/sync-board`, not from launchpad.

## Not this kit

- DORA dashboards (the schema is on the prayog pin).
- Removing labels: `apply-gates` creates the contract's labels and never deletes any.
