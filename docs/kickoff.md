# Kickoff: before the first repo

Run once when a programme starts, by its PM — or by an org owner on the programme's behalf. Only whoever sets
programmes up runs launchpad; developers, deciders and agents never need it (each works on GitHub as themselves:
an approval counts only from someone with write access who neither authored the change nor pushed last).

One GitHub org may hold many programmes. The token belongs to the org and is stored once; each programme is a
meta clone on this machine, with its one solution-design repo (the design lanes) and its service repos.

## 1. Install

```bash
pipx install "launchpad @ git+https://github.com/drivestream-lab/launchpad@<tag>"
```

## 2. The org's setup token — once per org

Create a PAT as the person who sets the org's programmes up (an owner, or whom the owner delegated to). Either:

- **classic** (*Settings → Developer settings → Personal access tokens → Tokens (classic)*): `repo`, `admin:org`,
  `workflow`, `project`; or
- **fine-grained** (*… → Fine-grained tokens → Generate new token*), set as below.

| Field | Set it to |
|---|---|
| Resource owner | the org (not your account). If the org is not listed, its owner has not allowed fine-grained tokens |
| Expiration | within the org's cap, if it sets one; `launchpad org add` again with the new token when it expires |
| Repository access | **All repositories** — the setup creates repos, and a token limited to selected repos cannot reach a new one |

Repository permissions:

| Permission | Access | What launchpad does with it |
|---|---|---|
| Administration | Read and write | creates repos (from a stack's template too), sets visibility, issues on and the default branch, rulesets, the repo's Actions event policies, gives teams access, sets the Actions workflow permissions; reads the Actions policy (`doctor`) |
| Contents | Read and write | reads branches and the integration branch's merges (ids in use), creates the change-request branch |
| Workflows | Read and write | that branch carries the pin's workflows: GitHub refuses a ref with workflow files without it |
| Pull requests | Read and write | opens the change request, finds an open one to reuse |
| Issues | Read and write | creates and updates labels, reads issues (the ids in use) |
| Metadata | Read-only | always on (GitHub requires it) |

Organization permissions:

| Permission | Access | What launchpad does with it |
|---|---|---|
| Members | Read and write | creates teams, reads their members and maintainers |
| Projects | Read and write | creates the board, its fields, links it to the repos |
| Administration | Read-only | reads the org's Actions policy for repos not created yet, and its workflow permissions (`doctor`) |
| Custom repository roles | Read-only | only when a ruleset's bypass actor is a custom repository role |

Leave every other permission at *No access*. If the org requires approval of fine-grained tokens, the token works
only once its owner approves it (*org Settings → Personal access tokens → Pending requests*); `org add` says so.
`org add` and `doctor` prove the reads; a missing write shows when `apply` first uses it, naming the call.

The token is for the GitHub API only. `git clone` and `git push` use your own git credential (a credential helper,
or SSH), which needs write access to the repos and, over HTTPS, the `workflow` scope.

```bash
launchpad org add example-org        # paste the PAT at the prompt (or pipe it in)
launchpad org add example-org --host git.example.com   # an org on a GitHub Enterprise Server or <name>.ghe.com
```

It is checked before it is stored in `~/.config/launchpad/env.d/example-org.env` (mode 600), with the org's host
when it is not github.com: the token is valid, the org's policies admit it, its login is a member of the org (an
owner, or noted), the org's plan (GitHub Free: rulesets need public repos), a classic token's scopes, a
fine-grained token's reads. Launchpad reads no other token — not `gh`, not an exported
`GITHUB_TOKEN`. Example file: [../examples/env.d/org.env.example](../examples/env.d/org.env.example).

## 3. Register the programme — once per programme

Once its meta clone holds the setup file ([bootstrap.md](bootstrap.md), Day 1):

```bash
launchpad register example --meta ~/Workspace/example/example-meta
launchpad --client example doctor
```

`clients.yaml` keeps the name and the meta clone ([../examples/clients.yaml.example](../examples/clients.yaml.example));
the org is the setup file's. `--client example` and `--meta <clone>` then use the same org token. `doctor` checks
the token again, then what the setup needs of each repo and team (below), the Actions policy against the
actions the repos' workflows use and the org's workflow permissions against the pins' (below), and names the org's other registered programmes and the teams they share: a
shared team's people decide for every programme that names it.

## 4. What the org shares, and stays a person's

| Thing | Who | Note |
|---|---|---|
| Team members | added by hand in GitHub | GitHub makes a team's creator its maintainer, so each team launchpad creates starts with the setup account: launchpad flags only a team with no members, it cannot tell a decider from the setup account |
| "Allow GitHub Actions to create and approve pull requests" | off; the org owner for the org | each pin declares it off for its repo (`workflow_permissions`) and `apply` holds it off there; `doctor` notes an org where it is on, `status` a repo |
| Team names | the setup files | the org's teams are shared by its programmes: prefix them with the programme unless they are meant to be shared |

Then stand the programme up: [bootstrap.md](bootstrap.md).

## Under an enterprise

When the org belongs to a GitHub enterprise, its admins set policies the setup must fit. Agree these with the
enterprise or org admin before the kickoff; launchpad names each one it meets.

| Policy | What to arrange | Where launchpad says so |
|---|---|---|
| SAML single sign-on | authorise the PAT for the org (the token's *Configure SSO*) | `org add`, `doctor`, any call: the authorise link |
| Classic tokens forbidden, a lifetime cap, approval of fine-grained tokens | a fine-grained PAT within the cap, approved by the org owner (*Pending requests*) | `org add`, `doctor` |
| An IP allow list | run launchpad from an allowed network, and allow the runners | `org add`, `doctor` |
| The PM is not an owner | a role (custom, or a team) that is admin of the repos and maintains the teams; the right to create repos and teams, or the owner creates them | `doctor`: each repo it is not admin of fails; repos and teams it cannot create are noted |
| The Actions policy | Actions on for the programme's repos; the actions its workflows use allowed | `doctor`: a blocked action fails, naming it |
| Enterprise-managed users | every decider is a managed user | not checked: the setup file names teams, not people |
| A host other than github.com | `org add --host` | `doctor` prints the host |

## On Windows

The skill links (`.harness/skills`, `.claude/skills`, `.agents/skills`) are committed symlinks. Git for Windows
checks them out as text files unless symlinks are on; `doctor` says which. Turn on Developer Mode, then
`git config --global core.symlinks true`, and clone again — or use WSL.
