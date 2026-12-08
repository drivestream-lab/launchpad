"""apply-harness checks the integration branch before it writes anything, and its plan names every write
(launchpad#172 LP-8)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from launchpad.commands import apply_harness

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "tenant-meta" / "config"


@pytest.fixture
def meta(tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
    cdir = tmp_path / "example-meta" / "config"
    shutil.copytree(EXAMPLE, cdir)
    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    return cdir, tmp_path / "example-meta"


class _NoIntegration:
    """GitHub: the repo's default branch is main and develop does not exist."""

    def __init__(self, *a, **kw) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a) -> None:
        pass

    def rest(self, method, path, **kw):
        if path.endswith("/branches/develop"):
            raise RuntimeError(404)
        return {"default_branch": "main"}


@pytest.mark.parametrize("apply", [False, True])
def test_a_missing_integration_branch_is_refused_before_anything_is_written(meta, monkeypatch, capsys,
                                                                            apply: bool) -> None:
    cdir, repo = meta
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr("launchpad.github_client.GitHubClient", _NoIntegration)
    called = []
    monkeypatch.setattr(apply_harness, "_apply_harness_to_repo", lambda *a, **kw: called.append(1) or 0)
    rc = apply_harness.run_apply_harness(meta=True, apply=apply, config_dir=cdir, workspace=repo.parent)
    captured = capsys.readouterr()
    assert rc == 1 and not called  # nothing seeded behind the failing exit code
    assert not (repo / ".launchpad-version").exists()
    assert "the integration branch develop does not exist" in captured.err and "nothing was changed" in captured.err
    assert "NEXT" in captured.out and "init-client --meta --apply" in captured.out


def test_the_plan_names_the_launchpad_version_file(meta, monkeypatch, capsys) -> None:
    cdir, repo = meta
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setattr(apply_harness, "_apply_harness_to_repo", lambda *a, **kw: 0)
    assert apply_harness.run_apply_harness(meta=True, apply=False, config_dir=cdir, workspace=repo.parent) == 0
    from launchpad import __version__
    assert f"[dry-run] .launchpad-version {__version__}" in capsys.readouterr().out
    assert not (repo / ".launchpad-version").exists()


def _behind(tmp_path: Path, monkeypatch, target_contract: str):
    """A clone whose prayog-skills checkout is an old commit (contract v2) while the pin lands on a newer one."""
    import subprocess
    from types import SimpleNamespace

    from launchpad.schema.harness import load_harness
    from launchpad.v3 import contract

    h = load_harness(EXAMPLE / "harness-example-org.yaml")
    profile = h.profiles["meta-pm"]
    repo = tmp_path / "example-meta"
    sub = repo / "prayog-skills"
    sub.mkdir(parents=True)
    (sub / "delivery-contract.yaml").write_text("id: sdd-delivery\nversion: 2\n", encoding="utf-8")
    for args in (["init", "-q"], ["-c", "user.email=t@e", "-c", "user.name=t", "commit", "-q", "--allow-empty",
                                  "-m", "old"]):
        subprocess.run(["git", *args], cwd=sub, check=True, capture_output=True)
    skill = SimpleNamespace(org="acme", repo="prayog-skills", ref="contract-v3")
    monkeypatch.setattr(apply_harness, "_resolve_profile_skill_refs", lambda p, channel: [(skill, "contract-v3")])
    lock = {**contract.load_lock(), "contract": target_contract}
    monkeypatch.setattr(contract, "target_lock", lambda *a, **kw: ("b" * 40, lock, ""))
    for name in ("install_community_skills", "copy_harness_profile", "_seed_harness_pin", "_seed_agents_md",
                 "_seed_claude_md", "_seed_gitignore_harness", "_seed_delivery_workflows", "_seed_v3_governed"):
        monkeypatch.setattr(apply_harness, name, lambda *a, **kw: [])
    monkeypatch.setattr(apply_harness, "_resolve_v3_labels", lambda *a, **kw: None)
    return lambda: apply_harness._apply_harness_to_repo(
        repo, profile, "meta-pm", "example-org", "sdd-delivery/v3", target="example-meta", meta_repo="example-meta",
        apply=False, repo_role="meta", channel="pre-release")


def test_a_dry_run_behind_the_tip_reads_the_target_contract(tmp_path, monkeypatch, capsys) -> None:
    """LP-8: the old checkout's contract (v2) is not the plan's: the dry run reads the commit the pin lands on and
    exits 0."""
    from launchpad.v3 import contract
    try:
        assert _behind(tmp_path, monkeypatch, "sdd-delivery/v3")() == 0
    finally:
        contract._OVERRIDE = None
    out = capsys.readouterr()
    assert "tip moves" in out.out and "[dry-run] delivery contract: sdd-delivery/v3 (at bbbbbbb)" in out.out
    assert "mismatch" not in out.err


def test_a_dry_run_refuses_a_target_whose_contract_differs(tmp_path, monkeypatch, capsys) -> None:
    from launchpad.v3 import contract
    try:
        assert _behind(tmp_path, monkeypatch, "sdd-delivery/v4")() == 1
    finally:
        contract._OVERRIDE = None
    out = capsys.readouterr()
    assert "prayog-skills at bbbbbbb provides 'sdd-delivery/v4' — nothing was changed" in out.err and "NEXT" in out.out
