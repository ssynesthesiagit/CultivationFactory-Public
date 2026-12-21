"""Finalization owns one database transaction and only its staged file outputs."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core import Database, FoundryError, Settings
from character_creation import auto_token, finalization
from tests.test_cg1_owner_resolution_finalization import _finalization_service_and_run


@pytest.fixture(autouse=True)
def no_automatic_portraits(monkeypatch):
    monkeypatch.setattr(auto_token, "start", lambda *a, **k: None)


class Pipeline:
    """Synthetic local build; no vendor, owner data, providers, or model servers."""
    def __init__(self, db, fail_after):
        self.db = db
        self.fail_after = fail_after
        self.production_release = SimpleNamespace(_stable=lambda release: {
            "factory_authoring": {}, "command5": {}, "consumer": {},
            "portable_audit": {}, "clean_import": {},
        })

    def _execute_live(self, run, plan, **kwargs):
        root = self.db.settings.data_dir
        with self.db.transaction() as conn:
            conn.execute("INSERT INTO owned VALUES ('character')")
            conn.execute("INSERT INTO locations VALUES (?)",
                         (str(self.db.published_path(root / "character_sheets" / "sheet.json")),))
        (root / "projects").mkdir(exist_ok=True)
        (root / "projects" / "p.json").write_text("finalized")
        (root / "character_sheets").mkdir(exist_ok=True)
        (root / "character_sheets" / "sheet.json").write_text("sheet")
        if self.fail_after == "stage1":
            raise RuntimeError("forced failure after stage1")
        return {"_production_release": {"production_artifact_identity": "release"},
                "sheet": {"path": str(root / "character_sheets" / "sheet.json")}}

    def _assert_completed_release_gate(self, outputs):
        from projector.service import ProjectionService
        projection = object.__new__(ProjectionService)
        projection.db = self.db
        staged = self.db.settings.data_dir / "projects" / "p" / "projections" / "v1" / "generated" / "ledger.json"
        staged.parent.mkdir(parents=True, exist_ok=True)
        staged.write_text("verified staged ledger")
        resolved = projection._resolved_artifact_path("p", "v1", "ledger.json", str(self.db.published_path(staged)))
        assert resolved == staged.resolve()
        assert resolved.read_text() == "verified staged ledger"
        if self.fail_after == "gate":
            raise RuntimeError("completion verification failed")
        assert (self.db.settings.data_dir / "character_sheets" / "sheet.json").read_text() == "sheet"


def service_at(tmp_path, *, fail_after=None, after_stage=None, data_dir=None):
    service, run, _ = _finalization_service_and_run(owner_resolutions=False)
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
        "candidate_identity": "recompiled", "deterministic": True,
        "independent_compilations": 2, "identities": {"sheet": "wrong"} if fail_after == "identity" else {},
        "preview": {"readiness": {}},
    }
    service.candidate_gm_authoring = SimpleNamespace(candidate_compilation_authority=lambda *a, **k: {})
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

    def pipeline(staged_db):
        if after_stage:
            after_stage(db)
        return Pipeline(staged_db, fail_after)
    service._publication_service = pipeline
    return service, run


def assert_no_stage(service):
    assert [path.name for path in finalization.publication_root(service.db).iterdir()] == ["lock"]


def test_failed_finalize_retry_succeeds_and_second_finalize_is_idempotent(tmp_path):
    service, run = service_at(tmp_path, fail_after="stage1")
    old_projection = service.db.settings.data_dir / "projects" / "p" / "projections" / "v1" / "generated" / "ledger.json"
    old_projection.parent.mkdir(parents=True)
    old_projection.write_text("previous ledger")
    with pytest.raises(FoundryError):
        service.finalize(run["run_id"], fail_after="stage1")
    service._publication_service = lambda db: Pipeline(db, None)
    first = service.finalize(run["run_id"])
    assert first["status"] == "CLEAN_AND_FINALIZED"
    assert first["commit"]["approved_candidate_identity"] == "recompiled"
    assert service.finalize(run["run_id"]) == first
    with service.db.connection() as conn:
        assert [row[0] for row in conn.execute("SELECT * FROM owned")] == ["character", "attempt"]
        stored = Path(conn.execute("SELECT path FROM locations").fetchone()[0])
        assert stored == Path(first["outputs"]["sheet"]["path"])
        assert stored.read_text() == "sheet"
    assert Path(first["outputs"]["sheet"]["path"]).read_text() == "sheet"
    assert_no_stage(service)
