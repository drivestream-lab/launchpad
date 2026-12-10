"""ServiceCatalog schema — service map for the programme.

File: config/service-catalog-<org>.yaml
Kind: ServiceCatalog

The catalog is REQUIRED.  On day 1 only the meta repo is a live entry.
App repos are placed as YAML comments (examples) and promoted to live
entries once they are scaffolded or onboarded.

Fields
------
org             Must match programme.yaml org.
services        Map of repo slug → ServiceEntry.
  stack         Required.  Must match a stack_profiles key in governance.
  description   Short description of the service.
  status        "live" | "planned" | "deprecated" (default: "live").
  teams         List of owning teams (informational, not enforced here).
  links         Free-form dict of named URLs (docs, dashboard, runbook, etc.).

  rc.9 (#182) — the Backstage entity model, which the solution lane reads to
  find the repos a change touches (Backstage catalogs and MCPs read the same names):
  owner         The owning team (a governance team).
  type          "service" | "meta" | "library" | "infra" (default: from the stack).
  kind          What the repo is: "backend" | "frontend" | "mobile" | "library" | …
  domain        The business domain it belongs to.
  providesApis  Contracts this repo provides (ids like "ctr-01").
  consumesApis  Contracts this repo consumes.
  dependsOn     Other repos or resources it depends on.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from launchpad.schema.errors import SchemaError

API_VERSION = "launchpad/v1"
KIND = "ServiceCatalog"

_VALID_STATUS = {"live", "planned", "deprecated"}
_VALID_TYPE = {"service", "meta", "library", "infra"}
_API_ID = __import__("re").compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")


class ServiceEntry:
    def __init__(self, name: str, raw: dict[str, Any], *, path: str = "") -> None:
        stack = str(raw.get("stack") or "").strip()
        if not stack:
            raise SchemaError(
                f"service-catalog.services.{name!r} missing required field 'stack'",
                path=path,
                hint="Set stack: to the repo's stack profile (e.g. 'python-backend')",
            )
        self.name = name
        self.stack = stack
        self.description = str(raw.get("description") or "").strip()
        status = str(raw.get("status") or "live").strip().lower()
        if status not in _VALID_STATUS:
            raise SchemaError(
                f"service-catalog.services.{name!r} status={status!r} is invalid",
                path=path,
                hint=f"Use one of: {sorted(_VALID_STATUS)}",
            )
        self.status = status
        self.teams: list[str] = list(raw.get("teams") or [])
        self.links: dict[str, str] = {
            k: str(v) for k, v in (raw.get("links") or {}).items()
        }
        # rc.9 (#182): Backstage entity fields
        self.owner = str(raw.get("owner") or (self.teams[0] if self.teams else "")).strip()
        default_type = "meta" if stack == "meta-pm" else "service"
        self.type = str(raw.get("type") or default_type).strip()
        if self.type not in _VALID_TYPE:
            raise SchemaError(f"service-catalog.services.{name!r} type={self.type!r} is invalid", path=path,
                              hint=f"Use one of: {sorted(_VALID_TYPE)}")
        self.kind = str(raw.get("kind") or "").strip()
        self.domain = str(raw.get("domain") or "").strip()
        for field in ("providesApis", "consumesApis", "dependsOn"):
            vals = raw.get(field) or []
            if not isinstance(vals, list) or not all(isinstance(v, str) for v in vals):
                raise SchemaError(f"service-catalog.services.{name!r} {field} must be a list of names", path=path,
                                  hint=f"e.g. {field}: [ctr-01]")
            if field != "dependsOn":
                bad = [v for v in vals if not _API_ID.match(v)]
                if bad:
                    raise SchemaError(f"service-catalog.services.{name!r} {field} {bad} are not contract ids",
                                      path=path, hint="Contract ids are lower case, e.g. ctr-01 (CTR-01 in the solution)")
            setattr(self, field, list(vals))
        if self.status == "live" and self.type != "meta" and not self.owner:
            raise SchemaError(f"service-catalog.services.{name!r} has no owner", path=path,
                              hint="Set owner: to the team that owns the repo (Backstage spec.owner)")


class CatalogSchema:
    """Validated, normalised representation of service-catalog-<org>.yaml."""

    def __init__(self, raw: dict[str, Any], *, path: str = "") -> None:
        self._path = path
        self.org: str = ""
        self.services: dict[str, ServiceEntry] = {}
        self._validate(raw)

    def _validate(self, raw: dict[str, Any]) -> None:
        p = self._path

        org = str(raw.get("org") or "").strip()
        if not org:
            raise SchemaError(
                "service-catalog YAML missing required field 'org'",
                path=p,
                hint="Set org: to match your programme.yaml org",
            )
        self.org = org

        services_raw = raw.get("services") or {}
        if not isinstance(services_raw, dict):
            raise SchemaError("'services' must be a mapping", path=p)

        if len(services_raw) == 0:
            raise SchemaError(
                "service-catalog must contain at least one entry in 'services'",
                path=p,
                hint="Add your meta repo as the first live service — see the examples below",
            )

        for svc_name, svc_data in services_raw.items():
            if not isinstance(svc_data, dict):
                raise SchemaError(f"services.{svc_name!r} must be a mapping", path=p)
            self.services[svc_name] = ServiceEntry(svc_name, svc_data, path=p)

    @property
    def live_services(self) -> list[ServiceEntry]:
        return [s for s in self.services.values() if s.status == "live"]

    def consumers_of(self, api: str) -> list[str]:
        """The repos that declare they consume a contract (Backstage consumesApis)."""
        return sorted(n for n, s in self.services.items() if api.lower() in [a.lower() for a in s.consumesApis])


def load_catalog(path: str | Path) -> CatalogSchema:
    """Load and validate a service-catalog-<org>.yaml from *path*."""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise SchemaError(f"Service catalog YAML not found: {p}")
    with p.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    if not isinstance(raw, dict):
        raise SchemaError(f"Service catalog YAML must be a YAML mapping: {p}")
    return CatalogSchema(raw, path=str(p))
