# The setup file

`<meta>/.prayog/setup-<org>.yaml` holds the programme's setup facts, and the repo list lives only here. It is the
one file launchpad reads. Delivery rules go in `delivery-<org>.yaml` and delivery knowledge in
`service-catalog-<org>.yaml`, both prayog formats launchpad hands to each repo's pin and never reads.

Example: [../examples/setup-example-org.yaml](../examples/setup-example-org.yaml).

| Key | Holds |
|---|---|
| `apiVersion`, `kind` | `launchpad/v1`, `Setup` |
| `org` | the GitHub org |
| `code_host`, `tracker` | `github` (the only one supported; `tracker` defaults to it) |
| `prayog` | the programme's default pin: `source` (git URL or path), `ref` (tag, branch or commit), `channel` (`pre-release` or `stable`, for `status`) |
| `branches` | `integration` and `release` branch names |
| `board` | `name`, and `number` once it exists |
| `teams` | the team slugs; members are added by hand in GitHub |
| `evaluator` | what posts the pin's required check: `credential` (`app`, the default, or `token`) and, for `app`, `app` (the slug of the programme's GitHub App). Required ([below](#the-evaluators-credential)) |
| `stacks.<name>` | `template` (owner/repo: a new repo's foundation), `constitution` (`repo`, `ref`, `path`: the stack's rules, mounted as a submodule), `ci_checks` (per branch role, the checks its CI posts) |
| `repos.<name>` | `role` (a repo role of the pin's contract, checked by its renderer; exactly one `meta`), `stack`, `visibility` (default `private`), `status`, `teams` (team → `pull`/`triage`/`push`/`maintain`/`admin`), `prayog` (this repo's pin; unset keys come from the default), `code_owners_extra` (CODEOWNERS lines of its own), `check_apps` (check → the App that posts it) |

## Status

| Status | launchpad |
|---|---|
| `planned` | renders it; `add-repo` creates it |
| `live` | applies it |
| `archived` | skips it; `archive-repo` archives it on GitHub |
| `external` | skips it: a dependency, never set up |

## Pins

Each repo's own pin is the authority for that repo: the content and forge state come from the manifest its pin
renders. Repos may run different pins of one `manifest_schema`; launchpad refuses a schema it does not apply and
a programme whose pins mix schemas. The board is the union of every pin's declaration.

## The evaluator's credential

Each repo's pin runs an evaluator that posts one required check. It reads every repo of the programme and posts
with a credential of its own, never the workflow's token. The pin **declares** what that credential needs; launchpad
**provisions** it; the team **chooses** it here:

- `credential: app` (the default) — a GitHub App the org owner creates and installs on the programme's repos
  ([kickoff.md](kickoff.md)). Each ruleset requires the check **from that App**, so no other identity can pass it.
- `credential: token` — a token (a machine user's). GitHub cannot pin a required check to a token: any workflow that
  may write statuses could post a check of that name. Choose it only where an App is not allowed.

What launchpad reads from each repo's manifest (prayog `docs/setup-interface.md`, `manifest_schema 2`):

| Manifest key | Holds | Launchpad |
|---|---|---|
| `evaluator.check` | the required check's name | refuses a manifest whose rulesets require it from another identity than the credential (an App: that App; a token: none) |
| `evaluator.credential.kind`, `.app` | the setup file's choice, as the pin rendered it | an App must exist, be installed on the org with at least `permissions`, and reach the repo (installed on all repos, or on this one) |
| `evaluator.credential.permissions` | what the evaluator needs (GitHub App permission names: read every programme repo's contents and pull requests, team membership, issues; write statuses) | compares the App installation's; named in a token's fix |
| `evaluator.credential.environment` | the Environment each repo keeps the credential in | creates it, deploying from the default branch only — a pull request's own workflow cannot use it |
| `evaluator.credential.app_id_variable` | (App) the Environment variable holding the App's id | writes the App's id |
| `evaluator.credential.secrets` | the Environment secrets the evaluator reads (the App's private key, or the token) | checks each is there; a person stores it (launchpad never writes a secret) |
| `owned` | the paths the pin's render owns (globs, `*` crosses `/`) | removes, in the content pull request, a tracked file matching one that the manifest no longer writes; refuses a manifest that writes a file no glob covers |

When an App or a secret is missing for a repo, `apply` and `add-repo` say `refused: evaluator: …` naming the repo
and the fix, leave its protection as it is (a required check nothing can post would lock the repo), and exit 1;
`status` shows the same line as drift. An App missing from the org, or short of a permission, refuses the whole run
before anything changes.

## What launchpad refuses

The old layout (`governance-*.yaml`, `harness-*.yaml`, `programme-*.yaml` beside it) — see
[migration-setup-file.md](migration-setup-file.md); an unknown key (delivery choices go in the delivery file);
a code host other than `github`; a team access naming an undeclared team; other than one meta repo; no
`evaluator`, an `app` credential without an App slug, or a `token` credential naming an App.
