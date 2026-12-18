"""An explicit, separate SQLite database for campaign snapshots and receipts."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import json
import sqlite3
from typing import Iterator

from .models import World, require, validate_world


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


class CampaignStore:
    def __init__(self, database_path: str | Path):
        self.path = Path(database_path).expanduser().resolve()
        require(self.path.parent.is_dir(), "DATABASE_PARENT_MISSING")
        # Refuse to adopt an application/character database by accident.
        with self.transaction(configure=False) as connection:
            tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            expected = {"campaign_meta", "campaign_worlds", "campaign_receipts", "campaign_events"}
            require(not tables or tables == expected, "NOT_A_CAMPAIGN_DATABASE")
            if tables:
                row = connection.execute("SELECT version FROM campaign_meta").fetchall()
                require(len(row) == 1 and row[0][0] == 1, "UNSUPPORTED_DATABASE_VERSION")
            else:
                connection.execute("CREATE TABLE campaign_meta (version INTEGER NOT NULL)")
                connection.execute("INSERT INTO campaign_meta VALUES (1)")
                connection.execute("""CREATE TABLE campaign_worlds (
                    world_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, snapshot TEXT NOT NULL
                )""")
                connection.execute("""CREATE TABLE campaign_receipts (
                    world_id TEXT NOT NULL REFERENCES campaign_worlds(world_id),
                    subject_id TEXT NOT NULL, command_id TEXT NOT NULL,
                    request_hash TEXT NOT NULL, receipt TEXT NOT NULL,
                    PRIMARY KEY (world_id, subject_id, command_id)
                )""")
                connection.execute("""CREATE TABLE campaign_events (
                    world_id TEXT NOT NULL REFERENCES campaign_worlds(world_id),
                    revision INTEGER NOT NULL, event_index INTEGER NOT NULL, event TEXT NOT NULL,
                    PRIMARY KEY (world_id, revision, event_index)
                )""")
        with self.connection() as connection:
            connection.execute("PRAGMA journal_mode=WAL")

    @contextmanager
    def connection(self, *, configure: bool = True) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=15000")
            if configure:
                connection.execute("PRAGMA synchronous=FULL")
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self, *, configure: bool = True) -> Iterator[sqlite3.Connection]:
        with self.connection(configure=configure) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.execute("COMMIT")
            except BaseException:
                connection.execute("ROLLBACK")
                raise

    def create_world(self, world: World) -> None:
        """Trusted host bootstrap only. No import from live character state here."""
        validate_world(world)
        require(world.revision == 0, "NEW_WORLD_REVISION_MUST_BE_ZERO")
        with self.transaction() as connection:
            require(connection.execute("SELECT 1 FROM campaign_worlds WHERE world_id=?",
                                       (world.world_id,)).fetchone() is None, "WORLD_EXISTS")
            connection.execute("INSERT INTO campaign_worlds VALUES (?, ?, ?)",
                               (world.world_id, world.revision, canonical(world.to_dict())))

    @staticmethod
    def load(connection: sqlite3.Connection, world_id: str) -> World:
        row = connection.execute("SELECT snapshot, revision FROM campaign_worlds WHERE world_id=?", (world_id,)).fetchone()
        require(row is not None, "WORLD_NOT_FOUND")
        world = World.from_dict(json.loads(row["snapshot"]))
        require(world.revision == row["revision"], "SNAPSHOT_REVISION_MISMATCH")
        return world
