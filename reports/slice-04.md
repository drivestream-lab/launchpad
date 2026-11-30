# Slice 4

Model: Grok 4.6, the model active in the IDE. Builder, verifier, and challenger
ran as named passes in the lead session on that model. No files were pushed.

| Criterion | Evidence | Result |
|---|---|---|
| Pin prayog-skills at `v3.0.0-rc.1` as a recorded decision (#96) | `decisions/pin-prayog-skills-v3.yaml`; `evidence/slice-04/prove.log` PASS pin decision | met |
| v3 fixture still 32 labels, no v2 names | `evidence/slice-04/prove.log` | met |
| REVIEWERS + generated CODEOWNERS, no catch-all blocking (#41, #97) | `tests/test_v3_scaffold.py`; `evidence/slice-04/pytest.log` | met |
| Artifact folders by role, mandate-verify@main on push, stub deploy record (#97) | same pytest; templates under `launchpad/templates/github/` | met |
| Readiness names each missing item, including a single label (#98) | `evidence/slice-04/pytest.log`; prove tempfile hide REVIEWERS | met |
| Governance optional role / tracker / profile (#101 walking-skeleton) | `tests/test_v3_scaffold.py` `test_governance_v3_fields`; v2 day-1 fixture still loads | met |
| Ruleset payload: merge-commit-only, empty bypass, mandate/github variants (#95) | `launchpad/v3/ruleset.py`; pytest `test_ruleset_payload_mandate_and_github` | met |
| Frozen v2 apply-harness workflow seed unchanged | `tests/test_v3_apply_harness.py`; 189 unit tests passed | met |
| Oracle fails if REVIEWERS template is missing | `evidence/slice-04/negative-prove.log` `missing REVIEWERS template` `exit=1` | met |

Tickets covered: #96 #97 #98 walking-skeleton; #95 defaults + payload (live GitHub apply held for KD); #101 schema fields (board live apply held).

## Decision

Pass. `scripts/prove.sh` exited 0. Hiding the REVIEWERS template fails the same command.
Live GitHub ruleset apply and programme-board creation are not this slice.
