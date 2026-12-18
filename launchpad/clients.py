"""This machine's launchpad config, under `~/.config/launchpad/`:

- `env.d/<org>.env` — the setup token (a PAT) of one GitHub org, shared by every programme in it, and the org's
  GitHub host when it is not github.com (an Enterprise Server or a `<name>.ghe.com`). Launchpad reads no other
  token: not `gh`, not an exported GITHUB_TOKEN. `launchpad org add <org> [--host HOST]` writes it.
- `clients.yaml` — each programme's name and meta clone; its org is its setup file's, never repeated here.
  `launchpad register <name> --meta <clone>` writes it.

The programme is --meta, else --client, else LAUNCHPAD_CLIENT, else the registry's default, else its only entry.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from launchpad.github_client import GITHUB_COM

CONFIG_DIR = Path.home() / ".config" / "launchpad"
CLIENTS_FILE = CONFIG_DIR / "clients.yaml"
ENV_D_DIR = CONFIG_DIR / "env.d"
TOKEN_KEY = "GITHUB_TOKEN"
HOST_KEY = "GITHUB_HOST"


class ClientRegistryError(RuntimeError):
    pass


# ── the org's token ──────────────────────────────────────────────────────────


def token_file(org: str) -> Path:
    return ENV_D_DIR / f"{org}.env"


def _org_env(org: str) -> dict[str, str]:
    path = token_file(org)
    out: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, _, value = line.strip().removeprefix("export ").partition("=")
            if value.strip().strip("'\""):
                out[key.strip()] = value.strip().strip("'\"")
    return out


def org_token(org: str) -> str:
    """The org's setup token from env.d/<org>.env."""
    token = _org_env(org).get(TOKEN_KEY)
    if not token:
        raise ClientRegistryError(f"no setup token for the org {org} ({token_file(org)}) — run launchpad org add {org}")
    return token


def org_host(org: str) -> str:
    """The org's GitHub host from env.d/<org>.env: github.com when it names none."""
    return _org_env(org).get(HOST_KEY, GITHUB_COM)


def write_org_token(org: str, token: str, host: str = GITHUB_COM) -> Path:
    path = token_file(org)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(f"# the setup token of the GitHub org {org} (launchpad org add)\n{TOKEN_KEY}={token}\n")
        if host != GITHUB_COM:
            fh.write(f"{HOST_KEY}={host}\n")
    path.chmod(0o600)
    return path


# ── the programmes ───────────────────────────────────────────────────────────


def load_clients_registry() -> dict[str, Any]:
    """~/.config/launchpad/clients.yaml, or {} when there is none."""
    if not CLIENTS_FILE.is_file():
        return {}
    data = yaml.safe_load(CLIENTS_FILE.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ClientRegistryError(f"expected a mapping in {CLIENTS_FILE}")
    return data


def list_clients() -> list[dict[str, str]]:
    clients = load_clients_registry().get("clients") or []
    if not isinstance(clients, list):
        raise ClientRegistryError(f"clients must be a list in {CLIENTS_FILE}")
    return [{"id": str(c["id"]), "path": str(c.get("path", ""))} for c in clients if isinstance(c, dict) and c.get("id")]


def resolve_client_id(explicit: str = "") -> str | None:
    if explicit.strip():
        return explicit.strip()
    env = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
    if env:
        return env
    default = str(load_clients_registry().get("default", "")).strip()
    if default:
        return default
    clients = list_clients()
    return clients[0]["id"] if len(clients) == 1 else None


def meta_path(client_id: str) -> Path:
    """The programme's meta clone."""
    client = next((c for c in list_clients() if c["id"] == client_id), None)
    if client is None:
        known = ", ".join(c["id"] for c in list_clients()) or "(none)"
        raise ClientRegistryError(f"unknown programme {client_id!r} — known: {known}; "
                                  f"launchpad register {client_id} --meta <its meta clone>")
    path = Path(client["path"]).expanduser().resolve()
    if not path.is_dir():
        raise ClientRegistryError(f"programme {client_id!r}: {path} is not a directory — fix its path in {CLIENTS_FILE}")
    return path


def register(client_id: str, meta: Path) -> None:
    """Add the programme to clients.yaml (the default when it is the first)."""
    data = load_clients_registry()
    clients = list(data.get("clients") or [])
    meta = meta.expanduser().resolve()
    for c in clients:
        if c.get("id") == client_id:
            raise ClientRegistryError(f"{client_id} is registered already ({c.get('path')}) — edit {CLIENTS_FILE} to move it")
        if c.get("path") and Path(str(c["path"])).expanduser().resolve() == meta:
            raise ClientRegistryError(f"{meta} is registered already as {c.get('id')}")
    clients.append({"id": client_id, "path": str(meta)})
    data["clients"] = clients
    data.setdefault("default", client_id)
    CLIENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    CLIENTS_FILE.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def programmes() -> list[tuple[str, Path, Any]]:
    """Every registered programme whose meta clone holds a setup file: (name, meta clone, setup)."""
    from launchpad.setup_file import SetupError, find_setup_file, load_setup
    out = []
    for c in list_clients():
        path = Path(c["path"]).expanduser()
        try:
            out.append((c["id"], path, load_setup(find_setup_file(path))))
        except (SetupError, OSError):
            continue
    return out


def format_clients_table() -> str:
    default = str(load_clients_registry().get("default", "")).strip()
    found = {name: setup for name, _, setup in programmes()}
    clients = list_clients()
    if not clients:
        return "No programmes registered.\nlaunchpad register <name> --meta <meta clone> (docs/kickoff.md)"
    lines = ["Programmes:", ""]
    for c in clients:
        setup = found.get(c["id"])
        org = setup.org if setup else "(no setup file at its path)"
        token = ("token: yes" if token_file(setup.org).is_file() else f"token: none — launchpad org add {setup.org}") \
            if setup else ""
        lines += [f"  {c['id']}{' (default)' if c['id'] == default else ''}", f"    meta:  {c['path']}",
                  f"    org:   {org}", *([f"    {token}"] if token else []), ""]
    return "\n".join(lines + [f"Registry: {CLIENTS_FILE}", f"Tokens:   {ENV_D_DIR}/<org>.env"])
