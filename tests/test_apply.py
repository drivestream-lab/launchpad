"""apply (#196) and add-repo / archive-repo (#206): the pin's manifest applied as given; the content lands before
protection; a brownfield repo gets it through a pull request; apply runs only from meta's integration branch."""
from __future__ import annotations

import json

import pytest

from conftest import PRAYOG, World, git, load, make_pin
from launchpad import programme
from launchpad.pins import RenderError
from launchpad.setup_file import SetupError

API = json.loads((PRAYOG / "example-api.json").read_text())


def show(world: World, repo: str, branch: str, path: str) -> str:
    return git(world.gh.bare(repo), "show", f"{branch}:{path}")


def test_add_repo_lays_the_foundation_first_and_protection_last(world) -> None:
    world.write_setup(world.setup_text().replace("stacks:\n  python-backend:\n",
                                                 "stacks:\n  python-backend:\n    template: example-org/python-template\n"))
    out = programme.add_repo(load(world), "example-api", apply=True)
    gh = world.gh
    assert "example-org/python-template" in gh.templates, "the stack's template is the foundation"
    assert show(world, "example-api", "develop", "FOUNDATION.md")
    assert show(world, "example-api", "develop", ".github/workflows/prayog.yml") == API["files"][".github/workflows/prayog.yml"].rstrip("\n")
    gitlink = git(gh.bare("example-api"), "ls-tree", "develop", "prayog-skills").split()
    assert gitlink[1] == "commit" and gitlink[2] == git(world.pin, "rev-parse", "v3.0.0-rc.9.1")
    assert gh.default_branch("example-api") == "develop"
    assert gh.branches_at_ruleset["example-api"] >= {"develop", "main"}, "branches are cut before protection"
    assert [n["name"] for n in gh.rulesets["example-api"].values()] == [r["name"] for r in API["github"]["rulesets"]]
    assert gh.access[("backend-devs", "example-api")] == "push"
    assert "content: the first commit on develop" in out
    assert not gh.pulls, "a new repo needs no pull request"


def test_rulesets_resolve_symbolic_ids_and_the_event_policies_apply_as_given(world) -> None:
    programme.add_repo(load(world), "example-api", apply=True)
    integration = next(r for r in world.gh.rulesets["example-api"].values() if r["name"] == "sdd-governed-integration")
    assert integration["bypass_actors"] == []
    checks = next(r for r in integration["rules"] if r["type"] == "required_status_checks")
    assert {"context": "prayog", "integration_id": 15368} in checks["parameters"]["required_status_checks"], \
        "a check is pinned to the App that posts it"
    assert list(world.gh.policies["example-api"].values()) == API["github"]["event_policies"]
    assert set(world.gh.labels["example-api"]) == {l["name"] for l in API["labels"]}


def test_the_skill_links_are_committed_relative_symlinks(world) -> None:
    programme.add_repo(load(world), "example-api", apply=True)
    bare = world.gh.bare("example-api")
    tree = {l.split("\t")[1]: l.split()[0] for l in git(bare, "ls-tree", "-r", "develop", "--", ".harness", ".claude",
                                                         ".agents").splitlines()}
    assert tree[".harness/skills/test-driven-development"] == "120000"
    assert show(world, "example-api", "develop", ".harness/skills/test-driven-development") == \
        "../../prayog-skills/skills/test-driven-development"
    assert show(world, "example-api", "develop", ".claude/skills/test-driven-development") == \
        "../../.harness/skills/test-driven-development"
    assert ".gitignore" not in git(bare, "ls-tree", "--name-only", "develop").split()


def test_a_fresh_clone_with_its_submodule_has_the_skills_without_launchpad(world, tmp_path) -> None:
    """A developer's clone: git clone, then git submodule update --init — no launchpad, no token."""
    programme.add_repo(load(world), "example-api", apply=True)
    dev = tmp_path / "dev"
    git(tmp_path, "clone", "-q", str(world.gh.bare("example-api")), str(dev))
    assert not (dev / ".claude" / "skills" / "test-driven-development" / "SKILL.md").exists(), "no submodule yet"
    git(dev, "-c", "protocol.file.allow=always", "submodule", "update", "--init", "-q")
    for root in (".harness/skills", ".claude/skills", ".agents/skills"):
        assert (dev / root / "test-driven-development" / "SKILL.md").is_file()


