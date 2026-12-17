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

## What launchpad refuses

The old layout (`governance-*.yaml`, `harness-*.yaml`, `programme-*.yaml` beside it) — see
[migration-setup-file.md](migration-setup-file.md); an unknown key (delivery choices go in the delivery file);
a code host other than `github`; a team access naming an undeclared team; other than one meta repo.
