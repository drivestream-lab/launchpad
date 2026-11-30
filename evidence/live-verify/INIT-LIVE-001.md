---
contract-version: 3
skill: write-outline
skill-version: 3.0.0-rc.1
profile: github
kind: initiative
repo: v3live-meta
role: product-manager
model: cursor-grok-4.6
---

# INIT-LIVE-001

Throwaway initiative used only to live-verify that a pinned v3 `write-outline`
skill can produce a contract-path outline on a governed dummy meta repo.

## job

A programme using `sdd-delivery/v3` must be able to start work from a repo
file at `docs/outline/{id}.md`, not from a chat transcript. Without that
file, later skills have no contract input.

## problem

Walking-skeleton verification lived only in fixtures and `prove.sh`. We did
not yet prove that Launchpad can pin `prayog-skills@contract-v3` onto a real
GitHub programme and that `write-outline` can write the outline standard
there under a github-profile ruleset.

## actors

- Live-verify operator (`nikd10x`) runs Launchpad and opens the outline PR.
- Second org member (`0xbeefdead`) supplies the required github-profile review.
- `v3live-owners` holds repo access for the dummy programme.

## users

The same two humans, acting as a disposable stand-in for a product-manager
and a reviewer on a new Mandate-governed programme.

## outcome

`docs/outline/INIT-LIVE-001.md` exists on `v3live-meta` `develop`, with this
stamp (`skill: write-outline`, `contract-version: 3`) and every required
section. Dummy GitHub objects are deleted after evidence is stored.

## success-measure

- Outline path is exactly `docs/outline/INIT-LIVE-001.md`.
- Stamp includes `skill: write-outline` and `contract-version: 3`.
- Sections `job`, `problem`, `actors`, `users`, `outcome`, `success-measure`,
  `non-goals`, and `out-of-scope` are all present.
- Change lands through the `v3live-governed` ruleset (PR + one approval +
  merge-commit), not a direct push to `develop`.

## non-goals

- Not a real product initiative.
- Not a formal release or tag (`v3.0.0-rc.1` / `v0.5.40-rc.1` stay uncut).
- Not a merge of `contract-v3` into `main` on prayog-skills or launchpad.

## out-of-scope

- Mandate App / `mandate/gate-decision`.
- Full initiative graph after outline (PRD, spec, waves).
- Frozen programmes (autrio10x, mandate-sandbox).
- Eight non-initiative work kinds.