def test_a_skill_link_out_of_step_is_drift(world) -> None:
    programme.add_repo(load(world), "example-api", apply=True)
    clone = world.meta.parent / "example-api"
    (clone / ".claude" / "skills" / "test-driven-development").unlink()
    (clone / ".claude" / "skills" / "stray").symlink_to("../../.harness/skills/stray")
    git(clone, "add", "-A")
    git(clone, "commit", "-qm", "hand edit")
    git(clone, "push", "-q", "origin", "develop")
    out = programme.status(load(world), ["example-api"])["example-api"]
    assert "file .claude/skills/test-driven-development: missing" in out
    assert "file .claude/skills/stray: not declared" in out


def test_brownfield_gets_its_content_through_a_pull_request_and_no_protection_yet(world) -> None:
    world.gh.add_repo("example-api", branch="develop")
    before = git(world.gh.bare("example-api"), "rev-parse", "develop")
    out = programme.add_repo(load(world), "example-api", apply=True)
    assert git(world.gh.bare("example-api"), "rev-parse", "develop") == before, "brownfield never pushes directly"
    assert world.gh.pulls[0]["base"] == "develop" and world.gh.pulls[0]["head"] == "harness/HARNESS-EX-001"
    assert "example-api" not in world.gh.rulesets
    assert any(l.startswith("protection: waits") for l in out)


def test_apply_again_before_the_merge_reuses_the_pull_request(world) -> None:
    """The clone is back on its branch with the submodule the setup branch left behind: apply adds it again,
    updates the same branch and reuses the open pull request."""
    world.gh.add_repo("example-api", branch="develop")
    programme.add_repo(load(world), "example-api", apply=True)
    out = programme.apply_programme(load(world), ["example-api"], apply=True)["example-api"]
    assert len(world.gh.pulls) == 1 and any(l.startswith("content: pull request") for l in out)
    assert world.gh.pulls[0]["head"] == "harness/HARNESS-EX-001", "the open pull request keeps its id"
    assert git(world.gh.bare("example-api"), "ls-tree", "harness/HARNESS-EX-001", ".gitmodules")


def test_after_the_merge_apply_protects_and_then_is_in_step(world) -> None:
    world.gh.add_repo("example-api", branch="develop")
    programme.add_repo(load(world), "example-api", apply=True)
    bare = world.gh.bare("example-api")
    git(bare, "update-ref", "refs/heads/develop", git(bare, "rev-parse", "harness/HARNESS-EX-001"))  # the merge
    programme.apply_programme(load(world), ["example-api"], apply=True)
    assert "example-api" in world.gh.rulesets
    again = programme.apply_programme(load(world), ["example-api"], apply=False)
    assert again["example-api"] == []


def test_a_rule_added_in_prayog_alone_is_applied_once_the_pin_moves(world) -> None:
    programme.add_repo(load(world), "example-api", apply=True)

    def new_rule(name, m):
        m["labels"].append({"name": "risk/high", "color": "B60205", "description": "a new prayog rule"})
    make_pin(world.pin.parent, "3.0.0-rc.9.2", edit=new_rule)
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.1", "ref: v3.0.0-rc.9.2"))
    out = programme.apply_programme(load(world), ["example-api"], apply=False)
    assert "label risk/high: missing" in out["example-api"]
    out = programme.apply_programme(load(world), ["example-api"], apply=True)["example-api"]
    assert "risk/high" in world.gh.labels["example-api"]
    assert "protection: as it is until the content is on the default branch — run apply again after the merge" in out


def test_apply_refuses_off_the_integration_branch(world) -> None:
    git(world.meta, "checkout", "-q", "-b", "feature/x")
    with pytest.raises(SetupError, match="not its integration branch develop"):
        programme.apply_programme(load(world), [], apply=False)


@pytest.mark.parametrize("schema", [1, 3])
def test_an_unsupported_manifest_schema_is_refused(world, schema) -> None:
    """Schema 1 is the pin before the owned files: refused, no compatibility."""
    make_pin(world.pin.parent, "4.0.0", manifest_schema=schema)
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.1", "ref: v4.0.0"))
    with pytest.raises(SetupError, match=f"speaks manifest_schema {schema} — this launchpad applies 2"):
        load(world)


