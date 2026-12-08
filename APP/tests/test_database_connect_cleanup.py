"""A failed connection setup still owns and must release its SQLite handle."""
from contextlib import closing
import sqlite3
import sys
import types
from pathlib import Path
from unittest.mock import patch

import pytest

from app.core import Database, Settings


class SetupStopped(BaseException):
    pass


class TrackedConnection(sqlite3.Connection):
    closed = False

    def close(self):
        self.closed = True
        return super().close()


def database(tmp_path):
    return Database(Settings.from_env(Path(__file__).resolve().parents[1], tmp_path))


@pytest.mark.parametrize("statement", [
    "PRAGMA foreign_keys=ON", "PRAGMA journal_mode=WAL",
    "PRAGMA synchronous=FULL", "PRAGMA busy_timeout=30000",
])
@pytest.mark.parametrize("failure_type", [sqlite3.OperationalError, SetupStopped])
def test_failed_setup_closes_handle_while_exception_is_retained(tmp_path, monkeypatch, statement, failure_type):
    db = database(tmp_path)
    opened = []
    original_connect = sqlite3.connect
    failure = failure_type("injected setup failure")

    class FailedSetup(TrackedConnection):
        def execute(self, sql, *args, **kwargs):
            if sql == statement:
                raise failure
            return super().execute(sql, *args, **kwargs)

    def connect(*args, **kwargs):
        conn = original_connect(*args, **kwargs, factory=FailedSetup)
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", connect)
    try:
        with pytest.raises(failure_type) as retained:
            db.connect()
        assert retained.value is failure
        assert len(opened) == 1
        assert opened[0].closed
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            opened[0].execute("SELECT 1")
    finally:
        for conn in opened:
            conn.close()


@pytest.mark.parametrize("entry", ["connection", "transaction"])
def test_real_locked_database_setup_is_closed_before_context_entry(tmp_path, monkeypatch, entry):
    db = database(tmp_path)
    original_connect = sqlite3.connect
    opened = []
    blocker = original_connect(db.settings.db_path, timeout=0, isolation_level=None)
    blocker.execute("CREATE TABLE existing(value INTEGER)")
    blocker.execute("BEGIN EXCLUSIVE")

    def connect(*args, **kwargs):
        kwargs["timeout"] = 0  # exercise the same lock failure without waiting 30 seconds
        conn = original_connect(*args, **kwargs, factory=TrackedConnection)
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", connect)
    try:
        with pytest.raises(sqlite3.OperationalError, match="locked") as retained:
            with getattr(db, entry)():
                pytest.fail("setup must fail before yielding")
        assert retained.value.__traceback__ is not None
        assert len(opened) == 1
        assert opened[0].closed
    finally:
        blocker.close()
        for conn in opened:
            conn.close()


def test_successful_connection_retains_configuration_and_caller_ownership(tmp_path):
    conn = database(tmp_path).connect()
    try:
        assert conn.row_factory is sqlite3.Row
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 30000
        assert conn.execute("SELECT 1 AS value").fetchone()["value"] == 1
    finally:
        conn.close()


def _migration_database(tmp_path: Path) -> Database:
    root = tmp_path / "application"
    (root / "migrations").mkdir(parents=True)
    (root / "migrations" / "001.sql").write_text(
        "CREATE TABLE payload(value TEXT);\nINSERT INTO payload VALUES('before');\n",
        encoding="utf-8",
    )
    return Database(Settings.from_env(root, tmp_path / "data"))


def test_restart_retries_row_reconciliation_after_schema_committed(tmp_path):
    db = _migration_database(tmp_path)
    module = types.ModuleType("migration.service")
    attempts = []

    def reconcile(database):
        attempts.append(database)
        if len(attempts) == 1:
            raise RuntimeError("interrupted row reconciliation")
        with database.connection() as conn:
            conn.execute("UPDATE payload SET value='reconciled'")

    module.reconcile_database = reconcile
    with patch.dict(sys.modules, {"migration.service": module}):
        with pytest.raises(RuntimeError, match="interrupted row reconciliation"):
            db.migrate()
        db.migrate()
    assert len(attempts) == 2
    with db.connection() as conn:
        assert [row[0] for row in conn.execute("SELECT value FROM payload")] == ["reconciled"]
        assert conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 1


def test_current_schema_skips_ddl_but_preserves_reconciliation(tmp_path):
    db = _migration_database(tmp_path)
    module = types.ModuleType("migration.service")
    module.reconcile_database = lambda database: None
    with patch.dict(sys.modules, {"migration.service": module}):
        db.migrate()
        with patch.object(module, "reconcile_database") as reconcile:
            db.migrate()
            reconcile.assert_called_once_with(db)
    with db.connection() as conn:
        assert [row[0] for row in conn.execute("SELECT value FROM payload")] == ["before"]


def _record_restore(db: Database, backup: Path, conn) -> None:
    conn.execute(
        "INSERT INTO schema_migration_journal(version,script_sha256,status,"
        "next_statement_index,statement_count,backup_path,started_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        ("recovery.sql", "hash", "failed", 0, 1, str(backup), "now", "now"),
    )


@pytest.mark.parametrize("keep_connection_open", [False, True])
def test_restore_uses_complete_sqlite_snapshots(tmp_path, keep_connection_open):
    db = _migration_database(tmp_path)
    with db.connection() as conn:
        db._ensure_migration_journal(conn)
        conn.execute("CREATE TABLE payload(value TEXT)")
        conn.execute("INSERT INTO payload VALUES('before')")
    backup = db.settings.backups_dir / "recorded snapshot.sqlite3"
    with db.connection() as source, closing(sqlite3.connect(backup)) as target:
        source.backup(target)
    keeper = db.connect()
    try:
        _record_restore(db, backup, keeper)
        keeper.execute("INSERT INTO payload VALUES('after')")
        if not keep_connection_open:
            keeper.close()
        assert db.restore_migration_backup("recovery.sql") == backup
        with db.connection() as conn:
            assert [row[0] for row in conn.execute("SELECT value FROM payload")] == ["before"]
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        if keep_connection_open:
            assert [row[0] for row in keeper.execute("SELECT value FROM payload")] == ["before"]
        retained_files = list(db.settings.backups_dir.glob("failed_before_restore_*.sqlite3"))
        assert len(retained_files) == 1
        with closing(sqlite3.connect(retained_files[0])) as retained:
            assert [row[0] for row in retained.execute("SELECT value FROM payload")] == ["before", "after"]
            assert retained.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        keeper.close()
