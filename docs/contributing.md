# Contributing to launchpad

One kit, many programmes. Programmes install a released tag and keep their own
config in `<slug>-meta`; a fix one programme finds reaches the others through
the next release, never through a fork.

## Run from source

```bash
pipx install -e .          # or ./bin/launchpad, which sets PYTHONPATH to the repo root
launchpad --version

# Read-only status against the example programme: no PAT, no clients.yaml
launchpad status --meta --no-client --config-dir examples/tenant-meta/config --workspace examples
```

Other commands need a client: register one in `clients.yaml` whose `path` is
a clone made from `examples/tenant-meta` ([join.md](join.md#2-register-the-programme)).

| Path | Holds |
|---|---|
| `launchpad/cli.py` | Entry point; its docstring is `launchpad --help` |
| `launchpad/commands/` | One module per command |
| `launchpad/schema/` | The five YAML kinds; governance keys are read from the contract lock |
| `launchpad/v3/` | Contract-driven pieces: pin, rulesets, policy checks and evaluator, CODEOWNERS, issue forms |
| `launchpad/contract/delivery-contract.lock.json` | The shipped lock, synced from the pinned prayog tag |
| `launchpad/templates/` | Files seeded into repos ([README](../launchpad/templates/README.md)) |
| `launchpad/onboarding/` | `onboard interview` |
| `decisions/` | The recorded prayog pin (`pin-prayog-skills-v3.yaml`) |
| `examples/tenant-meta/` | The example programme's config (smoke fixture) |

## Tests and guards

```bash
python -m pytest -q        # in a worktree: PYTHONPATH=<worktree> python -m pytest -q
bash scripts/prove.sh      # pin, lock sync, factory fixture, policy checks, forms, README names the pin
```

CI runs both, plus a schema load of the example config. Guards
that fail the suite:

- `tests/test_no_test_programme_names.py`: no internal test programme name
  (`tests/programme-terms.txt`) in any shipped file. Examples use `example`,
  `example-org`, `example-api`.
- `tests/test_friendly.py`: every command ends with a NEXT box naming the next
  command, every refusal names its fix, exit codes are honest.
- `scripts/sync_contract_lock.py --check`: the shipped lock matches the pin decision. The shipped lock carries only the keys launchpad reads (`launchpad/v3/contract.py` `KEYS`): re-sync at a pin bump, or when launchpad starts reading a new key — never for an upstream change to anything else. `tests/fixtures/prayog-skills/` is launchpad's own stand-in pin, never synced with prayog-skills.

## Kit or programme?

| Change | Goes to |
|---|---|
| CLI bug, a generic factory step or option, a documented GitHub limitation | this repo |
| Org, repos, teams, board, stacks, governance values | the programme's `config/*.yaml` |
| PRDs, specs, delivery content | the programme's repos |
| PAT, `clients.yaml` | `~/.config/launchpad/` on each machine, never committed |

File kit issues on `drivestream-lab/launchpad` with the command, the error and
what you expected, with org and repo names replaced by `example-org` /
`example-api`. Branch from `contract-v3` for v3 work, reproduce with the
example config or a unit test (never a programme's clone), and add tests for
new behaviour.

Before a public push, check by hand what tests cannot: no `.env` or real
token, no programme PRDs or planning, no private org or repo names, and harness
examples that reference public `drivestream-lab/*-rules` repos.

## Service mode (orchestrators)

An orchestrator that already holds synced clones and a programme token runs
`status` and `apply-harness` without `~/.config/launchpad`:

```bash
export GITHUB_TOKEN=…   # this process only, never on argv
launchpad status --no-client --repo example-api \
  --config-dir /srv/ws/example-meta/config --workspace /srv/ws [--format json]
launchpad apply-harness --no-client --repo example-api \
  --config-dir /srv/ws/example-meta/config --workspace /srv/ws --apply
```

`--no-client` skips `clients.yaml` and `env.d` and ignores `LAUNCHPAD_CLIENT`;
it needs `--config-dir`. `--format json` prints one JSON document on stdout
with the same checks and exit code. Do not commit from the service host.

## Releasing (maintainers)

Release prayog-skills first; a launchpad release pins that tag. Then
[`scripts/release.py`](../scripts/release.py): every step is a dry run that
prints each action, `--apply` acts, and each run ends with a NEXT box.

```bash
scripts/release.py 0.5.40-rc.8 prepare --prayog v3.0.0-rc.8 --apply
#   release/v0.5.40-rc.8 from contract-v3: pyproject 0.5.40rc8, __version__,
#   PIN_REF, both pin decisions, contract lock synced from the prayog tag;
#   lists files still naming the old tags. Edit README + CHANGELOG, commit.
scripts/release.py 0.5.40-rc.8 pr --apply        # checks versions, pin, lock, README, CHANGELOG; PR to contract-v3
# PR reviewed and merged with a merge commit
scripts/release.py 0.5.40-rc.8 tag --apply       # tags the verified merge commit
scripts/release.py 0.5.40-rc.8 notes --notes rn.md --prayog v3.0.0-rc.8 --apply   # template; fill it
scripts/release.py 0.5.40-rc.8 publish --notes rn.md --apply # --prerelease --latest=false
scripts/release.py 0.5.40-rc.8 verify            # pre-release, Latest and main untouched, clean install
```

Guards: an rc comes only from `contract-v3` and is never Latest; `main` is
never touched. A stable `N.N.N` is refused unless `--stable` is given; it then
runs from `main` and must pin a stable prayog tag. The script refuses an
existing tag, a dirty tree, a PR merged into another base or without a merge
commit, versions that disagree with the tag, a pin whose prayog tag does not
exist, a lock not synced from it, and notes that name a test programme
(`tests/programme-terms.txt`, `tests/release-notes-terms.txt`) or still say
TODO. Also bump `examples/tenant-meta/.launchpad-version` and the example
harness pin. Tell programme operators the version and any re-run commands.