def test_pins_of_mixed_manifest_schemas_are_refused(world, monkeypatch) -> None:
    from launchpad import pins
    make_pin(world.pin.parent, "4.0.0", manifest_schema=3)
    monkeypatch.setattr(pins, "SUPPORTED_MANIFEST_SCHEMAS", (2, 3))
    world.write_setup(world.setup_text().replace("role: service\n", "role: service\n    prayog: {ref: v4.0.0}\n"))
    with pytest.raises(SetupError, match=r"the pins mix manifest_schema \(example-api 3, example-design 2, example-meta 2\)"):
        load(world)


@pytest.mark.parametrize("key", ["manual_steps", "owned"])
def test_a_manifest_without_a_key_launchpad_applies_is_refused(world, key) -> None:
    def older(name, m):
        del m[key]
    make_pin(world.pin.parent, "3.0.0-rc.9.2", edit=older)
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.1", "ref: v3.0.0-rc.9.2"))
    with pytest.raises(RenderError, match=f"has no {key} — raise repos.example-(meta|api).prayog.ref"):
        load(world)


def test_a_file_no_owned_glob_covers_is_refused(world) -> None:
    """A file the render writes but does not own could never be retired: a pin defect."""
    make_pin(world.pin.parent, "3.0.0-rc.9.2", edit=lambda n, m: m["files"].__setitem__("docs/README.md", "x\n"))
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.1", "ref: v3.0.0-rc.9.2"))
    with pytest.raises(RenderError, match="writes docs/README.md, which no owned glob covers — a pin defect"):
        load(world)


def test_an_owned_file_the_pin_no_longer_produces_is_removed_and_others_are_kept(world) -> None:
    def older(name, m):
        m["files"][".github/workflows/policy-audit.yml"] = "name: policy-audit\n"
    make_pin(world.pin.parent, "3.0.0-rc.9.0", edit=older)
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.1", "ref: v3.0.0-rc.9.0"))
    programme.add_repo(load(world), "example-api", apply=True)
    clone, bare = world.meta.parent / "example-api", world.gh.bare("example-api")
    (clone / ".github" / "workflows" / "ci.yml").write_text("name: ci\n")  # the team's own workflow
    git(clone, "add", "-A")
    git(clone, "commit", "-qm", "ci")
    git(clone, "push", "-q", "origin", "develop")
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.0", "ref: v3.0.0-rc.9.1"))
    out = programme.status(load(world), ["example-api"])["example-api"]
    assert "file .github/workflows/policy-audit.yml: not declared" in out
    assert not [l for l in out if "ci.yml" in l]
    programme.apply_programme(load(world), ["example-api"], apply=True)
    head = world.gh.pulls[-1]["head"]
    tree = git(bare, "ls-tree", "-r", "--name-only", head).split()
    assert ".github/workflows/policy-audit.yml" not in tree and ".github/workflows/ci.yml" in tree


def test_a_renderer_refusal_names_the_pin(world) -> None:
    world.write_setup(world.setup_text() + "  example-web: {role: service, stack: python-backend}\n")
    with pytest.raises(RenderError, match="example-web: the renderer of prayog v3.0.0-rc.9.1 refused"):
        load(world)


def test_archived_and_external_repos_are_not_applied(world) -> None:
    world.write_setup(world.setup_text() + "  example-old: {role: service, stack: python-backend, status: archived}\n")
    p = load(world)
    assert "example-old" not in p.rendered
    with pytest.raises(SetupError, match="is archived — only planned and live repos are applied"):
        programme.apply_programme(p, ["example-old"], apply=False)
    with pytest.raises(SetupError, match="is archived — set it to planned or live"):
        programme.add_repo(p, "example-old", apply=False)


def test_archive_repo_needs_the_archived_status_then_archives(world) -> None:
    world.gh.add_repo("example-api")
    with pytest.raises(SetupError, match="set its status to archived in the setup file first"):
        programme.archive_repo(load(world), "example-api", apply=True)
    world.write_setup(world.setup_text().replace("    role: service\n", "    role: service\n    status: archived\n"))
    assert programme.archive_repo(load(world), "example-api", apply=True) == ["repo example-api: archive on GitHub"]
    assert world.gh.repos["example-api"]["archived"] is True


