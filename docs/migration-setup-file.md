# From the governance and harness files to the setup file

Launchpad reads only `.prayog/setup-<org>.yaml`. A meta repo that still holds `governance-<org>.yaml`,
`harness-<org>.yaml` or `programme-*.yaml` is refused until they are gone.

| Old | Goes to |
|---|---|
| `programme.yaml`: org, meta repo | `setup-<org>.yaml`: `org`, the repo with `role: meta` |
| governance `repos`, `teams`, `board`, `branches` | `setup-<org>.yaml`: `repos` (role, stack, visibility, team access), `teams`, `board`, `branches` |
| governance `code_owners_extra`, `check_apps` | `setup-<org>.yaml`: under each repo |
| governance task gates, autonomy, agents, bypass, deciders, repo codes | `delivery-<org>.yaml` (prayog `docs/delivery-file.md`) |
| harness contract pin and channel | `setup-<org>.yaml`: `prayog` (and a repo's own `prayog`) |
| harness skills per stack | `delivery-<org>.yaml`: `stacks.<name>.skills` |
| harness constitution per stack | `setup-<org>.yaml`: `stacks.<name>.constitution` |
| `scaffold-<org>.yaml` template per repo | `setup-<org>.yaml`: `stacks.<name>.template` |
| `service-catalog-<org>.yaml` | unchanged: prayog's format |
| team members | added by hand in GitHub; no file lists them |

Then, from the meta clone's integration branch: `launchpad status`, `launchpad apply`, and `launchpad apply
--apply`. Merge the pull requests it opens and run `launchpad apply --apply` again: protection follows the merge.
