from __future__ import annotations

import base64
import fcntl
import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from .canonical import canonical_bytes, canonical_sha256
from .diagnostics import RecoveryDisposition, error
from .gate2_engine import Gate2Engine
from .gate2_runtime_models import ActionIntent, CombatEvent, MatchState, RollRecord, TerminalResult
from .gate3_models import (
    Gate3CommitPayload,
    Gate3Genesis,
    Gate3Manifest,
    Gate3MatchLock,
    Gate3Snapshot,
)
from .gate3_reducer import Gate3EventReducer, canonical_state_document, enrich_committed_events
from .portable_runtime_authority import PortableRuntimeAuthority, RUNTIME_AUTHORITY_FILE, SOURCE_PACKAGE_FILE
from .saved_fight_format import UNSUPPORTED_MESSAGE, UnsupportedSavedFight, read_saved_json, read_saved_model

# Compiled Factory characters (combat/factory_compiler.py) saved with the match.
TYPED_BUNDLES_FILE = "Typed_Character_Bundles.json"
# A Factory test fight's arena (combat/arenas/*.json) saved with the match.
ARENA_FILE = "Arena_Battlefield.json"


def saved_engine_inputs(match_dir: Path) -> dict[str, Any]:
    """What a fight was started with beside its state: its characters, its map and a portable character's rules."""
    def optional(name):
        path = Path(match_dir) / name
        return read_saved_json(path) if path.is_file() else None

    return {
        "typed_bundles": tuple(optional(TYPED_BUNDLES_FILE) or ()),
        "battlefield": optional(ARENA_FILE),
        "runtime_authority": optional(RUNTIME_AUTHORITY_FILE),
    }


MATCH_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
MATCH_DIRECTORY_PREFIX = "m1_"


def _gate3_error(
    code: str,
    explanation: str,
    *,
    phase: str,
    subsystem: str,
    match_id: str | None = None,
    recommended_action: str,
    recovery: RecoveryDisposition = RecoveryDisposition.STOP,
    details: dict[str, Any] | None = None,
):
    return error(
        code,
        explanation,
        phase=phase,
        subsystem=subsystem,
        entity_id=match_id,
        recommended_action=recommended_action,
        recovery=recovery,
        details=details or {},
    )


def validate_match_id(match_id: str) -> str:
    if not MATCH_ID_PATTERN.fullmatch(match_id):
        raise _gate3_error(
            "MATCH_STORAGE_PATH_REJECTED",
            "The match ID is not a safe logical match identifier.",
            phase="STORAGE_PATH",
            subsystem="GATE3_STORAGE",
            match_id=match_id,
            recommended_action="Use only letters, numbers, period, underscore, colon, or hyphen.",
        )
    return match_id


def encode_match_directory_name(match_id: str) -> str:
    """A fight's folder name: its ID in base64url, so every ID makes a legal file name."""
    payload = base64.urlsafe_b64encode(validate_match_id(match_id).encode("utf-8")).decode("ascii")
    return MATCH_DIRECTORY_PREFIX + payload.rstrip("=")


def decode_match_directory_name(component: str) -> str:
    payload = component.removeprefix(MATCH_DIRECTORY_PREFIX)
    return validate_match_id(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode("utf-8"))


def drop_last_record(path: Path) -> None:
    """Take back the PREPARE of a step that was never accepted, so the same step can be tried again."""
    with path.open("r+b") as handle:
        raw = handle.read()
        handle.truncate(raw.rfind(b"\n", 0, len(raw) - 1) + 1)
        os.fsync(handle.fileno())


