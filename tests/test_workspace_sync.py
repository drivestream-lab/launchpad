"""#183: workspace sync plans clones of the live repos beside meta and writes the MCP config (setup only)."""
import json
from pathlib import Path

from launchpad.commands import workspace_sync as ws


def setup(tmp: Path, mcp=None):
    cfg = tmp / "acme-meta" / "config"
    cfg.mkdir(parents=True)
    (cfg / "service-catalog-acme.yaml").write_text(
        "org: acme\nservices:\n  acme-meta: {stack: meta-pm}\n  acme-api: {stack: python-backend, owner: api}\n"
        "  acme-old: {stack: python-backend, owner: api, status: deprecated}\n")
    gov = {"code_access": {"integration_branch": "develop"}}
    if mcp:
        gov["code_access"]["mcp"] = mcp
    (cfg / "governance-acme.yaml").write_text(json.dumps(gov))
    (tmp / "acme-meta" / ".git").mkdir()
    return cfg


def test_plan_clones_missing_live_repos_and_fetches_existing(tmp_path):
    cfg = setup(tmp_path)
    p = ws.plan(cfg, tmp_path)
    assert {r["repo"]: r["action"] for r in p["repos"]} == {"acme-meta": "fetch", "acme-api": "clone"}
    assert p["branch"] == "develop"


def test_mcp_config_is_written_for_both_runtimes(tmp_path):
    meta = tmp_path / "m"
    meta.mkdir()
    (meta / ".mcp.json").write_text(json.dumps({"mcpServers": {"keep": {"url": "x"}}}))
    written = ws.write_mcp(meta, {"code-graph": {"url": "https://graph/mcp"}})
    assert written == [".cursor/mcp.json", ".mcp.json"]
    both = json.loads((meta / ".mcp.json").read_text())["mcpServers"]
    assert set(both) == {"keep", "code-graph"}


def test_unreadable_repos_are_a_setup_gap(tmp_path, monkeypatch, capsys):
    cfg = setup(tmp_path)
    monkeypatch.setattr(ws, "readable", lambda slug: slug.endswith("meta"))
    rc = ws.run_workspace_sync(config_dir=cfg, workspace=tmp_path, meta=tmp_path / "acme-meta", apply=False)
    out = capsys.readouterr().out
    assert rc == 1 and "NOT readable" in out and "grant read access" in out.replace("\n", " ")


def test_checkout_points_origin_head_at_the_integration_branch(tmp_path):
    """#177: after init-client a clone's origin/HEAD follows the develop default, not main."""
    import subprocess
    from launchpad.commands.init_client import _checkout
    g = lambda *a, cwd: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout
    origin = tmp_path / "o.git"
    g("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    w = tmp_path / "w"
    g("clone", "-q", str(origin), str(w), cwd=tmp_path)
    g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x", cwd=w)
    g("push", "-q", "origin", "HEAD:main", "HEAD:develop", cwd=w)
    g("remote", "set-head", "origin", "main", cwd=w)
    _checkout(w, "develop")
    assert g("symbolic-ref", "refs/remotes/origin/HEAD", cwd=w).strip() == "refs/remotes/origin/develop"
