"""Walking-skeleton v3 factory: REVIEWERS, folders, pin, readiness (#95-#98, #101)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from launchpad.harness.skills_resolve import resolve_gate_resources
from launchpad.schema.governance import GovernanceSchema, SchemaError
from launchpad.v3.contract import load_lock
from launchpad.v3.folders import artifact_layout, seed_artifact_folders
from launchpad.v3.pin import PIN_CONTRACT, PIN_REF, load_pin_decision
from launchpad.v3.readiness import check_governed_readiness
from launchpad.v3.reviewers import (
    ReviewersError,
    generate_codeowners,
    parse_reviewers,
    render_reviewers,
)
from launchpad.v3.ruleset import (
    github_ruleset_body,
    merge_status_check_apps,
    require_mandate_check_app,
    ruleset_payload,
)
from launchpad.v3.scaffold import seed_governed_repo

V3 = Path(__file__).resolve().parent / "fixtures" / "prayog-skills-v3"
REPO_ROOT = Path(__file__).resolve().parents[1]
PIN_FILE = REPO_ROOT / "decisions" / "pin-prayog-skills-v3.yaml"
TRACKER = {"kind": "github", "project": "Mandate sandbox"}
SEED_ROLES = {
    "intent-decider": "v3live-owners",
    "design-decider": "v3live-owners",
    "release-decider": "v3live-owners",
    "housekeeping-decider": "v3live-owners",
}


def _labels(profile: str) -> list[str]:
    labels, _roles = resolve_gate_resources(V3, profile)
    return [item["name"] for item in labels]


def _ready(
    tmp_path: Path,
    role: str = "service",
    *,
    enforcement_profile: str = "github",
) -> Path:
    profile = "meta-pm" if role == "meta" else "python-backend"
    seed_governed_repo(
        tmp_path,
        role=role,
        labels=_labels(profile),
        enforcement_profile=enforcement_profile,
        apply=True,
        org="drivestream-lab",
        delivery_roles=SEED_ROLES,
        known_teams={"v3live-owners"},
    )
    return tmp_path


PACKAGED_PIN_FILE = REPO_ROOT / "launchpad" / "decisions" / "pin-prayog-skills-v3.yaml"


def test_pin_decision_records_v3_tag():
    decision = load_pin_decision(PIN_FILE)
    assert decision["ref"] == PIN_REF
    assert decision["delivery_contract"] == PIN_CONTRACT
    assert decision["ticket"] == 96


def test_packaged_pin_decision_matches_repo_root_copy():
    assert PIN_FILE.is_file()
    assert PACKAGED_PIN_FILE.is_file()
    assert PIN_FILE.read_text(encoding="utf-8") == PACKAGED_PIN_FILE.read_text(
        encoding="utf-8"
    )


def test_catch_all_blocking_rejected():
    with pytest.raises(ReviewersError, match="catch-all blocking"):
        parse_reviewers("* @x blocking\n")


def test_codeowners_from_blocking_only():
    entries = parse_reviewers(
        "docs/spec/ @tech-lead blocking\n"
        "* @product-manager advisory\n"
        ".github/workflows/ @platform-engineer blocking\n"
    )
    text = generate_codeowners(entries)
    assert "docs/spec/ @tech-lead" in text
    assert ".github/workflows/ @platform-engineer" in text
    assert "* @product-manager" not in text
    assert "Thresholds and advisory" in text


def test_deleting_blocking_entry_removes_codeowners_line():
    before = parse_reviewers(
        "src/payments/** @security-engineer blocking threshold=2\n"
        ".github/workflows/ @platform-engineer blocking\n"
    )
    after = parse_reviewers(".github/workflows/ @platform-engineer blocking\n")
    assert "src/payments/** @security-engineer" in generate_codeowners(before)
    assert "src/payments/** @security-engineer" not in generate_codeowners(after)


def test_ruleset_payload_mandate_and_github():
    mandate = ruleset_payload("mandate")
    github = ruleset_payload("github")
    assert mandate["bypass"] == []
    assert mandate["merge_method"] == "merge-commit-only"
    assert "mandate/gate-decision" in mandate["required_status_checks"]
    assert github["required_status_checks"] == []
    assert github["required_approvals"] == 1
    assert github["require_code_owner_reviews"] is True
    assert github["allowed_merge_methods"] == ["merge"]
    body = github_ruleset_body("github")
    pr_rule = next(item for item in body["rules"] if item["type"] == "pull_request")
    assert pr_rule["parameters"]["allowed_merge_methods"] == ["merge"]
    assert pr_rule["parameters"]["require_code_owner_review"] is True
    assert pr_rule["parameters"]["required_approving_review_count"] == 1
    assert body["bypass_actors"] == []
    assert not any(item["type"] == "required_status_checks" for item in body["rules"])




def test_github_ruleset_body_binds_optional_app():
    body = github_ruleset_body(
        "mandate", check_apps={"mandate/gate-decision": 4242}
    )
    checks_rule = next(
        item for item in body["rules"] if item["type"] == "required_status_checks"
    )
    checks = checks_rule["parameters"]["required_status_checks"]
    assert checks == [{"context": "mandate/gate-decision", "integration_id": 4242}]


def test_merge_status_check_apps_keeps_existing_integration_id():
    body = github_ruleset_body("mandate")
    existing = {
        "rules": [
            {
                "type": "required_status_checks",
                "parameters": {
                    "required_status_checks": [
                        {"context": "mandate/gate-decision", "integration_id": 99}
                    ]
                },
            }
        ]
    }
    merged = merge_status_check_apps(body, existing)
    checks_rule = next(
        item for item in merged["rules"] if item["type"] == "required_status_checks"
    )
    assert checks_rule["parameters"]["required_status_checks"] == [
        {"context": "mandate/gate-decision", "integration_id": 99}
    ]



def test_profile_scoped_labels_are_not_the_full_vocabulary():
    meta = _labels("meta-pm")
    app = _labels("python-backend")
    assert len(meta) != 32
    assert len(app) != 32
    assert "prd/approved" in meta
    assert "spec/approved" not in meta
    assert "spec/approved" in app
    assert "prd/approved" not in app


def test_seed_without_labels_fails_closed(tmp_path: Path):
    with pytest.raises(ValueError, match="profile-scoped labels"):
        seed_governed_repo(
            tmp_path,
            role="service",
            labels=[],
            enforcement_profile="github",
            apply=True,
            org="drivestream-lab",
            delivery_roles=SEED_ROLES,
            known_teams={"v3live-owners"},
        )


def test_seeded_github_service_repo_is_ready(tmp_path: Path):
    repo = _ready(tmp_path, "service")
    errors = check_governed_readiness(
        repo,
        role="service",
        expected_labels=_labels("python-backend"),
        enforcement_profile="github",
        tracker=TRACKER,
        declared_role="service",
        stack_profile="python-backend",
    )
    assert errors == []
    for rel in artifact_layout(load_lock(), "service")[0]:
        assert (repo / rel).is_dir()
    assert (repo / "tests/quarantine.yaml").is_file()
    verify = (repo / ".github/workflows/mandate-verify.yml").read_text(encoding="utf-8")
    assert "verify.yml@main" not in verify
    assert "workflow_dispatch" in verify
    assert "github profile" in verify
    deploy = (repo / ".github/workflows/deploy-stub.yml").read_text(encoding="utf-8")
    for field in ("commit", "environment", "started-at", "finished-at", "result"):
        assert field in deploy
    assert ".slice(0, 140)" in deploy


def test_seeded_mandate_repo_skips_verify_and_deploy(tmp_path: Path):
    repo = _ready(tmp_path, "service", enforcement_profile="mandate")
    errors = check_governed_readiness(
        repo,
        role="service",
        expected_labels=_labels("python-backend"),
        enforcement_profile="mandate",
        tracker=TRACKER,
        declared_role="service",
        stack_profile="python-backend",
        status_check_apps={"mandate/gate-decision": 4242},
    )
    assert errors == []
    assert not (repo / ".github/workflows/mandate-verify.yml").is_file()
    assert not (repo / ".github/workflows/deploy-stub.yml").is_file()


def test_readiness_rejects_branch_pin(tmp_path: Path):
    repo = _ready(tmp_path, "service")
    pin = repo / ".harness-pin.yaml"
    pin.write_text(
        "profile: python-backend\n"
        "delivery_contract: sdd-delivery/v3\n"
        "role: service\n"
        "agent_skills:\n"
        "  repo: drivestream-lab/prayog-skills\n"
        "  ref: contract-v3\n",
        encoding="utf-8",
    )
    errors = check_governed_readiness(
        repo,
        role="service",
        expected_labels=_labels("python-backend"),
        enforcement_profile="github",
        tracker=TRACKER,
        declared_role="service",
        stack_profile="python-backend",
    )
    assert any("recorded tag or local_sha" in item for item in errors)


def test_seeded_meta_repo_has_meta_folders(tmp_path: Path):
    repo = _ready(tmp_path, "meta", enforcement_profile="mandate")
    errors = check_governed_readiness(
        repo,
        role="meta",
        expected_labels=_labels("meta-pm"),
        enforcement_profile="mandate",
        tracker=TRACKER,
        declared_role="meta",
        stack_profile="meta-pm",
        status_check_apps={"mandate/gate-decision": 4242},
    )
    assert errors == []
    assert (repo / "docs/prd").is_dir()
    assert not (repo / "tests/quarantine.yaml").is_file()
    assert not (repo / ".github/workflows/mandate-verify.yml").is_file()


def test_seed_does_not_restore_deleted_item_papers(tmp_path: Path):
    """#103: apply-harness must not recreate folded {id} papers."""
    prd = tmp_path / "docs" / "prd" / "INIT-GONE.md"
    prd.parent.mkdir(parents=True)
    prd.write_text("# gone\n", encoding="utf-8")
    prd.unlink()
    spec = tmp_path / "docs" / "spec" / "INIT-GONE" / "spec.md"
    spec.parent.mkdir(parents=True)
    spec.write_text("# gone\n", encoding="utf-8")
    spec.unlink()
    spec.parent.rmdir()
    seed_artifact_folders(tmp_path, "meta", apply=True)
    seed_artifact_folders(tmp_path, "service", apply=True)
    assert not prd.exists()
    assert not spec.exists()
    assert not (tmp_path / "docs" / "spec" / "INIT-GONE").exists()
    errors = check_governed_readiness(
        tmp_path,
        role="meta",
        expected_labels=_labels("meta-pm"),
        enforcement_profile="github",
        tracker=TRACKER,
        declared_role="meta",
        stack_profile="meta-pm",
    )
    assert not any("INIT-GONE" in item for item in errors)


