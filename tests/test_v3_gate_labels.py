"""v3 delivery-contract fixture is readable by apply-gates without v2 labels."""

from __future__ import annotations

from pathlib import Path

from launchpad.harness.skills_resolve import resolve_delivery_contract, resolve_gate_resources

V3 = Path(__file__).resolve().parent / "fixtures" / "prayog-skills-v3"
V2_LABELS = {"impact-map-lgtm", "spec-lgtm", "wave-accepted"}


def test_v3_fixture_contract_id():
    assert resolve_delivery_contract(V3) == "sdd-delivery/v3"


def test_v3_meta_labels_are_profile_scoped():
    labels, roles = resolve_gate_resources(V3, "meta-pm")
    names = {item["name"] for item in labels}
    assert "prd/approved" in names
    assert "prd/revised" in names
    assert "kind/initiative" in names
    assert "hold" in names
    assert "spec/approved" not in names
    assert names.isdisjoint(V2_LABELS)
    assert roles["prd"] == "intent-decider"
    assert roles["closure"] == "housekeeping-decider"


def test_v3_app_labels_exclude_prd_gate():
    labels, roles = resolve_gate_resources(V3, "python-backend")
    names = {item["name"] for item in labels}
    assert "spec/approved" in names
    assert "wave/approved" in names
    assert "release/approved" in names
    assert "prd/approved" not in names
    assert names.isdisjoint(V2_LABELS)
    assert roles["spec"] == "design-decider"
    assert roles["wave"] == "release-decider"
