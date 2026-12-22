"""DELETE1 integration probes use migrated scratch databases only."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from app.core import FoundryError
from character_library_archive import CharacterLibraryArchiveService
from project_store.permanent_deletion import PermanentProjectDeletion, PROJECT_FOLDERS, PROJECT_FILES, RUN_FOLDERS, RUN_ID_FOLDERS
from project_store.service import ProjectStore

ROOT = Path(__file__).resolve().parents[1]


def insert(conn, table, **values):
    """Fill non-null metadata for a small production-schema storage probe."""
    for column in conn.execute(f'PRAGMA table_info("{table}")'):
        if column["name"] not in values and column["notnull"] and column["dflt_value"] is None:
            values[column["name"]] = 1 if column["type"] == "INTEGER" else "probe"
    conn.execute(f'INSERT INTO "{table}"({",".join(values)}) VALUES({",".join("?" for _ in values)})', list(values.values()))


def seed(db, pid="00000000-0000-4000-8000-000000000001", state="temporary", run_status="CANCELLED"):
    CharacterLibraryArchiveService(db)
    run_id = f"cg1.run.{pid}"
    with db.transaction() as conn:
        insert(conn, "projects", project_id=pid, working_name=f"Character {pid}", status="draft", project_json="{}")
        ProjectStore._set_builder_lifecycle(conn, pid, state, source="delete1_test")
        insert(conn, "character_creation_runs", run_id=run_id, project_id=pid,
               execution_mode="MANUAL_CHAT", status=run_status, request_json="{}")
        insert(conn, "character_creation_attempt_history", attempt_id=f"attempt-{pid}", run_id=run_id,
               project_id=pid, action_type="CANCEL_BUILD", status="CANCELLED", response_bytes=b"\x00\xffattempt")
        insert(conn, "dcc_controller_run_bindings", run_id=run_id, project_id=pid,
               route_mode="DETERMINISTIC_CREATIVE_CONTROLLER", binding_json="{}", binding_sha256="a" * 64,
               request_sha256="b" * 64, state="INACTIVE")
        insert(conn, "dcc_walk_state", run_id=run_id, committed_sha256="c" * 64, event_head_sha256="d" * 64)
        insert(conn, "events", project_id=pid, sequence_no=1, event_id=f"event-{pid}", event_json="{}")
        insert(conn, "snapshots", project_id=pid, sequence_no=1, state_json="{}")
        insert(conn, "event_hash_mappings", project_id=pid, old_event_hash=f"legacy-{pid}", new_event_hash=f"canonical-{pid}")
        insert(conn, "stage2_proposals", project_id=pid, proposal_id=f"proposal-{pid}", status="committed", proposal_json="{}")
        insert(conn, "stage2_commit_attempts", project_id=pid, proposal_id=f"proposal-{pid}", attempt_id=f"stage2-{pid}",
               status="committed", retryable=0)
        insert(conn, "projection_runs", project_id=pid, projection_id=f"projection-{pid}", generated_dir=f"projects/{pid}/projection")
        insert(conn, "projection_artifacts", projection_id=f"projection-{pid}", artifact_name="sheet", path=f"projects/{pid}/projection/sheet", bytes=4)
    root = db.settings.data_dir
    for folder in PROJECT_FOLDERS:
        directory = root / folder / pid
        directory.mkdir(parents=True)
        (directory / "data.bin").write_bytes(b"\x00\xff" + pid.encode())
        (directory / "empty").mkdir()
    for folder in PROJECT_FILES:
        (root / folder).mkdir(exist_ok=True)
        (root / folder / f"{pid}.json").write_text(json.dumps({"owner": pid}))
    digest = hashlib.sha256(run_id.encode()).hexdigest()
    for folder, length in RUN_FOLDERS.items():
        directory = root / folder / digest[:length]
        directory.mkdir(parents=True)
        (directory / "run.json").write_text(json.dumps({"project_id": pid}))
    for folder in RUN_ID_FOLDERS:
        directory = root / folder / run_id
        directory.mkdir(parents=True)
        (directory / "data.json").write_text("{}")
    diagnostic = root / "diagnostics/character_creation" / f"{digest[:32]}.jsonl"
    diagnostic.parent.mkdir(parents=True, exist_ok=True)
    diagnostic.write_text("{}\n")
    return ProjectStore(db)


def project_state(db, pid):
    service = PermanentProjectDeletion(db)
    with db.connection() as conn:
        _, rows = service.snapshot(conn, pid)
    normalized = {t: [{k: v for k, v in r.items() if k != "__rowid__"} for r in rs] for t, rs in rows.items()}
    paths = service.paths(pid, rows)
    return normalized, service.tree(paths)


def everything_else(db, pid):
    """Hash all unrelated rows and file bytes, including shared metadata."""
    service = PermanentProjectDeletion(db)
    with db.connection() as conn:
        schema, owned = service.snapshot(conn, pid)
        rows = {}
        for table in schema:
            ids = {r["__rowid__"] for r in owned.get(table, [])}
            try:
                rows[table] = [tuple(r) for r in conn.execute(f'SELECT rowid,* FROM "{table}" ORDER BY rowid') if r[0] not in ids]
            except sqlite3.OperationalError:
                assert not ids, "Project-owned tables must have row identities"
                rows[table] = sorted(tuple(r) for r in conn.execute(f'SELECT * FROM "{table}"'))
    paths = service.paths(pid, owned)
    files = {}
    for path in sorted(db.settings.data_dir.rglob("*")):
        relative = path.relative_to(db.settings.data_dir).as_posix()
        if (relative.startswith("backups/") or relative.startswith("foundry.sqlite3")
                or any(relative == p or relative.startswith(p + "/") for p in paths)):
            continue
        if path.is_file():
            files[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashlib.sha256(repr((rows, files)).encode()).hexdigest()


def test_delete_attempt_history_backup_restore_and_other_projects_identical(fresh_db):
    db = fresh_db
    store = seed(db)
    seed(db, "00000000-0000-4000-8000-000000000002", "saved_draft")
    (db.settings.data_dir / "shared-private.bin").write_bytes(b"owner data")
    before = project_state(db, "00000000-0000-4000-8000-000000000001")
    others = everything_else(db, "00000000-0000-4000-8000-000000000001")
    result = store.delete_project_permanently("00000000-0000-4000-8000-000000000001")
    assert result["deleted"] and result["cleanup_pending"] is None
    backup = db.settings.data_dir / result["backup"]
    assert backup.parent == db.settings.data_dir / "backups/deleted-characters"
    assert project_state(db, "00000000-0000-4000-8000-000000000001")[0] == {}
    assert everything_else(db, "00000000-0000-4000-8000-000000000001") == others
    with zipfile.ZipFile(backup) as archive:
        assert archive.testzip() is None
        assert "character_creation_attempt_history" in json.loads(archive.read("manifest.json"))["rows"]
    assert store.restore_project_permanently(backup) == {"project_id": "00000000-0000-4000-8000-000000000001", "restored": True}
    assert project_state(db, "00000000-0000-4000-8000-000000000001") == before
    assert everything_else(db, "00000000-0000-4000-8000-000000000001") == others
    with pytest.raises(FoundryError):
        store.restore_project_permanently(backup)


def test_restore_preserves_library_revision_and_future_trigger_updates(fresh_db):
    pid = "00000000-0000-4000-8000-000000000001"
    store = seed(fresh_db)
    with fresh_db.transaction() as conn:
        conn.execute("UPDATE project_library_source_revision SET revision=37 WHERE project_id=?", (pid,))
    before = project_state(fresh_db, pid)
    result = store.delete_project_permanently(pid)
    store.restore_project_permanently(fresh_db.settings.data_dir / result["backup"])
    assert project_state(fresh_db, pid) == before
    with fresh_db.transaction() as conn:
        conn.execute("UPDATE projects SET project_id=project_id WHERE project_id=?", (pid,))
        assert conn.execute("SELECT revision FROM project_library_source_revision WHERE project_id=?", (pid,)).fetchone()[0] == 38


@pytest.mark.parametrize("state,status,archived,allowed", [
    ("completed", "CLEAN_AND_FINALIZED", False, False),
    ("completed", "CLEAN_AND_FINALIZED", True, True),
    ("saved_draft", "WAITING_FOR_RESPONSE", False, False),
])
def test_eligibility(fresh_db, state, status, archived, allowed):
    store = seed(fresh_db, state=state, run_status=status)
    if archived:
        CharacterLibraryArchiveService(fresh_db).archive("00000000-0000-4000-8000-000000000001")
    before = project_state(fresh_db, "00000000-0000-4000-8000-000000000001")
    if allowed:
        store.delete_project_permanently("00000000-0000-4000-8000-000000000001")
    else:
        with pytest.raises(FoundryError):
            store.delete_project_permanently("00000000-0000-4000-8000-000000000001")
        assert project_state(fresh_db, "00000000-0000-4000-8000-000000000001") == before
        assert not (fresh_db.settings.data_dir / "backups/deleted-characters").exists()


def test_active_project_requires_archive(fresh_db):
    store = seed(fresh_db, state="saved_draft")
    with fresh_db.transaction() as conn:
        conn.execute("UPDATE projects SET status='active' WHERE project_id='00000000-0000-4000-8000-000000000001'")
    with pytest.raises(FoundryError):
        store.delete_project_permanently("00000000-0000-4000-8000-000000000001")