@pytest.mark.parametrize(
    "gone,named",
    [
        ("REVIEWERS", "REVIEWERS"),
        (".github/CODEOWNERS", "CODEOWNERS"),
        ("docs/spec", "docs/spec"),
        (".github/workflows/mandate-verify.yml", "mandate-verify caller"),
        (".github/workflows/deploy-stub.yml", "deploy pipeline"),
        (".harness-pin.yaml", "v3 pin"),
        (".launchpad/labels.yaml", "labels"),
        (".launchpad/ruleset.yaml", "governed ruleset"),
    ],
)
def test_readiness_names_the_missing_item(tmp_path: Path, gone: str, named: str):
    repo = _ready(tmp_path, "service")
    target = repo / gone
    if target.is_dir():
        for child in target.iterdir():
            child.unlink()
        target.rmdir()
    else:
        target.unlink()
    errors = check_governed_readiness(
        repo,
        role="service",
        expected_labels=_labels("python-backend"),
        enforcement_profile="github",
        tracker=TRACKER,
        declared_role="service",
        stack_profile="python-backend",
    )
    assert errors, f"expected a failure naming {named}"
    assert any(named in item for item in errors)


def test_removing_one_label_is_named(tmp_path: Path):
    import yaml

    repo = _ready(tmp_path, "service")
    labels_path = repo / ".launchpad" / "labels.yaml"
    payload = yaml.safe_load(labels_path.read_text(encoding="utf-8")) or {}
    payload["labels"] = [name for name in payload.get("labels") or [] if name != "hold"]
    labels_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    errors = check_governed_readiness(
        repo,
        role="service",
        expected_labels=_labels("python-backend"),
        enforcement_profile="github",
        tracker=TRACKER,
        declared_role="service",
        stack_profile="python-backend",
    )
    assert any("label hold" in item for item in errors)


