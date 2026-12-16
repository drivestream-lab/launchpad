# Join a programme

Set up a machine for a programme that already exists on GitHub. Standing up a
new one is [bootstrap.md](bootstrap.md).

| | PM (meta repo) | Engineer (app repo) |
|---|---|---|
| Factory PAT in `env.d` | yes, if you run `init-client` or other GitHub-writing commands | no |
| `clients.yaml` entry | yes | yes |
| Meta clone | yes, you commit to it | yes, read-only: launchpad reads its `.prayog/` |
| App clone | optional | yes, your home repo |
| `apply-harness` | `--meta` | `--repo <name>` |

## 1. Install

```bash
pipx install "launchpad @ git+https://github.com/drivestream-lab/launchpad@<tag>"
launchpad --version
```

Use the tag in `<slug>-meta/.launchpad-version`. Upgrade with
`pipx install --force …` at the new tag.

## 2. Register the programme

```yaml
# ~/.config/launchpad/clients.yaml
clients:
  - id: example                              # = programme_slug in programme.yaml
    path: ~/Workspace/example/example-meta   # the meta clone
    workspace: ~/Workspace/example           # parent of the repo clones (default: parent of path)
    forge: github
```

With `--client <id>` (or `export LAUNCHPAD_CLIENT=<id>`) launchpad finds the
config and the sibling clones from here, whatever directory you are in. With
one client, or a `default:` entry, `--client` can be left out.

PMs who run GitHub-writing commands add their own PAT (scopes:
[bootstrap.md](bootstrap.md#1-before-you-start)); never share or commit it:

```bash
mkdir -p ~/.config/launchpad/env.d
printf 'GITHUB_TOKEN=github_pat_…\n' > ~/.config/launchpad/env.d/example.env
chmod 600 ~/.config/launchpad/env.d/example.env
launchpad --client example doctor
```

That file wins over a `GITHUB_TOKEN` in your shell. Use `gh auth login` for
day-to-day clone, push and pull requests; launchpad does not read it.

## 3. Clone and materialize the skills

```bash
gh repo clone example-org/example-meta ~/Workspace/example/example-meta
gh repo clone example-org/example-api  ~/Workspace/example/example-api   # engineers
cd ~/Workspace/example/<repo> && git checkout develop && git submodule update --init --recursive

launchpad --client example apply-harness --repo example-api --apply   # PM: --meta
launchpad --client example status        --repo example-api
```

The skill folders are gitignored, so run `apply-harness` after every fresh
clone and after every pin bump. It changes nothing to commit unless the pin,
`AGENTS.md` or a submodule moved; then its NEXT names the branch and the pull
request. Run `apply-forge-templates` only if `status` says the issue forms or
pull request template are missing or stale.

### Code access (many repos)

The solution lane (`/map-impact`) reads every repo's code. Clone them all beside
the meta repo, shallow and read-only on the integration branch:

```bash
launchpad workspace sync            # dry run: what is cloned, fetched, and readable by your token
launchpad workspace sync --apply    # clone the missing repos, fetch the rest, write the MCP config
```

A programme with a code-graph MCP declares it in governance (`code_access.mcp`);
`workspace sync --apply` writes it to the meta repo's `.cursor/mcp.json` and
`.mcp.json`. A runtime-global plugin (Cursor's Figma plugin) is outside
launchpad's reach: the skills check it themselves.

Credentials the skills' independent checks use (a Figma token for design
evidence, a code-search token) belong outside anything an agent session reads:
an OS keychain or a separate user, not a file in your home directory. An agent
that can read the checker's key can make the "independent" check agree with it.

## 4. Work

Open the **repo root** in your runtime:

| Runtime | Skills at | Invoke |
|---|---|---|
| Cursor, PI, OpenCode | `.agents/skills/<name>/` (or `.cursor/skills/` when the harness profile lists it in `skill_runtimes`) | `/<name>` |
| Claude Code | `.claude/skills/<name>/` | `/<name>` |

What to run, who signs and where artifacts go: prayog
[`docs/guide.md`](https://github.com/drivestream-lab/prayog-skills/blob/contract-v3/docs/guide.md).
Each skill ends with a `Next:` line. Engineers bind the board once with
`launchpad --client example board-bind` (and `gh auth refresh -s project`)
before `/sync-board`.

**Pin bump.** When the harness YAML in meta changes: `git pull` in meta, then
`git pull && git submodule update --init --recursive` in your repo, then
`apply-harness` and `status` again.

**Commit** PRDs, specs, `.prayog/` changes, `.harness-pin.yaml`, `AGENTS.md` and
submodule gitlinks through pull requests. **Never commit** `~/.config/launchpad/`,
`.harness/skills/` or the runtime skill links.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `no client active` | add the programme to `clients.yaml`, or pass `--client <id>` |
| `config_dir not resolved` | the meta `path` in `clients.yaml` must exist on disk |
| `GITHUB_TOKEN not set` | fill `env.d/<id>.env` (PM), or run a command that needs no token |
| Skills missing, or `status` shows the skill path ✗ | `apply-harness` for that repo |
| Version mismatch | install the tag in `.launchpad-version` |

Every other refusal names its fix and its NEXT command.
