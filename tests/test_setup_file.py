"""The setup file (#205): one file of setup facts; the old layout, an unknown code host and delivery keys refused;
the facts handed to the renderer are prayog's example facts."""
from __future__ import annotations

import json

import pytest

from conftest import ORG, PRAYOG, World
from launchpad.setup_file import SetupError, find_setup_file, load_setup


def setup(world: World):
    return load_setup(find_setup_file(world.meta))


def refused(world: World, text: str, match: str) -> None:
    world.write_setup(text, commit=False)
    with pytest.raises(SetupError, match=match):
        setup(world)


def test_the_facts_are_prayogs_example_facts(world) -> None:
    """The contract: what launchpad hands the renderer is prayog's documented example (defaults filled)."""
    want = json.loads((PRAYOG / "setup-facts.json").read_text())
    for r in want["repos"].values():
        r.setdefault("code_owners_extra", [])
        r.setdefault("check_apps", {})
        r.setdefault("ci_checks", {})
    assert setup(world).facts() == want


def test_a_repo_pin_overrides_the_programme_default(world) -> None:
    text = world.setup_text().replace("role: service\n", "role: service\n    prayog: {ref: v3.0.0-rc.10}\n")
    world.write_setup(text, commit=False)
    s = setup(world)
    assert s.repos["example-api"].pin.ref == "v3.0.0-rc.10"
    assert s.repos["example-api"].pin.source == s.pin.source
    assert s.repos["example-meta"].pin.ref == "v3.0.0-rc.9.1"


def test_the_old_layout_is_refused_with_the_migration_guide(world) -> None:
    (world.meta / ".prayog" / f"governance-{ORG}.yaml").write_text("{}\n")
    with pytest.raises(SetupError, match=r"old layout \(governance-example-org.yaml\).*docs/migration-setup-file.md"):
        setup(world)


def test_an_unknown_code_host_is_refused(world) -> None:
    refused(world, world.setup_text().replace("code_host: github", "code_host: gitlab"),
            "code_host: 'gitlab' is not supported — use one of: github")


def test_delivery_choices_are_refused_in_the_setup_file(world) -> None:
    text = world.setup_text()
    refused(world, text + "task_gate: paired\n", "delivery choices go in the delivery file")
    refused(world, text.replace("    role: service\n", "    role: service\n    code: API\n"),
            "a repo's code and required checks go in the delivery file")


def test_a_team_access_must_name_a_declared_team_and_permission(world) -> None:
    text = world.setup_text()
    refused(world, text.replace("{backend-devs: push}", "{qa-team: push}"), "maps a declared team to its permission")
    refused(world, text.replace("{backend-devs: push}", "{backend-devs: owner}"),
            "maps a declared team to its permission")


def test_exactly_one_meta_repo(world) -> None:
    refused(world, world.setup_text().replace("role: meta", "role: service"), "0 repos with role meta")


def test_exactly_one_solution_design_repo(world) -> None:
    """The design lanes run in one solution-design repo: none, or two, is refused."""
    text = world.setup_text()
    design = "  example-design: {role: solution-design, stack: solution-design, visibility: public}\n"
    assert design in text
    refused(world, text.replace(design, ""), "0 repos with role solution-design — name exactly one solution-design repo")
    refused(world, text.replace(design, design + design.replace("example-design", "example-design-2")),
            r"2 repos with role solution-design \(example-design, example-design-2\)")


def test_the_solution_design_repo_is_pinned_with_meta(world) -> None:
    """The design lanes read the PRD lane's contract: a solution-design pin other than meta's is refused, and a
    pin that moves both together passes."""
    text = world.setup_text()
    design = "{role: solution-design, stack: solution-design, visibility: public}"
    refused(world, text.replace(design, design[:-1] + ", prayog: {ref: v3.0.0-rc.10}}"),
            r"repos\.example-design\.prayog: pins v3\.0\.0-rc\.10 .*not the meta repo's v3\.0\.0-rc\.9\.1 .* pin "
            r"example-design with example-meta")
    world.write_setup(text.replace("ref: v3.0.0-rc.9.1", "ref: v3.0.0-rc.10"), commit=False)
    s = setup(world)
    assert s.repos["example-design"].pin == s.repos["example-meta"].pin


def test_an_unknown_status_is_refused(world) -> None:
    refused(world, world.setup_text().replace("visibility: public, teams: {pm-team", "status: retired, teams: {pm-team"),
            "status: 'retired' is not supported")


def test_a_repo_not_in_the_setup_file_is_refused(world) -> None:
    with pytest.raises(SetupError, match="has no repo 'example-web' — add it under repos: first"):
        setup(world).repo("example-web")


def test_a_role_is_the_contracts_and_passes_to_the_renderer(world) -> None:
    """Launchpad knows two roles, meta and solution-design (one each); every other role is the pin's contract's
    (its renderer checks it)."""
    world.write_setup(world.setup_text().replace("role: service\n", "role: frontend\n"), commit=False)
    assert setup(world).facts()["repos"]["example-api"]["role"] == "frontend"
