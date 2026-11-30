# v3live live-verify (2026-11-30)

Throwaway GitHub programme. Segregated branches `contract-v3` only. No tags.
Torn down after this pack was copied to `launchpad/evidence/live-verify/`.

## What passed

- Pushed `contract-v3` (no `main`, no tags):
  - prayog-skills `5a45733`
  - launchpad `23ce3f1`
- Dummy programme `v3live` (`v3live-meta`, `v3live-svc`, team `v3live-owners`, board #6).
- GitHub Free: private rulesets 403. Repos made **public** (approved) then ruleset applied.
- Ruleset `v3live-governed` active on `main`+`develop`, empty bypass, 1 approval, code owners, no force-push, no deletion.
- Direct push to `develop` rejected (`GH013` / Changes must be made through a pull request).
- `apply-harness` + `apply-gates` from local launchpad `contract-v3`.
- Seed PRs merged as merge-commits after `0xbeefdead` approval:
  - https://github.com/drivestream-lab/v3live-meta/pull/1
  - https://github.com/drivestream-lab/v3live-svc/pull/1
- Submodule `prayog-skills` at `5a45733` (`contract-v3` tip). Delivery contract `sdd-delivery/v3`.
- No v2 labels (`impact-map-lgtm`, `spec-lgtm`, `wave-accepted`).
- `write-outline` produced `docs/outline/INIT-LIVE-001.md` with stamp `skill: write-outline`, `contract-version: 3`.
  - https://github.com/drivestream-lab/v3live-meta/pull/2

## Findings (do not paper over)

1. **Pin file vs submodule.** `_seed_v3_governed` writes `.harness-pin.yaml` `ref: v3.0.0-rc.1` even though harness YAML and the git submodule are `contract-v3`. Tag does not exist.
2. **v3 skills are not materialized.** `profiles/meta-pm.yaml` still lists v2 `requirements_skills`. Runtime links are `prd-think` etc. `write-outline` lives at `prayog-skills/skills/write-outline/` in the submodule, not under `.agents/skills/`.
3. **Factory CODEOWNERS teams do not exist** in drivestream-lab (`@product-manager`, `@tech-lead`, `@platform-engineer`). Outline PR still merged; GitHub did not block on unknown code owners.
4. **Labels are profile-scoped**, not 32 on every repo. Meta got `prd/*`; svc got `spec/*` `wave/*` `release/*` `rollout/*`. Combined they cover the contract. GitHub default labels (`bug`, `enhancement`, …) remain.
5. **Classic branch protection 403** on private repos (GitHub Free). Rulesets worked only after making dummy repos public.
6. **Ruleset `allowed_merge_methods` still listed squash/rebase** even though repo settings were merge-commit-only.
7. `launchpad status` kit line reports `v0.5.39` (VERSION in this checkout). Board and forge-templates show gaps; forge templates were out of walking-skeleton scope.

## Not done (by design)

- Formal release / tags
- Merge `contract-v3` → `main`
- Mandate App / `mandate/gate-decision`
- Full initiative graph after outline