def test_v2_governance_fixtures_still_load():
    from launchpad.schema.governance import load_governance

    gov = load_governance(Path(__file__).parent / "fixtures" / "schema" / "governance-day1.yaml")
    assert gov.repos["kola-meta"].role == ""
    assert gov.profile == ""
    assert gov.tracker == {}


def test_governance_v3_fields():
    gov = GovernanceSchema(
        {
            "org": "drivestream-lab",
            "profile": "mandate",
            "status_check_apps": {"mandate/gate-decision": 4242},
            "tracker": {"kind": "github", "project": "sandbox"},
            "stack_profiles": {"meta-pm": "meta", "python-backend": "svc"},
            "teams": [{"name": "platform-engineer"}],
            "repos": {
                "mandate-sandbox-meta": {
                    "stack": "meta-pm",
                    "role": "meta",
                    "teams": ["platform-engineer"],
                }
            },
        }
    )
    assert gov.profile == "mandate"
    assert gov.status_check_apps == {"mandate/gate-decision": 4242}
    assert gov.tracker["kind"] == "github"
    assert gov.repos["mandate-sandbox-meta"].role == "meta"


def test_require_mandate_check_app_fails_when_missing():
    with pytest.raises(ValueError, match="status_check_apps"):
        require_mandate_check_app("mandate", {})
    require_mandate_check_app("github", {})
    require_mandate_check_app("mandate", {"mandate/gate-decision": 4242})


