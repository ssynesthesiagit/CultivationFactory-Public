from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from app.api import create_app
from app.core import Database, Settings
from project_store.service import ProjectStore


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


def test_clean_save_reopen_and_export_import(catalog_environment, tmp_path: Path):
    source_db = catalog_environment["db"]
    target_settings = Settings.from_env(Path(__file__).resolve().parents[1], tmp_path / "clean-import-target")
    # Clone only the clean catalog/runtime foundation before the source project is
    # created. The target therefore receives the project solely through import.
    target_db = _clone_catalog_database(source_db, target_settings)
    state = create_app(catalog_environment["settings"]).state
    project_id = state.creation.make({"id": "persistence", "level": 7, "power": "supporting", "choices": {}})

    # Save, close, and reopen through a fresh Database/ProjectStore instance.
    reopened_source_store = ProjectStore(Database(source_db.settings))
    reopened_source = reopened_source_store.get_project(project_id)
    export = reopened_source_store.export_project(project_id, "persistence-proof.tianxia-project.zip")
    assert export["exported"] is True
    package = Path(export["path"])
    assert package.is_file()

    imported = ProjectStore(target_db).import_project(package)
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
    assert imported_wrapper["project"]["user_locks"] == reopened_source["project"]["user_locks"]
    assert imported_wrapper["project"]["content_lock"] == reopened_source["project"]["content_lock"]
    assert reopened_target_store.replay(project_id)["state_hash"] == reopened_source_store.replay(project_id)["state_hash"]
