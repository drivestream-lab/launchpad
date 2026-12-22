# Launchpad

**Sets up a programme that delivers with prayog-skills, and applies what each repo's pinned prayog declares.**

Launchpad creates the repos, teams and board, and mounts prayog-skills into every repo. It never interprets a
delivery rule: each repo's own prayog pin renders that repo's manifest (`prayog render-setup`, run as a separate
process), and launchpad applies it as given — the workflow of its one required check, CODEOWNERS, issue forms,
labels, the teams' access, protected branches with their review settings and required checks, the Actions event
policies and workflow permissions, and the board. A file the pin owns and no longer writes is removed.

Launchpad releases on its own line; it applies any prayog-skills release whose manifest is **`manifest_schema 2`**.

## Install

```bash
pipx install "launchpad @ git+https://github.com/drivestream-lab/launchpad@<tag>"
launchpad --help
```

## The commands

| Command | Does |
|---|---|
| `launchpad add-repo NAME` | a repo of the setup file: its stack's template, the constitution and prayog as its first commit, branches, protection, then the board (an existing repo: through a pull request) |
| `launchpad apply [--repo X]` | every managed repo's manifest from its own pin: the content through a pull request, then the forge state |
| `launchpad status [--repo X]` | the manifests against live: drift, a manual step not done, a pin whose version is behind its channel, mixed versions, delivery keys a pin does not apply |
| `launchpad archive-repo NAME` | archives a repo the setup file marks `archived` |
| `launchpad org add ORG [--host H]` | the kickoff: stores the org's setup token (a PAT), and its GitHub host if not github.com, once it is checked |
| `launchpad register NAME --meta M` | the kickoff: names the programme whose meta clone is `M` |
| `launchpad doctor` | the org's token, what the setup needs of each repo and team, the Actions policy, the org's other programmes |
| `launchpad clients` | the programmes on this machine, each with its org |

Only whoever sets programmes up runs launchpad, with the org's token (`~/.config/launchpad/env.d/<org>.env`).
`apply`, `add-repo` and `archive-repo` print the plan until you pass `--apply`. `apply` runs only from the meta
clone's integration branch: what is applied is what was merged.

## The files

| File | Owner | Holds |
|---|---|---|
| `<meta>/.prayog/setup-<org>.yaml` | launchpad | the setup facts: org, repos, stacks, teams, branches, board, prayog pins ([docs/setup-file.md](docs/setup-file.md)) |
| `<meta>/.prayog/delivery-<org>.yaml` | prayog | the delivery rules |
| `<meta>/.prayog/service-catalog-<org>.yaml` | prayog | delivery knowledge per repo |

## Docs

| You | Read |
|---|---|
| Stand up a new programme, add a repo | [docs/bootstrap.md](docs/bootstrap.md) |
| Kick a programme off: the org's token, the programme on this machine | [docs/kickoff.md](docs/kickoff.md) |
| What a setup key means | [docs/setup-file.md](docs/setup-file.md) |
| Moving from the governance and harness files | [docs/migration-setup-file.md](docs/migration-setup-file.md) |
| Hack on or release launchpad | [docs/contributing.md](docs/contributing.md) |
| Release notes | [CHANGELOG.md](CHANGELOG.md) |

GitHub is the only supported code host and tracker.

## License

MIT — see [LICENSE](LICENSE).
