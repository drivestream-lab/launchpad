# Changelog

All notable changes to the launchpad kit. Install a release tag:

```bash
pipx install "launchpad @ git+https://github.com/drivestream-lab/launchpad@<tag>"
launchpad --version
```

Pick `<tag>` from the latest section below or [GitHub Releases](https://github.com/drivestream-lab/launchpad/releases).

---

## [Unreleased]

## [0.5.42-rc.7] — 2026-12-22

### Added — the board's `ready` Status (prayog-skills v3.0.0-rc.9.2)

- The pin's board states carry `ready` (a planned task a builder may claim) after `planned`; apply adds it to the
  Project's Status options like every state. Re-vendored goldens.

### Added — only the release team approves into main (prayog-skills v3.0.0-rc.9.2)

- The release ruleset's `required_reviewers` (the pin names the release decider's team by slug) is resolved to the
  team's id: `{reviewer: {id, type: Team}, file_patterns, minimum_approvals}`. A reviewer removed or changed on
  GitHub is drift (`ruleset sdd-governed-release: differs`), restored by apply; a team that does not exist is
  refused. The integration and feature rulesets name no reviewers.

### Added — the board's Order field and issues on every repo (prayog-skills v3.0.0-rc.9.2)

- A pin's board field of type `number` (prayog's `Order`: the signed plan's wave order, the fallback where a
  cross-repo blocked-by dependency is refused) is created as a NUMBER field; `text` and `single_select` as before.
  A field that exists with another type is reported, never changed in place (that loses its values): delete it on
  GitHub, then apply.
- Every programme repo has its issues on (the board's tickets live there): issues disabled is drift, reported by
  `status` and enabled by `apply`.

### Added — `scripts/revendor.py`

- Re-vendors prayog-skills' example facts, delivery files and golden manifests into `tests/fixtures/prayog/`
  from a checkout (`--prayog DIR`, default the sibling one): the goldens come from that checkout's renderer on
  launchpad's facts (the contract test, `LAUNCHPAD_REVENDOR=1`), then the contract test runs again on them.

### Changed — the solution-design repo (prayog-skills v3.0.0-rc.9.2)

- The setup file names **exactly one `solution-design` repo**, where the pin's design lanes run (impact, solution,
  plan, ux); none, or two, is refused. Its pin must be the meta repo's (source and ref): a different one is refused,
  naming the fix (pin it with meta).
- The pin's `github.team_access` grants `triage` across the lanes (the intent decider's team on solution-design,
  the design decider's on meta); `apply` sets it and `status` names its drift, as for every grant.
- The example setup file and the test programme carry `example-design`; launchpad's fixtures are re-vendored from
  prayog's render (each repo's gate drops are its own role's papers) and its example delivery and setup facts;
  the contract test renders example-design too.

### Changed — minimal governance (prayog-skills v3.0.0-rc.9.2): one check, native approvals

The pin's one required check runs on the workflow's own token in its own repo: launchpad provisions no credential
for it. Approval is GitHub's own, set from what the pin declares.

- Applies **`manifest_schema 2`** only: a pin of schema 1 is refused, naming the fix (raise the pin); a programme
  whose pins mix schemas is refused. Schema 2 adds three keys launchpad requires: `owned`, `github.team_access` and
  `github.workflow_permissions`; a manifest without one is refused, naming it.
- `owned`: a tracked file the pin owns and no longer writes (a retired workflow, a removed issue form) is drift
  (`not declared`) and is removed in the content pull request; files it does not own are kept. A manifest that
  writes a file no `owned` glob covers is refused.
- `github.team_access`: each team gets at least the permission the pin grants it on the repo (an approval counts
  only from someone with write access). A higher grant in the setup file stays; a lower one, or a team the setup
  file does not declare, is refused naming the fix; a permission launchpad does not know refuses the manifest.
  Live drift either way is named by `status` and set by `apply`.
- `github.workflow_permissions`: the repo's Actions workflow permissions the pin names (a workflow's token may not
  approve pull requests) are set by `apply` and their drift named by `status`; `doctor` notes an org whose own
  setting differs.
- The rulesets' review settings — one approval, by someone other than the last pusher, stale approvals dismissed,
  up to date, merge commits only, no bypass — are applied as the pin declares them, like every ruleset field; a
  loosened live value is drift and `apply` restores it (now tested setting by setting).

### Removed — the org secret

- The `secret` manual step: launchpad no longer reads the org secret the old policy checks read the teams with
  (`read:org`), nor a repo secret of that name.
- The fine-grained token's organization Secrets read (`org add`, `doctor`): it reads the org's teams only.
- An unused test helper (`World.seen`).

### Removed

- The step that took out the `.gitignore` block an earlier launchpad wrote for the skill links: the one
  programme that had it is migrated.
- `GitHubClient.org_ok` (never called) and the `"dry-run"` token case it relied on.

### Fixed

- prove.sh claimed "no lock reading"; launchpad reads the pin's lock for `manifest_schema`, in one place
  (`pins.Checkout.manifest_schema`). The check now says so and proves it, apart from "no delivery file read or
  rendered".
- The change request's id is counted from the integration branch's merge subjects too, as the contract's id
  sources list (a deleted branch merged without a pull request kept its id only there).
