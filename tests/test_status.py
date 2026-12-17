"""status (#207): the manifests against live — drift, a pin behind its channel, mixed versions, a delivery key a
repo's pin does not apply — and the real prayog renderer giving its golden manifests from launchpad's facts."""
from __future__ import annotations

import json

from conftest import PRAYOG, git, load, make_pin
from launchpad import pins, programme
from launchpad.setup_file import find_setup_file, load_setup


def applied(world):
    programme.add_repo(load(world), "example-api", apply=True)
    programme.apply_programme(load(world), [], apply=True)


def test_in_step_after_apply(world) -> None:
    applied(world)
    out = programme.status(load(world), [])
    assert out["example-api"] == []
    assert out["(programme)"] == []


def test_drift_in_files_and_forge_is_named(world) -> None:
    applied(world)
    clone = world.meta.parent / "example-api"
    git(clone, "checkout", "-q", "develop")
    (clone / ".github" / "CODEOWNERS").write_text("* @someone\n")
    git(clone, "commit", "-qam", "hand edit")
    git(clone, "push", "-q", "origin", "develop")
    world.gh.labels["example-api"].pop("spec/approved")
    rid = next(i for i, r in world.gh.rulesets["example-api"].items() if r["name"] == "sdd-governed-integration")
    world.gh.rulesets["example-api"][rid]["enforcement"] = "disabled"
    out = programme.status(load(world), ["example-api"])["example-api"]
    assert "file .github/CODEOWNERS: differs" in out
    assert "label spec/approved: missing" in out
    assert "ruleset sdd-governed-integration: differs" in out
    assert "run launchpad apply --repo example-api" in out


def test_a_repo_behind_its_channel(world) -> None:
    applied(world)
    make_pin(world.pin.parent, "3.0.0-rc.10")
    out = programme.status(load(world), ["example-api"])["example-api"]
    assert "pin v3.0.0-rc.9.1 (3.0.0-rc.9.1): behind v3.0.0-rc.10 on pre-release — raise repos.example-api.prayog.ref" in out


def test_the_stable_channel_skips_release_candidates(world) -> None:
    make_pin(world.pin.parent, "3.0.0-rc.10")
    pin = load_setup(find_setup_file(world.meta)).pin
    assert pins.newest(pin) == "v3.0.0-rc.10"
    assert pins.newest(pins.Pin(pin.source, pin.ref, "stable")) == ""
    assert pins.version_key("v3.0.0-rc.9") < pins.version_key("v3.0.0-rc.9.1") < pins.version_key("v3.0.0-rc.10") \
        < pins.version_key("v3.0.0")


def test_mixed_versions_and_a_key_one_pin_does_not_apply(world) -> None:
    def older(name, m):
        m["warnings"] = ["delivery.ux_lane: not a key of this pin's contract (sdd-delivery/v3); ignored"]
    make_pin(world.pin.parent, "3.0.0-rc.9.0", edit=older)
    world.write_setup(world.setup_text().replace("role: service\n", "role: service\n    prayog: {ref: v3.0.0-rc.9.0}\n"))
    p = load(world)
    warnings = programme.programme_warnings(p)
    assert "repos run different prayog versions: example-api 3.0.0-rc.9.0, example-meta 3.0.0-rc.9.1" in warnings
    assert "delivery.ux_lane: example-api's pin v3.0.0-rc.9.0 does not apply it — raise its pin to apply it" in warnings


def test_a_key_no_pin_knows_is_only_the_renderers_warning(world) -> None:
    def typo(name, m):
        m["warnings"] = ["delivery.ux_lan: not a key of this pin's contract (sdd-delivery/v3); ignored"]
    make_pin(world.pin.parent, "3.0.0-rc.9.2", edit=typo)
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.1", "ref: v3.0.0-rc.9.2"))
    p = load(world)
    assert programme.programme_warnings(p) == []
    assert p.rendered["example-api"].warnings == ["delivery.ux_lan: not a key of this pin's contract (sdd-delivery/v3); ignored"]


def test_the_real_renderer_gives_the_golden_manifests_from_launchpads_facts(world, real_prayog) -> None:
    """The contract test: launchpad's facts through the sibling prayog-skills' own renderer, as a separate process."""
    setup = load_setup(find_setup_file(world.meta))
    co = pins.Checkout(setup.pin, "", real_prayog)
    for repo in ("example-api", "example-meta"):
        got = pins.render(co, setup, repo).manifest
        assert got == json.loads((PRAYOG / f"{repo}.json").read_text()), f"{repo}: re-vendor tests/fixtures/prayog"


def test_a_pin_given_as_a_commit_is_compared_by_its_version(world) -> None:
    """A commit has no version in its ref: its VERSION is the one compared. A
    commit after the newest tag, at that version, is in step; a commit whose VERSION is older is behind."""
    applied(world)
    git(world.pin, "commit", "-q", "--allow-empty", "-m", "after the tag")
    sha = git(world.pin, "rev-parse", "HEAD")
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.1", f"ref: {sha}"))
    assert not [l for l in programme.status(load(world), ["example-api"])["example-api"] if l.startswith("pin ")]
    make_pin(world.pin.parent, "3.0.0-rc.10")
    out = programme.status(load(world), ["example-api"])["example-api"]
    assert f"pin {sha} (3.0.0-rc.9.1): behind v3.0.0-rc.10 on pre-release — raise repos.example-api.prayog.ref" in out


def test_the_real_pin_proposes_the_change_request_id(world, real_prayog) -> None:
    """The contract test for ids: the sibling prayog-skills' own `prayog ids propose`, as a separate process."""
    setup = load_setup(find_setup_file(world.meta))
    co = pins.Checkout(setup.pin, "", real_prayog)
    assert pins.propose_id(co, setup, "harness", "harness/HARNESS-EX-001\nharness/HARNESS-EX-004-integrate", ["HARNESS-EX-005"]) \
        == "HARNESS-EX-006"
