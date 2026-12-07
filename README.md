# Launchpad

**YAML-driven forge factory for programmes that deliver with prayog-skills.**

Launchpad stands up a programme on GitHub from five YAML files: teams, repos,
gitflow, the project board, rulesets and the generated policy checks. It pins
the prayog-skills delivery contract and skills into every repo, for Cursor and
Claude Code. The pinned contract owns the delivery rules; launchpad applies
them and checks that GitHub matches.

**v3 (this branch):** pin prayog-skills **`v3.0.0-rc.7`**. Kit tag
**`v0.5.40-rc.7`**. An rc pin needs `channel: pre-release` in `harness-<org>.yaml`.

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

```text
Day 0   launchpad onboard interview                    # 5 YAML files, clients.yaml, PAT stub
        launchpad --client <id> doctor
Day 1   launchpad --client <id> init-client    --meta --apply
        launchpad --client <id> apply-harness  --meta --apply   # then land its pull request
        launchpad --client <id> apply-gates    --meta --apply
        launchpad --client <id> apply-rulesets --meta --apply
        launchpad --client <id> apply-forge-templates --meta --apply
        launchpad --client <id> status         --meta
Day N   the same commands with --repo <name> (apply-scaffold first, if you scaffold)
```

Every apply command is a dry run until you pass `--apply`, takes `--meta` or
`--repo <name>`, and ends with a NEXT box naming the next command. YAML is the
single source of truth: no CLI argument overrides it. Why the order matters:
[docs/bootstrap.md](docs/bootstrap.md).

---

## Five YAML files

| File | Holds |
|---|---|
| `config/programme.yaml` | Identity: name, slug, org, meta repo, forge |
| `config/governance-<org>.yaml` | Teams, repos, stacks, task gates, autonomy, agents, bypass, board |
| `config/harness-<org>.yaml` | Contract pin, channel, decider teams, skills and constitution per stack |
| `config/scaffold-<org>.yaml` | Cookiecutter template per repo (optional) |
| `config/service-catalog-<org>.yaml` | Service map |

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
