"""doctor checks repo visibility against the org's plan, like init-client does (launchpad#172 LP-9)."""

from __future__ import annotations

import shutil
from pathlib import Path

from launchpad import doctor

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "tenant-meta" / "config"


class _Client:
    def __init__(self, *a, **kw) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a) -> None:
        pass

    def whoami(self) -> str:
        return "ops"

    def token_scopes(self):
        return None

    def rest(self, method, path, **kw):
        return {"plan": {"name": "free"}}


def test_doctor_refuses_a_private_repo_on_github_free(tmp_path: Path, monkeypatch, capsys) -> None:
    meta = tmp_path / "example-meta"
    shutil.copytree(EXAMPLE, meta / "config")
    gov = meta / "config" / "governance-example-org.yaml"
    gov.write_text(gov.read_text(encoding="utf-8").replace("visibility: public", "visibility: private", 1),
                   encoding="utf-8")
    monkeypatch.setenv("LAUNCHPAD_CLIENT", "example")
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(doctor, "resolve_client_path", lambda cid: meta)
    monkeypatch.setattr(doctor, "GitHubClient", _Client)
    assert doctor.run() == 1
    out = capsys.readouterr()
    assert "GitHub Free, which does not enforce rulesets on private repos (example-meta)" in out.err
    assert "NEXT" in out.out
    gov.write_text(gov.read_text(encoding="utf-8").replace("visibility: private", "visibility: public", 1),
                   encoding="utf-8")
    doctor.run()
    assert "repo visibility: OK" in capsys.readouterr().out