def atomic_write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp")
    with temp.open("wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    # One fsync (the file content above) is the durability boundary: the
    # directory entry after replace is not fsynced, because every file written
    # here is either rebuildable from the fsynced journal COMMIT or, at match
    # creation, not yet a committed transaction.
    os.replace(temp, path)


class LocalMatchWriterLock:
    def __init__(self, path: Path, match_id: str):
        self.path = path
        self.match_id = match_id
        self._handle = None

    def __enter__(self):
        # Nothing here makes a folder. A missing parent (a deleted fight) raises
        # FileNotFoundError from open(), so a lock can never re-create a match.
        self._handle = self.path.open("a+b")
        try:
            fcntl.flock(self._handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self._handle.close()
            self._handle = None
            raise _gate3_error(
                "MATCH_STORAGE_LOCKED",
                "Another local process currently owns this match directory.",
                phase="MATCH_OPEN",
                subsystem="GATE3_STORAGE",
                match_id=self.match_id,
                recommended_action="Close the other match process and retry.",
                recovery=RecoveryDisposition.RETRY,
                details={"lock_path": str(self.path)},
            ) from exc
        # The content only says that a writer is at work (writer_lock_owned_or_stale); the system lock keeps others out.
        self._handle.truncate(0)
        self._handle.write(str(os.getpid()).encode("ascii"))
        self._handle.flush()
        return self

    def __exit__(self, exc_type, exc, tb):
        self._handle.truncate(0)
        self._handle.close()  # also frees the system lock
        self._handle = None


class Gate3MatchStore:
    def __init__(self, userdata_root: Path, match_id: str):
        userdata_root = Path(userdata_root).resolve()
        matches_root = userdata_root / "Combat" / "Matches"
        self._set_paths(matches_root, matches_root / encode_match_directory_name(match_id), match_id)

    @classmethod
    def from_match_dir(cls, match_dir: Path, match_id: str) -> Gate3MatchStore:
        """A store view for a caller that already resolved the fight folder.

        The table and its seat runner hold the folder, not the combat
        service's UserData root, so they take the same writer lock without
        reaching through the combat service. The lock file sits beside the
        Matches collection (the folder's parent), exactly as the
        UserData-root constructor puts it, so both views reserve one inode.
        This view never resolves or makes a folder: a missing match folder
        still raises FileNotFoundError from ``writer_lock``.
        """
        store = cls.__new__(cls)
        store._set_paths(Path(match_dir).parent, Path(match_dir), validate_match_id(match_id))
        return store

    def _set_paths(self, matches_root: Path, match_dir: Path, match_id: str) -> None:
        self.matches_root = matches_root
        self.match_id = match_id
        self.match_dir = match_dir
        # Keep the lock inode outside the fight and out of saved-fight listings.
        lock_root = self.matches_root.with_name(f"{self.matches_root.name}.writer-locks")
        self.lock_path = lock_root / f"{encode_match_directory_name(self.match_id)}.lock"
        self.match_lock_path = self.match_dir / "MatchLock.json"
        self.genesis_path = self.match_dir / "GenesisState.json"
        self.journal_path = self.match_dir / "Journal.ndjson"
        self.manifest_path = self.match_dir / "Manifest.json"
        self.snapshots_dir = self.match_dir / "Snapshots"

    @contextmanager
    def writer_lock(self, *, create: bool = False):
        """Reserve this fight for one writer; the lock inode lives outside the match.

        Keeping the lock beside the match collection keeps the same inode reserved
        across a deletion, so a fight cannot be removed while a writer owns it, and
        the lock file never shows up in a saved-fight listing. Callers default to an
        existing fight, where a missing match directory raises FileNotFoundError
        before anything is written; create=True reserves a fight about to be created.
        """
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        with LocalMatchWriterLock(self.lock_path, self.match_id):
            if not create and not self.match_dir.is_dir():
                raise FileNotFoundError(self.match_dir)
            yield

    def writer_lock_owned_or_stale(self) -> bool:
        """True when the writer lock file carries owner metadata (read-only check).

        A clean release empties the file, so bytes mean either a writer holds the
        lock now or one stopped without releasing it. Either way a load must take
        the lock: to wait for the writer, or to diagnose and replace the stale owner.
        """
        try:
            return self.lock_path.stat().st_size > 0
        except FileNotFoundError:
            return False

    def append_record(self, document: dict[str, Any], *, sync: bool = True) -> dict[str, Any]:
        with self.journal_path.open("ab") as handle:
            handle.write(canonical_bytes(document) + b"\n")
            handle.flush()
            if sync:
                os.fsync(handle.fileno())
        return document

    def read_journal(self) -> tuple[list[dict[str, Any]], bytes]:
        """Every complete journal record, and the unfinished last line a power cut can leave; never writes."""
        data = self.journal_path.read_bytes()
        end = data.rfind(b"\n") + 1
        return [json.loads(line) for line in data[:end].splitlines()], data[end:]

    def repair_trailing_partial(self, trailing: bytes) -> None:
        """Cut off the unfinished last line a power cut can leave."""
        if trailing:
            with self.journal_path.open("r+b") as handle:
                handle.truncate(self.journal_path.stat().st_size - len(trailing))
                os.fsync(handle.fileno())

    def write_snapshot(
        self,
        state: MatchState,
        *,
        commanded_cui_this_turn: bool,
        journal_record_sequence: int,
    ) -> Path:
        snapshot = Gate3Snapshot(
            match_id=self.match_id,
            journal_record_sequence=journal_record_sequence,
            state=state,
            commanded_cui_this_turn=commanded_cui_this_turn,
        )
        path = self.snapshots_dir / f"Snapshot_{journal_record_sequence:08d}.json"
        self.snapshots_dir.mkdir(exist_ok=True)
        atomic_write_bytes(path, canonical_bytes(snapshot.model_dump(mode="json", by_alias=True)) + b"\n")
        # A reader may be opening the one before this; older ones serve nobody.
        for old in sorted(self.snapshots_dir.glob("Snapshot_*.json"), reverse=True)[3:]:
            old.unlink(missing_ok=True)
        return path

    def latest_snapshot(self, record_count: int) -> Gate3Snapshot | None:
        """The newest snapshot taken at or before the last journal record that was read."""
        for path in sorted(self.snapshots_dir.glob("Snapshot_*.json"), reverse=True):
            if int(path.stem.removeprefix("Snapshot_")) <= record_count:
                return read_saved_model(path, Gate3Snapshot)
        return None


@dataclass
class _Gate3LoadPlan:
    """A saved fight as loaded in memory, with the repairs it still needs on disk.

    The whole load runs before anything is written, so a save this version cannot open keeps its exact bytes.
    """

    engine: Gate2Engine
    records: list[dict[str, Any]]
    diagnostics: list[dict[str, Any]]
    truncate_trailing: bytes
    journal_appends: list[dict[str, Any]]
    controller_appends: list[dict[str, Any]]
    rebuild_manifest: bool

    @property
    def writes(self) -> bool:
        """True when ``_apply_load_plan`` has anything to write."""
        return bool(self.truncate_trailing or self.journal_appends or self.controller_appends or self.rebuild_manifest)


class Gate3Persistence:
    # The persistence layer that owns a match selects its engine for both genesis and resume.
    engine_type = Gate2Engine

    def __init__(self, source_root: Path, userdata_root: Path):
        self.source_root = Path(source_root).resolve()
        self.userdata_root = Path(userdata_root).resolve()
        self.reducer = Gate3EventReducer()

    # ------------------------------------------------------------------
    # Content and immutable authority
    # ------------------------------------------------------------------
    def create_match(
        self, *, match_seed: str, maximum_rounds: int = 20,
        genesis_setup: dict[str, dict[str, object]] | None = None,
        roster_setup: dict[str, object] | None = None,
        runtime_authority: dict[str, Any] | None = None,
        source_package: Path | None = None,
        typed_bundles: tuple[dict[str, Any], ...] = (),
        battlefield: dict[str, Any] | None = None,
    ) -> "PersistentMatchSession":
        authority = PortableRuntimeAuthority.model_validate(runtime_authority) if runtime_authority else None
        runtime_document = authority.model_dump(mode="json", by_alias=True) if authority else None
        engine = self.engine_type(
            self.source_root, match_seed=match_seed, maximum_rounds=maximum_rounds,
            genesis_setup=genesis_setup, roster_setup=roster_setup,
            runtime_authority=runtime_document,
            typed_bundles=tuple(typed_bundles), battlefield=battlefield,
        )
        store = Gate3MatchStore(self.userdata_root, engine.state.match_id)
        store.match_dir.mkdir(parents=True, exist_ok=True)  # the create path makes its folder before locking
        with store.writer_lock(create=True):
            if store.match_lock_path.exists():
                raise FileExistsError(store.match_dir)
            store.journal_path.touch()
            genesis = Gate3Genesis(
                match_id=engine.state.match_id,
                state=engine.state,
                initial_events=tuple(event.model_dump(mode="json") for event in engine.events),
                initial_rolls=tuple(roll.model_dump(mode="json") for roll in engine.rolls),
                commanded_cui_this_turn=bool(engine._commanded_cui_this_turn),
            )
            match_lock = Gate3MatchLock(
                match_id=engine.state.match_id,
                match_seed=match_seed,
                initial_roll_counter=engine.state.roll_counter,
                actor_ids=tuple(sorted(engine.state.actors)),
                created_at_display=datetime.now(timezone.utc).isoformat(),
            )
            if runtime_document is not None:
                atomic_write_bytes(store.match_dir / SOURCE_PACKAGE_FILE, Path(source_package).read_bytes())
            for name, document in (
                (RUNTIME_AUTHORITY_FILE, runtime_document),
                (TYPED_BUNDLES_FILE, list(typed_bundles)),
                (ARENA_FILE, battlefield),
                (store.genesis_path.name, genesis.model_dump(mode="json", by_alias=True)),
                (store.match_lock_path.name, match_lock.model_dump(mode="json", by_alias=True)),
            ):
                if document:
                    atomic_write_bytes(store.match_dir / name, canonical_bytes(document) + b"\n")
            self._write_manifest(store, engine.state, 0)
        return PersistentMatchSession(self, store, match_lock, engine)

    def _load_lock_genesis(self, store: Gate3MatchStore) -> tuple[Gate3MatchLock, Gate3Genesis]:
        """What the fight is, and the state it started from."""
        if not store.match_dir.is_dir():
            raise FileNotFoundError(store.match_dir)
        return read_saved_model(store.match_lock_path, Gate3MatchLock), read_saved_model(store.genesis_path, Gate3Genesis)

    # ------------------------------------------------------------------
    # Replay and load
    # ------------------------------------------------------------------
    @staticmethod
    def _commit_records(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        """Every record that moved the fight on: a finished step, or the note a refused one leaves (kept in its ABORT)."""
        receipts = []
        for record in records:
            if record["record_type"] == "COMMIT":
                receipts.append(record)
            elif record["record_type"] == "ABORT":
                receipts.append({**record, **record["refusal_receipt"]})
        return receipts

    def _apply_commit(self, state: MatchState, record: dict[str, Any]) -> None:
        self.reducer.apply_events_in_place(state, record["events"])
        state.state_version = record["post_state_version"]
        state.roll_counter = record["roll_counter_end"]
        if record["terminal_result"] is not None:
            state.terminal_result = TerminalResult.model_validate(record["terminal_result"])

    def saved_position(
        self, store: Gate3MatchStore, genesis: Gate3Genesis, records: list[dict[str, Any]],
    ) -> tuple[MatchState, list[dict[str, Any]], list[dict[str, Any]], bool]:
        """Where the fight stands after ``records``: state, all events, all rolls, commanded_cui_this_turn.

        The state comes from the newest snapshot and the steps after it, so opening a long fight costs no more.
        """
        commits = self._commit_records(records)
        start = store.latest_snapshot(len(records)) or genesis
        done = getattr(start, "journal_record_sequence", 0)
        state = start.state.model_copy(deep=True)
        commanded = start.commanded_cui_this_turn
        events, rolls = list(genesis.initial_events), list(genesis.initial_rolls)
        for record in commits:
            events.extend(record["events"])
            rolls.extend(record["rolls"])
            if record["record_sequence"] <= done:
                continue
            self._apply_commit(state, record)
            control = record["events"][-1]["payload"].get("gate3_runtime_control_after") if record["events"] else None
            if control is not None:
                commanded = bool(control["commanded_cui_this_turn"])
        return state, events, rolls, commanded

    def history_boundaries(self, match_id: str) -> dict[str, Any]:
        """The state after every step of the fight, for the battle timeline; writes nothing."""
        store = Gate3MatchStore(self.userdata_root, match_id)
        lock, genesis = self._load_lock_genesis(store)
        records, _trailing = store.read_journal()
        state = genesis.state.model_copy(deep=True)
        boundaries: list[dict[str, Any]] = [{
            "boundary_index": 0,
            "boundary_kind": "GENESIS",
            "record_sequence": 0,
            "transaction_id": "txn:match-creation",
            "intent": None,
            "events": list(genesis.initial_events),
            "rolls": list(genesis.initial_rolls),
            "state": canonical_state_document(state),
        }]
        for record in self._commit_records(records):
            self._apply_commit(state, record)
            boundaries.append({
                "boundary_index": len(boundaries),
                "boundary_kind": record["record_type"],
                "record_sequence": record["record_sequence"],
                "transaction_id": record["transaction_id"],
                "intent": record["intent"],
                "events": record["events"],
                "rolls": record["rolls"],
                "state": canonical_state_document(state),
            })
        return {
            "match_id": lock.match_id,
            "journal_record_count": len(records),
            "commit_count": sum(row["boundary_kind"] == "COMMIT" for row in boundaries),
            "boundaries": boundaries,
        }

    def _engine_from_loaded(
        self,
        state: MatchState,
        events: list[dict[str, Any]],
        rolls: list[dict[str, Any]],
        *,
        commanded_cui_this_turn: bool,
    ) -> Gate2Engine:
        inputs = saved_engine_inputs(Gate3MatchStore(self.userdata_root, state.match_id).match_dir)
        return self.engine_type.from_boundary(
            self.source_root, state, [CombatEvent.model_validate(event) for event in events],
            [RollRecord.model_validate(roll) for roll in rolls],
            commanded_cui_this_turn=commanded_cui_this_turn, take_state=True, **inputs,
        )

    def load_match(self, match_id: str) -> "PersistentMatchSession":
        store = Gate3MatchStore(self.userdata_root, match_id)
        lock, genesis = self._load_lock_genesis(store)
        # A fight at rest is read without the writer lock: holding it would refuse every step
        # saved meanwhile. A tail a writer is still appending looks torn or unfinished, so only
        # a plan made under the lock may repair it. A session that goes stale later is refused
        # by command_boundary's tail check.
        plan = None
        if not store.writer_lock_owned_or_stale():
            plan = self._plan_load(store, genesis, defer_recovery=True)
        if plan is None or plan.writes:
            with store.writer_lock():
                plan = self._plan_load(store, genesis)
                self._apply_load_plan(store, plan)
        return PersistentMatchSession(
            self, store, lock, plan.engine, diagnostics=plan.diagnostics, records=plan.records
        )

    def _plan_load(
        self,
        store: Gate3MatchStore,
        genesis: Gate3Genesis,
        *,
        defer_recovery: bool = False,
    ) -> _Gate3LoadPlan | None:
        """Load the fight in memory and note the repairs it needs, writing nothing.

        With ``defer_recovery`` (a plan made without the writer lock) an unfinished journal
        returns None: a writer may still be at that tail.
        """
        records, trailing = store.read_journal()
        if defer_recovery and self._journal_needs_recovery(records, trailing):
            return None
        diagnostics: list[dict[str, Any]] = []
        journal_appends: list[dict[str, Any]] = []
        controller_appends: list[dict[str, Any]] = []
        if records and records[-1]["record_type"] == "PREPARE":
            notice, finished = self._recover_incomplete_prepare(
                store, genesis, records, controller_appends=controller_appends
            )
            diagnostics.append(notice)
            records.append(finished)
            journal_appends.append(finished)
        state, events, rolls, commanded = self.saved_position(store, genesis, records)
        engine = self._engine_from_loaded(state, events, rolls, commanded_cui_this_turn=commanded)
        return _Gate3LoadPlan(
            engine=engine,
            records=records,
            diagnostics=diagnostics,
            truncate_trailing=trailing,
            journal_appends=journal_appends,
            controller_appends=controller_appends,
            # The program can stop between a step's COMMIT and its manifest.
            rebuild_manifest=(not store.manifest_path.is_file()
                              or read_saved_json(store.manifest_path)["last_valid_journal_record"] != len(records)),
        )

    def _apply_load_plan(self, store: Gate3MatchStore, plan: _Gate3LoadPlan) -> None:
        """Write the repairs a completed ``_plan_load`` decided on."""
        store.repair_trailing_partial(plan.truncate_trailing)
        for record in plan.journal_appends:
            store.append_record(record)
        if plan.rebuild_manifest:
            self._write_manifest(store, plan.engine.state, len(plan.records))

    def needs_recovery(self, match_id: str) -> bool:
        """Read-only twin of the journal repairs planned by _plan_load."""
        records, trailing = Gate3MatchStore(self.userdata_root, match_id).read_journal()
        return self._journal_needs_recovery(records, trailing)

    @staticmethod
    def _journal_needs_recovery(records: list[dict[str, Any]], trailing: bytes) -> bool:
        """The program stopped while it was writing a record, or between a step's PREPARE and its COMMIT."""
        return bool(trailing or (records and records[-1]["record_type"] == "PREPARE"))

    def _recover_incomplete_prepare(
        self,
        store: Gate3MatchStore,
        genesis: Gate3Genesis,
        records: list[dict[str, Any]],
        *,
        controller_appends: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Finish in memory the step the program was stopped in; returns ``(notice, its journal record)``.

        ``controller_appends`` collects the controller-journal records a subclass wants written with it.
        """
        prepare = records[-1]
        intent = ActionIntent.model_validate(prepare["intent"])
        state, events, rolls, commanded = self.saved_position(store, genesis, records[:-1])
        engine = self._engine_from_loaded(state, events, rolls, commanded_cui_this_turn=commanded)
        self._validate_intent_binding(engine, intent, prepare["candidate_binding"])
        event_start, roll_start = len(engine.events), len(engine.rolls)
        refused = self.execute_recorded_intent(engine, intent, prepare["candidate_binding"])
        _commit, record = self.step_record(engine, prepare, event_start, roll_start, refused)
        return {
            "code": ("MATCH_RECOVERY_PREPARED_TRANSACTION_REFUSED" if refused is not None
                     else "MATCH_RECOVERY_PREPARED_TRANSACTION_COMPLETED"),
            "match_id": store.match_id,
            "last_valid_transaction": prepare["transaction_id"],
        }, record

    @staticmethod
    def step_record(
        engine: Gate2Engine, prepare: dict[str, Any], event_start: int, roll_start: int, refused: Exception | None,
    ) -> tuple[Gate3CommitPayload, dict[str, Any]]:
        """The record that closes a prepared step: its COMMIT, or an ABORT holding the note of its refusal."""
        events = enrich_committed_events(engine.events[event_start:], post_engine=engine)
        commit = Gate3CommitPayload(
            transaction_id=prepare["transaction_id"],
            intent=ActionIntent.model_validate(prepare["intent"]),
            post_state_version=engine.state.state_version,
            event_sequence_start=events[0]["sequence"] if events else prepare["event_sequence_before"] + 1,
            event_sequence_end=events[-1]["sequence"] if events else prepare["event_sequence_before"],
            roll_counter_start=prepare["roll_counter_start"],
            roll_counter_end=engine.state.roll_counter,
            events=events,
            rolls=tuple(roll.model_dump(mode="json") for roll in engine.rolls[roll_start:]),
            terminal_result=engine.state.terminal_result,
        )
        document = commit.model_dump(mode="json")
        if refused is not None:
            document = {
                "transaction_id": prepare["transaction_id"],
                "intent": prepare["intent"],
                "diagnostic": refused.diagnostic.model_dump(mode="json"),
                "refusal_receipt": document,
            }
        return commit, {
            "record_type": "COMMIT" if refused is None else "ABORT",
            "record_sequence": prepare["record_sequence"] + 1,
            **document,
        }

    # ------------------------------------------------------------------
    # Manifest and export
    # ------------------------------------------------------------------
    def _write_manifest(self, store: Gate3MatchStore, state: MatchState, record_count: int) -> None:
        """The short card of the fight: the lists and the update check read it without opening the fight."""
        manifest = Gate3Manifest(
            match_id=store.match_id,
            status="ACTIVE" if state.terminal_result is None else "COMPLETE",
            last_valid_journal_record=record_count,
            last_event_sequence=state.event_sequence,
            state_version=state.state_version,
            terminal_result=state.terminal_result,
        )
        atomic_write_bytes(store.manifest_path, canonical_bytes(manifest.model_dump(mode="json", by_alias=True)) + b"\n")

    def match_directory(self, match_id: str) -> Path:
        return Gate3MatchStore(self.userdata_root, match_id).match_dir

    def list_matches(self) -> list[dict[str, Any]]:
        matches_root = self.userdata_root / "Combat" / "Matches"
        rows: list[dict[str, Any]] = []
        for path in sorted(matches_root.glob(MATCH_DIRECTORY_PREFIX + "*")):
            row: dict[str, Any] = {"match_id": decode_match_directory_name(path.name)}
            try:
                read_saved_model(path / "MatchLock.json", Gate3MatchLock)
                manifest = read_saved_model(path / "Manifest.json", Gate3Manifest)
                row.update(
                    status=manifest.status,
                    state_version=manifest.state_version,
                    last_event_sequence=manifest.last_event_sequence,
                )
            except UnsupportedSavedFight:
                # A fight of an older version stays listed, so its owner can delete it.
                row.update(status="UNSUPPORTED", unavailable_message=UNSUPPORTED_MESSAGE)
            rows.append(row)
        return rows

    @staticmethod
    def _validate_intent_binding(
        engine: Gate2Engine, intent: ActionIntent, candidate_binding: dict[str, Any]
    ) -> None:
        from .fact_consent_admission import WORLD_KIND, validate_world_binding
        if candidate_binding.get('kind') == WORLD_KIND:
            validate_world_binding(engine, intent, candidate_binding)
            return
        from .match_ambient import AMBIENT_KIND, validate_ambient_binding
        if candidate_binding.get('kind') == AMBIENT_KIND:
            validate_ambient_binding(engine, intent, candidate_binding)
            return
        from .settings_service import BATCH_KINDS, validate_batch
        if candidate_binding.get("kind") in BATCH_KINDS:
            validate_batch(engine, intent, candidate_binding)
            return
        candidate = engine.bind_recorded_move(intent, candidate_binding) if candidate_binding.get('kind') == 'MOVE' else None
        if candidate is None:
            candidates = {candidate.candidate_id: candidate for candidate in engine.candidates_for_intent(intent)}
            candidate = candidates.get(intent.candidate_id)
        if candidate is None or candidate.model_dump(mode="json") != candidate_binding:
            raise _gate3_error(
                "MATCH_RECOVERY_DETERMINISM_MISMATCH",
                "The prepared candidate binding is no longer the exact legal candidate.",
                phase="MATCH_RECOVERY",
                subsystem="GATE3_RECOVERY",
                match_id=engine.state.match_id,
                recommended_action="Restore the exact content and pre-state; do not substitute another candidate.",
                details={"intent_id": intent.intent_id, "candidate_id": intent.candidate_id},
            )


    @staticmethod
    def execute_recorded_intent(engine, intent, binding):
        """Dispatch only an explicitly recorded versioned input policy; old intents unchanged."""
        from .diagnostics import ActionRefused

        # This is the existing persistent intent checkpoint. It also contains
        # END_TURN's separate mechanical transactions. A response refusal must
        # leave only its diagnostic, not an earlier accepted-intent receipt.
        from .control_flow import ControllerPause

        state_before = engine.state.model_copy(deep=True)
        events_before, rolls_before = list(engine.events), list(engine.rolls)
        counter_before = engine.roller.counter
        commanded_before = engine._commanded_cui_this_turn
        try:
            Gate3Persistence._dispatch_recorded_intent(engine, intent, binding)
        except (Exception, ControllerPause) as exc:
            engine.state = state_before
            engine.events, engine.rolls = events_before, rolls_before
            engine.roller.counter = counter_before
            engine._commanded_cui_this_turn = commanded_before
            from .zones import sync_walls
            sync_walls(engine)
            if not isinstance(exc, ActionRefused):
                raise
            engine._record_action_refusal(exc, intent)
            # Publish the same typed receipt live and durably, including its
            # replay-control fields. Recovery uses this dispatch boundary too.
            engine.events[-1] = CombatEvent.model_validate(
                enrich_committed_events(engine.events[-1:], post_engine=engine)[0]
            )
            return exc

    @staticmethod
    def _dispatch_recorded_intent(engine, intent, binding):
        from .fact_consent_admission import WORLD_KIND, validate_world_binding
        if binding.get('kind') == WORLD_KIND:
            validate_world_binding(engine, intent, binding)
            return
        from .match_ambient import AMBIENT_KIND, execute_ambient_binding
        if binding.get('kind') == AMBIENT_KIND:
            execute_ambient_binding(engine, intent, binding)
            return
        from .settings_service import BATCH_KINDS, execute_batch
        if binding.get("kind") in BATCH_KINDS:
            execute_batch(engine, intent, binding)
        else:
            engine.execute_intent(intent)


class PersistentMatchSession:
    def __init__(
        self,
        persistence: Gate3Persistence,
        store: Gate3MatchStore,
        match_lock: Gate3MatchLock,
        engine: Gate2Engine,
        *,
        diagnostics: list[dict[str, Any]] | None = None,
        records: list[dict[str, Any]] | None = None,
    ):
        self.persistence = persistence
        self.store = store
        self.match_lock = match_lock
        self.engine = engine
        self.diagnostics = diagnostics or []
        self._records = list(records) if records is not None else []

    @property
    def match_id(self) -> str:
        return self.match_lock.match_id

    @contextmanager
    def command_boundary(self):
        """Reserve and check a loaded/retained session before any journal write.

        Gate4 also uses this seam so its controller PREPARE cannot precede a
        stale-session refusal. Nested mechanical execution shares this SAME
        reservation, never a second OS lock. A session belongs to one task.
        """
        if getattr(self, "_command_reserved", False):
            yield
            return
        with self.store.writer_lock():
            # A reused logical match ID can have the same journal tail but a
            # different immutable owner (for example, delete then recreate).
            # Parse the existing schema so formatting alone is not a change.
            current_lock = read_saved_model(self.store.match_lock_path, Gate3MatchLock)
            records = self._records
            expected = canonical_bytes(records[-1]) + b"\n" if records else b""
            with self.store.journal_path.open("rb") as stream:
                stream.seek(0, os.SEEK_END)
                size = stream.tell()
                stream.seek(max(0, size - len(expected)))
                actual = stream.read()
            if current_lock != self.match_lock or actual != expected or (not records and size):
                raise _gate3_error(
                    "MATCH_SESSION_STALE", "This fight changed or was replaced; reopen it before continuing.",
                    phase="INTENT_ACCEPT", subsystem="GATE3_PERSISTENCE", match_id=self.match_id,
                    recommended_action="Discard this session and load the verified saved boundary.",
                    recovery=RecoveryDisposition.RETRY,
                )
            self._command_reserved = True
            try:
                yield
            finally:
                self._command_reserved = False

    def execute_intent(
        self,
        intent: ActionIntent,
        *,
        settings_binding: dict[str, Any] | None = None,
        on_commit: Callable[[Gate3CommitPayload], None] | None = None,
    ) -> None:
        from .control_flow import ControllerPause

        if self.engine.state.terminal_result is not None:
            raise _gate3_error(
                "MATCH_ALREADY_COMPLETE",
                "A completed match cannot accept another intent.",
                phase="INTENT_ACCEPT",
                subsystem="GATE3_PERSISTENCE",
                match_id=self.match_id,
                recommended_action="Use status or export for completed matches.",
            )
        with self.command_boundary():
            engine = self.engine
            records = list(self._records)
            if records and records[-1]["record_type"] == "PREPARE":
                raise _gate3_error(
                    "MATCH_STORAGE_LOCKED",
                    "The journal already has an incomplete prepared transaction.",
                    phase="INTENT_ACCEPT",
                    subsystem="GATE3_PERSISTENCE",
                    match_id=self.match_id,
                    recommended_action="Resume the match to recover the prepared transaction first.",
                )
            if settings_binding is not None:
                self.persistence._validate_intent_binding(engine, intent, settings_binding)
                candidates = {}
                binding = settings_binding
            else:
                candidates = {candidate.candidate_id: candidate for candidate in engine.candidates_for_intent(intent)}
                candidate = candidates.get(intent.candidate_id)
                binding = candidate.model_dump(mode="json") if candidate else None
            if binding is None:
                raise _gate3_error(
                    "GATE2_STALE_OR_ILLEGAL_CANDIDATE",
                    "The selected candidate is not legal in the current state.",
                    phase="INTENT_ACCEPT",
                    subsystem="GATE3_PERSISTENCE",
                    match_id=self.match_id,
                    recommended_action="Regenerate candidates and select one exact current candidate.",
                    recovery=RecoveryDisposition.RETRY,
                )
            intent_document = intent.model_dump(mode="json")
            # PREPARE is flushed but not fsynced: the COMMIT append below is the
            # one fsynced durability boundary, and it also flushes PREPARE. A
            # power loss in between loses only the uncommitted transaction.
            prepare = self.store.append_record({
                "record_type": "PREPARE",
                "record_sequence": len(records) + 1,
                "transaction_id": f"persist:{engine.state.state_version + 1:08d}:{canonical_sha256(intent_document)[:16]}",
                "intent": intent_document,
                "candidate_binding": binding,
                "pre_state_version": engine.state.state_version,
                "event_sequence_before": engine.state.event_sequence,
                "roll_counter_start": engine.state.roll_counter,
            }, sync=False)
            event_start, roll_start = len(engine.events), len(engine.rolls)
            try:
                with engine._reuse_legal_candidates(candidates.values()):
                    refused = self.persistence.execute_recorded_intent(engine, intent, binding)
            except ControllerPause:
                # Preserve the existing recoverable PREPARE protocol. The
                # paused live session cannot accept a new intent before
                # recovery, and does not outrun the durable pre-state.
                self._records = records + [prepare]
                raise
            except Exception:
                # The recorded dispatch already rolled the engine back to
                # the pre-attempt state, so this attempt was never accepted
                # and its PREPARE must leave no journal trace: the corrected
                # retry recomputes the same transaction id.
                drop_last_record(self.store.journal_path)
                raise
            commit, record = self.persistence.step_record(engine, prepare, event_start, roll_start, refused)
            records += [prepare, self.store.append_record(record)]
            self._records = records
            if on_commit is not None and refused is None:
                on_commit(commit)
            if (
                sum(row["record_type"] == "COMMIT" for row in records) % 10 == 0
                or any(event["event_type"] == "ROUND_STARTED" for event in commit.events)
                or engine.state.terminal_result is not None
            ):
                self.store.write_snapshot(
                    engine.state,
                    commanded_cui_this_turn=bool(engine._commanded_cui_this_turn),
                    journal_record_sequence=len(records),
                )
            self.persistence._write_manifest(self.store, engine.state, len(records))
            if refused is not None:
                # The refusal receipt is now durable. Surface the failed action
                # only after publication; callers must not report it resolved.
                raise refused

    def explicit_snapshot(self) -> Path:
        # Publishing a retained state is a write: use the same durable-tail
        # check and reservation as commands, including nested owned calls.
        with self.command_boundary():
            return self.store.write_snapshot(
                self.engine.state,
                commanded_cui_this_turn=bool(self.engine._commanded_cui_this_turn),
                journal_record_sequence=len(self._records),
            )