def test_the_board_is_the_union_of_every_repos_declaration(world) -> None:
    def extra_state(name, m):
        if name == "example-api":
            m["board"]["states"].insert(3, "in-review")
            m["board"]["fields"]["Lane"]["options"].append("data")
    make_pin(world.pin.parent, "3.0.0-rc.9.2", edit=extra_state)
    world.write_setup(world.setup_text().replace("role: service\n", "role: service\n    prayog: {ref: v3.0.0-rc.9.2}\n"))
    programme.add_repo(load(world), "example-api", apply=True)
    programme.apply_programme(load(world), [], apply=True)
    status = [o["name"] for o in world.gh.project["fields"]["Status"]["options"]]
    assert status == ["planned", "ready", "in-progress", "in-review", "blocked", "done", "stopped"]
    assert "data" in [o["name"] for o in world.gh.project["fields"]["Lane"]["options"]]
    assert world.gh.project["repos"] == {"example-meta", "example-api"}


def test_the_order_field_is_a_number_and_a_field_of_another_type_is_reported(world) -> None:
    programme.add_repo(load(world), "example-api", apply=True)
    fields = world.gh.project["fields"]
    assert (fields["Order"]["dataType"], fields["Contract"]["dataType"]) == ("NUMBER", "TEXT")
    fields["Order"]["dataType"] = "TEXT"
    out = programme.apply_programme(load(world), [], apply=True)
    assert "board field Order: is TEXT, the pins declare NUMBER — delete it on GitHub, then apply" in out["(board)"]
    assert fields["Order"]["dataType"] == "TEXT", "never changed in place"


def test_the_context_field_is_a_single_select_with_its_options_and_a_wrong_type_is_reported(world) -> None:
    programme.add_repo(load(world), "example-api", apply=True)
    fields = world.gh.project["fields"]
    assert (fields["Appetite"]["dataType"], fields["Estimate"]["dataType"], fields["Actual"]["dataType"]) == \
        ("NUMBER", "TEXT", "TEXT")
    assert fields["Context"]["dataType"] == "SINGLE_SELECT"
    assert [o["name"] for o in fields["Context"]["options"]] == ["supplied", "partial", "missing"]
    fields["Context"]["dataType"] = "TEXT"
    out = programme.apply_programme(load(world), [], apply=True)
    assert "board field Context: is TEXT, the pins declare SINGLE_SELECT — delete it on GitHub, then apply" in \
        out["(board)"]
    assert fields["Context"]["dataType"] == "TEXT", "never changed in place"


def test_issues_disabled_on_a_programme_repo_is_drift_and_apply_enables_them(world) -> None:
    programme.add_repo(load(world), "example-api", apply=True)
    world.gh.repos["example-api"]["has_issues"] = False
    line = "repo example-org/example-api: issues disabled → enabled (the board's tickets live there)"
    assert line in programme.status(load(world), ["example-api"])["example-api"]
    assert line in programme.apply_programme(load(world), ["example-api"], apply=True)["example-api"]
    assert world.gh.repos["example-api"]["has_issues"] is True


def test_a_new_repo_is_named_for_add_repo_not_created_by_apply(world) -> None:
    out = programme.apply_programme(load(world), ["example-api"], apply=True)
    assert out["example-api"] == ["repo example-api: not created — run launchpad add-repo example-api"]
    assert "example-api" not in world.gh.repos


def test_day_one_the_meta_repo_is_created_from_the_local_clone(tmp_path, world) -> None:
    """The meta repo does not exist yet: its local history and its content are its first push; main follows."""
    import shutil
    shutil.rmtree(world.gh.bare("example-meta"))
    del world.gh.repos["example-meta"]
    git(world.meta, "remote", "remove", "origin")
    out = programme.add_repo(load(world), "example-meta", apply=True)
    bare = world.gh.bare("example-meta")
    assert git(bare, "show", "develop:.prayog/setup-example-org.yaml"), "the local history is kept"
    assert git(bare, "show", "develop:.prayog/programme.json")
    assert git(bare, "rev-parse", "main") == git(bare, "rev-parse", "develop"), "main is cut from develop"
    assert world.gh.default_branch("example-meta") == "develop"
    assert world.gh.rulesets["example-meta"] and not world.gh.pulls
    assert "content: the first commit on develop" in out


def test_a_new_repo_without_a_template_starts_empty(world) -> None:
    programme.add_repo(load(world), "example-api", apply=True)
    bare = world.gh.bare("example-api")
    assert git(bare, "rev-list", "--count", "develop") == "1"
    assert git(bare, "rev-parse", "main") == git(bare, "rev-parse", "develop")


