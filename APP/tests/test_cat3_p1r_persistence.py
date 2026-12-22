from __future__ import annotations

import shutil
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from app.core import Database, Settings
from character_builder import CharacterBuilderService
from project_store.service import ProjectStore

ASPECTS = [
    "tianxia.aspect.beauty",
    "tianxia.aspect.ash",
    "tianxia.aspect.athletics",
    "tianxia.aspect.blood",
    "tianxia.aspect.dark",
]
FREE_GRANTS = {
    "tianxia.aspect.beauty": "tianxia.talent.beauty.social_perception_craft",
    "tianxia.aspect.ash": "tianxia.talent.ash.ash_ward",
    "tianxia.aspect.athletics": "tianxia.talent.athletics.wall_stunt_sure_grip_technique",
    "tianxia.aspect.blood": "tianxia.talent.blood.blood_armament",
    "tianxia.aspect.dark": "TAL_DARK_BLACK_LUNG",
}
ORDINARY = [
    "tianxia.talent.ash.burial_ground_ashfall_augment",
    "tianxia.talent.athletics.air_stunt_sparrow_s_path_realm_evolution",
    "tianxia.talent.blood.blood_puppet_forbidden_thread",
]
PRIORITY_TALENTS = [
    "tianxia.talent.beauty.social_perception_craft",
    "tianxia.talent.ash.burial_ground_ashfall_augment",
    "tianxia.talent.athletics.wall_stunt_sure_grip_technique",
    "tianxia.talent.athletics.air_stunt_sparrow_s_path_realm_evolution",
    "tianxia.talent.blood.blood_puppet_forbidden_thread",
]
PREREQUISITE_CHAIN_TALENT = "tianxia.talent.athletics.air_stunt_sparrow_s_path_realm_evolution"


def _clone_catalog_database(source_db: Database, target_settings: Settings) -> Database:
    target_settings.ensure_dirs()
    source = sqlite3.connect(source_db.settings.db_path)
    target = sqlite3.connect(target_settings.db_path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    source_security = source_db.settings.data_dir / "security"
    target_security = target_settings.data_dir / "security"
    if source_security.is_dir():
        shutil.copytree(source_security, target_security, dirs_exist_ok=True, copy_function=shutil.copy2)
    cloned = Database(target_settings)
    cloned.migrate()
    return cloned


def _lock_map(wrapper: dict[str, Any]) -> dict[str, Any]:
    return {row["field"]: row["value"] for row in wrapper["project"]["user_locks"]}


def run_cat3_p1r_persistence_acceptance(
    source_db: Database,
    *,
    target_settings: Settings,
) -> None:
    """Execute the CAT3-P1R save/reopen/export/clean-import authority proof."""

    # Clone only the clean catalog/runtime foundation before the source project is
    # created. The target therefore receives the project solely through import.
    target_db = _clone_catalog_database(source_db, target_settings)
    source_builder = CharacterBuilderService(source_db)
    project_id = str(uuid.uuid4())
    created = source_builder.create_project(
        working_name="CAT3-P1R persistence proof",
        concept="Exact canonical save, reopen, export, clean import, and revalidation proof.",
        target_cl=7,
        power_band="standard",
        source_reference="CAT3-P1R acceptance fixture",
        creation_mode="detailed",
        ability_scores={},
        selections={},
        aspect_priority_ids=ASPECTS,
        talent_priority_ids=PRIORITY_TALENTS,
        canonical_aspect_ids=ASPECTS,
        aspect_free_talent_grants=FREE_GRANTS,
        ordinary_talent_ids=ORDINARY,
        project_id_override=project_id,
    )
    assert created["project"]["project_id"] == project_id
    source_builder.projects.save_builder_draft(project_id)

    # Save, close, and reopen through a fresh Database/ProjectStore instance.
    reopened_source_store = ProjectStore(Database(source_db.settings))
    reopened_source = reopened_source_store.get_project(project_id)
    source_locks = _lock_map(reopened_source)
    source_plan = source_locks["character_sheet.canonical_grant_plan"]
    source_character_projection = source_locks["character_sheet.canonical_character_projection"]
    source_preferences = source_locks["character_sheet.planning_preferences"]

    assert source_preferences == {
        "aspect_priority_ids": ASPECTS,
        "talent_priority_ids": PRIORITY_TALENTS,
    }
    assert source_plan["acquired_canonical_aspect_ids"] == ASPECTS
    assert {row["aspect_id"]: row["talent_id"] for row in source_plan["grant_accounting"]["free_aspect_talent_grants"]} == FREE_GRANTS
    assert source_plan["grant_accounting"]["ordinary_talent_ids"] == ORDINARY
    assert source_plan["grant_accounting"]["double_count_detected"] is False
    selected_ids = set(FREE_GRANTS.values()).union(ORDINARY)
    assert source_plan["grant_accounting"]["total_distinct_talent_ids"] == len(selected_ids)

    source_selected_dispositions = {
        row["canonical_talent_id"]: row for row in source_plan["selected_talent_dispositions"]
    }
    prerequisite_disposition = source_selected_dispositions[PREREQUISITE_CHAIN_TALENT]
    prerequisite_results = prerequisite_disposition["prerequisite_evaluation"]["predicate_results"]
    assert any(row["kind"] == "talent" and row["passed"] for row in prerequisite_results)

    export = reopened_source_store.export_project(project_id, "cat3-p1r-persistence-proof.tianxia-project.zip")
    assert export["exported"] is True
    package = Path(export["path"])
    assert package.is_file()

    imported_store = ProjectStore(target_db)
    imported = imported_store.import_project(package)
    assert imported["imported"] is True
    assert imported["project_id"] == project_id
    assert imported["project_hash"] == export["project_hash"]
    assert imported["state_hash"] == export["state_hash"]
    assert imported["event_count"] == export["event_count"]

    # Close and reopen the clean target after import.
    reopened_target_db = Database(target_settings)
    reopened_target_db.migrate()
    reopened_target_store = ProjectStore(reopened_target_db)
    imported_wrapper = reopened_target_store.get_project(project_id)
    imported_locks = _lock_map(imported_wrapper)
    imported_plan = imported_locks["character_sheet.canonical_grant_plan"]
    imported_character_projection = imported_locks["character_sheet.canonical_character_projection"]
    imported_preferences = imported_locks["character_sheet.planning_preferences"]

    assert imported_preferences == source_preferences
    assert imported_plan == source_plan
    assert imported_character_projection == source_character_projection
    assert imported_wrapper["project"]["content_lock"] == reopened_source["project"]["content_lock"]
    assert reopened_target_store.replay(project_id)["state_hash"] == reopened_source_store.replay(project_id)["state_hash"]

    imported_selected_ids = {
        row["talent_id"] for row in imported_plan["grant_accounting"]["free_aspect_talent_grants"]
    }.union(imported_plan["grant_accounting"]["ordinary_talent_ids"])
    assert imported_selected_ids == selected_ids
    assert imported_plan["grant_accounting"]["total_distinct_talent_ids"] == len(imported_selected_ids)
    assert imported_plan["grant_accounting"]["double_count_detected"] is False


def test_cat3_p1r_clean_save_reopen_and_export_import(catalog_environment, tmp_path: Path):
    run_cat3_p1r_persistence_acceptance(
        catalog_environment["db"],
        target_settings=Settings.from_env(Path(__file__).resolve().parents[1], tmp_path / "clean-import-target"),
    )
