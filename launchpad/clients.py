"""Client registry: `~/.config/launchpad/clients.yaml` names each programme's meta clone on this machine, and
`env.d/<id>.env` holds its token. The programme's other repos are cloned beside the meta clone.

The client is the explicit --client, else LAUNCHPAD_CLIENT, else the registry's default, else its only entry.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path.home() / ".config" / "launchpad"
CLIENTS_FILE = CONFIG_DIR / "clients.yaml"
ENV_D_DIR = CONFIG_DIR / "env.d"


class ClientRegistryError(RuntimeError):
    pass


def _load_dotenv_file(path: Path) -> None:
    """Load client secrets from env.d; file values win over ambient env.

    ``~/.config/launchpad/env.d/<client>.env`` is SSOT for factory PATs on
    operator machines. Ambient ``GITHUB_TOKEN`` / ``GH_TOKEN`` must not shadow
    the file (common cause of private-repo 404s when a stale shell export wins).
    """
    if not path.is_file():
        return
    ambient = os.environ.get("GITHUB_TOKEN", "")
    try:
        from dotenv import load_dotenv

        load_dotenv(path, override=True)
    except ImportError:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip("'\"")
            if key:
                os.environ[key] = value
    if ambient and os.environ.get("GITHUB_TOKEN", "") != ambient:
        print(f"note: using GITHUB_TOKEN from {path} (it wins over the exported GITHUB_TOKEN)", file=sys.stderr)


def load_clients_registry() -> dict[str, Any]:
    """~/.config/launchpad/clients.yaml, or {} when there is none."""
    if not CLIENTS_FILE.is_file():
        return {}
    data = yaml.safe_load(CLIENTS_FILE.read_text(encoding="utf-8"))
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
    """The client's meta clone."""
    client = next((c for c in list_clients() if c["id"] == client_id), None)
    if client is None:
        known = ", ".join(c["id"] for c in list_clients()) or "(none)"
        raise ClientRegistryError(f"unknown client {client_id!r} — known: {known}; edit {CLIENTS_FILE}")
    path = Path(client["path"]).expanduser().resolve()
    if not path.is_dir():
        raise ClientRegistryError(f"client {client_id!r}: {path} is not a directory — fix its path in {CLIENTS_FILE}")
    return path


def apply_client_context(explicit: str = "") -> str | None:
    """Resolve the client, load its env.d secrets, export LAUNCHPAD_CLIENT; None when no client resolves."""
    client_id = resolve_client_id(explicit)
    if client_id:
        os.environ["LAUNCHPAD_CLIENT"] = client_id
        _load_dotenv_file(ENV_D_DIR / f"{client_id}.env")
    return client_id


def format_clients_table() -> str:
    default = str(load_clients_registry().get("default", "")).strip()
    clients = list_clients()
    if not clients:
        return f"No clients configured.\nCreate {CLIENTS_FILE} — see docs/setup-file.md"
    lines = ["Configured clients:", ""]
    for c in clients:
        secrets = "yes" if (ENV_D_DIR / f"{c['id']}.env").is_file() else "no env.d file"
        lines += [f"  {c['id']}{' (default)' if c['id'] == default else ''}", f"    meta:    {c['path']}",
                  f"    secrets: {secrets}", ""]
    return "\n".join(lines + [f"Registry: {CLIENTS_FILE}", f"Secrets:  {ENV_D_DIR}/<id>.env"])
