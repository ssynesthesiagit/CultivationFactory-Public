from __future__ import annotations

from pathlib import Path

import pytest

from app.core import Database, FoundryError, Settings, canonical_json, utcnow
from non_aspect_authority import NonAspectAuthorityService
from tests.ns1r_evidence_helpers import (
    access_evidence,
    install_authority_test_pack,
    lock_authority_test_pack,
)

ROOT = Path(__file__).resolve().parents[1]
BODY = "tianxia.path.body_refining"
QI = "tianxia.path.qi_cultivation"
SPIRIT = "tianxia.path.spirit_awakening"


def insert_project(db: Database, project_id: str, target_cl: int = 10) -> None:
    now = utcnow()
    doc = {"project_id": project_id, "working_name": project_id, "user_locks": [{"field": "target_cl", "value": target_cl}], "events": []}
    with db.transaction() as conn:
        conn.execute(
            """INSERT INTO projects(project_id,working_name,status,revision,created_at,updated_at,
               target_factory_version,target_candidate_schema_version,catalog_build_hash,
               quality_target,project_json,compatibility_projection_status,compile_status,consumer_verification_status,
               legacy_project_json,canonical_project_hash,canonical_schema_version,contract_status)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (project_id, project_id, "DRAFT", 0, now, now, "HF05ZVK-R1H", "HF05ZVK-R1F", None,
             "rival/boss", canonical_json(doc), "NOT_BUILT", "NOT_COMPILED", "NOT_VERIFIED", None, "0" * 64,
             "Tianxia.CharacterProject.v3", "legacy-unverified"),
        )
    lock_authority_test_pack(db, project_id, target_cl)


@pytest.fixture(scope="module")
def authority(tmp_path_factory) -> tuple[NonAspectAuthorityService, Database]:
    """Install the sealed test pack once per module; every test writes only its own project ids."""
    settings = Settings.from_env(ROOT, tmp_path_factory.mktemp("ns1rr1") / "data")
    settings.ensure_dirs()
    db = Database(settings)
    db.migrate()
    service = NonAspectAuthorityService(db)
    install_authority_test_pack(db, service)
    return service, db


def test_method_acquisition_dispositions(authority):
    service, _ = authority
    freely_available = []
    for method_id, method in sorted(service.methods.items()):
        without = service.method_acquisition_satisfied(method, [])
        with_exact = service.method_acquisition_satisfied(method, [{
            "authority_type": "method_access", "method_id": method_id, "source_record_id": f"proof.{method_id}",
        }])
        assert with_exact is True
        if without:
            freely_available.append((method_id, method["acquisition"]["access_tier"]))
    assert freely_available == [("METHOD-001", "OPEN_SECT_BASIC")]


def test_restricted_method_rejected_in_initialization_and_raw_save(authority):
    service, db = authority
    insert_project(db, "init-restricted")
    with pytest.raises(FoundryError) as exc:
        service.initialize_for_project("init-restricted", target_cl=5, path_ids=[BODY], method_id="METHOD-002")
    assert exc.value.code == "NS1R_METHOD_ACCESS_REQUIRED"

    insert_project(db, "raw-restricted")
    state = service.blank_state("raw-restricted", 5)
    state["known_method_ids"] = ["METHOD-002"]
    state["primary_method_id"] = "METHOD-002"
    with pytest.raises(FoundryError) as exc:
        service.save_state("raw-restricted", state)
    assert exc.value.code == "NS1R_NATIVE_SEMANTIC_MUTATION_REJECTED"
    assert any(row["code"] == "METHOD_ACQUISITION_EVIDENCE_REQUIRED" for row in exc.value.details["blockers"])


def complete_background_routes(service: NonAspectAuthorityService, background_id: str) -> dict[str, str]:
    authority = service.background_route_authority[background_id]
    route = authority["route_options"][0]
    return {
        "background_route_record_id": route["background_route_record_id"],
        "background_aspect_choice_id": route["background_aspect_choice_id"],
        "background_talent_choice_id": route["background_talent_choice_id"],
        "origin_insight_choice_id": authority["origin_insight_options"][0]["origin_insight_choice_id"],
        "ability_grant_mode_id": authority["ability_grant_modes"][0]["ability_grant_mode_id"],
        "equipment_authority_id": authority["equipment_authority_id"],
        "skills_authority_id": authority["skills_authority_id"],
        "tools_languages_trades_authority_id": authority["tools_languages_trades_authority_id"],
    }


def test_background_routes_exact_fail_closed(authority):
    service, db = authority
    open_background = next(iter(service.backgrounds.values()))
    exact = complete_background_routes(service, open_background["background_id"])
    result = service.validate_background(open_background["background_id"], selected_route_ids=exact)
    assert result["ready"] is True
    assert result["background_talent_separate_from_ordinary_talents"] is True
    fake = dict(exact, background_route_record_id="fake.route")
    assert service.validate_background(open_background["background_id"], selected_route_ids=fake)["ready"] is False


@pytest.mark.parametrize("method_id,paths,multiplier", [
    ("METHOD-081", [BODY, QI], 3),
    ("METHOD-085", [BODY, QI, SPIRIT], 5),
])
def test_dual_and_triple_method_burdens(authority, method_id, paths, multiplier):
    service, db = authority
    insert_project(db, method_id)
    state = service.initialize_for_project(method_id, target_cl=10, path_ids=paths, method_id=method_id, access_source_records=access_evidence(db,service,method_id,method_id))
    assert service.methods[method_id]["ap_cost_multiplier"] == multiplier
    assert state["ap_transaction_history"][0]["ap_spent"] == len(paths) * multiplier
