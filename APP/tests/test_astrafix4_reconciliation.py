from pathlib import Path
import shutil

import pytest

from app.core import Database, Settings
from contracts.registry import SchemaRegistry
from migration import service

ROOT = Path(__file__).resolve().parents[1]


def test_reconciliation_retries_after_ddl_and_does_not_repeat_quarantine(tmp_path, monkeypatch):
    db = Database(Settings.from_env(ROOT, tmp_path / "data"))
    original_reconcile = service.reconcile_database
    def crash_before_reconcile(_db):
        raise RuntimeError("interrupted after DDL")
    monkeypatch.setattr(service, "reconcile_database", crash_before_reconcile)
    with pytest.raises(RuntimeError, match="interrupted after DDL"):
        db.migrate()
    monkeypatch.setattr(service, "reconcile_database", original_reconcile)
    with db.transaction() as conn:
        conn.execute("INSERT INTO content_packs(pack_id,version,pack_hash,lifecycle_state,authority,manifest_json,installed_at) VALUES('p','1','h','active','test','{}','now')")
        conn.execute("""INSERT INTO catalog_records(record_id,content_type,display_name,pack_id,pack_version,authority,publication_state,source_path,source_anchor,source_hash,record_hash,data_json)
                     VALUES('bad','test','Bad','p','1','test','published','x','x','h','h','{}')""")
    original = service._canonicalize_catalog
    def interrupted(conn, registry, inventory):
        original(conn, registry, inventory)
        raise RuntimeError("interrupted after quarantine")
    monkeypatch.setattr(service, "_canonicalize_catalog", interrupted)
    with pytest.raises(RuntimeError, match="interrupted"):
        db.migrate()
    monkeypatch.setattr(service, "_canonicalize_catalog", original)
    for _ in range(3):
        db.migrate()
    with db.connection() as conn:
        assert conn.execute("SELECT contract_status FROM catalog_records").fetchone()[0] == "quarantined"
        assert conn.execute("SELECT count(*) FROM contract_quarantine").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM contract_migration_runs").fetchone()[0] == 1


def _legacy_database(tmp_path):
    root = tmp_path / "application"
    (root / "migrations").mkdir(parents=True)
    (root / "schemas").mkdir()
    for filename in SchemaRegistry.VERSION_TO_FILE.values():
        shutil.copyfile(ROOT / "schemas" / filename, root / "schemas" / filename)
    shutil.copyfile(
        ROOT / "migrations" / "001_initial.sql",
        root / "migrations" / "001_initial.sql",
    )
    db = Database(Settings.from_env(root, tmp_path / "data"))
    db.migrate()
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO content_packs(pack_id,version,pack_hash,lifecycle_state,"
            "authority,manifest_json,installed_at) VALUES(?,?,?,?,?,?,?)",
            ("test.pack", "1", "hash", "installed", "core", "{}", "now"),
        )
        conn.execute(
            "INSERT INTO catalog_records(record_id,content_type,display_name,"
            "pack_id,pack_version,authority,publication_state,source_path,"
            "source_anchor,source_hash,record_hash,data_json) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            ("test.invalid", "talent", "Unresolved legacy row", "test.pack", "1",
             "core", "published", "test", "test", "source", "record", "{}"),
        )
    shutil.copyfile(
        ROOT / "migrations" / "002_runtime_contract_reconciliation.sql",
        root / "migrations" / "002_runtime_contract_reconciliation.sql",
    )
    return db


def _snapshot(db):
    with db.connection() as conn:
        return {
            "status": conn.execute("SELECT contract_status FROM catalog_records").fetchone()[0],
            "quarantine": conn.execute("SELECT COUNT(*) FROM contract_quarantine").fetchone()[0],
            "runs": conn.execute("SELECT COUNT(*) FROM contract_migration_runs").fetchone()[0],
            "applied": conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0],
        }


def test_processed_quarantine_does_not_repeat_on_three_startups(tmp_path):
    db = _legacy_database(tmp_path)
    for _ in range(3):
        db.migrate()
        assert _snapshot(db) == {
            "status": "quarantined", "quarantine": 1, "runs": 1, "applied": 2,
        }
