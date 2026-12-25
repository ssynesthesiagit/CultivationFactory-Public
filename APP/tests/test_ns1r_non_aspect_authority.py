from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest
from app.core import Database, Settings, canonical_json, utcnow
from non_aspect_authority.service import NonAspectAuthorityService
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
    project_doc = {
        "project_id": project_id,
        "working_name": project_id,
        "user_locks": [{"field": "target_cl", "value": target_cl}],
        "events": [],
    }
    with db.transaction() as conn:
        conn.execute(
            """INSERT INTO projects(project_id,working_name,status,revision,created_at,updated_at,
               target_factory_version,target_candidate_schema_version,catalog_build_hash,
               quality_target,project_json,compatibility_projection_status,compile_status,consumer_verification_status,
               legacy_project_json,canonical_project_hash,canonical_schema_version,contract_status)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                project_id, project_id, "DRAFT", 0, now, now,
                "HF05ZVK-R1H", "HF05ZVK-R1F", None,
                "rival/boss", canonical_json(project_doc), "NOT_BUILT", "NOT_COMPILED", "NOT_VERIFIED",
                None, "0" * 64, "Tianxia.CharacterProject.v3", "legacy-unverified",
            ),
        )
    lock_authority_test_pack(db, project_id, target_cl)


@pytest.fixture(scope="session")
def _authority_template_db(tmp_path_factory):
    """Build the migrated DB with the sealed NS1R test pack once per session.

    Per-test fixtures copy this template with a sqlite3 backup instead of
    re-running migrate + install_authority_test_pack in every test,
    mirroring stage1_db in tests/conftest.py.
    """
    template_dir = tmp_path_factory.mktemp("ns1r_authority_template")
    settings = Settings.from_env(ROOT, template_dir / "data")
    settings.ensure_dirs()
    db = Database(settings)
    db.migrate()
    install_authority_test_pack(db, NonAspectAuthorityService(db))
    return {"db_path": settings.db_path, "security_dir": settings.data_dir / "security"}


@pytest.fixture()
def authority(tmp_path: Path, _authority_template_db) -> tuple[NonAspectAuthorityService, Database]:
    settings = Settings.from_env(ROOT, tmp_path / "data")
    settings.ensure_dirs()
    source = sqlite3.connect(_authority_template_db["db_path"])
    target = sqlite3.connect(settings.db_path)
    source.backup(target)
    target.close()
    source.close()
    # Pack seals are keyed by the template's security files; copy them over
    # the per-test key material Settings.from_env just provisioned (stage1_db).
    template_security = _authority_template_db["security_dir"]
    if template_security.is_dir():
        shutil.copytree(template_security, settings.data_dir / "security", dirs_exist_ok=True, copy_function=shutil.copy2)
    db = Database(settings)
    db.migrate()
    return NonAspectAuthorityService(db), db


def test_dormant_paths_do_not_activate_resources_features_or_foundation_expressions(authority):
    service, db = authority
    insert_project(db, "dormant")
    state = service.initialize_for_project("dormant", target_cl=10, path_ids=[QI], method_id="METHOD-001", foundation_id="mud_lotus_dantian_v0_2A")
    assert [row["path_id"] for row in state["paths"] if row["status"] == "ACTIVE"] == [QI]
    for row in state["paths"]:
        assert row["resource"]["active"] is (row["path_id"] == QI)
    projection = state["foundation_projection"]
    assert projection["active_expression_path_ids"] == [QI]
    assert set(projection["dormant_expression_path_ids"]) == {BODY}
    assert SPIRIT not in projection["active_expression_path_ids"]
    assert projection["compatibility_grants_ap"] is False


def test_background_core_authority_keeps_talent_accounting_separate(authority):
    service, _ = authority
    backgrounds = list(service.backgrounds.values())
    assert len(backgrounds) == 43
    assert all("ability_score_grants" in row and "skills" in row and "starting_equipment" in row and "origin_insight" in row and "background_aspect_talent_routes" in row for row in backgrounds)
    row = backgrounds[0]
    result = service.validate_background(row["background_id"])
    assert result["background_talent_separate_from_ordinary_talents"] is True
    invalid = service.validate_background(row["background_id"], selected_route_ids={"ordinary_talent_id": "forbidden"})
    assert invalid["ready"] is False


def test_initial_multi_path_attainment_and_subpaths_persist_from_builder_authority(authority):
    service, db = authority
    insert_project(db, "multi-build", target_cl=5)
    body_choice = next(row for row in service.subpaths.values() if row["owning_path_id"] == BODY and not row["access"].get("access_source_record_required"))
    qi_choice = next(row for row in service.subpaths.values() if row["owning_path_id"] == QI and not row["access"].get("access_source_record_required"))
    state = service.initialize_for_project(
        "multi-build",
        target_cl=5,
        path_ids=[BODY, QI],
        method_id="METHOD-081",
        access_source_records=access_evidence(db, service, "multi-build", "METHOD-081"),
        path_attainment_by_id={BODY: 5, QI: 5},
        subpath_ids=[body_choice["canonical_id"], qi_choice["canonical_id"]],
    )
    by_path = {row["path_id"]: row for row in state["paths"]}
    assert by_path[BODY]["attainment"] == by_path[QI]["attainment"] == 5
    assert by_path[SPIRIT]["attainment"] == 0
    assert by_path[BODY]["subpath_or_tradition_id"] == body_choice["canonical_id"]
    assert by_path[QI]["subpath_or_tradition_id"] == qi_choice["canonical_id"]
    assert state["readiness"]["status"] == "READY"
