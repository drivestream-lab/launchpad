# Kickoff: before the first repo

Run once when a programme starts, by its PM — or by an org owner on the programme's behalf. Only whoever sets
programmes up runs launchpad; developers, deciders and agents never need it (each works on GitHub as themselves:
the policy checks count an approval only from a decider who did not author the change).

One GitHub org may hold many programmes. The token belongs to the org and is stored once; each programme is a
meta clone on this machine.

## 1. Install

```bash
pipx install "launchpad @ git+https://github.com/drivestream-lab/launchpad@<tag>"
```

## 2. The org's setup token — once per org

Create a PAT as the person who sets the org's programmes up (an owner, or whom the owner delegated to):

- **fine-grained**, resource owner the org, all repositories: Administration, Contents, Workflows, Pull requests,
  Issues, Secrets (write) on repositories; Members, Secrets, Projects (write) on the org; or
- **classic**: `repo`, `admin:org`, `workflow`, `project`.

```bash
launchpad org add example-org        # paste the PAT at the prompt (or pipe it in)
```

It is checked before it is stored in `~/.config/launchpad/env.d/example-org.env` (mode 600): the token is valid,
its login is a member of the org (an owner, or noted), the org's plan (GitHub Free: rulesets need public repos), a
classic token's scopes, a fine-grained token's reads. Launchpad reads no other token — not `gh`, not an exported
`GITHUB_TOKEN`. Example file: [../examples/env.d/org.env.example](../examples/env.d/org.env.example).

## 3. Register the programme — once per programme

Once its meta clone holds the setup file ([bootstrap.md](bootstrap.md), Day 1):

```bash
launchpad register example --meta ~/Workspace/example/example-meta
launchpad --client example doctor
```

`clients.yaml` keeps the name and the meta clone ([../examples/clients.yaml.example](../examples/clients.yaml.example));
the org is the setup file's. `--client example` and `--meta <clone>` then use the same org token. `doctor` checks
the token again and names the org's other registered programmes and the teams they share: a shared team's people
decide for every programme that names it.

## 4. What the org shares, and stays a person's

| Thing | Who | Note |
|---|---|---|
| Team members | added by hand in GitHub | GitHub makes a team's creator its maintainer, so each team launchpad creates starts with the setup account: launchpad flags only a team with no members, it cannot tell a decider from the setup account |
| The policy checks' org secret (its name is the pin's) | the PM or owner | a token that reads the org's teams (`read:org`) — a dedicated one, not the setup token; visible to every repo of the programme. `status` names a repo that cannot see it |
| Team names | the setup files | the org's teams are shared by its programmes: prefix them with the programme unless they are meant to be shared |

Then stand the programme up: [bootstrap.md](bootstrap.md).

## On Windows

The skill links (`.harness/skills`, `.claude/skills`, `.agents/skills`) are committed symlinks. Git for Windows
checks them out as text files unless symlinks are on; `doctor` says which. Turn on Developer Mode, then
`git config --global core.symlinks true`, and clone again — or use WSL.
