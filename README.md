# Launchpad

**YAML-driven forge factory for programmes that deliver with prayog-skills.**

Launchpad stands up a programme on GitHub from five YAML files: teams, repos,
gitflow, the project board, rulesets and the generated policy checks. It pins
the prayog-skills delivery contract and skills into every repo, for Cursor and
Claude Code. The pinned contract owns the delivery rules; launchpad applies
them and checks that GitHub matches.

**v3 (this branch):** sets up any prayog-skills release whose contract is
**`sdd-delivery/v3`**; launchpad carries no prayog version of its own. The
onboarding interview offers the newest prayog release on the programme's
channel; an rc pin needs `channel: pre-release` in `harness-<org>.yaml`.
Launchpad releases on its own line, not paired with prayog-skills releases.

---

## Install

Pick a tag from [CHANGELOG.md](CHANGELOG.md) or
[GitHub Releases](https://github.com/drivestream-lab/launchpad/releases):

```bash
pipx install "launchpad @ git+https://github.com/drivestream-lab/launchpad@<tag>"
launchpad --version   # should match <slug>-meta/.launchpad-version
launchpad --help      # every command and flag
```

---

## The sequence

Day 0 `launchpad onboard interview`, then `doctor`. Day 1 the meta repo, Day N
each app repo: the commands and their order are in
[docs/bootstrap.md](docs/bootstrap.md#3-day-1--the-meta-repo). Every apply
command is a dry run until you pass `--apply`, takes `--meta` or
`--repo <name>`, and ends with a NEXT box naming the next command. YAML is the
single source of truth: no CLI argument overrides it.

---

## Five YAML files

| File | Holds |
|---|---|
| `.prayog/programme.yaml` | Identity: name, slug, org, meta repo, forge |
| `.prayog/governance-<org>.yaml` | Teams, repos, stacks, task gates, autonomy, agents, bypass, board |
| `.prayog/harness-<org>.yaml` | Contract pin, channel, decider teams, skills and constitution per stack |
| `.prayog/scaffold-<org>.yaml` | Cookiecutter template per repo (optional) |
| `.prayog/service-catalog-<org>.yaml` | Service map |

Every key: [docs/SCHEMA.md](docs/SCHEMA.md).

---

## Docs

| You | Read |
|---|---|
| Stand up a new programme | [docs/bootstrap.md](docs/bootstrap.md) |
| Join a programme (PM, engineer) | [docs/join.md](docs/join.md) |
| What a YAML key means | [docs/SCHEMA.md](docs/SCHEMA.md) |
| Hack on or release launchpad | [docs/contributing.md](docs/contributing.md) |
| Release notes | [CHANGELOG.md](CHANGELOG.md) |

GitHub is the supported forge; GitLab is refused with a clear error.

## License

MIT — see [LICENSE](LICENSE).
