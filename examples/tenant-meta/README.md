# Example programme meta (smoke fixture)

The config of a fictional programme (`example`, org `example-org`): the five
YAML files a `<slug>-meta` repo holds in `config/`. CI loads each one;
`launchpad status --no-client --config-dir` reads it without a PAT
([contributing.md](../../docs/contributing.md#run-from-source)).

| File | Kind |
|---|---|
| `config/programme.yaml` | Programme |
| `config/governance-example-org.yaml` | GovernanceConfig |
| `config/harness-example-org.yaml` | HarnessConfig (rc pin, so `channel: pre-release`) |
| `config/scaffold-example-org.yaml` | ScaffoldConfig |
| `config/service-catalog-example-org.yaml` | ServiceCatalog |
| `.launchpad-version` | the launchpad version the programme installs |

To start a programme from it instead of `launchpad onboard interview`: copy
this folder, rename `*-example-org.yaml` to `*-<org>.yaml`, edit, and follow
[docs/bootstrap.md](../../docs/bootstrap.md). Every key:
[docs/SCHEMA.md](../../docs/SCHEMA.md).

Product folders (`docs/prd/`, …) are not here: `apply-harness` creates them
from the pinned contract. Secrets never live in meta; they stay in
`~/.config/launchpad/env.d/<slug>.env`.