def test_mandate_readiness_names_missing_app(tmp_path: Path):
    repo = _ready(tmp_path, "service", enforcement_profile="mandate")
    errors = check_governed_readiness(
        repo,
        role="service",
        expected_labels=_labels("python-backend"),
        enforcement_profile="mandate",
        tracker=TRACKER,
        declared_role="service",
        stack_profile="python-backend",
    )
    assert any("status_check_apps mandate/gate-decision" in item for item in errors)


def test_github_readiness_rejects_mandate_check(tmp_path: Path):
    repo = _ready(tmp_path, "service", enforcement_profile="github")
    ruleset = repo / ".launchpad" / "ruleset.yaml"
    raw = yaml.safe_load(ruleset.read_text(encoding="utf-8")) or {}
    raw["required_status_checks"] = ["mandate/gate-decision"]
    ruleset.write_text(yaml.safe_dump(raw), encoding="utf-8")
    errors = check_governed_readiness(
        repo,
        role="service",
        expected_labels=_labels("python-backend"),
        enforcement_profile="github",
        tracker=TRACKER,
        declared_role="service",
        stack_profile="python-backend",
    )
    assert any("must not require mandate/gate-decision" in item for item in errors)


def test_readiness_rejects_sha_other_than_local_sha(tmp_path: Path):
    repo = _ready(tmp_path, "service")
    pin = repo / ".harness-pin.yaml"
    pin.write_text(
        "profile: python-backend\n"
        "delivery_contract: sdd-delivery/v3\n"
        "role: service\n"
        "agent_skills:\n"
        "  repo: drivestream-lab/prayog-skills\n"
        "  ref: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n",
        encoding="utf-8",
    )
    errors = check_governed_readiness(
        repo,
        role="service",
        expected_labels=_labels("python-backend"),
        enforcement_profile="github",
        tracker=TRACKER,
        declared_role="service",
        stack_profile="python-backend",
    )
    assert any("recorded tag or local_sha" in item for item in errors)


def test_governance_rejects_star_role():
    with pytest.raises(SchemaError, match="role="):
        GovernanceSchema(
            {
                "org": "acme",
                "stack_profiles": {"meta-pm": "m"},
                "teams": [{"name": "t"}],
                "repos": {"r": {"stack": "meta-pm", "role": "everything", "teams": ["t"]}},
            }
        )


ROLES = {d: "v3live-owners" for d in ("intent-decider", "design-decider", "release-decider", "housekeeping-decider")}


def test_reviewers_come_from_the_contract_for_each_repo_role():
    lock = load_lock()
    meta = render_reviewers(lock, "meta", org="drivestream-lab", delivery_roles=ROLES, known_teams={"v3live-owners"})
    svc = render_reviewers(lock, "service", org="drivestream-lab", delivery_roles=ROLES, known_teams={"v3live-owners"})
    assert "docs/prd/ @drivestream-lab/v3live-owners blocking" in meta
    assert "docs/spec/" not in meta  # a meta repo never holds a spec
    assert "docs/spec/ @drivestream-lab/v3live-owners blocking" in svc
    assert "docs/prd/" not in svc
    for text in (meta, svc):
        assert "* @drivestream-lab/v3live-owners advisory" in text
        parse_reviewers(text)  # never a blocking catch-all


def test_reviewers_need_a_team_for_every_decider_and_a_declared_team():
    lock = load_lock()
    with pytest.raises(ReviewersError, match="delivery_roles has no team for intent-decider"):
        render_reviewers(lock, "meta", org="drivestream-lab", delivery_roles={})
    with pytest.raises(ReviewersError, match="not declared"):
        render_reviewers(lock, "meta", org="drivestream-lab", delivery_roles=ROLES, known_teams={"other"})


def test_folders_come_from_the_contract():
    lock = load_lock()
    assert artifact_layout(lock, "meta")[0] == lock["repo_layout"]["meta"]["folders"]
    assert "tests/quarantine.yaml" in artifact_layout(lock, "service")[1]
