# Mandate-sandbox v3 apply plan (#99)

Recorded this slice. KD runs Launchpad on the lab machine **after** candidate
tags exist: `prayog-skills v3.0.0-rc.1` and `launchpad v0.5.40-rc.1`.

Repos: `drivestream-lab/mandate-sandbox-meta` (role meta) and
`drivestream-lab/mandate-sandbox-svc` (role service).

Dry-run already passes `scripts/prove_sandbox.py` against the trees under
`repos/`. Live apply is not this slice.

Steps after tags (KD):

1. Pin both repos to `sdd-delivery/v3` at `v3.0.0-rc.1`.
2. Seed labels, REVIEWERS, CODEOWNERS, artifact folders, mandate-verify caller,
   stub deploy pipeline.
3. Apply the mandate-profile governed ruleset (merge-commit-only, empty bypass,
   `mandate/gate-decision`).
4. Remove v2 leftovers (`impact-map-lgtm`, `spec-lgtm`, `wave-accepted`).
5. Confirm Launchpad readiness (#98) on both repos before Mandate proofs.
