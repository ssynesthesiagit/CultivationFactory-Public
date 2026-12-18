"""Host-facing boundary for admitted commands; transport authentication is external."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
import secrets
from typing import Callable

from .models import EngineError, World, identifier, integer, require
from .rules import COMMANDS, GM_COMMANDS, transition
from .store import CampaignStore, canonical
from .views import player_context


@dataclass(frozen=True)
class Command:
    command_id: str
    expected_revision: int
    kind: str
    actor_id: str | None = None
    payload: dict = field(default_factory=dict)


class CampaignEngine:
    def __init__(self, database_path: str | Path, *, roll_die: Callable[[int], int] | None = None):
        self.store = CampaignStore(database_path)
        self.roll_die = roll_die or (lambda sides: secrets.randbelow(sides) + 1)

    def create_world(self, world: World) -> None:
        self.store.create_world(world)

    @staticmethod
    def _authorize(world: World, subject_id: str, actor_id: str | None = None, *, gm: bool = False) -> None:
        member = world.members.get(subject_id)
        require(member is not None, "ACCESS_DENIED")
        require(not gm or member.role == "gm", "ACCESS_DENIED")
        if actor_id is not None:
            require(actor_id in world.actors and (member.role == "gm" or actor_id in member.actor_ids), "ACCESS_DENIED")

    def execute(self, world_id: str, subject_id: str, command: Command) -> dict:
        """Atomically persist state, semantic events, and the retry receipt.

        subject_id comes from the authenticated host, not a portal/model field.
        A successful retry returns the original receipt even after later commands.
        Reusing a key for different input fails. Rejections consume no revision.
        """
        require(identifier(world_id) and identifier(subject_id) and identifier(command.command_id), "INVALID_COMMAND_ID")
        require(integer(command.expected_revision) and isinstance(command.kind, str)
                and command.kind in COMMANDS, "INVALID_COMMAND")
        require(command.actor_id is None or identifier(command.actor_id), "INVALID_ACTOR_ID")
        require(isinstance(command.payload, dict), "INVALID_PAYLOAD")
        try:
            request = canonical(asdict(command))
            require(len(request.encode("utf-8")) <= 65536, "COMMAND_TOO_LARGE")
            # Freeze mutable caller-owned payloads before entering the transaction.
            payload = json.loads(request)["payload"]
        except (TypeError, ValueError) as error:
            if isinstance(error, EngineError):
                raise
            raise EngineError("INVALID_PAYLOAD") from error
        request_hash = hashlib.sha256(request.encode("utf-8")).hexdigest()
        with self.store.transaction() as connection:
            world = self.store.load(connection, world_id)
            self._authorize(world, subject_id, command.actor_id, gm=command.kind in GM_COMMANDS)
            old = connection.execute(
                "SELECT request_hash, receipt FROM campaign_receipts WHERE world_id=? AND subject_id=? AND command_id=?",
                (world_id, subject_id, command.command_id),
            ).fetchone()
            if old:
                require(old["request_hash"] == request_hash, "IDEMPOTENCY_KEY_REUSED")
                return json.loads(old["receipt"])
            require(world.revision == command.expected_revision, "STALE_REVISION")
            # Stable internal activity identity, including principal and campaign scope.
            activity_id = hashlib.sha256(canonical([world_id, subject_id, command.command_id]).encode()).hexdigest()
            updated, events = transition(world, command.actor_id, command.kind, payload, activity_id, self.roll_die)
            updated.revision += 1
            receipt = {"command_id": command.command_id, "revision": updated.revision,
                       "minute": updated.minute, "events": events}
            connection.execute("UPDATE campaign_worlds SET revision=?, snapshot=? WHERE world_id=?",
                               (updated.revision, canonical(updated.to_dict()), world_id))
            connection.executemany("INSERT INTO campaign_events VALUES (?, ?, ?, ?)",
                                   [(world_id, updated.revision, i, canonical(e)) for i, e in enumerate(events)])
            connection.execute("INSERT INTO campaign_receipts VALUES (?, ?, ?, ?, ?)",
                               (world_id, subject_id, command.command_id, request_hash, canonical(receipt)))
            return receipt

    def context(self, world_id: str, subject_id: str, actor_id: str) -> dict:
        with self.store.connection() as connection:
            world = self.store.load(connection, world_id)
            self._authorize(world, subject_id, actor_id)
            return player_context(world, actor_id)

    def gm_snapshot(self, world_id: str, subject_id: str) -> dict:
        with self.store.connection() as connection:
            world = self.store.load(connection, world_id)
            self._authorize(world, subject_id, gm=True)
            return world.to_dict()

    def gm_events(self, world_id: str, subject_id: str, *, after_revision: int = 0) -> list[dict]:
        require(integer(after_revision), "INVALID_REVISION")
        with self.store.connection() as connection:
            world = self.store.load(connection, world_id)
            self._authorize(world, subject_id, gm=True)
            return [{"revision": row["revision"], "index": row["event_index"], **json.loads(row["event"])}
                    for row in connection.execute(
                        "SELECT revision, event_index, event FROM campaign_events WHERE world_id=? AND revision>? ORDER BY revision, event_index",
                        (world_id, after_revision))]
