# Stand up a programme

On Day 1 there is only the meta repo; service repos are added as the solution lane decides (Day N). Every
command prints its plan until you pass `--apply`. Run them from the meta clone's integration branch.

## 1. Before you start

- A GitHub org on a plan whose private repos take rulesets (GitHub Team), or public repos.
- The org's setup token stored: `launchpad org add <org>` ([kickoff.md](kickoff.md)).
- The evaluator's credential chosen and, for an App, created and installed ([kickoff.md](kickoff.md), section 5).

## 2. Day 1 — the meta repo

```bash
mkdir -p ~/Workspace/example/example-meta && cd $_
git init -b develop
mkdir .prayog
#   .prayog/setup-example-org.yaml           the setup facts (setup-file.md)
#   .prayog/delivery-example-org.yaml        the delivery rules (prayog docs/delivery-file.md)
#   .prayog/service-catalog-example-org.yaml
git add .prayog && git commit -m "chore: the programme's setup and delivery files"

launchpad register example --meta .                          # the programme on this machine (kickoff.md)
launchpad --client example doctor
launchpad --client example add-repo example-meta            # the plan
launchpad --client example add-repo example-meta --apply
```

`add-repo` creates the repo, pushes your commit plus the content its pin declares as its first commit, creates
the evaluator's Environment, cuts the branches, and turns on protection last — once the evaluator's secret is in
the Environment. The first time, it stops there (`refused: evaluator: secret … — gh secret set …`): store it, then
`launchpad --client example apply --apply`. From here every change to the meta repo goes through a pull request.

## 3. Day N — a service repo

Add the repo to `setup-<org>.yaml` (`status: planned`, its stack and team access) and its code to the delivery
file, through a pull request to the meta repo. Once merged:

```bash
git checkout develop && git pull
launchpad --client example add-repo example-api --apply
```

A new repo gets, in order: its stack's template (the foundation), the stack's constitution and prayog-skills at
its pin with the rendered content (the first commit), the evaluator's Environment, its branches, protection (once
the evaluator's secret is stored and the App reaches the repo), and its place on the board. A repo that already exists
gets the content through a pull request; protection follows once it merges (`launchpad apply --apply` again).
Set its status to `live` when it takes work.

## 4. Moving a pin

Raise `prayog.ref` (the programme's or one repo's) in the setup file through a pull request; once merged,
`launchpad status` shows what changes and `launchpad apply --apply` lands it: the content through a pull request
per repo — a file the pin owns and no longer writes (a retired workflow) is removed in it — then labels, event
policies, the evaluator's Environment, rulesets and the board.

The pull request is the pin's change request (`change_request` in its manifest), so the pin's check accepts it: a
`harness/{id}` branch, each repo's id its own, counted programme-wide by the pin's `prayog ids propose`. The
harness gate's decider and the guarded paths' teams approve it like any harness change. Run `apply` again before it
merges and it updates the same pull request; run it after the merge and protection follows.

## 5. Manual steps

Launchpad automates the non-negotiables. What only a person can do, the pin's manifest names (`manual_steps`),
and `add-repo`, `apply` and `status` print each one not done yet, as `manual: … — <fix>`:

- people in the decider teams — a team with no members is named (members are added by hand; a team launchpad
  created starts with the setup account, see [kickoff.md](kickoff.md)).

The skill links are committed with the content (relative symlinks into `prayog-skills`), so a developer's
`git clone` plus `git submodule update --init` has them — no launchpad. A plain `git pull` leaves `prayog-skills`
behind a pin move; launchpad brings its own clones up to date before it writes.

The evaluator's secret in each repo's Environment is a person's too; until it is there launchpad refuses that
repo's protection (`refused: evaluator: …`, see [kickoff.md](kickoff.md), section 5). A secret the token may not
read is named as one launchpad cannot check.

`status` counts a manual step not done, and a refusal, as drift. A planned repo build waits on (`waiting-on-setup` in the lanes)
needs `add-repo`.
