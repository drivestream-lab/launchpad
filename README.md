# Launchpad

**YAML-driven forge factory and harness engineering kit for multi-tenant engineering programmes.**

Launchpad is not a "create GitHub repos" script.  It is a repeatable kit for running product delivery
where **specs are truth**, **agents have a pinned constitution**, and **factory automation enables
the configured environment** — gitflow, project board, constitution submodules,
and agent skills. The pinned Prayog contract defines delivery-stage semantics.

**v3 (this branch):** pin prayog-skills **`v3.0.0-rc.7`**. Kit tag
**`v0.5.40-rc.7`**. Walk: [docs/contract-v3.md](docs/contract-v3.md).
Came from v2: [docs/v2-to-v3.md](docs/v2-to-v3.md).

---

## Core commands

```
launchpad onboard interview          # Day 0  — org, workspace, pin, a team + members per decider → 5 YAML files
launchpad init-client --meta         # Day 1  — meta repo on GitHub (teams, gitflow, board)
launchpad apply-scaffold --meta      # Day 1  — scaffold from YAML (optional)
launchpad apply-harness  --meta      # Day 1  — pin constitution + seed skills (Cursor + Claude Code)
launchpad apply-gates    --meta      # Day 1  — create the contract labels; check each gate decider team
launchpad apply-rulesets --meta      # Day 1  — upsert sdd-governed rulesets per branch role
launchpad status         --meta      # Any    — verify harness is correct
```

All commands are **dry-run by default** — pass `--apply` to execute.
All commands require `--meta` or `--repo <name>` (no `--all` flag).
YAML is the single source of truth — no CLI arguments override config.

---

## Five YAML files

| File | Purpose |
|---|---|
| `config/programme.yaml` | Identity: name, org, meta_repo, forge provider |
| `config/governance-<org>.yaml` | GitHub: teams, repos, gitflow policy, project board |
| `config/harness-<org>.yaml` | Constitution (rules submodule) + agent skills per stack |
| `config/scaffold-<org>.yaml` | Cookiecutter template sources per repo |
| `config/service-catalog-<org>.yaml` | Service map (required; meta live + app examples) |

The interview writes all five on Day 0.  You edit them incrementally on Day N.

---

## Install

Pick the latest tag from [CHANGELOG.md](CHANGELOG.md) (or [GitHub Releases](https://github.com/drivestream-lab/launchpad/releases)):

```bash
pipx install "launchpad @ git+https://github.com/drivestream-lab/launchpad@<tag>"
launchpad --version   # should match <slug>-meta/.launchpad-version
```

---

## Greenfield walkthrough

### Day 0 — Local setup

```bash
launchpad onboard interview
```

4 questions.  Output:
```
  Programme name:   KOLA
  Programme slug:   kola
  GitHub org:       apex-common
  Workspace path:   ~/Workspace/kola
```

Writes:
```
~/Workspace/kola/kola-meta/config/
  programme.yaml          ← shared (no workspace path)
  governance-apex-common.yaml
  harness-apex-common.yaml
  scaffold-apex-common.yaml
  service-catalog-apex-common.yaml
~/.config/launchpad/clients.yaml     ← id: kola, path + workspace (local)
~/.config/launchpad/env.d/kola.env  ← PAT stub
```

Prints:
```
NEXT:
  1. Open ~/.config/launchpad/env.d/kola.env and set GITHUB_TOKEN
  2. chmod 600 ~/.config/launchpad/env.d/kola.env
  3. launchpad --client kola doctor
```

### Day 1 — Meta repo on GitHub

```bash
source ~/.config/launchpad/env.d/kola.env
launchpad init-client --meta --dry-run    # preview
launchpad init-client --meta --apply      # execute
```

Creates team, repo, gitflow, project board.  Idempotent — safe to re-run.

### Day 1 — Scaffold and harness (optional)

```bash
# Edit config/scaffold-apex-common.yaml: set meta.enabled: true
launchpad apply-scaffold --meta --apply

launchpad apply-harness --meta --apply
launchpad apply-gates --meta --apply
launchpad apply-rulesets --meta --apply
launchpad status --meta
```

### Day N — Add an app repo

```bash
# Edit governance-apex-common.yaml: add the repo
launchpad init-client --repo kola-platform-core --apply

# Edit scaffold-apex-common.yaml: add the repo
launchpad apply-scaffold --repo kola-platform-core --apply

launchpad apply-harness --repo kola-platform-core --apply
launchpad apply-gates --repo kola-platform-core --apply
launchpad apply-rulesets --repo kola-platform-core --apply
launchpad status --repo kola-platform-core
```

### Any time — Readiness check

```bash
launchpad status --meta
launchpad status --repo kola-platform-core
```

---

## Stacks

Stacks are declared in `governance-<org>.yaml` → `stack_profiles` (YAML SSOT).
The kit does not merge a built-in list. Each stack needs a matching harness profile;
scaffold is optional per repo in `scaffold-<org>.yaml`.

See [docs/stacks.md](docs/stacks.md) for example stack names and wiring.

---

## Scaffold is fully YAML-driven

Scaffolding is **optional per repo**. No block in `scaffold-<org>.yaml`, or
`enabled: false` → launchpad does not scaffold (brownfield path).

The kit does not own any template keys.  All `context:` fields are passed
free-form to cookiecutter.  Template owners evolve their `cookiecutter.json`
without any Launchpad changes.

```yaml
# scaffold-apex-common.yaml
repos:
  kola-platform-core:
    enabled: true
    template: gh:drivestream-lab/python-fastapi-foundation
    ref: v2.0.0
    context:
      project_name: kola-platform-core
      has_kafka: true          # template owner adds this param tomorrow
      has_postgres: true       # no Launchpad change needed
```

---

## Forge support

| Provider | Status |
|---|---|
| GitHub | Supported |
| GitLab | Planned — see [CHANGELOG.md](CHANGELOG.md) |

---

## Docs

See **[docs/README.md](docs/README.md)** for the full index. Quick links:

| Document | Purpose |
|---|---|
| [docs/contract-v3.md](docs/contract-v3.md) | sdd-delivery/v3 pin, rulesets, Cursor + Claude Code |
| [docs/v2-to-v3.md](docs/v2-to-v3.md) | Factory delta from v0.5.x |
| [docs/setup/pm-setup.md](docs/setup/pm-setup.md) | PM joining an existing programme |
| [docs/setup/engineer-setup.md](docs/setup/engineer-setup.md) | Engineer joining an existing programme |
| [docs/onboarding/tenant-meta.md](docs/onboarding/tenant-meta.md) | New tenant meta onboarding |
| [docs/scaffolding.md](docs/scaffolding.md) | Cookiecutter scaffold guide |
| [CHANGELOG.md](CHANGELOG.md) | Release notes and install tags |
| [docs/SCHEMA.md](docs/SCHEMA.md) | 5 YAML kinds reference |
| [playbook/](playbook/) | Delivery workflow, harness pins, RBAC |

---

## Contributing

Standard `fork → branch → PR` to `drivestream-lab/launchpad`.  
See [docs/contributing/kit-evolution.md](docs/contributing/kit-evolution.md) for the tenant feedback → kit PR process.

---

## License

MIT — see [LICENSE](LICENSE).