- A test for a stack's constitution: mounted as a submodule at its path and ref in the new repo's first commit.
- Negative tests restored: `status` reads no pull request or issue (#202); the setup never writes a team's members
  (#203).
- CHANGELOG 0.5.42-rc.1: the bullets left from the uncut 0.5.41-rc.2 (`--config-dir`, `v3/rules.py`, the interview,
  decider lists, no programme-wide ids) are rewritten to what shipped.

### Docs

- docs/kickoff.md lists a fine-grained setup token's fields and each repository and organization permission,
  with what launchpad does with it; org Secrets is read-only (launchpad never writes a secret).

## [0.5.42-rc.6] — 2026-12-18

### Added — orgs under an enterprise

- An org on a GitHub Enterprise Server or `<name>.ghe.com`: `launchpad org add <org> --host HOST` keeps the host
  beside the token; the API, GraphQL and git remotes follow it.
- A refusal by an org policy is named with its fix, wherever a call meets it: SAML single sign-on (with the
  authorise link), an IP allow list, classic tokens forbidden, a token lifetime cap, a fine-grained token not
  approved or not granted.
- `doctor` checks what the setup needs of the token's user, by each repo's own answer (a custom role or a team
  counts, not only ownership): admin of each existing repo (else it fails); for a non-owner, the repos and teams it
  would create and the teams it does not maintain are noted. It also checks the Actions policy (the repo's, or the
  org's for a repo not created yet) against the actions the rendered workflows use: Actions off or a blocked action
  fails; a policy it cannot read, or one that allows verified creators, is noted.
- The classic-scope refusal says "add it" for one missing scope.

## [0.5.42-rc.5] — 2026-12-18

### Changed — the kickoff, the org's token, committed skill links

- The setup token is the org's: `~/.config/launchpad/env.d/<org>.env`, chosen by the setup file's `org:`, the same
  for `--meta` and `--client`. Launchpad reads no other token (no exported `GITHUB_TOKEN`, no `gh`); `--meta`
  used to skip the config. python-dotenv is no longer a dependency.
- The kickoff (docs/kickoff.md, replacing join.md): `launchpad org add <org>` checks a PAT (membership, plan,
  scopes, a fine-grained token's reads) before storing it; `launchpad register <name> --meta <clone>`; `doctor`
  names the org's other programmes and the teams they share, and on Windows whether git makes symlinks.
  `whoami` is gone (`doctor` shows the login).
- The skill links are committed relative symlinks, so `git clone` + `git submodule update --init` has them with no
  launchpad; `status` names a link missing, retargeted or not declared. The `.gitignore` block an earlier
  launchpad wrote is taken out with the next content change.

### Fixed

- A clone whose `prayog-skills` a plain `git pull` left behind a pin move is brought to its branch's commit before
  the clean check, not refused as having uncommitted changes.

## [0.5.42-rc.4] — 2026-12-17

### Fixed

- After a content pull request the clone's `prayog-skills` is back at its branch's commit: it was left at the new
  pin, so the next repo's apply refused the clone as having uncommitted changes.

## [0.5.42-rc.3] — 2026-12-17

### Fixed — the first setup on real GitHub, round 2

- The content pull request is the pin's `change_request`: a `harness/{id}` branch with one id per repo from the
  pin's `prayog ids propose`, counted over the programme's branches, pull request heads and board markers. The
  policy checks refused the old `setup/prayog-<ref>` branch on every repo. An open one is reused on the next apply.
- A repo already protected is said to keep its protection until the content merges, not to wait for it.

## [0.5.42-rc.2] — 2026-12-17

### Fixed — the first setup on real GitHub

- `status` compares a pin's `VERSION`, not its ref: a pin given as a commit is no longer always "behind".
- Team access is read with GitHub's repository media type: it was always drift and re-put by every apply.
- `add-repo` puts the repo on the board too.
- `apply` again before a setup pull request merges no longer fails on the submodule the setup branch left behind.

### Added

- The manifest's `manual_steps` (the org secret the policy checks read teams with, people in the decider teams):
  `add-repo`, `apply` and `status` name each one not done, with its fix; launchpad never hard-codes them.
- A manifest without a key launchpad applies is refused, naming the key and the pin to raise.

## [0.5.42-rc.1] — 2026-12-17

Launchpad is a setup tool and takes no part in delivery.

### Setup-only: apply what each pin declares (#196, #205, #206, #207)

- **One setup file** (#205): `<meta>/.prayog/setup-<org>.yaml` holds the setup facts — org, code host, repos
  (role, stack, visibility, team access, status, an optional prayog pin), stacks (template, constitution, CI
  checks), the default pin, teams, branches, board. Launchpad reads nothing else. The old layout
  (`governance-*`, `harness-*`, `programme-*`) is refused with [docs/migration-setup-file.md](docs/migration-setup-file.md);
  so are delivery keys, an unknown code host, and pins of a `manifest_schema` it does not apply or of mixed ones.
- **`launchpad apply`** (#196): each managed repo's own pin is fetched (cached by commit) and its renderer run as
  a separate process; the manifest is applied as given. Content lands through a pull request; labels, event
  policies, rulesets (bypass and check Apps resolved to GitHub ids) and the board (the union of every pin's
  declaration) follow. Protection waits until the content is on the default branch. Apply runs only from the
  meta clone's integration branch.
- **`add-repo` and `archive-repo`** (#206): a new repo gets its stack's template, then the constitution and
  prayog as its first commit, its branches, and protection last; an existing one gets its content through a pull
  request. On Day 1 the meta repo is created from the local clone. `archive-repo` archives a repo the setup file
  marks archived.
- **`status`** (#207) is one comparison: each manifest against live — files on the default branch, the pin's
  commit, forge state — plus a pin behind its channel's newest, mixed prayog versions, and a delivery key one
  repo's pin does not apply ("raise its pin to apply it"). Exit 1 on drift.
- **Removed**: the contract interpreter and every renderer of delivery content (`v3/`: policies, rulesets,
  CODEOWNERS, issue forms, folders, readiness, team checks), the schema of the five YAML files, the onboarding
  interview, `init-client`, `apply-scaffold`, `apply-harness`, `reset-harness`, `apply-gates`, `apply-rulesets`,
  `board-bind`, `apply-forge-templates`, `workspace-sync`, the kit templates, and the cookiecutter dependency.
- A repo's `role` is the pin's contract's (its renderer checks it); launchpad knows only that one repo is `meta`.
- Release guards name the `manifest_schema` launchpad applies (`SUPPORTED_MANIFEST_SCHEMAS` in `launchpad/pins.py`).

- **The programme's files live in `<meta>/.prayog/`** (was `config/`), as the pinned prayog-skills reads them;
  `.prayog/` is a guarded path in every repo.
- **No policy evaluator and no rules of its own**: the policy checks, their workflows, item-id formats and guarded
  paths are files and forge state in the pin's manifest, applied as given.
- **No interview** (#201): the setup file is the only input; `init-client` is gone.
- **Teams are created, never populated** (#203): add people by hand in GitHub; launchpad never writes a team's
  members.
- **`status` reports setup only** (#202): it reads no pull request, issue or audit finding.
- **Launchpad's own changes go through a pull request** (#204), never a direct push to a protected branch, and it
  reserves nothing in git config. (The branch and its id come from the pin since 0.5.42-rc.3.)

## [0.5.41-rc.1] — 2026-12-15

Pre-release on `contract-v3` (not `main`). Sets up any prayog-skills release
whose contract is `sdd-delivery/v3`. `main` and the Latest release are
unchanged.

Launchpad is decoupled from prayog-skills releases: it sets up whichever
harness version the programme pins, and releases on its own line.

- **The channel offers the harness** (#192): the interview offers prayog's
  newest release on the programme's channel whose contract launchpad sets up
  (`stable`: vX.Y.Z; `pre-release`: rc tags too, `rc.N.M` included), and
  writes that tag into `harness-<org>.yaml`. `status` names a newer release on
  the channel. Launchpad records no prayog version of its own.
- **No shipped lock** (#193): with no mounted `prayog-skills/`, launchpad
  reads the lock of the programme's pinned ref from GitHub, cached per commit.
  A release without a lock (it predates v3), an unreachable GitHub and a rate
  limit are refusals that name their fix.
- **Compatibility by contract** (#194): launchpad sets up the contracts in
  `SUPPORTED_CONTRACTS` at a lock schema in `LOCK_SCHEMAS`; `doctor` and the
  interview refuse any other with the reason.
- **Choice keys need no launchpad code** (#195): a governance key whose
  values the contract lists is asked in the contract's words, checked, and
  carried into `policy.json` where the contract's shape names it.
- **Own release line** (#197): `scripts/release.py` takes no `--prayog`; a
  release names the contracts it sets up. `prepare` keeps a version already
  set on the base.

## [0.5.40-rc.9] — 2026-12-15

Pre-release on `contract-v3` (not `main`) for v3 programmes only
(sdd-delivery/v3). Pins prayog-skills **`v3.0.0-rc.9`**; the shipped contract
lock is synced from that tag. Programmes on v2 stay on launchpad v0.5.38 with
prayog-skills v0.5.x. `main` and the Latest release are unchanged.

### Added — many repos, coordinated

- **Lane branches and gates** (#184): lane and per-contract branches are
  classified and accepted by the guardrails; a lane pull request routes to its
  own lane's gate, and the contract gate to its contract branch. One decider per
  gate: the consumer-signer model is dropped, authority comes from the contract.
- **Board fields** (#185): the board gets the fields the contract declares
  (Lane, Contract), created at init-client and board-bind.
- **Code access** (#183): `launchpad workspace sync` makes shallow clones of
  every live repo beside meta and checks read access per repo.
- **Service catalogue on the Backstage entity model** (#182): owner, type,
  kind, domain, providesApis, consumesApis and dependsOn, validated.
- **Who drives a lane:** governance `autonomy.authorize` per lane (`'*'`
  allowed) is validated and resolved.
- **Self-signed gates:** governance `gate_self_sign` (off by default) from the
  rc.9 contract. A one-person team's decider may sign papers they authored; the
  interview asks it, `policy.json` carries it, and `policy-gate` accepts an
  author's attestation only when the programme allows it and the attestation
  says `self-signed: true`.

### Changed

- **CODEOWNERS replaces REVIEWERS:** `.github/CODEOWNERS` is rendered from the
  contract's `github.code_owners`; status checks code-owner teams.
- **The harness is read-only in a programme repo:** both agent guides say
  `prayog-skills/`, `.harness/` and `.cursor/rules/` are set up by launchpad and
  never edited there; `CLAUDE.md` imports `AGENTS.md`, so every runtime reads one
  guide.
- **The shipped lock carries only what launchpad reads** (37 top-level keys);
  an upstream change to anything else no longer changes launchpad.
- **status is setup-only** (#189).

### Fixed

- **Independence fails closed on the forge** (#178): policy-review and
  policy-gate refuse a commit whose git author has no GitHub login.
- Setup minors (#177).

### Removed

- No v2 paths, no legacy attestation grace: skill resolution reads a profile's
  one `skills:` list; attestations get no grace for an older stamp.
## [0.5.40-rc.8] — 2026-12-09

Pre-release on `contract-v3` (not `main`) for v3 programmes only
(sdd-delivery/v3). Pins prayog-skills **`v3.0.0-rc.8`**; the shipped contract
lock is synced from that tag. Programmes on v2 stay on launchpad v0.5.38 with
prayog-skills v0.5.x. `main` and the Latest release are unchanged.

### Added — generated policy checks

- **`policy-review`, `policy-gate` and `policy-audit`** in every governed repo
  (#148), generated from the pinned contract into `policy.yml` and
  `policy.json`:
  - `policy-review`: the task gate level, `task/verified`, independence and
    autonomy;
  - `policy-gate`: the gate's signer, with **attestations verified by digest**
    through the API, and drops committed first (#155, #173);
  - `policy-audit`: the provenance of every push.

  The evaluator never runs pull-request code and reads `policy.json` from its
  own commit. Each status says what is missing and who may act, human or agent
  (#150). `hold` is enforced (#168).
- **Rulesets per branch role** (develop, `feature/*`, main). Every required
  check is pinned to GitHub Actions, and the bypass is empty unless declared
  (#148). **The default branch is develop**, because GitHub loads
  `pull_request_target` from the default branch. Two **Actions event
  policies** let the checks run on public repos.
- **Integrate branch, shortcut flow and item ids** are understood by the
  branch-name, merge-source and gate checks (#161, #163, #168).
- **Merge-commit authorship** (#171, #173): a merge counts as authorship
  unless GitHub made and signed it.

### Added — governance and status

- **Governance validated against the contract lock** (#145): task gate, wave
  sign-off, required checks, extra reviewers, agents, autonomy per gate,
  verifiers, bypass, decider source, item ids and codes. The interview asks
  every key with a recommendation.
- **`status`** gains a policy-checks section; drift in the generated files,
  rulesets and event policies; audit issues; held items; unlisted bots; and
  the item's next step (#150, #165, #176).
- **Board** created with the contract's states. **Channel option** with a
  stable guard (#142). Community skill pins are checked against the registry
  (#147).
- **`scripts/release.py`** with production guards (#143).

### Fixed

- Re-apply defects: worktrees, silent REVIEWERS removals, staleness (#141).
- Bootstrap, PM, spec, integrate and failure-case walk findings (#153, #155,
  #158, #161, #165, #168, #171), and the forge gate findings LP-1 to LP-12
  (#173, #176).

### Changed

- **Docs consolidated** into README, bootstrap, join, SCHEMA and contributing
  (#146, #149).
- **Retired:** enforcement profiles and `mandate/gate-decision`.
  `policy.default_branch` is now `policy.release_branch`.

### Re-applying an existing v3 programme

Edit governance (`policy.release_branch`, `programme_code`, repo `code`;
optionally autonomy and agents), land it through a harness PR, then run
`apply-harness` (land its PR), `apply-rulesets` and `status` on each repo.

### Known issues (planned for rc.9)

- `policy-review` / `policy-gate` skip a commit whose git email is linked to
  no GitHub account. Set `git config user.email` to an address linked to the
  committing account (#178).
- Setup minors from a fresh programme: Cursor skill paths in `AGENTS.md`, the
  interview's scaffold example keys, `[?]` template versions in `status`,
  `origin/HEAD` after `init-client` (#177).

## [0.5.40-rc.7] — 2026-12-07

Pre-release on `contract-v3` (not `main`) for v3 programmes only
(sdd-delivery/v3). Pins prayog-skills **`v3.0.0-rc.7`**; the shipped contract
lock is synced from that tag. Programmes on v2 stay on launchpad v0.5.38 with
prayog-skills v0.5.x — `main` and the Latest release are unchanged.

### Changed — a prayog pin is a tag or a branch

- A bare commit SHA (or a floating `latest`) as the prayog-skills ref is
  refused by `apply-harness`, `status` and the onboarding interview, naming the
  supported ref. A release tag pins a programme; a branch tries a pre-release.
- No prayog branch name is written into launchpad's code: the supported ref
  comes from the pin decision (a test guards it).

### Fixed — forge gate GR4 findings

- **`status` checks the declared ref the way `apply-harness` does** (GR4-05):
  an unsupported ref is the first ✗ and NEXT, and `status` holds back the
  "land it through a pull request" hint for a config that carries it.
- **One row for an unreadable pinned contract** (GR4-06), shown before the
  Harness row, with a fix that names the client.
- **On a work branch, `status` says so** (GR4-03, GR4-04): what the integration
  branch does not carry yet, and how to get back after the merge.

### Fixed — forge gate pin-move findings

- **An unsupported pin is refused before anything changes** (GR3-01):
  `apply-harness` resolves the target ref to its commit and reads that commit's
  contract lock first. If this launchpad cannot read it, the dry run and apply
  both refuse, say "nothing was changed", and NEXT names the supported ref.
- **`status` explains an unreadable pinned contract** (GR3-02) in one ✗ row
  with the fix and a NEXT, instead of failing with empty sections.
- **The dry run shows what apply does** (GR3-03, GR3-06): the commit a tag
  points at (not the tag object), judged by the target commit's lock rather
  than the current checkout's.
- **`status` recommends only a pin whose contract this launchpad carries**
  (GR3-04).
- **The NEXT box never splits a word** (GR3-05): a long path runs past the
  border so the command pastes whole.

### Fixed — forge gate GR re-check findings

- **Moving the prayog pin no longer loops** (GR2-01): after `apply-harness`
  moves the pin, NEXT lands it through a pull request (work branch
  `chore/PIN-<sha>`, the changed paths, `gh pr create --base <integration>`).
  `status` tells "pin moved, not committed yet" (open that PR) from "checkout
  drifted off the pin" (`apply-harness`), and the pin row defers to the PR.
- **One way to land changes** (GR2-03): every "commit these" hint is a work
  branch named to the contract's pattern and a PR into the integration branch —
  never a push to `develop`, never a PR into `main`, no placeholders.
- **Meta and service repos refuse an undeclared team the same way** (GR2-02),
  before REVIEWERS is rendered, with the same NEXT: declare the team (or re-map
  the decider), then `init-client`, then `apply-harness`.
- **Every printed command names the client** (GR2-04): errors, ✗ rows and tips,
  not only the NEXT box.
- **The pin row reports the pin recorded in the repo** (GR2-05), not the local
  checkout, so a stale checkout no longer reads as a moved branch.

### Fixed — forge gate re-check findings

- **Every NEXT targets the programme in use** (GR-02): the NEXT box adds
  `--client <id>` to each launchpad command, so a pasted command never acts on
  the default client's programme on a machine with several.
- **A refusal's NEXT matches its cause** (GR-03): a decider mapped to a team
  nobody declared says to declare it (or re-map the decider), not just
  `init-client`.
- **A missing team is named as missing** (GR-04) in the gate rows too, never
  given a `gh api` grant that cannot work.
- **A dirty clone goes through a pull request** (GR-05): the fix names the
  changed paths and uses a work branch (develop takes pull requests only); a
  prayog-skills checkout that differs from the pin goes to `apply-harness`,
  never a hand commit.
- **Concrete names** (GR-06): fixes name `governance-<your org>.yaml` and
  `harness-<your org>.yaml`; `clients` / `whoami` fill in the client in use;
  `doctor` on a set-up programme points at `status`, not Day 1.

### Fixed — forge gate re-run findings

- **A refusal always ends with NEXT** (R03): a refusing `apply-harness` names
  the command that clears it (the `gh api` fix or `init-client --meta --apply`,
  then `apply-harness` again). The dry run now refuses exactly as apply would
  (exit 1), on meta and service repos alike, instead of warning and suggesting
  an apply that fails.
- **Every command ends with NEXT** (R04): `clients`, `whoami` and
  `apply-scaffold` with scaffold off; `init-client`'s dry run points at its own
  `--apply`, and a service repo without a scaffold entry goes to `apply-harness`.
- **Dry runs read the real state** (R04): `apply-gates` shows the team's real
  permission, not "dry-run".
- **`status` rows agree and name fixes** (R04): a gate row for an empty team is
  ✗ like the governance row; a team with no repo access names the `gh api` fix;
  the uncommitted-changes row carries its command; reviewer rows lead with the
  team problem; `[?]` rows say what to do.
- **Meta `status` compares the prayog SHA with the branch tip** (R05), like a
  service repo: a moved tip is ✗ with `apply-harness --meta --apply`.
- `apply-harness` on a service repo no longer calls it a "meta/config repo" (R07).

### Fixed — pre-release forge gate findings

- **Every decider team is checked** (FG-02, FG-04): `status` and `apply-harness`
  check each decider in the contract — not only those with blocking REVIEWERS
  lines — so an empty closure team or a decider mapped to a missing team is
  refused now, not at closure. Under the mandate profile the team need only exist.
- **`status` tells the truth** (FG-03): a service repo's ✗ rows were overwritten
  by the harness drift check, so it said "all checks pass" and exited 0. Every
  ✗ now fails the run, and NEXT names the command that fixes the first problem.
- **`status` checks branches and ruleset targets** (FG-16): a branch role's
  branch missing on GitHub, or a ruleset still on an old branch, is flagged with
  `init-client` / `apply-rulesets`.
- **Team permission** (FG-09): read from the team's repo listing (the single-repo
  endpoint answers 204), so gates show `write`, not `pull`.
- **`apply-scaffold --repo`** for a repo without a scaffold entry: nothing to do,
  exit 0 (FG-06).
- **Dry runs show what changes**: the prayog-skills tip move (FG-07) and each
  ruleset's approvals, code-owner review and stale-review dismissal (FG-15).
  After `apply-harness --apply`, NEXT commits exactly the changed paths.
- **Meta `status` names the checked-out prayog SHA** (FG-08).
- **Token source** (FG-10): a note when the env.d token wins over an exported
  `GITHUB_TOKEN`; one scope list everywhere (repo, admin:org, workflow, project).

### Changed — friendly by design

- Every refusal names its fix as a command or an exact config edit (FG-05):
  reviewer and team errors, Issues off, unpushed commits, a v2 harness, a
  missing contract lock. `doctor` ends with a NEXT box like every command.
- `tests/test_friendly.py` guards it: every command ends with NEXT and every
  refusal on these paths carries a fix.

### Fixed — status compares the prayog pin with the recorded pin; AGENTS points to step checks

- `status` compared a pin with GitHub's newest non-pre-release tag (`v0.5.5`,
  a v2 release — every rc is a pre-release) and said "v0.5.5 available". It now
  compares with the pin this launchpad records: equal, a branch (pre-release
  use), or an older tag to bump. The unused latest-release lookup is removed.
  Found by the pre-release gate walk.
- The AGENTS blocks tell people they can re-check any step or gate an agent
  says passed (prayog-skills guide § Checking a step). The shipped lock is
  synced to prayog `contract-v3` @ 3d6e61f (validators, handoff_from, produces).


### Changed — launchpad is v3-only; records removed; reviewer teams under the mandate profile (#111)

- **v3-only**: the harness config must declare `delivery_contract:
  sdd-delivery/v3`; a floating `ref: latest` is refused. Removed: per-stack v2
  CODEOWNERS (`harness/codeowners_render.py`, `schema/owners.py`,
  `templates/codeowners/`), the legacy-pin branches in doctor / apply-gates /
  skills_resolve, the `.cursor/skills` and gitignore migrations, the
  `board-seed-gate` purge entry and their tests. The example config is v3.
- **#111** Under the `mandate` profile (contract `reviewer_met_by:
  decider-attestation`) a blocking reviewer team must exist but need not have
  members or write access — the decider's signed attestation meets the line;
  REVIEWERS keeps teams (an App cannot be a CODEOWNER). Re-applying regenerates
  REVIEWERS from the contract.
- **Records removed**: `playbook/`, `reports/`, `evidence/`, `PLAN.md` and the
  historical decisions (the live prayog pin decision stays). The shipped lock
  is synced to prayog `contract-v3` @ efaafe9.


### Fixed — status, per-role rulesets and the last hardcoded facts (F04–F07, F10, F11, F21)

- **Rulesets per branch role** (`sdd-governed-integration`, `sdd-governed-release`)
  on the programme's branch names from governance, each requiring its role's
  policy check (contract `role_checks`) plus the profile's checks;
  `apply-rulesets` replaces the old combined `sdd-governed` ruleset. Renaming
  the integration branch moves the ruleset with it.
- **status** gains a "GitHub governance" section: every decider bound to a
  declared, existing team; a ruleset per branch role (or the plan's 403);
  Issues enabled; nothing uncommitted or unpushed in the clone.
- **PR template** carries no delivery facts (it pointed at v2 merges and board
  fields); the body comes from the artifact through `/open-pr`.
- Team permission is read with the repo media type (`write`, not `pull`).
- **Repo roles and enforcement profiles** come from the contract lock; a repo's
  role is its governance `role` (required) — the hardcoded stack→role map is
  gone. The interview writes `role: meta`.
- Dead code removed: `v3/labels.py`, `templates/INIT-PRD-outline.md`.


### Fixed — onboarding blockers from the pre-release gate (F01–F03, F08, F09, F12–F14, F16, F27, F28)

- **Preflight** (`launchpad/preflight.py`): `doctor` and `init-client` check the
  token's scopes (repo, admin:org, workflow, project) and refuse with the
  `gh auth refresh` fix; `init-client` refuses private repos in an org on
  GitHub Free (rulesets would not be enforced) — before creating anything.
- **Interview** asks the enforcement profile (from the contract) and repo
  visibility (default public), writes logins quoted (`0xbeefdead` stays a
  login), names the board after the programme, and drops the classic
  protection keys.
- **init-client** pushes the Day-0 config on top of the repo's initial commit
  *before* creating the integration branch, and fails (exit 1) when the push
  or clone fails. It no longer applies classic branch protection: branch rules
  are the contract's rulesets (`apply-rulesets`).
- **No profile default in code**: apply-harness, scaffold, readiness and
  apply-rulesets take the governance `profile`; missing is an error.
- Dry runs list the folders apply creates; issue-form config has no empty or
  dead contact links.


### Changed — issue forms, board columns and forge wording from the contract (rc.7 L7, L8, L10, L11)

- **Issue forms**: one `.github/ISSUE_TEMPLATE/<kind>.yml` per contract kind,
  labelled `kind/<kind>`, with the contract's attributes (meta forms also ask
  which repos the item touches). The v2 feature / bug / chore forms are gone.
- **Board**: `board-bind --apply` makes the Project's Status options the
  contract's ticket states (`planned`, `in-progress`, `done`, `stopped`);
  `done` / `stopped` close an issue (`board.closed`).
- **Forge wording**: AGENTS blocks no longer name the walk or the forge
  skills — they point at prayog-skills' guide and workflow (`/sync-board` and
  `/open-pr` replace `/sync-tickets`, `/create-board-tickets`, `/open-draft-pr`
  in every message).
- **v2 leftovers**: v3 repos no longer get the per-stack v2 CODEOWNERS before
  the contract-generated one; `INIT-spec-PR.md` is removed.


### Changed — branch policies and rulesets from the contract (rc.7 L4, L5, L6)

- `policy-branch-name` and `policy-merge-source` are generated from the
  pinned contract's branch model (`{kind}/{id}` work branches, the release
  role accepting only the integration role), bound to the programme's branch
  names from governance policy, and written into **every** v3 repo (meta
  too). They were fixed templates allowing `feature/fix/hotfix/release/chore`
  and `main` from `develop|release/*|hotfix/*`.
- Rulesets (approvals, code-owner review, status checks, merge method, force
  push / deletion, bypass) come from the contract's `github.rulesets`.
- Removed: `templates/github/ruleset-defaults.yaml` and the two policy
  templates. The shipped lock is synced to prayog `contract-v3` @ 1c6a49a.


### Fixed — the onboarding interview writes a v3 config (rc.7 L3)

- The deciders come from the contract lock shipped with launchpad; the
  interview asks only who and where: the org, the workspace, the
  prayog-skills ref to pin (default: the recorded pin; never `latest`), a
  team for each decider (one team may sign several) and each team's members
  (GitHub logins, at least one).
- It writes `delivery_contract` from the lock, `delivery_roles` for every
  decider, the pinned ref, and governance teams with `members`. It wrote
  `sdd-delivery/v2`, `engineering-gate`, `ref: latest` and two fixed teams.
- `init-client` adds each team's members (`members` in governance), so a
  fresh programme's reviewer teams pass the L1 check on the first run.


### Changed — REVIEWERS and artifact folders from the contract (rc.7 L2, L9)

- REVIEWERS / CODEOWNERS are generated from the pinned contract's
  `github.reviewers` for the repo's role (path → decider → blocking/advisory),
  each decider bound to the programme's team through `delivery_roles`. A meta
  repo no longer gets `docs/spec/`, a service repo no longer `docs/prd/`.
  Removed: `templates/github/REVIEWERS` and the hardcoded
  `PORTABLE_OWNER_TO_ROLE` / `bind_reviewers`.
- Artifact folders and seed files come from the contract's `repo_layout`
  (service repos now also get `docs/grounding/`). Removed: `FOLDERS_BY_ROLE`,
  `FILES_BY_ROLE`. Readiness checks the same layout.


### Added — launchpad reads the delivery model from the pinned contract (rc.7 L0)

- `launchpad/contract/delivery-contract.lock.json`: the prayog-skills lock,
  shipped inside launchpad for steps that run before any repo carries the
  submodule (onboarding interview, init-client). `scripts/sync_contract_lock.py
  REF` copies it at a pin bump and records `lock_ref`, `lock_commit`,
  `lock_sha256` in the pin decision; prove checks the shipped lock against it.
- `launchpad/v3/contract.py`: one loader — the pinned submodule's lock when a
  repo has it, the shipped lock otherwise; refuses an older lock by name.

### Fixed — reviewer teams fail loudly (rc.7 L1, Mandate request)

- `apply-harness` checks every blocking reviewer team on GitHub before it
  writes REVIEWERS / CODEOWNERS: the team exists, has members and can write to
  the repo. Dry run warns; `--apply` refuses and names each path and fix. No
  token is a problem, not a pass.
- `status` re-checks the teams and GitHub's CODEOWNERS errors on the
  integration branch (new "Reviewer teams" section).


_(empty)_

## [0.5.40-rc.6] — 2026-12-04

PM-lane RC on `contract-v3` (not `main`). Pin `prayog-skills` at `v3.0.0-rc.6`. Does not move `v0.5.40-rc.1`–`rc.5`; `main`, `develop` and `v0.5.x` programmes are unaffected. Mandate and mandate-sandbox are re-applied with this RC.

### Changed

- Pin `prayog-skills` `v3.0.0-rc.6`: PM lane on the v3 prompt architecture (manifests, validators, promote question, walk check).
- Meta AGENTS walk line: run `/run-readiness` in a fresh chat; it asks the promote question; `/write-prd` promote executes it.

## [0.5.40-rc.5] — 2026-12-01

Persona-split RC on `contract-v3` (not `main`). Pin `prayog-skills` at `v3.0.0-rc.5`. Does not move `v0.5.40-rc.4`. Live mandate-sandbox stays on rc.1 until re-apply.

### Changed

- Recorded pin `v3.0.0-rc.5` / `3a49701611845681cb1aa2f3d7799a368c1da271`.
- App walk: `/ground-prd` before `/write-spec`. `/run-readiness` is PM quality on meta.

## [0.5.40-rc.4] — 2026-12-01

Ready-PR and PRD-candidate RC on `contract-v3` (not `main`). Pin `prayog-skills` at `v3.0.0-rc.4`. Does not move `v0.5.40-rc.3`. Live mandate-sandbox stays on rc.1 until re-apply.

### Changed

- Recorded pin `v3.0.0-rc.4` / `5ffaeb28698d053d9c683dc7f593d75ee0881f15`.
- Community skill materialize finds nested packages (`skills/**/{name}/SKILL.md`) so `mattpocock/skills` `grilling` installs.
- AGENTS templates: `/open-draft-pr` opens a ready PR (prayog rc.4 forge).

## [0.5.40-rc.3] — 2026-11-30

Learning-loop RC on `contract-v3` (not `main`). Pin `prayog-skills` at `v3.0.0-rc.3`. Does not move `v0.5.40-rc.2`. Live mandate-sandbox stays on rc.1 until re-apply.

### Added

- `github_issue_state(done|stopped)=closed` so sync-tickets closes GitHub issues on last gate.
- Seed folders do not recreate folded `{id}` papers.

### Changed

- Recorded pin `v3.0.0-rc.3` / `d9ecdd2b57301cab0ed7b9fc31fef316e65052b9` (clean-slate prayog tree).
- Front-door docs are greenfield v3 ([`docs/contract-v3.md`](docs/contract-v3.md)); v0.5.x delta is [`docs/v2-to-v3.md`](docs/v2-to-v3.md).

---

## [0.5.40-rc.2] — 2026-11-30

Github-profile factory RC on `contract-v3` (not `main`). Pin `prayog-skills` at `v3.0.0-rc.2`. Skill-learning loop is `v0.5.40-rc.3` and up.

### Added

- `status` uses `clients.yaml` workspace; `init-client --force` explains instead of clobbering.
- Claude Code: `apply-harness` seeds `CLAUDE.md` once; skills stay gitignored until clone.
- v3human github-profile fixture (`profile: github`, no Mandate check).
- Persist GitHub Project number/status on `board-bind`.

### Changed

- github-profile readiness fails if the ruleset requires `mandate/gate-decision`.
- Mandate-sandbox recorded config: App **5832609**, public repos, policy 0 reviews.

---

## [0.5.40-rc.1] — 2026-11-30

Walking-skeleton RC on `contract-v3` (not `main`). Pin `prayog-skills` at `v3.0.0-rc.1`. Later factory fixes are `v0.5.40-rc.2` and up.

### Added

- Mandate profile fail-closed on missing `status_check_apps["mandate/gate-decision"]`.
- Packaged pin decision in the wheel; pytest fails if it drifts from `decisions/`.

### Changed

- `ensure_ruleset` raises on GET failure (no PUT without the current App id).
- Dropped `workflows_codeowner` from ruleset defaults (CODEOWNERS already binds workflows).

---

## [0.5.39] — 2026-09-30

### Changed

- **Seeded `ci.yml` triggers:** default is **`pull_request` → develop/main only**.
  Removed `push` on `feature/**` (and default tip `push`) to stop double-running
  CI on every WIP push + PR update — a major Actions-minutes burn under multi-repo
  wave delivery. Job id remains **`ci`** for gitflow `require_ci`.

### Docs

- Template comments: optional tip-health `push` to develop/main; optional
  `paths-ignore` for docs/md.
- `templates/README.md` + `playbook/github/github-enforcement.md` — CI trigger
  policy table and migration note.

### Migration (enrolled tenants)

`apply-harness` **still skips** existing `.github/workflows/ci.yml`. Brownfield
repos that still have `push: … feature/**` must update `on:` via a per-repo PR
(or replace only the trigger block). New seeds after this tag get the PR-only
default automatically.

---

## [0.5.38] — 2026-09-28

### Fixed

- **`init-client` default branch:** when `policy.default_branch` is `develop`
  (or any name other than GitHub's auto_init tip), create that branch from
  `main`/`master` before PATCHing the default. Stops HTTP 422
  "branch … was not found" on brand-new private repos.

### Docs

- Stack catalog + greenfield playbook: `edge-agent-foundation` preferred;
  `rust-device` / `rust-device-foundation` listed.

---

## [0.5.37] — 2026-09-02

### Changed

- **Think-first PM lane:** default meta-pm examples and onboarding no longer
  ship `community_skills: awesome-copilot /prd`. Use prayog **`/prd-think`** and
  **`/prd-quality`** (prayog **v0.5.4+**) instead.

### Docs

- Templates (`AGENTS.meta.md`, `INIT-PRD-outline.md`), playbooks, SCHEMA, and
  harness interview defaults updated for the think-first chain.

---

## [0.5.36] — 2026-08-21

### Added

- **Config-scalable stacks (B+C):** `.harness-pin.yaml` is always generated from
  the harness profile (no per-stack `harness-pin.*` kit files). CODEOWNERS is
  rendered from **layout families** (`owners.layout` + `owners.team`, optional
  `extra_paths`) under `templates/codeowners/family.*`.
- **Layout families:** `app_src`, `app_nextjs`, `flink`, `iac`, `meta`,
  `android_kotlin`, `ios_swift`, `none` (plus internal edge-shaped `app_src` for
  `edge-agent` parity).
- **Catalog:** `edge-inference-engine`, `android-kotlin`, `ios-swift`; mobile
  ownership via `mobile-devs`.
- **Migration defaults** for known stacks so enrolled metas need not set
  `owners:` on first remount.

### Changed

- Kit no longer ships `CODEOWNERS.<stack>` or `harness-pin.<stack>.yaml`.
- Legacy `codeowners_template: CODEOWNERS.<stack>` names resolve via a shim and
  print **WARN + fix instructions** (never silent). `harness_pin_template` is
  ignored with a WARN. Dry-run shows the same WARNs.
- Remount path unchanged: `reset-harness --apply` then `apply-harness --apply`.

### Docs

- `docs/stacks.md`, `templates/README.md`, teams/examples/interview comments
  updated for owners + families; Law 5/6 notes for edge-triton-client and
  dual mobile monorepos.

---

## [0.5.35] — 2026-08-17

### Added

- **Service-mode `apply-harness`:** same `--no-client` + `--config-dir` +
  `--workspace` contract as `status`. Full `--apply` (pin + materialize);
  no second apply dialect. Operator `--client` / `env.d` path unchanged.
- **`--format json`** on `status` and `apply-harness` (opt-in). Same checks and
  exit codes as the human TTY; JSON on stdout, TTY on stderr. Default remains
  the current human output even with `--no-client`.

---

## [0.5.34] — 2026-08-17

### Added

- **Service-mode `status`:** `--no-client` + `--config-dir` + `--workspace` for
  headless/VM inspect without `~/.config/launchpad`. Skips `clients.yaml` /
  `env.d`; honours child-process `GITHUB_TOKEN` / `GH_TOKEN` only (no `--token`
  argv). Operator `--client` path unchanged.

---

## [0.5.33] — 2026-08-10

### Fixed

- **`--client` workspace resolution:** `reset-harness` no longer treats
  `workspace=""` as an override of cwd. Blank overrides are ignored;
  `clients.yaml` workspace (via `--client` / `LAUNCHPAD_CLIENT`) is used from
  any working directory. CLI now passes `client_id` explicitly into harness /
  status / scaffold / init / gates / forge-template commands.

---

## [0.5.32] — 2026-08-07

### Fixed

- **Origin tip SSOT for harness pins:** `apply-harness` force-updates retargeted
  tip tags and reports `tip moved` when local HEAD ≠ origin tip.
  `status --repo` compares local submodule HEAD to origin tip (same helper);
  prints `[?]` when origin is unreachable instead of false-green remote sync.
- Maintainer fixture tip checklist + optional `scripts/check-fixture-pin.sh`.

---

## [0.5.31] — 2026-08-06

### Breaking

- **Wave-acceptance alignment:** playbooks, AGENTS, examples, and fixtures track
  prayog tip **`d3bd94e`** (`wave-acceptance`; label **`wave-accepted`**; no
  `/verify` skill; no `live-verify` checkpoint). Pass-2: closeout → pin
  `wave-done-action` (board Done) → `wave-signoff` (merge only).
- **Dual initiative-closure signoffs:** consume
  `initiative-closure-signoff-app` / `initiative-closure-signoff-meta` (drop
  single `initiative-closure-signoff`).
- **Drop prayog v0.4.3 floor:** `forge_skills` required again at the pinned
  profile. Remount programmes onto tip `d3bd94e` (or a later retag) before
  following delivery playbooks: fix meta `skills[].ref`, then
  `reset-harness` → `apply-harness`.

### Changed

- Fixtures vendored from `d3bd94e` (scrubbed orch product names from comments).
- Deleted fixture `skills/development/verify/` stub.

---

## [0.5.30] — 2026-08-04

### Changed

- **Compat / prayog floor v0.4.3:** `apply-harness` accepts profiles that omit
  or leave empty `forge_skills` (lane skills only). Newer pins that declare
  `forge_skills` still materialize forge. Tenant chooses `skills[].ref`; Launchpad
  does not require a tip bump to rematerialize.

---

## [0.5.29] — 2026-08-04

### Breaking

- **Stack identity equality:** remove `prayog_profile` aliases (schema rejects the
  field). Harness profile name == prayog `profiles/{name}.yaml` == pin profiles.
- **Remove `data-platform` stack kit** (`harness-pin` / `CODEOWNERS`). Domain/team
  remains `data-platform-devs` owning stack **`flink`**.
- Fix `harness-pin.nextjs-frontend.yaml` to use `nextjs-frontend` (was `frontend`).

### Added

- Stacks **`flink`** and **`edge-agent`**: pin + CODEOWNERS templates, example
  YAML, interview comments, fixtures/tests.
- Docs: stack/team laws (`stacks.md`, `teams-and-rbac.md`); `reset-harness`
  documented with harness apply flow.
- Generalized constitution `rules.repo` rewrite in `apply-harness` (no allowlist).

### Remount

1. Meta: drop `prayog_profile:`; rename `data-platform` stack → `flink`; bump
   `skills[].ref` to **`v0.5.0-rc.2`** (retagged prayog tip).
2. Per clone: `launchpad reset-harness --apply` then `apply-harness --apply`.
3. Commit pin, AGENTS, CODEOWNERS, submodule SHAs.

Pairs with prayog-skills tip under the **same** tag `v0.5.0-rc.2`
(`nextjs-frontend`, `flink`, `edge-agent` profiles).

---

## [0.5.28] — 2026-08-04

### Changed

- **`AGENTS.meta.md`:** add initiative-closure narrative for the meta workspace
  (`/purge-initiative-artifacts-meta` after app purge; automated closure PR;
  human `initiative-closure-signoff`). Slash list was already seeded from the
  profile; this closes the app/meta AGENTS asymmetry from v0.5.27.

---

## [0.5.27] — 2026-08-04

### Changed

- **Remount tip `v0.5.0-rc.2` @ `bb8b1db`:** initiative-closure purge lane fixtures
  and playbooks. Pass-1/Pass-2 unchanged; add closure once after all waves.
- Profiles: `purge-initiative-artifacts-app` (app) /
  `purge-initiative-artifacts-meta` (meta); fixture `frontend.yaml` added.
- `review_roles`: `initiative-closure-signoff` (app + meta-pm).
- Playbooks/AGENTS: no per-wave purge; no required `/open-draft-pr` on
  `initiative-closure-pr-action` when pin `authorization: automated`; Launchpad
  still does not delete files or own WorkManifest.

### Added

- Fixture stubs for both purge skills (`SKILL.md` only).

---

## [0.5.26] — 2026-07-30

### Changed

- **Pass-1 UX:** playbooks/AGENTS no longer require a human `/open-draft-pr` click
  for `spec-pr-action` / `wave-pr-action` when the pin sets `authorization: automated`.
  Sequence stays `/pre-implement` → `/loop-spec` → `wave-pr-action` → `live-verify`.
  Forge trio remains for walkers; Launchpad still does not parse authorization.
- Re-vendor pin `workflow.yaml` + `delivery-contract.yaml` (tip of `v0.5.0-rc.2`
  family); example harness `ref` stays **`v0.5.0-rc.2`**.

---

## [0.5.25] — 2026-07-30

### Changed

- **Remount prayog `v0.5.0-rc.2`** (`b3180b3…`): keep `delivery_contract: sdd-delivery/v2`
  (WorkManifest + `wave-pr-action` on tip without a v3 contract bump).
- **Pass-1 docs:** `/pre-implement` → `/loop-spec` → `wave-pr-action` (`/open-draft-pr`)
  → `live-verify`. Pass-2 unchanged. Content vs Forge wording in AGENTS/playbooks.
- **Retire board-seed gate:** delete `board-seed-gate.yml` from kit and stop seeding it.
- **WorkManifest debt:** remove `launchpad/v1` example YAML; point at prayog contract +
  `tests/fixtures/workmanifest/valid.yaml`; plan §9 SSOT.
- **Audition:** T1–T12, P1–P16, G1–G10 (`GF-*`); C2 excluded.
- Vendored pin `workflow.yaml` + `delivery-contract.yaml` into test fixtures.

### Added

- **`launchpad reset-harness`** — clear skill hub/mirrors, `.harness-pin.yaml`, AGENTS
  harness block; `--include-seeded-workflows` purges allowlisted kit workflows
  (including legacy `board-seed-gate.yml`).

---

## [0.5.24] — 2026-07-29

### Changed

- **Pass-1 / learning-extract alignment:** fixtures and docs match prayog purpose-named
  checkpoints (`prd-impact-acceptance`, `coding-readiness`) and Pass-1 stop at
  `live-verify` with Pass-2 closeout `/learning-extract` → `/ground-spec` →
  `wave-signoff`. `/verify` remains installable as manual.
- Fixture `review_roles` keys retargeted; app profiles add `learning-extract`
  (order mirrors prayog); label descriptions use purpose names (label **names**
  unchanged).
- Playbook, skills audition, agent prompt templates, spec-layout, exit criteria
  updated for the new wave sequencing.

---

## [0.5.23] — 2026-07-28

### Changed

- **Retire `/board-seed` guidance:** human copy, AGENTS, status, board-bind,
  engineer-setup, and delivery-workflow point at forge
  `/create-board-tickets` after spec merge (plan §9 WorkManifest; no separate
  content hop). Pairs with prayog Option B
  (`spec-merge` → `board-tickets-action` → `pre-implement`).
- Fixtures/tests: drop `board-seed` from app `development_skills` expectations;
  keep forge trio including `create-board-tickets`.
- `board-seed-gate.yml`: filename and workflow `name` unchanged; comments/echo
  say `/create-board-tickets`.

---

## [0.5.22] — 2026-07-28

### Added

- **Forge skills install surface:** `apply-harness` resolves required
  `forge_skills` from prayog `profiles/*.yaml` and materializes
  `skills/forge/<name>/` into the hub and configured runtimes (meta + app).
  Shared human skills: `/commit-workspace`, `/open-draft-pr`,
  `/create-board-tickets`. Not workflow graph nodes; distinct from kit forge
  templates (`apply-forge-templates`).

### Changed

- **Fail-closed skill materialize:** missing or empty `forge_skills`, or any
  listed skill without `SKILL.md` under `skills/{requirements|development|forge}/`,
  causes `apply-harness` to exit non-zero (no soft WARN skip).
- Playbook / SCHEMA: document the third install bucket and forge-skills vs
  forge-templates terminology.

---

## [0.5.21] — 2026-07-17

### Changed

- **`AGENTS.md` ownership contract (Option A):** launchpad regenerates only the
  marked harness block between `<!-- launchpad:harness-start -->` and
  `<!-- launchpad:harness-end -->`. Team sections outside the markers
  (Run/verify, Product, local notes) are never overwritten.
- Greenfield seed writes templates that already include the markers.
- Unmarked brownfield: `apply-harness` strips stale factory prose, inserts the
  managed block, and keeps team sections — no extra CLI flags.
- AGENTS templates: workflow path is `prayog-skills/workflow.yaml` (root submodule).
- **`status --repo` skills drift** checks `prayog-skills/` at repo root (not the
  pre-v0.5.20 nested `.agents/skills/prayog-skills/` path).
- **`apply-gates`** skips with exit 0 when `delivery_contract` is omitted
  (legacy pin); still requires a contract-compatible prayog pin when declared.
- **`status --meta`** reports prayog-skills declared refs vs GitHub
  `releases/latest` (advisory only — tenants own `skills[].ref` bumps).
- Docs/examples: drop stale `v0.4.3-rc.1`; pin choice is tenant-owned via
  GitHub latest (illustrative examples use `v0.4.3`).
- **Selective agent skills:** do not symlink the full `prayog-skills` pack into
  `.agents/skills/` / `.claude/skills/`. Only names from the pinned
  `profiles/*.yaml` list are linked; leftover full-pack runtime links are removed
  on apply.
- **`onboard interview` day-1:** asks for PM/PE team slugs (defaults `pm-team` /
  `pe-team`), writes them into governance + `delivery_roles`; seeds meta-pm with
  `prayog-skills` `ref: latest`, community `/prd`, and `delivery_contract`; app
  profiles commented for Day N. Drops `platform-core` / `python-agent-skills`.
- **`ref: latest` for skills:** `apply-harness` resolves GitHub `releases/latest`
  and pins that tag; harness-pin / AGENTS record the concrete resolved ref.

---

## [0.5.20] — 2026-07-15

### Changed

- **`prayog-skills` submodule mounts at repo root** (`prayog-skills/`) instead of
  `.agents/skills/prayog-skills/`, so only hub-selected skills are activated under
  `.agents/skills/` / `.claude/skills/`. Re-run `apply-harness --apply` and commit
  the updated gitlink after upgrading.
- Constitution `repo` accepts `org/repo` slugs (e.g.
  `drivestream-lab/python-services-rules`); org is parsed from the slug when present.

---

## [0.5.19] — 2026-07-14

### Fixed

- **`env.d/<client>.env` is SSOT for factory PATs** — `load_dotenv(..., override=True)`
  so a stale shell `GITHUB_TOKEN` / `GH_TOKEN` no longer shadows the client file
  (avoids private-repo label 404s when ambient env wins).

---

## [0.5.18] — 2026-07-14

### Added

- **`board-bind`** — resolve programme engineering board from governance YAML
  (read-only meta); optional `--apply` links repo(s) to the org Project.
- Delivery-contract / workflow verification against the pinned Prayog checkout;
  contract recorded in harness pins and `status`.
- **`apply-gates`** — dry-run/apply for contract-declared labels and review-role
  access validation.
- Profile token `app` — stack-agnostic Gate 2 labels for any non-meta-pm harness.
- `apply-harness --repo` seeds delivery workflows (`ci.yml`,
  `policy-branch-name.yml`, `board-seed-gate.yml`) when `delivery_contract` is set.
- `AGENTS.md` programme board section (`{{BOARD_NAME}}`, `{{BOARD_URL}}`) for
  app repos with a delivery contract.

### Changed

- **`workspace` lives in `~/.config/launchpad/clients.yaml`** (machine-local).
  Shared `programme.yaml` must not contain `workspace` — schema fails closed.
- Clone layout: `clients[].workspace` or default `path.parent`.
- `onboard interview` writes `path` + `workspace` into clients.yaml only.
- Delivery playbook documents Draft spec PR, Gate 2, PE attestation, and
  merge → `/board-seed` → `/pre-implement` sequencing (pairs with Prayog v0.4.3).
- Existing team-owned `AGENTS.md` preserved in full on re-apply.

### Removed

- **`LAUNCHPAD_TENANT_ROOT`** — unused env override; docs and examples purged.
  Use `--client` / `clients.yaml`, or `--config-dir` for scripts.

---

## [0.5.17] — 2026-07-10

### Added

- **`apply-harness`** seeds `.gitignore` harness block (`gitignore.harness` template) so skill symlink mirrors are ignored
- **`examples/tenant-meta/.gitignore`** — skeleton for Path B onboarding

### Changed

- Upgrades legacy `.agents/skills/*/` patterns to `.agents/skills/*` on re-apply (symlinks vs directories)

---

## [0.5.16] — 2026-07-10

### Added

- **`docs/`** four-pillar layout — setup, onboarding, scaffolding, contributing
- **`playbook/`** subdirs — `ship/`, `harness/`, `github/`, `operator/`, `wiki/`
- **`docs/onboarding/`** — bootstrap prerequisites, factory CLI, exit criteria
- **`examples/agent-prompt-templates.md`** — moved from playbook
- **`CHANGELOG.md`** at repo root as version SSOT for docs (`@<tag>`)

### Changed

- Onboarding docs folded: org setup → `tenant-meta.md`; Cursor ↔ GitHub → `engineer-setup.md`
- **`apply-harness`** preserves existing `AGENTS.md` **Run and verify** section on re-sync
- Harness docs aligned with gitignored skill symlinks + tracked submodules model
- Kit templates and cross-links updated for new paths

### Removed

- Flat `playbook/*.md` files at playbook root (replaced by subdirs + `docs/onboarding/`)
- Obsolete `docs/` files (setup-guide, greenfield, onboarding-wizard, blog, etc.) — no redirects
- **`setup.py`** — unused wheel hook; packaging is `pyproject.toml` only (`launchpad/templates/` via `package-data`)

---

## [0.5.15] — 2026-07-10

### Added

- **`apply-forge-templates`** — seed `.github/ISSUE_TEMPLATE/` and `pull_request_template.md` from kit + governance
- Harness skill **hub** materialization with **community skills** support
- **`print_next_box`** — shared CLI helper for consistent NEXT output across commands
- Forge template staleness checks in **`status`**

### Changed

- **`status`** — forge template drift detection; hub + runtime skill path checks
- Kit issue templates use governance placeholders (`{{REPO_LIST_YAML}}`, `{{BOARD_URL}}`, etc.)

---

## [0.5.14] — 2026-07-09

### Added

- Harness skill **hub** (`.harness/skills/<name>/`) mirrored into `skill_runtimes` (default `.agents/skills`, `.claude/skills`)
- **`community_skills`** and **`skill_runtimes`** on harness profiles; community submodules under `.harness/community/`
- **`prayog_profile`** optional alias when harness stack name differs from prayog profile filename

### Changed

- **`apply-harness`** resolves skill names from prayog `profiles/*.yaml` at pinned ref (no Python fallbacks)
- **`status`** checks hub + all runtime paths; fails if prayog profile missing at pinned ref

---

## [0.5.13] — 2026-06

### Added

- **`CODEOWNERS.terraform-iac`** and **`harness-pin.terraform-iac.yaml`** harness templates
- Terraform-iac stack examples and docs

### Changed

- **`apply-harness`** substitutes `terraform-infra-rules` in harness pin templates
- **`init-client`** creates `develop` from `main` (`policy.integration_branch`) and protects both branches
- **`apply-harness`** pins constitution and prayog-skills as git submodules; improved tag fetch/checkout
- **`status --repo`** skills submodule drift check
- **`apply-scaffold`** helpful `--force` hint when output directory already exists
- Restore **`github_ops.py`** for GitHub forge (teams, repos, branch protection, projects)

---

## [0.5.11] — 2026-05

### Changed

- Align playbook, docs, examples, and templates with the 5-command CLI (remove stale commands)
- **`apply-harness`** seeds agent skills under **`.agents/skills/`** (removes legacy `.cursor/skills` submodule)
- Wiki publish documented as manual git flow (no `publish-wiki` CLI)

---

## [0.5.10] — 2026-04

### Added

- **5-YAML config model** — programme, governance, harness, scaffold, service-catalog
- **5-command CLI** — `onboard interview`, `init-client`, `apply-scaffold`, `apply-harness`, `status`
- **`onboard interview`** — 4 questions → writes config YAMLs + client registry + PAT stub
- GitHub-only forge (GitLab planned)

### Removed

- Legacy commands: `setup-gitflow`, `seed-work`, `bootstrap-project`, public `onboard apply/plan/show`

---

## Earlier releases

See git history and [GitHub Releases](https://github.com/drivestream-lab/launchpad/releases) for pre-0.5.10 tags.
