# Slice 4a (start, not wave-pass)

Model: Grok 4.6, the model active in the IDE. Parallel to prayog-skills slice 2.
Does not close slice 4. Pin, REVIEWERS, folders, stub deploy, and readiness remain.

| Criterion | Evidence | Result |
|---|---|---|
| v3 fixture contract is `sdd-delivery/v3` with 32 labels | `evidence/slice-04a/prove.log` | met |
| apply-gates can resolve v3 labels without v2 names | `evidence/slice-04a/pytest.log` 3 passed, exit=0 | met |
| Ruleset defaults record merge-commit-only, empty bypass, `@platform-engineer`, `mandate/gate-decision` | `launchpad/templates/github/ruleset-defaults.yaml` | met |
| Oracle fails if bypass is not empty | `evidence/slice-04a/negative-prove.log` `exit=1` | met |

Tickets touched, not done: #95 (defaults recorded, GitHub apply remaining), #97 (labels readable; scaffold remaining), #100 epic.

## Decision

Start accepted. Slice 4 is not passed.