def test_a_pull_that_moved_the_pin_leaves_no_dirty_clone(world) -> None:
    """A plain git pull moves the gitlink, not the submodule's checkout: apply brings it to the branch's commit
    (launchpad owns that folder) instead of refusing the clone as having uncommitted changes."""
    programme.add_repo(load(world), "example-api", apply=True)
    clone = world.meta.parent / "example-api"
    git(clone / "prayog-skills", "checkout", "-q", "--detach", "HEAD~0")
    make_pin(world.pin.parent, "3.0.0-rc.9.2")
    git(clone / "prayog-skills", "-c", "protocol.file.allow=always", "fetch", "-q", "--tags", "origin")
    git(clone / "prayog-skills", "checkout", "-q", "--detach", "v3.0.0-rc.9.2")
    assert git(clone, "status", "--porcelain", "--untracked-files=no")
    assert programme.apply_programme(load(world), ["example-api"], apply=True)["example-api"] == []


def test_status_reads_a_dirty_clone_and_apply_refuses_it(world) -> None:
    programme.add_repo(load(world), "example-api", apply=True)
    clone = world.meta.parent / "example-api"
    (clone / ".github" / "CODEOWNERS").write_text("* @someone\n")
    assert programme.status(load(world), ["example-api"])["example-api"] == []
    world.gh.labels["example-api"].pop("task/verified")
    with pytest.raises(SetupError, match="has uncommitted changes — commit or stash them"):
        programme.apply_programme(load(world), ["example-api"], apply=True)


def test_add_repo_puts_the_repo_on_the_board(world) -> None:
    """add-repo finishes a repo: on the board too, with no apply after it."""
    programme.add_repo(load(world), "example-api", apply=True)
    assert world.gh.project["repos"] == {"example-meta", "example-api"}


def test_a_dry_run_add_repo_changes_no_board(world) -> None:
    out = programme.add_repo(load(world), "example-api", apply=False)
    assert world.gh.project is None and "and the board" in out[-1]


def test_team_access_is_read_with_the_repository_media_type(world) -> None:
    """GitHub answers a team's repo access with 204 and no permissions without it, so every apply re-put it. Once
    applied, apply puts nothing; a changed permission is put once."""
    programme.add_repo(load(world), "example-api", apply=True)
    programme.apply_programme(load(world), [], apply=True)
    world.gh.calls.clear()
    programme.apply_programme(load(world), [], apply=True)
    assert not [c for c in world.gh.calls if c[0] == "PUT" and "/teams/" in c[1]]
    world.gh.access[("backend-devs", "example-api")] = "pull"
    out = programme.apply_programme(load(world), ["example-api"], apply=True)["example-api"]
    assert "team backend-devs on example-api: pull → push" in out
    assert world.gh.access[("backend-devs", "example-api")] == "push"


def test_the_manual_steps_not_done_are_named_with_their_fix(world) -> None:
    """The decider teams' people are a person's to do; add-repo names each team with none, from the manifest."""
    world.gh.members["pe-team"] = []
    out = programme.add_repo(load(world), "example-api", apply=True)
    (members,) = API["manual_steps"]
    assert f"manual: team pe-team: no members — {members['fix']}" in out
    world.gh.members["pe-team"] = ["pe"]
    out = programme.apply_programme(load(world), ["example-api"], apply=True)["example-api"]
    assert not [l for l in out if l.startswith("manual:")]


def test_a_manual_step_launchpad_cannot_check_is_shown_as_given(world) -> None:
    from launchpad import github
    out = github.manual_steps(world.gh, "example-org", "example-api", [{"kind": "sso", "fix": "authorise the App"}])
    assert out == ["manual: authorise the App (launchpad cannot check a sso step)"]


def test_each_repos_change_request_takes_its_own_id_counted_programme_wide(world) -> None:
    """One id names one item across the programme: two repos' pull requests take two numbers, after every id in
    use — a branch in another repo, a closed pull request's head, a board marker on an issue."""
    world.gh.add_repo("example-api", branch="develop")
    git(world.gh.bare("example-meta"), "branch", "harness/HARNESS-EX-001", "develop")
    world.gh.pulls.append({"repo": "example-api", "head": "harness/HARNESS-EX-002", "base": "develop",
                           "title": "an old one", "state": "closed", "html_url": "x"})
    world.gh.issues["example-meta"] = [{"body": "<!-- prayog-board: HARNESS-EX-003 -->"}]
    programme.apply_programme(load(world), [], apply=True)
    heads = sorted(p["head"] for p in world.gh.pulls if p["state"] == "open")
    assert heads == ["harness/HARNESS-EX-004", "harness/HARNESS-EX-005"]


