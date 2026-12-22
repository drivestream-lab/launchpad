# Contributing to launchpad

## Run from source

```bash
python3 -m venv .venv && .venv/bin/pip install -e . pytest
bin/launchpad --help
```

## Layout

| Path | Holds |
|---|---|
| `launchpad/setup_file.py` | the setup file: schema, refusals, the facts handed to the renderer |
| `launchpad/pins.py` | each repo's pin: fetched once per commit, its renderer run as a separate process, `manifest_schema` checks, channel versions |
| `launchpad/mount.py` | a manifest's content in a clone: files, folders, the pin as a submodule, skill links; owned files the pin no longer writes removed |
| `launchpad/github.py` | the GitHub adapter: one `sync_*` per resource, a plan without `apply` and the change with it |
| `launchpad/programme.py` | `apply`, `add-repo`, `archive-repo`, `status`; each repo's team access (the setup file's with the pin's) |
| `launchpad/kickoff.py` | the kickoff: what the org's token may do, what the setup needs of each repo and team, the Actions policy and workflow permissions |
| `launchpad/cli.py`, `clients.py`, `github_client.py` | the commands; the org tokens and the programme registry; the REST and GraphQL client, its host and the org-policy refusals |

Launchpad never imports prayog and never decides a rule: a change that needs a delivery rule belongs in
prayog-skills' renderer.

## Tests and guards

```bash
.venv/bin/python -m pytest -q tests
bash scripts/prove.sh
```

`tests/fixtures/prayog/` holds prayog's example setup facts, delivery files and golden manifests (vendored from
prayog-skills `tests/fixtures/setup/` and `docs/examples/`). The tests run a fake pin that returns them and a
fake GitHub whose branches are real bare repos; `test_the_real_renderer_gives_the_golden_manifests…` runs the
sibling prayog-skills checkout's own renderer when there is one. When prayog's render or example files change,
re-vendor them with `scripts/revendor.py [--prayog DIR]` (default: the sibling checkout): it copies the example
facts and delivery files, writes the goldens from that checkout's renderer on launchpad's facts, re-runs the
contract test and lists what changed. Commit the result as its own launchpad change.

## Releasing (maintainers)

Launchpad releases on its own line, whenever its setup code changes; it pins
no prayog-skills release, so a prayog release never needs a launchpad one. The
tie is the manifest: `SUPPORTED_MANIFEST_SCHEMAS` in `launchpad/pins.py`. Release with
[`scripts/release.py`](../scripts/release.py): every step is a dry run that
prints each action, `--apply` acts, and each run ends with a NEXT box.

```bash
scripts/release.py 0.5.42-rc.7 prepare --apply
#   release/v0.5.42-rc.7 from contract-v3: pyproject 0.5.42rc7 and __version__
#   (kept when already set); lists files still naming the old tag. Edit CHANGELOG, commit.
scripts/release.py 0.5.42-rc.7 pr --apply        # checks versions, README names the schemas, CHANGELOG; PR to contract-v3
# PR reviewed and merged with a merge commit
scripts/release.py 0.5.42-rc.7 tag --apply       # tags the verified merge commit
scripts/release.py 0.5.42-rc.7 notes --notes rn.md --apply   # template; fill it
scripts/release.py 0.5.42-rc.7 publish --notes rn.md --apply # --prerelease --latest=false
scripts/release.py 0.5.42-rc.7 verify            # pre-release, Latest and main untouched, clean install
```

Guards: an rc comes only from `contract-v3` and is never Latest; `main` is
never touched. A stable `N.N.N` is refused unless `--stable` is given; it then
runs from `main`. The script refuses an existing tag, a dirty tree, a PR merged
into another base or without a merge commit, versions that disagree with the
tag, a README or notes that do not name the supported schemas, and notes that
name a test programme (`tests/programme-terms.txt`,
`tests/release-notes-terms.txt`) or still say TODO. Tell programme operators the version
and any re-run commands.
