"""#182: the service catalog on the Backstage entity model (setup only; the solution lane reads it)."""
import pytest

from launchpad.schema.catalog import CatalogSchema
from launchpad.schema.errors import SchemaError


def cat(**svc):
    return CatalogSchema({"org": "acme", "services": svc})


def test_backstage_fields_are_read_and_consumers_found():
    c = cat(**{"shop-meta": {"stack": "meta-pm", "status": "live"},
               "shop-api": {"stack": "python-backend", "owner": "api-design", "providesApis": ["ctr-01"]},
               "shop-web": {"stack": "nextjs-frontend", "owner": "web-design", "kind": "frontend",
                            "consumesApis": ["ctr-01", "ctr-05"]}})
    assert c.services["shop-meta"].type == "meta"
    assert c.services["shop-api"].providesApis == ["ctr-01"]
    assert c.consumers_of("CTR-01") == ["shop-web"]


def test_a_live_service_names_its_owner():
    with pytest.raises(SchemaError, match="has no owner"):
        cat(**{"shop-api": {"stack": "python-backend"}})
    assert cat(**{"shop-api": {"stack": "python-backend", "teams": ["api-design"]}}).services["shop-api"].owner == "api-design"


def test_contract_ids_and_types_are_checked():
    with pytest.raises(SchemaError, match="not contract ids"):
        cat(**{"shop-api": {"stack": "python-backend", "owner": "x", "providesApis": ["CTR 01"]}})
    with pytest.raises(SchemaError, match="type="):
        cat(**{"shop-api": {"stack": "python-backend", "owner": "x", "type": "widget"}})


def test_consumer_signers_come_from_the_catalog():
    from launchpad.v3.policies import consumer_signers
    c = cat(**{"shop-api": {"stack": "python-backend", "owner": "api-design", "providesApis": ["ctr-01"]},
               "shop-web": {"stack": "nextjs-frontend", "owner": "web-design", "consumesApis": ["ctr-01"]},
               "shop-billing": {"stack": "python-backend", "owner": "bill", "consumesApis": ["ctr-09"]}})
    got = consumer_signers(c, "shop-api", lambda team: {"web-design": ["web-lead"]}.get(team, []))
    assert got == {"shop-web": ["web-lead"]}
    assert consumer_signers(c, "shop-web", lambda t: []) == {}
