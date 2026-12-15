"""Tests for prayog skill resolution and harness hub symlink materialization."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from launchpad.commands.apply_harness import _verify_delivery_contract
from launchpad.harness.paths import HARNESS_SKILLS_HUB_REL, PRAYOG_SKILLS_SUBMODULE_REL
from launchpad.harness.skills_materialize import (
    all_runtime_skills_present,
    hub_skill_present,
    materialize_community_skill_tree,
    materialize_skill_tree,
    runtime_skill_present,
)
from launchpad.harness.skills_resolve import (
    HarnessResolveError,
    find_skill_source_dir,
    resolve_delivery_contract,
    resolve_skill_names,
    slash_list,
)
from launchpad.schema.harness import HarnessProfile

FIXTURES = Path(__file__).parent / "fixtures" / "prayog-skills"
RUNTIMES = [".agents/skills", ".claude/skills"]

_FORGE_SKILLS = ["commit-workspace", "open-pr", "sync-board"]


def _meta_profile() -> HarnessProfile:
    return HarnessProfile(
        "meta-pm",
        {
            "skills": [{"repo": "prayog-skills", "ref": "contract-v3"}],
            "skill_runtimes": RUNTIMES,
        },
    )


def _meta_profile_with_community() -> HarnessProfile:
    return HarnessProfile(
        "meta-pm",
        {
            "skills": [{"repo": "prayog-skills", "ref": "contract-v3"}],
            "community_skills": [
                {"source": "github/awesome-copilot", "ref": "v1.0.0", "skill": "legacy-skill"}
            ],
            "skill_runtimes": RUNTIMES,
        },
    )


def _python_profile() -> HarnessProfile:
    return HarnessProfile(
        "python-backend",
        {
            "skills": [{"repo": "prayog-skills", "ref": "contract-v3"}],
            "skill_runtimes": RUNTIMES,
        },
    )


def _terraform_profile() -> HarnessProfile:
    return HarnessProfile(
        "terraform-iac",
        {
            "skills": [{"repo": "prayog-skills", "ref": "contract-v3"}],
            "skill_runtimes": RUNTIMES,
        },
    )


def _nextjs_profile() -> HarnessProfile:
    return HarnessProfile(
        "nextjs-frontend",
        {
            "skills": [{"repo": "prayog-skills", "ref": "contract-v3"}],
            "skill_runtimes": RUNTIMES,
        },
    )


def _flink_profile() -> HarnessProfile:
    return HarnessProfile(
        "flink",
        {
            "skills": [{"repo": "prayog-skills", "ref": "contract-v3"}],
            "skill_runtimes": RUNTIMES,
        },
    )


def _edge_agent_profile() -> HarnessProfile:
    return HarnessProfile(
        "edge-agent",
        {
            "skills": [{"repo": "prayog-skills", "ref": "contract-v3"}],
            "skill_runtimes": RUNTIMES,
        },
    )




def listed(profile: str) -> list[str]:
    """The skills a fixture profile lists, in order."""
    text = (FIXTURES / "profiles" / f"{profile}.yaml").read_text(encoding="utf-8")
    block = re.search(r"^skills:[^\n]*\n((?:[ \t]*-[ \t]*\S+[ \t]*\n?)+)", text, re.M).group(1)
    return re.findall(r"-\s*(\S+)", block)


class TestResolveSkillNames:
    @pytest.mark.parametrize("profile,harness", [
        ("meta-pm", _meta_profile), ("python-backend", _python_profile), ("terraform-iac", _terraform_profile),
        ("nextjs-frontend", _nextjs_profile), ("flink", _flink_profile), ("edge-agent", _edge_agent_profile)])
    def test_a_profile_mounts_its_skills_list(self, profile, harness):
        names = resolve_skill_names(FIXTURES, harness(), profile)
        assert names == listed(profile) and set(_FORGE_SKILLS) <= set(names)

    def test_a_listed_skill_the_pin_does_not_carry_is_refused(self, tmp_path: Path):
        (tmp_path / "profiles").mkdir()
        (tmp_path / "profiles" / "meta-pm.yaml").write_text("profile: meta-pm\nskills:\n  - write-prd\n",
                                                            encoding="utf-8")
        with pytest.raises(HarnessResolveError, match="does not carry"):
            resolve_skill_names(tmp_path, _meta_profile(), "meta-pm")

    def test_a_profile_without_a_skills_list_is_refused(self, tmp_path: Path):
        (tmp_path / "profiles").mkdir()
        (tmp_path / "profiles" / "meta-pm.yaml").write_text("profile: meta-pm\n", encoding="utf-8")
        with pytest.raises(HarnessResolveError, match="no skills: list"):
            resolve_skill_names(tmp_path, _meta_profile(), "meta-pm")

    def test_delivery_contract_from_pinned_fixture(self):
        assert resolve_delivery_contract(FIXTURES) == "sdd-delivery/v3"

    def test_delivery_contract_requires_workflow(self, tmp_path: Path):
        (tmp_path / "delivery-contract.yaml").write_text(
            "id: sdd-delivery\nversion: 3\nworkflow: workflow.yaml\n", encoding="utf-8")
        with pytest.raises(HarnessResolveError, match="workflow.yaml"):
            resolve_delivery_contract(tmp_path)

    def test_delivery_contract_mismatch_fails_before_materialization(self):
        with pytest.raises(HarnessResolveError, match="mismatch"):
            _verify_delivery_contract(FIXTURES, "sdd-delivery/v1")

    def test_missing_profile_hints_identity_equality(self, tmp_path: Path):
        with pytest.raises(HarnessResolveError, match="no aliases"):
            resolve_skill_names(tmp_path, _meta_profile(), "meta-pm")

    def test_missing_profile_raises(self, tmp_path: Path):
        with pytest.raises(HarnessResolveError, match="profiles/meta-pm.yaml"):
            resolve_skill_names(tmp_path, _meta_profile(), "meta-pm")


class TestFindSkillSourceDir:
    def test_finds_a_skill_package(self):
        assert find_skill_source_dir(FIXTURES, "write-prd") == FIXTURES / "skills" / "write-prd"

    def test_finds_a_forge_skill(self):
        assert find_skill_source_dir(FIXTURES, "commit-workspace") == FIXTURES / "skills" / "forge" / "commit-workspace"

    def test_none_when_the_pin_does_not_carry_it(self):
        assert find_skill_source_dir(FIXTURES, "no-such-skill") is None


class TestMaterializeSkillTree:
    @pytest.fixture
    def repo(self, tmp_path: Path) -> Path:
        repo_path = tmp_path / "demo-meta"
        repo_path.mkdir()
        subprocess.run(["git", "init"], cwd=repo_path, check=True, capture_output=True)
        submodule_dest = repo_path / PRAYOG_SKILLS_SUBMODULE_REL
        submodule_dest.parent.mkdir(parents=True, exist_ok=True)

        def _copy_tree(src: Path, dest: Path) -> None:
            dest.mkdir(parents=True, exist_ok=True)
            for item in src.iterdir():
                target = dest / item.name
                if item.is_dir():
                    _copy_tree(item, target)
                else:
                    target.write_text(item.read_text(encoding="utf-8"), encoding="utf-8")

        _copy_tree(FIXTURES, submodule_dest)
        return repo_path

    def test_materialize_hub_and_runtimes_for_meta_pm(self, repo: Path):
        profile = _meta_profile()
        names = resolve_skill_names(repo / PRAYOG_SKILLS_SUBMODULE_REL, profile, "meta-pm")
        materialized = materialize_skill_tree(
            repo,
            prayog_submodule_rel=PRAYOG_SKILLS_SUBMODULE_REL,
            skill_names=names,
            runtime_roots=profile.skill_runtimes,
            community_submodule_dirs=[],
            apply=True,
        )
        assert materialized == names
        for name in names:
            assert hub_skill_present(repo, name)
            assert runtime_skill_present(repo, name, ".agents/skills")
            assert runtime_skill_present(repo, name, ".claude/skills")
        assert all_runtime_skills_present(repo, names, profile.skill_runtimes)
        for name in _FORGE_SKILLS:
            assert hub_skill_present(repo, name)
            assert runtime_skill_present(repo, name, ".agents/skills")
        for runtime in profile.skill_runtimes:
            pack = repo / runtime / "prayog-skills"
            assert not pack.exists() and not pack.is_symlink()

    def test_materialize_forge_skills_for_app_profile(self, repo: Path):
        profile = _python_profile()
        names = resolve_skill_names(repo / PRAYOG_SKILLS_SUBMODULE_REL, profile, "python-backend")
        materialized = materialize_skill_tree(
            repo,
            prayog_submodule_rel=PRAYOG_SKILLS_SUBMODULE_REL,
            skill_names=names,
            runtime_roots=profile.skill_runtimes,
            community_submodule_dirs=[],
            apply=True,
        )
        assert materialized == names
        for name in _FORGE_SKILLS:
            assert hub_skill_present(repo, name)
            assert runtime_skill_present(repo, name, ".agents/skills")

    def test_materialize_skips_missing_skill_source(self, repo: Path):
        profile = _meta_profile()
        names = resolve_skill_names(repo / PRAYOG_SKILLS_SUBMODULE_REL, profile, "meta-pm")
        missing_name = "does-not-exist"
        materialized = materialize_skill_tree(
            repo,
            prayog_submodule_rel=PRAYOG_SKILLS_SUBMODULE_REL,
            skill_names=names + [missing_name],
            runtime_roots=profile.skill_runtimes,
            community_submodule_dirs=[],
            apply=True,
        )
        assert missing_name not in materialized
        assert len(materialized) == len(names)

    def test_materialize_does_not_expose_full_pack_in_runtime(self, repo: Path):
        """Profile YAML guides activation — full submodule must stay out of agent roots."""
        agents = repo / ".agents" / "skills"
        agents.mkdir(parents=True)
        leak = agents / "prayog-skills"
        leak.symlink_to(os.path.relpath(repo / PRAYOG_SKILLS_SUBMODULE_REL, agents))

        profile = _meta_profile()
        names = resolve_skill_names(repo / PRAYOG_SKILLS_SUBMODULE_REL, profile, "meta-pm")
        materialize_skill_tree(
            repo,
            prayog_submodule_rel=PRAYOG_SKILLS_SUBMODULE_REL,
            skill_names=names,
            runtime_roots=profile.skill_runtimes,
            community_submodule_dirs=[],
            apply=True,
        )
        assert (repo / PRAYOG_SKILLS_SUBMODULE_REL).is_dir()
        for runtime in profile.skill_runtimes:
            pack = repo / runtime / "prayog-skills"
            assert not pack.exists() and not pack.is_symlink()
        for name in names:
            assert runtime_skill_present(repo, name, ".agents/skills")

    def test_materialize_removes_stale_runtime_skill(self, repo: Path):
        stale = repo / ".agents" / "skills" / "pre-implement"
        stale.mkdir(parents=True)
        (stale / "SKILL.md").write_text("stale", encoding="utf-8")

        profile = _meta_profile()
        names = resolve_skill_names(repo / PRAYOG_SKILLS_SUBMODULE_REL, profile, "meta-pm")
        materialize_skill_tree(
            repo,
            prayog_submodule_rel=PRAYOG_SKILLS_SUBMODULE_REL,
            skill_names=names,
            runtime_roots=profile.skill_runtimes,
            community_submodule_dirs=[],
            apply=True,
        )
        assert not stale.exists()


class TestCommunitySkillTree:
    def test_community_hub_and_runtime_symlinks(self, tmp_path: Path):
        repo = tmp_path / "meta"
        community_root = repo / ".harness" / "community" / "awesome-copilot" / "skills" / "legacy-skill"
        community_root.mkdir(parents=True)
        (community_root / "SKILL.md").write_text("# legacy-skill", encoding="utf-8")

        assert materialize_community_skill_tree(
            repo,
            community_submodule_rel=".harness/community/awesome-copilot",
            skill_name="legacy-skill",
            runtime_roots=RUNTIMES,
            apply=True,
        )
        assert hub_skill_present(repo, "legacy-skill")
        assert runtime_skill_present(repo, "legacy-skill", ".agents/skills")
        assert (repo / HARNESS_SKILLS_HUB_REL / "legacy-skill").is_symlink()

    def test_community_nested_productivity_grilling(self, tmp_path: Path):
        repo = tmp_path / "meta"
        nested = (
            repo / ".harness" / "community" / "skills" / "skills" / "productivity" / "grilling"
        )
        nested.mkdir(parents=True)
        (nested / "SKILL.md").write_text("# grilling", encoding="utf-8")

        assert materialize_community_skill_tree(
            repo,
            community_submodule_rel=".harness/community/skills",
            skill_name="grilling",
            runtime_roots=RUNTIMES,
            apply=True,
        )
        assert hub_skill_present(repo, "grilling")
        assert runtime_skill_present(repo, "grilling", ".agents/skills")
        assert runtime_skill_present(repo, "grilling", ".claude/skills")


class TestSlashList:
    def test_formats_slash_commands(self):
        assert slash_list(["ground-spec", "pre-implement"]) == (
            "`/ground-spec`, `/pre-implement`"
        )
