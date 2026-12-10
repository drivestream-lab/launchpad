"""init-client — Day-1 setup for a programme (meta repo) or Day-N repo.

Pipeline (for --meta):
  1. Validate programme.yaml + governance-<org>.yaml
  2. Ensure GitHub team(s) declared for the meta repo
  3. Ensure the meta repo on GitHub
  4. Assign teams to repo
  5. Setup gitflow (the integration branch from the release branch; the integration branch is the
     GitHub default branch, where GitHub loads the policy workflows from)
  6. Ensure project board + link repo
  7. Re-ensure clients.yaml entry from programme.yaml
  8. Local git setup: init + commit config + push, or clone if no local dir
  9. Print NEXT: block

Pipeline (for --repo <name>):
  1. Validate programme.yaml + governance-<org>.yaml
  2. Ensure GitHub team(s) declared for the repo
  3. Ensure the app repo on GitHub
  4. Assign teams to repo
  5. Setup gitflow
  6. Link repo to project board
  7. Clone repo locally (if not already cloned)
  8. Print NEXT: block

All steps are idempotent — re-run after a config fix with the same flags.

``--force`` is not valid here (operators confuse it with apply-scaffold).
The CLI rejects it with a hint pointing at ``apply-scaffold --apply --force``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

from launchpad.schema import SchemaError
from launchpad.schema.catalog import load_catalog
from launchpad.schema.governance import load_governance
from launchpad.schema.programme import load_programme
from launchpad.clients import (
    CLIENTS_FILE,
    CONFIG_DIR,
    resolve_programme_workspace,
)
from launchpad.ui import print_next_box
from launchpad.v3.policy_eval import POLICY_JSON


def _find_config(config_dir: Path, pattern: str) -> Path | None:
    matches = list(config_dir.glob(pattern))
    return matches[0] if matches else None


def _load_all_schemas(config_dir: Path) -> tuple[Any, Any, Any]:
    prog_path = config_dir / "programme.yaml"
    if not prog_path.is_file():
        raise SchemaError(
            f"programme.yaml not found in {config_dir}",
            hint="Run 'launchpad onboard interview' first",
        )
    prog = load_programme(prog_path)

    gov_path = _find_config(config_dir, f"governance-*.yaml")
    if gov_path is None:
        raise SchemaError(
            f"governance-<org>.yaml not found in {config_dir}",
            hint="Run 'launchpad onboard interview' first",
        )
    gov = load_governance(gov_path)

    cat_path = _find_config(config_dir, f"service-catalog-*.yaml")
    if cat_path is None:
        raise SchemaError(
            f"service-catalog-<org>.yaml not found in {config_dir}",
            hint="Run 'launchpad onboard interview' first",
        )
    cat = load_catalog(cat_path)

    return prog, gov, cat


def _patch_clients_yaml(slug: str, meta_path: Path, *, workspace: Path | None = None) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if CLIENTS_FILE.is_file():
        with CLIENTS_FILE.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    else:
        data = {}
    if not isinstance(data, dict):
        data = {}
    clients: list[dict[str, Any]] = data.get("clients") or []
    if not isinstance(clients, list):
        clients = []
    existing = next(
        (c for c in clients if isinstance(c, dict) and c.get("id") == slug),
        None,
    )
    ws = workspace if workspace is not None else meta_path.parent
    if existing and str(existing.get("workspace") or "").strip():
        # Preserve an explicit local workspace if the operator already set one
        ws_value = str(existing["workspace"]).strip()
    else:
        ws_value = str(ws)
    entry = {
        "id": slug,
        "path": str(meta_path),
        "workspace": ws_value,
        "forge": "github",
    }
    clients = [c for c in clients if not (isinstance(c, dict) and c.get("id") == slug)]
    clients.append(entry)
    data["clients"] = clients
    with CLIENTS_FILE.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False, default_flow_style=False)


def _setup_local_repo(
    repo_path: Path,
    org: str,
    repo_name: str,
    release_branch: str,
    *,
    dry_run: bool,
) -> bool:
    """Ensure repo_path is a local git clone of org/repo_name. False when it could not.

    Three cases:
      A) repo_path already has .git/  → nothing to do (idempotent)
      B) repo_path is a plain dir     → git init, commit, set remote, push
      C) repo_path does not exist     → git clone from GitHub
    """
    remote_url = f"https://github.com/{org}/{repo_name}.git"

    if (repo_path / ".git").is_dir():
        print(f"  ✔  local repo already exists: {repo_path}")
        return True

    if dry_run:
        if repo_path.is_dir():
            print(f"  [dry-run] git init + push config → {remote_url}")
        else:
            print(f"  [dry-run] git clone {remote_url} → {repo_path}")
        return True

    def _run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)

    if repo_path.is_dir():
        # Case B: plain dir from onboard interview — init + push config files
        print(f"  Initialising git in existing directory: {repo_path}")
        _run(["git", "init", "-b", release_branch], repo_path)
        _run(["git", "remote", "add", "origin", remote_url], repo_path)

        # Stage everything (config/ files written by interview)
        _run(["git", "add", "."], repo_path)

        # Only commit if there is something staged
        staged = _run(["git", "diff", "--cached", "--name-only"], repo_path)
        if staged.stdout.strip():
            _run(
                ["git", "commit", "-m", "chore: initial config from launchpad onboard interview"],
                repo_path,
            )
            # The repo was created with an initial commit: put the config on top of it.
            _run(["git", "fetch", "origin", release_branch], repo_path)
            if _run(["git", "rev-parse", "--verify", f"origin/{release_branch}"], repo_path).returncode == 0:
                rb = _run(["git", "rebase", f"origin/{release_branch}"], repo_path)
                if rb.returncode != 0:
                    _run(["git", "rebase", "--abort"], repo_path)
                    print(f"  ERROR: could not put the config on top of origin/{release_branch}: "
                          f"{rb.stderr.strip()}", file=sys.stderr)
                    return False
            result = _run(["git", "push", "-u", "origin", release_branch], repo_path)
            if result.returncode != 0:
                print(f"  ERROR: git push failed: {result.stderr.strip()}", file=sys.stderr)
                print(f"  Fix and re-run: cd {repo_path} && git push -u origin {release_branch}", file=sys.stderr)
                return False
            print(f"  ✔  committed config/ and pushed to {remote_url}")
        else:
            print(f"  ✔  git init done (nothing to commit yet)")
        return True
    else:
        # Case C: directory does not exist — clone the (empty) repo from GitHub
        repo_path.parent.mkdir(parents=True, exist_ok=True)
        print(f"  Cloning {remote_url} → {repo_path} …")
        result = subprocess.run(
            ["git", "clone", remote_url, str(repo_path)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            print(f"  ERROR: git clone failed: {result.stderr.strip()}", file=sys.stderr)
            print(f"  Clone manually: git clone {remote_url} {repo_path}", file=sys.stderr)
            return False
        else:
            print(f"  ✔  cloned {remote_url} → {repo_path}")
    return True


def _checkout(repo_path: Path, branch: str) -> None:
    """Leave the clone on the integration branch (where the next pull requests start), unless it has
    uncommitted changes."""
    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=repo_path, capture_output=True, text=True)

    if not (repo_path / ".git").is_dir():
        return
    # origin/HEAD follows the default branch init-client just set (a clone taken before still points at main)
    if git("fetch", "origin", branch).returncode == 0:
        git("remote", "set-head", "origin", branch)
    if git("branch", "--show-current").stdout.strip() == branch:
        return
    if git("status", "--porcelain").stdout.strip():
        print(f"  [–] the clone has uncommitted changes; switch to {branch} yourself: git -C {repo_path} switch {branch}")
        return
    git("fetch", "origin", branch)
    if git("checkout", "-B", branch, f"origin/{branch}").returncode == 0:
        print(f"  ✔  checked out {branch}")
    else:
        print(f"  [–] could not check out {branch}: git -C {repo_path} switch {branch}")


INIT_CLIENT_FORCE_HINT = (
    "ERROR: --force is not valid for init-client.\n"
    "  Use it on apply-scaffold after the local clone exists:\n"
    "\n"
    "    launchpad --client <id> apply-scaffold --meta --apply --force\n"
    "    launchpad --client <id> apply-scaffold --repo <name> --apply --force"
)


def run_init_client(
    *,
    meta: bool = False,
    repo_name: str = "",
    apply: bool = False,
    dry_run: bool = True,
    force: bool = False,
    config_dir: Path | None = None,  # None only in tests — main() always resolves via clients.yaml
    client_id: str | None = None,
) -> int:
    if force:
        print(INIT_CLIENT_FORCE_HINT, file=sys.stderr)
        return 1
    if not meta and not repo_name:
        print("ERROR: pass --meta or --repo <name>", file=sys.stderr)
        return 1

    if config_dir is None:
        # Should not reach here — main() blocks client-less commands early.
        raise RuntimeError("config_dir not resolved — pass --client <id> or run launchpad onboard interview")
    cdir = config_dir

    try:
        prog, gov, cat = _load_all_schemas(cdir)
    except SchemaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    org = prog.org
    slug = prog.programme_slug
    dr = dry_run or not apply
    ws = resolve_programme_workspace(client_id=client_id, config_dir=cdir)

    from launchpad.forge.providers.github import GitHubForgeProvider

    targets: list[str] = []
    if meta:
        targets = [prog.meta_repo]
    else:
        if repo_name not in gov.repos:
            print(f"ERROR: repo '{repo_name}' is not declared in governance-{org}.yaml", file=sys.stderr)
            print(f"  Known repos: {sorted(gov.repos)}", file=sys.stderr)
            return 1
        targets = [repo_name]

    policy = gov.policy
    release_branch = str(policy.get("release_branch", "main"))
    integration_branch = str(policy.get("integration_branch", "develop"))

    # Preflight: token scopes and visibility vs the org's plan (fail before creating anything)
    if os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"):
        from launchpad.github_client import GitHubClient
        from launchpad.preflight import token_scope_problems, visibility_problems
        from launchpad.clients import ENV_D_DIR
        env_file = str(ENV_D_DIR / f"{os.environ.get('LAUNCHPAD_CLIENT', '').strip() or slug}.env")
        with GitHubClient(dry_run=False) as client:
            problems = token_scope_problems(client, env_file) + visibility_problems(
                client, org, {t: gov.repos[t].visibility for t in targets if t in gov.repos})
        if problems:
            for prob in problems:
                print(f"ERROR: {prob}", file=sys.stderr)
            again = f"launchpad init-client {'--meta' if meta else '--repo ' + repo_name}{'' if dr else ' --apply'}"
            print_next_box([f"{problems[0].split(' — ', 1)[-1]}, then: {again}"])
            return 1
    elif not dr:
        print("ERROR: GITHUB_TOKEN is not set", file=sys.stderr)
        return 1

    with GitHubForgeProvider(dry_run=dr) as forge:
        # Ensure project board (for all targets, use a shared board)
        board_id = ""
        if gov.project_board.get("enabled"):
            board_name = str(gov.project_board.get("name") or prog.programme)
            if not dr:
                print(f"  Ensuring project board: {board_name}")
            board_id = forge.ensure_project_board(org, board_name)
            if dr and (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")):
                from launchpad.github_client import GitHubClient
                from launchpad.github_ops import _project_number_by_title, ensure_board_columns, ensure_board_fields
                from launchpad.v3.contract import load_lock
                states = load_lock()["board"]["states"]
                with GitHubClient(dry_run=False) as client:
                    number = _project_number_by_title(client, org, board_name)
                    if number is not None:  # the plan names the Status options the apply sets
                        ensure_board_columns(client, org, number, states, apply=False)
                        ensure_board_fields(client, org, number, load_lock(), apply=False)
                    else:
                        print(f"  [dry-run] Board columns ← {', '.join(states)} (contract board.states)")
            elif dr:
                from launchpad.v3.contract import load_lock
                print(f"  [dry-run] Board columns ← {', '.join(load_lock()['board']['states'])} (contract board.states)")
            if not dr:
                from launchpad.github_client import GitHubClient
                from launchpad.github_ops import _project_number_by_title
                from launchpad.programme.board_binding import (
                    persist_project_board_fields,
                    project_board_url,
                )

                gov_path = _find_config(cdir, "governance-*.yaml")
                with GitHubClient(dry_run=False) as client:
                    number = _project_number_by_title(client, org, board_name)
                    if number is not None:  # the contract's ticket states are the board's Status options
                        from launchpad.github_ops import ensure_board_columns, ensure_board_fields
                        from launchpad.v3.contract import load_lock
                        ensure_board_columns(client, org, number, load_lock()["board"]["states"])
                        ensure_board_fields(client, org, number, load_lock())
                if gov_path is not None and number is not None:
                    url = project_board_url(org, number)
                    if persist_project_board_fields(gov_path, number=number, url=url):
                        print(
                            f"  ✔  recorded project_board.number {number} in {gov_path.name}"
                        )

        for target_repo in targets:
            repo_cfg = gov.repos.get(target_repo)
            if repo_cfg is None:
                print(f"  WARN: {target_repo} not in governance — skipping", file=sys.stderr)
                continue

            print(f"\ninit-client  →  {org}/{target_repo}")

            # 1. Teams
            for team_name in repo_cfg.teams:
                team_entry = next((t for t in gov.teams if t.name == team_name), None)
                desc = team_entry.description if team_entry else ""
                privacy = team_entry.privacy if team_entry else "closed"
                forge.ensure_team(org, team_name, description=desc, privacy=privacy)
                if team_entry and team_entry.members:
                    forge.ensure_team_members(org, team_name, team_entry.members)

            # 2. Repo
            forge.ensure_repo(
                org,
                target_repo,
                description=repo_cfg.description,
                visibility=repo_cfg.visibility,
            )

            # 3. Assign teams
            for team_name in repo_cfg.teams:
                forge.add_team_to_repo(org, target_repo, team_name)

            # 4. Local clone / Day-0 config pushed onto the release branch first, so the
            #    integration branch starts from it
            local = (ws / prog.meta_repo) if meta else (ws / target_repo)
            if not _setup_local_repo(local, org, target_repo, release_branch, dry_run=dr):
                return 1

            # 5. Gitflow — the integration branch from the release branch, and the integration
            #    branch as GitHub's default (GitHub loads pull_request_target, issue_comment and
            #    workflow_run workflows from the default branch: the policy checks live there).
            #    Branch rules come from the contract's rulesets (launchpad apply-rulesets).
            if integration_branch != release_branch:
                forge.ensure_branch(org, target_repo, integration_branch, from_branch=release_branch)
            forge.ensure_default_branch(org, target_repo, integration_branch)
            if not dr:
                _checkout(local, integration_branch)

            # 5. Link to board
            if board_id:
                forge.link_repo_to_project(org, target_repo, board_id)

    # 6. Re-ensure clients.yaml + local git setup (meta only)
    if meta:
        meta_path = ws / prog.meta_repo
        _patch_clients_yaml(slug, meta_path, workspace=ws)
        if dr:
            print(f"  [dry-run] ensure clients.yaml entry: id={slug}")
        else:
            print(f"  ✔  ~/.config/launchpad/clients.yaml  (id={slug})")


    # NEXT step: a dry run's next step is its own apply
    if dr:
        print_next_box([f"launchpad init-client {'--meta' if meta else '--repo ' + repo_name} --apply"])
        return 0
    flag = "--meta" if meta else f"--repo {repo_name}"
    local = ws / (prog.meta_repo if meta else repo_name)
    if (local / POLICY_JSON).is_file():  # a re-run: the harness is already applied, status names what is left
        print_next_box([f"launchpad status {flag}   (the harness is already applied; status names anything left)"])
        return 0
    if meta:
        sca_path = _find_config(cdir, "scaffold-*.yaml")
        scaffold_enabled = False
        if sca_path and sca_path.is_file():
            try:
                from launchpad.schema.scaffold import load_scaffold
                sca = load_scaffold(sca_path)
                scaffold_enabled = sca.meta is not None and sca.meta.enabled
            except SchemaError:
                pass

        if scaffold_enabled:
            print_next_box(["launchpad apply-scaffold --meta --apply"])
        else:
            print_next_box([
                "Option A — skip scaffold (no foundation template):",
                "launchpad apply-harness --meta --apply",
                "",
                "Option B — scaffold from a cookiecutter template first:",
                f"Edit config/scaffold-{org}.yaml",
                "Set meta.enabled: true, template, ref, context",
                "launchpad apply-scaffold --meta --apply",
            ])
    else:
        sca_path = _find_config(cdir, "scaffold-*.yaml")
        on = False
        if sca_path and sca_path.is_file():
            try:
                from launchpad.schema.scaffold import load_scaffold
                entry = load_scaffold(sca_path).repos.get(repo_name)
                on = bool(entry and entry.enabled)
            except SchemaError:
                pass
        print_next_box([f"launchpad apply-scaffold --repo {repo_name} --apply --force" if on
                        else f"launchpad apply-harness --repo {repo_name} --apply"])

    return 0
