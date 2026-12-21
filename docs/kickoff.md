# Kickoff: before the first repo

Run once when a programme starts, by its PM — or by an org owner on the programme's behalf. Only whoever sets
programmes up runs launchpad; developers, deciders and agents never need it (each works on GitHub as themselves:
the pin's check counts an Approve only from a decider who did not author the change).

One GitHub org may hold many programmes. The token belongs to the org and is stored once; each programme is a
meta clone on this machine.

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
| Administration | Read and write | creates repos (from a stack's template too), sets visibility and the default branch, rulesets, the repo's Actions event policies, gives teams access; reads the Actions policy (`doctor`) |
| Environments | Read and write | creates the evaluator's Environment, limits it to the default branch, stores the App's id in it |
| Contents | Read and write | reads branches and the integration branch's merges (ids in use), creates the change-request branch |
| Workflows | Read and write | that branch carries the pin's workflows: GitHub refuses a ref with workflow files without it |
| Pull requests | Read and write | opens the change request, finds an open one to reuse |
| Issues | Read and write | creates and updates labels, reads issues (the ids in use) |
| Secrets | Read-only | checks the evaluator's secret is in each repo's Environment (a person stores it: launchpad never writes a secret) |
| Metadata | Read-only | always on (GitHub requires it) |

Organization permissions:

| Permission | Access | What launchpad does with it |
|---|---|---|
| Members | Read and write | creates teams, reads their members and maintainers |
| Projects | Read and write | creates the board, its fields, links it to the repos |
| Administration | Read-only | reads the org's Actions policy for repos not created yet (`doctor`), and the evaluator App's installation |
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
the token again, then the evaluator's App (section 5), what the setup needs of each repo and team (below) and the
Actions policy against the
actions the repos' workflows use, and names the org's other registered programmes and the teams they share: a
shared team's people decide for every programme that names it.

## 4. What the org shares, and stays a person's

| Thing | Who | Note |
|---|---|---|
| Team members | added by hand in GitHub | GitHub makes a team's creator its maintainer, so each team launchpad creates starts with the setup account: launchpad flags only a team with no members, it cannot tell a decider from the setup account |
| The evaluator's credential | the org owner (the App), the PM (the secret) | see below |
| Team names | the setup files | the org's teams are shared by its programmes: prefix them with the programme unless they are meant to be shared |

## 5. The evaluator's credential — once per programme

Each repo's pin posts one required check from an evaluator that reads every repo of the programme. It posts with a
credential of its own, kept in a GitHub Environment that deploys from the default branch only, so a pull request's
own workflow can neither use it nor post the check. The pin declares what it needs (`launchpad status` and
`doctor` name it); the setup file says which kind ([setup-file.md](setup-file.md#the-evaluators-credential)).

**A GitHub App (the default).** The org owner, once per programme:

1. Creates a GitHub App owned by the org (*org Settings → Developer settings → GitHub Apps → New*): no webhook;
   the permissions the pin declares — today Repository *Contents*, *Pull requests*, *Issues*: read; *Commit
   statuses*: write; Organization *Members*: read.
2. Generates its private key, and installs it on the programme's repos (all of them, or each as it is added).
3. Names it in the setup file: `evaluator: {credential: app, app: <its slug>}`.

Each ruleset then requires the check from that App. A changed permission must be accepted on the installation;
`doctor` and `apply` refuse an App that is missing, not installed, or short of a permission.

**A token.** `evaluator: {credential: token}` — a token of a machine user with the same reads on every programme
repo and statuses write. GitHub cannot pin a required check to a token, so any workflow allowed to write statuses
could post one of that name: choose it only where the org allows no App.

**The secret, per repo.** `add-repo` and `apply` create each repo's Environment (with the App's id), then refuse
its protection until the secret is in it, naming the repo and the command:

```bash
gh secret set <secret> --env <environment> --repo <org>/<repo> < app-private-key.pem   # or the token
```

The names are the pin's (`status` prints them). Then run `apply --apply` again: protection follows.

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