def test_a_stacks_constitution_is_mounted_at_its_ref(world) -> None:
    """A stack's constitution (#206) is a submodule of each new repo of the stack, at its path and ref, in the
    repo's first commit beside the pin."""
    world.gh.add_repo("rules", branch="main")
    git(world.gh.bare("rules"), "tag", "v1", "main")
    want = git(world.gh.bare("rules"), "rev-parse", "v1^{commit}")
    world.write_setup(world.setup_text().replace(
        "  python-backend:\n", "  python-backend:\n    constitution: {repo: example-org/rules, ref: v1, path: rules}\n"))
    programme.add_repo(load(world), "example-api", apply=True)
    bare = world.gh.bare("example-api")
    branch = world.gh.default_branch("example-api")
    entry = git(bare, "ls-tree", branch, "rules").split()
    assert entry[:2] == ["160000", "commit"] and entry[2] == want
    modules = git(bare, "show", f"{branch}:.gitmodules")
    assert 'path = rules' in modules and "example-org/rules.git" in modules and "path = prayog-skills" in modules


def test_an_id_left_only_in_a_merge_subject_is_counted(world) -> None:
    """A merged branch that was deleted, merged without a pull request, keeps its id only in the integration branch's
    merge subject: the count reads it, so the id is never given again."""
    bare, work = world.gh.bare("example-meta"), world.root / "merge-work"
    git(world.root, "clone", "-q", "-b", "develop", str(bare), str(work))
    git(work, "checkout", "-q", "-b", "harness/HARNESS-EX-006")
    (work / "note.md").write_text("x\n")
    git(work, "add", "note.md")
    git(work, "commit", "-qm", "note")
    git(work, "checkout", "-q", "develop")
    git(work, "merge", "-q", "--no-ff", "-m", "Merge branch 'harness/HARNESS-EX-006' into develop", "harness/HARNESS-EX-006")
    git(work, "push", "-q", "origin", "develop")
    git(world.meta, "pull", "-q")
    world.gh.add_repo("example-api", branch="develop")
    programme.apply_programme(load(world), ["example-api"], apply=True)
    assert [p["head"] for p in world.gh.pulls if p["repo"] == "example-api"][-1] == "harness/HARNESS-EX-007"


def test_an_open_pull_request_of_another_shape_is_not_reused(world) -> None:
    """Only an open pull request on the change request's branch shape is the setup's: a same-titled one from any
    other branch (a branch the contract refuses) gets a new harness branch beside it."""
    world.gh.add_repo("example-api", branch="develop")
    world.gh.pulls.append({"repo": "example-api", "head": "setup/prayog-v3.0.0-rc.9.1", "base": "develop",
                           "title": "setup: prayog-skills v3.0.0-rc.9.1", "state": "open", "html_url": "x"})
    programme.add_repo(load(world), "example-api", apply=True)
    assert [p["head"] for p in world.gh.pulls if p["repo"] == "example-api"][-1] == "harness/HARNESS-EX-001"


def test_a_pin_move_leaves_each_clone_clean_on_its_branch(world) -> None:
    """After the content pull request, the clone is back on its branch with the submodule at that branch's
    commit: the next repo, and the next apply, find it clean."""
    programme.add_repo(load(world), "example-api", apply=True)
    make_pin(world.pin.parent, "3.0.0-rc.9.2")
    world.write_setup(world.setup_text().replace("ref: v3.0.0-rc.9.1", "ref: v3.0.0-rc.9.2"))
    programme.apply_programme(load(world), ["example-api"], apply=True)
    clone = world.meta.parent / "example-api"
    assert git(clone, "branch", "--show-current") == "develop"
    assert git(clone, "status", "--porcelain", "--untracked-files=no") == ""
    out = programme.apply_programme(load(world), ["example-api"], apply=True)["example-api"]
    assert any(l.startswith("content: pull request") for l in out)
