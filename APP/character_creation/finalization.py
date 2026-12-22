"""Keep a reviewed character build and publish it when the owner finalizes.

The candidate is compiled in a scratch copy of the data root. Its changed files
and the database rows it wrote are kept, one build per run, beside the data
root. Finalizing replays the rows AND the run's publishing receipt in one live
Database transaction, renames each kept file into place (retaining replaced
files), marks the lifecycle done and removes the build. Before commit, failure
is a database rollback. After commit, recovery always rolls forward, including
after interruption between renames.
"""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import shutil

from app.core import Database, canonical_json, utcnow


def remove_tree(path: Path) -> None:
    def retry(function, target, _error):
        for item in (os.path.dirname(target), target):
            try:
                os.chmod(item, 0o700)
            except OSError:
                pass
        function(target)
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, onexc=retry)
    else:
        path.unlink(missing_ok=True)


def publication_root(db: Database) -> Path:
    data = db.settings.data_dir
    return data.parent / ("." + data.name + "-finalizations")


@contextmanager
def publication_lock(db: Database):
    root = publication_root(db)
    root.mkdir(parents=True, exist_ok=True)
    with (root / "lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def sync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def relocate(value, source: Path, target: Path):
    """Translate transient absolute output paths, not artifact contents/hashes."""
    if isinstance(value, dict):
        return {key: relocate(item, source, target) for key, item in value.items()}
    if isinstance(value, list):
        return [relocate(item, source, target) for item in value]
    if isinstance(value, str):
        prefix = str(source) + os.sep
        if value.startswith(prefix):
            return str(target) + value[len(str(source)):]
    return value


def file_stats(root: Path):
    return {
        path.relative_to(root).as_posix(): (
            path.lstat().st_mtime_ns, path.lstat().st_ctime_ns,
            path.lstat().st_size, path.lstat().st_ino,
        )
        for path in root.rglob("*") if path.is_file() or path.is_symlink()
    }


def directory_modes(root: Path):
    return {path.relative_to(root).as_posix(): path.stat().st_mode & 0o777
            for path in root.rglob("*") if path.is_dir()}


# Creation-run bookkeeping stays with the live run, the library revision is kept
# by triggers, and the approval clock belongs to the process that observes it.
_ROWS_NOT_RECORDED = (
    "character_creation_runs", "project_library_source_revision",
    "approval_clock_authority_state", "approval_process_epochs", "_build_rows",
)


def record_rows(scratch_db: Database) -> None:
    """From here on, log every row change in the scratch database as SQL."""
    def name(value):
        return '"' + value + '"'

    with scratch_db.transaction() as conn:
        conn.execute("CREATE TABLE _build_rows(sequence INTEGER PRIMARY KEY, statement TEXT NOT NULL)")
        tables = [row[0] for row in conn.execute(
            "SELECT name FROM pragma_table_list WHERE schema='main' AND type='table' AND name NOT LIKE 'sqlite_%'"
        ) if row[0] not in _ROWS_NOT_RECORDED]
        for table in tables:
            info = conn.execute(f"PRAGMA table_info({name(table)})").fetchall()
            columns = [row["name"] for row in info]
            keys = [row["name"] for row in info if row["pk"]] or ["rowid"]
            if len(keys) == 1 and any(row["pk"] and row["type"] == "INTEGER" for row in info):
                columns.remove(keys[0])  # a running number: the live database gives its own
            where = "' WHERE " + "||' AND ".join(f"{name(key)}='||quote(OLD.{name(key)})" for key in keys)
            values = "||','||".join(f"quote(NEW.{name(column)})" for column in columns)
            changed = " OR ".join(f"NEW.{name(column)} IS NOT OLD.{name(column)}" for column in columns)
            settings = "||".join(
                f"CASE WHEN NEW.{name(column)} IS NOT OLD.{name(column)} "
                f"THEN ',{name(column)}='||quote(NEW.{name(column)}) ELSE '' END"
                for column in columns
            )
            for event, condition, statement in (
                # Content-addressed record blobs may already be in the live database.
                ("INSERT", "", f"'INSERT INTO {name(table)}({','.join(map(name, columns))}) VALUES('||{values}||') ON CONFLICT DO NOTHING'"),
                ("UPDATE", f"WHEN {changed}", f"'UPDATE {name(table)} SET '||substr({settings},2)||{where}"),
                ("DELETE", "", f"'DELETE FROM {name(table)}'||{where}"),
            ):
                conn.execute(
                    f"CREATE TRIGGER {name(f'_build_{event}_{table}')} AFTER {event} ON {name(table)} {condition} "
                    f"BEGIN INSERT INTO _build_rows(statement) VALUES({statement}); END"
                )


def store_build(db: Database, run_id: str, scratch_db: Database, *, candidate_identity, outputs, baseline, baseline_modes):
    """Keep the finished scratch build of ``run_id`` until it is finalized."""
    from .service import _reflink_copy2
    source = scratch_db.settings.data_dir
    database = scratch_db.settings.db_path.name
    with scratch_db.connection() as conn:
        rows = [row[0] for row in conn.execute("SELECT statement FROM _build_rows ORDER BY sequence")]
    files = sorted(
        path for path, stat in file_stats(source).items()
        if baseline.get(path) != stat and path not in {database, database + "-wal", database + "-shm"}
    )
    with publication_lock(db):
        directory = publication_root(db) / run_id
        if directory.exists():
            remove_tree(directory)
        for path in files:
            target = directory / "data" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            _reflink_copy2(source / path, target)
        directory.mkdir(parents=True, exist_ok=True)
        build = {
            "candidate_identity": candidate_identity,
            "outputs": outputs,
            "rows": rows,
            "receipt": {
                "state": "publishing", "directory": run_id, "files": files,
                "directory_modes": {path: mode for path, mode in directory_modes(source).items()
                                    if baseline_modes.get(path) != mode},
            },
        }
        (directory / "build.json").write_text(json.dumps(build), encoding="utf-8")
        for path in directory.rglob("*"):
            if path.is_dir():
                sync_directory(path)
            else:
                with path.open("rb") as handle:
                    os.fsync(handle.fileno())
        sync_directory(directory)
        sync_directory(directory.parent)


def stored_build(db: Database, run_id: str):
    path = publication_root(db) / run_id / "build.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


class Publication:
    def __init__(self, db: Database, directory: Path):
        self.db = db
        self.directory = directory
        self.data = directory / "data"
        self.backups = directory / "replaced"

    def promote(self, receipt, fail_after=None):
        self.backups.mkdir(exist_ok=True)
        for ordinal, name in enumerate(receipt["files"]):
            relative = Path(name)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("Invalid publication path")
            staged = self.data / relative
            live = self.db.settings.data_dir / relative
            backup = self.backups / relative
            if staged.exists():
                live.parent.mkdir(parents=True, exist_ok=True)
                # Never follow a live ancestor symlink outside the data root.
                if not live.parent.resolve().is_relative_to(self.db.settings.data_dir.resolve()):
                    raise ValueError("Publication path leaves the data root")
                if (live.exists() or live.is_symlink()) and not backup.exists():
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    # Retain the old inode without removing the live name: the
                    # subsequent replace is one atomic old-to-new publication.
                    os.link(live, backup, follow_symlinks=False)
                    sync_directory(backup.parent)
                os.replace(staged, live)
                sync_directory(staged.parent)
                sync_directory(live.parent)
            elif not live.is_file():
                raise FileNotFoundError(f"Missing publication output: {name}")
            if ordinal == 0:
                failpoint("mid_promotion", fail_after)
        for name, mode in sorted(receipt.get("directory_modes", {}).items(), reverse=True):
            directory = self.db.settings.data_dir / name
            directory.mkdir(parents=True, exist_ok=True)
            directory.chmod(mode)
            sync_directory(directory)

    def discard(self):
        if self.directory.exists():
            remove_tree(self.directory)


def failpoint(phase, fail_after):
    if fail_after == phase:
        raise RuntimeError("forced failure after " + phase)


def finish(db, run_id, commit, fail_after=None):
    receipt = commit["publication"]
    publication = Publication(db, publication_root(db) / receipt["directory"])
    publication.promote(receipt, fail_after)
    failpoint("after_promotion", fail_after)
    commit = {**commit, "publication": {**receipt, "state": "done"}}
    now = utcnow()
    with db.transaction() as conn:
        conn.execute(
            "UPDATE character_creation_runs SET commit_json=?,status='CLEAN_AND_FINALIZED',"
            "updated_at=?,completed_at=? WHERE run_id=?",
            (canonical_json(commit), now, now, run_id),
        )
    publication.discard()


def recover(db):
    """Called under publication_lock at startup and before a new finalization."""
    with db.connection() as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='character_creation_runs'").fetchone():
            return
        rows = conn.execute("SELECT run_id FROM character_creation_runs WHERE status='PUBLISHING'").fetchall()
    for row in rows:
        with db.connection() as conn:
            commit = json.loads(conn.execute(
                "SELECT commit_json FROM character_creation_runs WHERE run_id=?", (row["run_id"],)
            ).fetchone()["commit_json"] or "{}")
        receipt = commit.get("publication")
        if not receipt:
            continue
        directory = receipt["directory"]
        if Path(directory).name != directory or directory in {".", ".."}:
            raise ValueError("Invalid publication directory")
        if receipt["state"] == "publishing":
            finish(db, row["run_id"], commit)
        else:
            Publication(db, publication_root(db) / directory).discard()
    # A build is kept only while its run can still be finalized.
    with db.connection() as conn:
        unfinished = {row["run_id"] for row in conn.execute(
            "SELECT run_id FROM character_creation_runs "
            "WHERE status NOT IN ('CLEAN_AND_FINALIZED','CANCELLED','REVISED')"
        )}
    for directory in publication_root(db).iterdir():
        if directory.is_dir() and directory.name not in unfinished:
            remove_tree(directory)
