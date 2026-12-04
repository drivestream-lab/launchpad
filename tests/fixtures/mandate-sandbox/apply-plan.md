# Mandate-sandbox v3 apply plan (#99)

Recorded this slice. Live apply used `prayog-skills v3.0.0-rc.1` and
`launchpad v0.5.40-rc.1` (plus pin-name fix `e4c0781`). The kit pin is now
`v3.0.0-rc.6` / `v0.5.40-rc.6`. Mandate-sandbox is re-applied with rc.6 through launchpad.

Repos: `drivestream-lab/mandate-sandbox-meta` (role meta) and
`drivestream-lab/mandate-sandbox-svc` (role service). App id **5832609**
(mandate-test). Both repos are **public**.

Dry-run already passes `scripts/prove_sandbox.py` against the trees under
`repos/`.

Fixes before the run:

1. `status_check_apps.mandate/gate-decision` is **5832609**, not 4242.
2. Both repos `visibility: public`.
3. Delete leftover svc ruleset `mandate-gate-decision` (id 27788560) **before**
   harness PRs. Launchpad only upserts `sdd-governed`.
4. After `apply-gates`, **hand-delete** v2 GitHub labels. Launchpad never
   removes labels; readiness only reads `.launchpad/labels.yaml`.
   - meta: `impact-map-lgtm`, `spec-lgtm`, `spec-revised`, `spec-stale`,
     `wave-accepted`, `wave-revised`, `design-lgtm`
   - svc: `wave-accepted`, `preflight-lgtm`

Steps (dry-run each Launchpad command, then `--apply`):

1. Pin both repos to `sdd-delivery/v3` at the recorded tag (`v3.0.0-rc.6`).
2. `init-client` then `apply-harness` (pin, REVIEWERS, CODEOWNERS, folders).
   Commit on a branch in each clone, PR to `develop`, merge. Do not seed
   mandate-verify / deploy under the mandate profile.
3. `apply-gates`, then fix 4 by hand.
4. `apply-rulesets` last (`sdd-governed`, merge-commit only, 5832609).
5. Confirm Launchpad readiness (#98) on both repos before Mandate proofs.
