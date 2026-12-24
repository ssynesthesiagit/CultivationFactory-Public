from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.api import create_app
from app.core import Database
from tests.catalog_clone_support import _clone_catalog_db
from project_store.service import ProjectStore


def _temporary_project(db: Database, name: str) -> dict:
    return ProjectStore(db).create_project(working_name=name, builder_persistence_state="temporary")


def _project_exists(db: Database, project_id: str) -> bool:
    with db.connection() as conn:
        return conn.execute("SELECT 1 FROM projects WHERE project_id=?", (project_id,)).fetchone() is not None


def _clone_project_row(db: Database, source_project_id: str, *, working_name: str) -> str:
    project_id = str(uuid.uuid4())
    with db.transaction() as conn:
        source = conn.execute("SELECT * FROM projects WHERE project_id=?", (source_project_id,)).fetchone()
        assert source is not None
        data = dict(source)
        data["project_id"] = project_id
        data["working_name"] = working_name
        columns = list(data)
        conn.execute(
            f"INSERT INTO projects({','.join(columns)}) VALUES({','.join('?' for _ in columns)})",
            tuple(data[column] for column in columns),
        )
    return project_id


def test_temporary_cleanup_keeps_unfinished_builds_evidence_and_queued_deletions(catalog_environment, tmp_path):
    """Cleanup removes only plain abandoned temporaries, whatever else the database holds.

    Each documented keep-reason is seeded explicitly, so the split between
    removed, skipped and retained is pinned: an unfinished
    build is skipped, immutable attempt history is retained as a draft, a
    permanent deletion already in flight is left to that queue, and a plain
    abandoned temporary character is still removed.
    """
    _settings, db = _clone_catalog_db(catalog_environment, tmp_path / "cleanup keep reasons")
    store = ProjectStore(db)
    current = _temporary_project(db, "Cleanup Keep Reasons")
    plain_id = _clone_project_row(db, current["project_id"], working_name="Abandoned Temporary")
    building_id = _clone_project_row(db, current["project_id"], working_name="Build In Progress")
    history_id = _clone_project_row(db, current["project_id"], working_name="Build Evidence Kept")
    deleting_id = _clone_project_row(db, current["project_id"], working_name="Deletion Queued")
    with db.transaction() as conn:
        for project_id in (plain_id, building_id, history_id, deleting_id):
            store._set_builder_lifecycle(conn, project_id, "temporary", source="test_fixture")
        # A finished build leaves immutable attempt history: the project CASCADE
        # would erase it, so cleanup retains the project as a draft instead.
        conn.execute(
            """INSERT INTO character_creation_runs(
               run_id,project_id,starting_revision,execution_mode,idempotency_key,request_json,
               status,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            ("run.evidence.kept", history_id, 0, "MANUAL_CHAT", "idem.evidence.kept", "{}",
             "COMPLETED", "2026-10-03T00:00:00Z", "2026-10-03T00:00:00Z"),
        )
        conn.execute(
            """INSERT INTO character_creation_attempt_history(
               attempt_id,run_id,project_id,ordinal,action_type,status,created_at)
               VALUES(?,?,?,?,?,?,?)""",
            ("attempt.evidence.kept", "run.evidence.kept", history_id, 1, "REQUEST_CREATED",
             "APPLIED", "2026-10-03T00:00:00Z"),
        )
        # An unfinished build is resumed, never deleted out from under the owner.
        conn.execute(
            """INSERT INTO character_creation_runs(
               run_id,project_id,starting_revision,execution_mode,idempotency_key,request_json,
               status,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            ("run.still.building", building_id, 0, "MANUAL_CHAT", "idem.still.building", "{}",
             "NEEDS_REVIEW", "2026-10-03T00:00:00Z", "2026-10-03T00:00:00Z"),
        )
        conn.execute(
            """INSERT INTO project_deletion_requests(
               project_id,requested_by,requested_at,confirmation,status,reason)
               VALUES(?,?,?,?,?,?)""",
            (deleting_id, "owner", "2026-10-03T00:00:00Z", "DELETE", "queued", "owner requested"),
        )

    cleanup = store.cleanup_temporary_projects(reason="simulated_restart")

    assert plain_id in cleanup["removed_project_ids"] and not _project_exists(db, plain_id)
    assert building_id in cleanup["skipped_active_project_ids"] and _project_exists(db, building_id)
    assert history_id in cleanup["retained_history_project_ids"] and _project_exists(db, history_id)
    # A queued permanent deletion owns its own outcome row; cleanup never touches it.
    assert deleting_id not in cleanup["removed_project_ids"] and _project_exists(db, deleting_id)
    assert building_id not in cleanup["removed_project_ids"]
    assert store.builder_lifecycle(history_id)["persistence_state"] == "saved_draft"
    assert store.builder_lifecycle(building_id)["persistence_state"] == "temporary"
    with db.connection() as conn:
        assert conn.execute(
            "SELECT status FROM project_deletion_requests WHERE project_id=?", (deleting_id,)
        ).fetchone()["status"] == "queued"
    # Repeat-safe: the second pass finds nothing left that it may remove.
    assert store.cleanup_temporary_projects(reason="repeat")["removed_count"] == 0


def test_normal_shutdown_removes_only_unsaved_temporary_character(catalog_environment, tmp_path):
    settings, db = _clone_catalog_db(catalog_environment, tmp_path / "shutdown cleanup")
    with TestClient(create_app(settings)):
        project_id = _temporary_project(db, "Shutdown Temporary")["project_id"]
        assert _project_exists(db, project_id)
    assert not _project_exists(db, project_id)


def test_startup_cleans_crash_left_temporary_but_saved_and_completed_survive(catalog_environment, tmp_path):
    settings, db = _clone_catalog_db(catalog_environment, tmp_path / "startup cleanup")
    store = ProjectStore(db)
    abandoned = _temporary_project(db, "Crash Left Temporary")
    saved_id = _clone_project_row(db, abandoned["project_id"], working_name="Saved Before Crash")
    completed_id = _clone_project_row(db, abandoned["project_id"], working_name="Completed Before Crash")
    with db.transaction() as conn:
        store._set_builder_lifecycle(conn, saved_id, "saved_draft", source="owner_save_draft")
        store._set_builder_lifecycle(conn, completed_id, "completed", source="character_build_completed")

    with TestClient(create_app(settings)) as client:
        assert not _project_exists(db, abandoned["project_id"])
        assert _project_exists(db, saved_id)
        assert _project_exists(db, completed_id)
        cleanup = client.app.state.character_builder_startup_cleanup
        assert abandoned["project_id"] in cleanup["removed_project_ids"]
    assert not _project_exists(db, abandoned["project_id"])
    assert _project_exists(db, saved_id)
    assert _project_exists(db, completed_id)
