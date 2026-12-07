"""Community skill pins are checked against prayog-skills' registry before anything changes (#144)."""

from __future__ import annotations

import pytest

from launchpad.harness.community_skills import check_community_pins
from launchpad.schema.harness import HarnessProfile


FIX_WORDS = ("launchpad ", "set ", "run ")


def _has_fix(msg: str) -> bool:  # the test_friendly rule: a refusal names its fix after " — "
    return " — " in msg and any(w in msg.split(" — ", 1)[1] for w in FIX_WORDS)

REVIEWED = "1" * 40
MOVED = "2" * 40
CORE = [("acme/prayog-skills", "v3.0.0-rc.8")]
HARNESS = "config/harness-acme.yaml"
REGISTRY = f"""
schema_version: 1
skills:
  - name: test-driven-development
    mode: vendor
    upstream:
      repo: upstream-org/superpowers
      tag: v7.0.2
      commit: {REVIEWED}
    files:
      SKILL.md: skills/test-driven-development/SKILL.md
    status: active
  - name: old-skill
    upstream:
      repo: upstream-org/superpowers
      tag: v7.0.2
      commit: {REVIEWED}
    files:
      SKILL.md: skills/old-skill/SKILL.md
    status: deprecated
"""


def _profile(*entries: dict) -> HarnessProfile:
    return HarnessProfile("python-backend", {
        "skills": [{"repo": "prayog-skills", "org": "acme", "ref": "v3.0.0-rc.8"}],
        "community_skills": list(entries),
    })


def _check(profile, registry=REGISTRY, tag_at=REVIEWED):
    return check_community_pins(profile, CORE, registry, harness_file=HARNESS, resolve=lambda url, ref: tag_at)


def test_a_reviewed_tag_pins_the_reviewed_commit():
    pins, refusals = _check(_profile({"source": "upstream-org/superpowers", "ref": "v7.0.2",
                                      "skill": "test-driven-development"}))
    assert refusals == [] and pins == [REVIEWED]


def test_a_moved_tag_is_refused_naming_the_reviewed_commit_and_the_curated_copy():
    _, refusals = _check(_profile({"source": "upstream-org/superpowers", "ref": "v7.0.2",
                                   "skill": "test-driven-development"}), tag_at=MOVED)
    assert len(refusals) == 1
    msg = refusals[0]
    assert "moved" in msg and f"set ref: {REVIEWED}" in msg and HARNESS in msg
    assert "source: acme/prayog-skills, ref: v3.0.0-rc.8, skill: test-driven-development" in msg
    assert _has_fix(msg)


def test_a_vanished_tag_is_refused():
    _, refusals = _check(_profile({"source": "upstream-org/superpowers", "ref": "v7.0.2",
                                   "skill": "test-driven-development"}), tag_at="")
    assert "not on upstream-org/superpowers any more" in refusals[0] and _has_fix(refusals[0])


@pytest.mark.parametrize("entry", [
    {"source": "upstream-org/superpowers", "ref": "v7.0.3", "skill": "test-driven-development"},  # other tag
    {"source": "upstream-org/superpowers", "ref": "main", "skill": "test-driven-development"},  # a branch
    {"source": "upstream-org/superpowers", "ref": "v7.0.2", "skill": "brainstorming"},  # skill not reviewed
    {"source": "upstream-org/superpowers", "ref": "v7.0.2", "skill": "old-skill"},  # deprecated entry
    {"source": "someone/else", "ref": "v1.0.0", "skill": "prd"},  # repo not reviewed
])
def test_an_unreviewed_tag_or_branch_is_refused_asking_for_a_commit(entry):
    _, refusals = _check(_profile(entry))
    assert len(refusals) == 1
    assert "full 40-char commit sha" in refusals[0] and _has_fix(refusals[0])


def test_a_full_commit_is_pinned_as_given_without_a_registry():
    sha = "abcdef0123456789abcdef0123456789abcdef01"
    pins, refusals = _check(_profile({"source": "someone/else", "ref": sha, "skill": "prd"}), registry=None)
    assert refusals == [] and pins == [sha]


def test_an_unreadable_registry_refuses_a_tag():
    _, refusals = _check(_profile({"source": "upstream-org/superpowers", "ref": "v7.0.2",
                                   "skill": "test-driven-development"}), registry=None)
    assert "could not be read" in refusals[0] and _has_fix(refusals[0])


def test_the_curated_copy_rides_on_the_core_pin():
    pins, refusals = _check(_profile({"source": "acme/prayog-skills", "ref": "v3.0.0-rc.8",
                                      "skill": "test-driven-development"}))
    assert refusals == [] and pins == ["v3.0.0-rc.8"]


def test_the_curated_copy_at_another_release_is_refused():
    _, refusals = _check(_profile({"source": "acme/prayog-skills", "ref": "v3.0.0-rc.7",
                                   "skill": "test-driven-development"}))
    assert "set ref: v3.0.0-rc.8" in refusals[0] and _has_fix(refusals[0])


def test_the_curated_copy_must_be_listed_in_the_registry():
    _, refusals = _check(_profile({"source": "acme/prayog-skills", "ref": "v3.0.0-rc.8", "skill": "old-skill"}))
    assert "not an active curated skill" in refusals[0] and _has_fix(refusals[0])
