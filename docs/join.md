# Run launchpad for a programme

Launchpad is run by whoever sets the programme up (an admin or the PM); engineers and agents never need it —
they clone the repos, and prayog-skills is already mounted in each.

## 1. Install

```bash
pipx install "launchpad @ git+https://github.com/drivestream-lab/launchpad@<tag>"
```

## 2. Register the programme

```yaml
# ~/.config/launchpad/clients.yaml
default: example
clients:
  - id: example
    path: ~/Workspace/example/example-meta   # the meta clone; the other repos are cloned beside it
```

Put the token in `~/.config/launchpad/env.d/example.env` (`chmod 600`; see
[../examples/env.d/client.env.example](../examples/env.d/client.env.example)). It wins over a `GITHUB_TOKEN` in
your shell. Then:

```bash
launchpad --client example doctor
launchpad --client example status
```

`--meta <path>` names a meta clone without a registry entry.

## 3. After a clone

Skill links (`.harness/skills`, `.claude/skills`, `.agents/skills`) are git-ignored; `launchpad apply --apply`
re-creates them in the clones beside the meta clone.
