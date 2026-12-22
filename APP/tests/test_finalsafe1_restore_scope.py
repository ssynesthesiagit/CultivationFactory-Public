"""Finalization publishes the reviewed build: its rows and its files, all or nothing."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path

import pytest

from app.core import Database, FoundryError, Settings
from character_creation import auto_token, finalization
from tests.test_cg1_owner_resolution_finalization import _finalization_service_and_run


@pytest.fixture(autouse=True)
def no_automatic_portraits(monkeypatch):
    monkeypatch.setattr(auto_token, "start", lambda *a, **k: None)


def keep_build(service, run, *, candidate_identity="recompiled"):
    """Synthetic scratch build; no vendor, owner data, providers, or model servers."""
    live = service.db.settings
    root = live.data_dir.parent / "scratch"
    scratch = Database(replace(live, data_dir=root, db_path=root / live.db_path.name, security_dir=root / "security"))
    with scratch.transaction() as conn:
        for table, column in (("owned", "value"), ("locations", "path"), ("preferences", "value")):
            conn.execute(f"CREATE TABLE IF NOT EXISTS {table}({column} TEXT)")
    baseline, modes = finalization.file_stats(root), finalization.directory_modes(root)
    finalization.record_rows(scratch)
    with scratch.transaction() as conn:
        conn.execute("INSERT INTO owned VALUES ('character')")
        conn.execute("INSERT INTO locations VALUES ('character_sheets/sheet.json')")
    for name, text in (("projects/p.json", "finalized"), ("character_sheets/sheet.json", "sheet")):
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_text(text)
    finalization.store_build(
        service.db, run["run_id"], scratch, candidate_identity=candidate_identity,
        outputs={"sheet": {"path": str(live.data_dir / "character_sheets" / "sheet.json")}},
        baseline=baseline, baseline_modes=modes,
    )
    finalization.remove_tree(root)


def service_at(tmp_path, *, data_dir=None):
    service, run = _finalization_service_and_run(owner_resolutions=False)
    settings = Settings.from_env(Path(__file__).resolve().parents[1], data_dir or tmp_path / "live")
    settings = replace(settings, security_dir=settings.data_dir / "security",
                       fixture_path=None)
    db = Database(settings)
    with db.transaction() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS character_creation_runs
          (run_id TEXT PRIMARY KEY, owner_decision TEXT, commit_json TEXT,
           final_revision INTEGER, output_json TEXT, status TEXT,
           dry_run_json TEXT, quality_json TEXT, updated_at TEXT, completed_at TEXT)""")
        conn.execute(
            "INSERT OR IGNORE INTO character_creation_runs(run_id,status,dry_run_json,quality_json) VALUES (?,?,?,?)",
            (run["run_id"], run["status"], '{"candidate_identity":"reviewed"}',
             '{"status":"CLEAN","candidate_identity":"reviewed"}'),
        )
        conn.execute("CREATE TABLE IF NOT EXISTS owned(value TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS locations(path TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS preferences(value TEXT)")
        if not conn.execute("SELECT 1 FROM preferences").fetchone():
            conn.execute("INSERT INTO preferences VALUES ('MANUAL_CHAT')")
    service.db = db
    run["created_at"] = "2026-10-01T00:00:00Z"
    run["request"]["typed_choice_snapshot"] = {"snapshot_sha256": "snapshot"}
    service._approved_candidate_for_finalization = lambda *a: {
        "candidate_identity": "recompiled", "identities": {},
        "preview": {"readiness": {}},
    }
    service._require_frozen_choice_snapshot = lambda *a: {}
    service._record_stage_timings = lambda *a: None
    service._latest_attempt_id = lambda *a: None

    def append(*a, **k):
        with db.transaction() as conn:
            conn.execute("INSERT INTO owned VALUES ('attempt')")
    service._append_attempt = append

    def get(run_id):
        result = deepcopy(run)
        with db.connection() as conn:
            row = conn.execute("SELECT * FROM character_creation_runs WHERE run_id=?", (run_id,)).fetchone()
        result["status"] = row["status"]
        result["dry_run"] = json.loads(row["dry_run_json"])
        result["quality"] = json.loads(row["quality_json"])
        result["commit"] = json.loads(row["commit_json"] or "{}")
        result["outputs"] = json.loads(row["output_json"] or "{}")
        return result
    service.get = get

    if finalization.stored_build(db, run["run_id"]) is None:
        keep_build(service, run)
    return service, run


def assert_no_stage(service):
    assert [path.name for path in finalization.publication_root(service.db).iterdir()] == ["lock"]


def test_failed_finalize_retry_succeeds_and_second_finalize_is_idempotent(tmp_path):
    service, run = service_at(tmp_path)
    with pytest.raises(FoundryError):
        service.finalize(run["run_id"], fail_after="after_staging")
    first = service.finalize(run["run_id"])
    assert first["status"] == "CLEAN_AND_FINALIZED"
    assert first["commit"]["approved_candidate_identity"] == "recompiled"
    assert service.finalize(run["run_id"]) == first
    with service.db.connection() as conn:
        assert [row[0] for row in conn.execute("SELECT * FROM owned")] == ["character", "attempt"]
        assert conn.execute("SELECT path FROM locations").fetchone()[0] == "character_sheets/sheet.json"
    assert Path(first["outputs"]["sheet"]["path"]).read_text() == "sheet"
    assert_no_stage(service)
