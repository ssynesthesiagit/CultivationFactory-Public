from __future__ import annotations

import json
import os
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from . import fight_stream
from .canonical import canonical_bytes, canonical_sha256
from .control_flow import ControllerPause
from .gate2_runtime_models import ActionIntent
from .gate3_models import Gate3CommitPayload
from .gate3_storage import (
    Gate3Persistence, Gate3MatchStore, PersistentMatchSession,
    LocalMatchWriterLock, drop_last_record,
)
from .gate4_context import build_reaction_context
from .gate4_controller import LocalDeterministicController
from .gate4_engine import Gate4ControllerEngine, ReactionProvider
from .gate4_models import ControllerChoice, DecisionRecord
from .gate4_policy import PolicyLibrary


CONTROLLER_JOURNAL_SCHEMA = "TianxiaGate4ControllerJournal.v1"


def _append_jsonl(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = canonical_bytes(document) + b"\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        remaining = memoryview(payload)
        while remaining:
            written = os.write(fd, remaining)
            if written <= 0:
                raise OSError("Could not complete the controller journal write.")
            remaining = remaining[written:]
        os.fsync(fd)
    finally:
        os.close(fd)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class Gate4PersistentSession:
    def __init__(self, persistence: "Gate4Persistence", mechanical: PersistentMatchSession):
        self.persistence = persistence
        self.mechanical = mechanical
        self.engine: Gate4ControllerEngine = mechanical.engine  # type: ignore[assignment]
        self.store = mechanical.store
        self.match_lock = mechanical.match_lock
        self.diagnostics = mechanical.diagnostics
        self._controller_record_sequence = len(_read_jsonl(self.controller_journal_path))

    @property
    def match_id(self) -> str:
        return self.mechanical.match_id

    @property
    def controller_journal_path(self) -> Path:
        return self.store.match_dir / "ControllerJournal.ndjson"

    def _append_controller_record(self, document: dict[str, Any]) -> None:
        self._controller_record_sequence += 1
        _append_jsonl(self.controller_journal_path, {
            **document,
            "schema": CONTROLLER_JOURNAL_SCHEMA,
            "record_sequence": self._controller_record_sequence,
        })

    def submit_intent(
        self,
        intent: ActionIntent,
        *,
        primary_decision_record: DecisionRecord | None,
        reaction_provider: ReactionProvider | None,
        settings_binding: dict[str, Any] | None = None,
    ) -> None:
        """A settings writer owns its audit through both durable COMMIT records.

        Recovery takes the same guard, so a reader cannot close a live writer's
        mechanical/controller gap. Ordinary intent locking stays unchanged.
        """
        guard = (LocalMatchWriterLock(self.store.match_dir / ".settings_audit.lock", self.match_id)
                 if settings_binding is not None else nullcontext())
        # Reserve before controller PREPARE too. Mechanical execution nests
        # the same generic boundary; stale retained sessions append nothing.
        with fight_stream.defer_notifications(), guard, self.mechanical.command_boundary():
            self._submit_intent(intent, primary_decision_record=primary_decision_record,
                                reaction_provider=reaction_provider, settings_binding=settings_binding)

    def _notify_commit(self, commit: Gate3CommitPayload) -> None:
        if commit.events:
            fight_stream.publish_events(self.match_id, commit.event_sequence_end)
        else:
            fight_stream.publish_changed(self.match_id)

    def _submit_intent(
        self,
        intent: ActionIntent,
        *,
        primary_decision_record: DecisionRecord | None,
        reaction_provider: ReactionProvider | None,
        settings_binding: dict[str, Any] | None = None,
    ) -> None:
        if settings_binding is not None and (primary_decision_record is not None or reaction_provider is not None):
            raise ValueError("Settings batches cannot carry controller combat decisions.")
        transaction_id = (
            f"persist:{self.engine.state.state_version + 1:08d}:"
            f"{canonical_sha256(intent.model_dump(mode='json'))[:16]}"
        )
        prepare = {
            "record_type": "CONTROLLER_PREPARE",
            "transaction_id": transaction_id,
            "intent_id": intent.intent_id,
            "state_version": intent.state_version,
            "primary_decision_record": (
                primary_decision_record.model_dump(mode="json", by_alias=True)
                if primary_decision_record is not None else None
            ),
        }
        if settings_binding is not None:
            prepare["settings_policy"] = settings_binding
        self._append_controller_record(prepare)
        self.engine.set_reaction_provider(reaction_provider)
        try:
            # Versioned settings provenance uses the same PREPARE/COMMIT audit,
            # rollback and crash recovery as ordinary single intents.
            self.mechanical.execute_intent(intent, settings_binding=settings_binding, on_commit=self._notify_commit)
        except ControllerPause:
            # An in-process pause (a manual reaction checkpoint on the live
            # engine) never accepted the intent, so its prepared transaction
            # must leave no trace: resubmitting the same action with the answer
            # is the expected retry, and it recomputes the same transaction id.
            drop_last_record(self.store.journal_path)
            drop_last_record(self.controller_journal_path)
            self.mechanical._records = self.mechanical._records[:-1]
            self._controller_record_sequence -= 1
            raise
        except Exception as exc:
            last = self.mechanical._records[-1] if self.mechanical._records else {}
            saved = last.get("transaction_id") == transaction_id
            self._append_controller_record({
                "record_type": "CONTROLLER_" + (last["record_type"] if saved else "ABORT"),
                "transaction_id": transaction_id,
                "diagnostic": {"type": type(exc).__name__, "message": str(exc)},
            })
            raise
        finally:
            self.engine.set_reaction_provider(None)
        self._append_controller_record({
            "record_type": "CONTROLLER_COMMIT",
            "transaction_id": transaction_id,
            "reaction_decision_records": self.engine.gate4_reaction_decision_records,
        })

    def execute_controller_choice(
        self,
        choice: ControllerChoice,
        *,
        controller: LocalDeterministicController,
        policy_library: PolicyLibrary,
    ) -> None:
        def provider(request: dict[str, Any]):
            policy, _ = policy_library.for_actor(str(request["reactor_id"]))
            context = build_reaction_context(self.engine, policy, request)
            reaction = controller.choose_reaction(context)
            return reaction.decision, reaction.record.model_dump(mode="json", by_alias=True)
        self.submit_intent(
            choice.intent,
            primary_decision_record=choice.record,
            reaction_provider=provider,
        )


class Gate4Persistence(Gate3Persistence):
    engine_type = Gate4ControllerEngine

    def __init__(self, source_root: Path, userdata_root: Path, *,
                 policy_library=None, engine_inputs=None):
        """``engine_inputs(engine)`` refreshes read-only controls on reconstruction; it may not load a fight or write."""
        super().__init__(source_root, userdata_root)
        self.policy_library = policy_library or PolicyLibrary(source_root)
        self.engine_inputs = engine_inputs
        self.local_controller = LocalDeterministicController()
        self._recovery_provider_enabled = False
        self._recovery_reaction_records: list[dict[str, Any]] = []

    def _engine_from_loaded(self, state, events, rolls, *, commanded_cui_this_turn):
        engine = super()._engine_from_loaded(state, events, rolls, commanded_cui_this_turn=commanded_cui_this_turn)
        if self.engine_inputs is not None:
            self.engine_inputs(engine)
        if self._recovery_provider_enabled:
            def provider(request: dict[str, Any]):
                policy, _ = self.policy_library.for_actor(str(request["reactor_id"]))
                context = build_reaction_context(engine, policy, request)
                reaction = self.local_controller.choose_reaction(context)
                record = reaction.record.model_dump(mode="json", by_alias=True)
                self._recovery_reaction_records.append(record)
                return reaction.decision, record
            engine.set_reaction_provider(provider)
        return engine

    def _recover_incomplete_prepare(self, store, genesis, records, *, controller_appends):
        transaction_id = records[-1]["transaction_id"]
        controller_rows = _read_jsonl(store.match_dir / "ControllerJournal.ndjson")
        self._recovery_reaction_records = []
        self._recovery_provider_enabled = True
        try:
            result, commit_record = super()._recover_incomplete_prepare(
                store, genesis, records, controller_appends=controller_appends
            )
        finally:
            self._recovery_provider_enabled = False
        if any(row["transaction_id"] == transaction_id for row in controller_rows):
            # Queued for the write phase; a load that fails after this point must
            # leave the controller journal untouched too.
            controller_appends.append({
                "schema": CONTROLLER_JOURNAL_SCHEMA,
                "record_type": "CONTROLLER_" + commit_record["record_type"],
                "record_sequence": len(controller_rows) + 1,
                "transaction_id": transaction_id,
                "reaction_decision_records": ([] if result["code"] == "MATCH_RECOVERY_PREPARED_TRANSACTION_REFUSED"
                                              else self._recovery_reaction_records),
                "recovered_from_incomplete_prepare": True,
            })
        return result, commit_record

    def _apply_load_plan(self, store, plan) -> None:
        """Write the mechanical repairs, then any queued controller records."""
        super()._apply_load_plan(store, plan)
        for document in plan.controller_appends:
            _append_jsonl(store.match_dir / "ControllerJournal.ndjson", document)

    def create_match(
        self, *, match_seed: str, maximum_rounds: int = 20,
        genesis_setup: dict[str, dict[str, object]] | None = None,
        roster_setup: dict[str, object] | None = None,
        runtime_authority: dict[str, Any] | None = None,
        source_package: Path | None = None,
        typed_bundles: tuple[dict[str, Any], ...] = (),
        battlefield: dict[str, Any] | None = None,
    ) -> Gate4PersistentSession:
        base = super().create_match(
            match_seed=match_seed, maximum_rounds=maximum_rounds,
            genesis_setup=genesis_setup, roster_setup=roster_setup,
            runtime_authority=runtime_authority, source_package=source_package,
            typed_bundles=typed_bundles, battlefield=battlefield,
        )
        return Gate4PersistentSession(self, base)

    @staticmethod
    def _open_settings_audits(rows):
        from .settings_service import BATCH_KINDS
        from .fact_consent_admission import WORLD_KIND
        from .match_ambient import AMBIENT_KIND
        policies = {*BATCH_KINDS, WORLD_KIND, AMBIENT_KIND}
        closed = {r["transaction_id"] for r in rows if r["record_type"] in {"CONTROLLER_COMMIT", "CONTROLLER_ABORT"}}
        return (r for r in rows if r["record_type"] == "CONTROLLER_PREPARE"
                and r["transaction_id"] not in closed and (r.get("settings_policy") or {}).get("kind") in policies)

    def _closable_settings_audits(self, rows, records):
        for row in self._open_settings_audits(rows):
            end = next((r for r in reversed(records) if r.get("transaction_id") == row["transaction_id"]
                        and r["record_type"] in {"COMMIT", "ABORT"}), None)
            start = next((r for r in records if r.get("transaction_id") == row["transaction_id"]
                          and r["record_type"] == "PREPARE"), None)
            if end and start and start["candidate_binding"] == row["settings_policy"]:
                yield row, end

    def needs_recovery(self, match_id: str) -> bool:
        # One mechanical journal read serves both the inherited recovery
        # check and the settings-audit check below.
        store = Gate3MatchStore(self.userdata_root, match_id)
        records, trailing = store.read_journal()
        if self._journal_needs_recovery(records, trailing):
            return True
        rows = _read_jsonl(store.match_dir / "ControllerJournal.ndjson")
        if not any(self._open_settings_audits(rows)):
            return False
        return any(self._closable_settings_audits(rows, records))

    def _reconcile_settings_audit(self, session, rows):
        """Close only versioned no-reaction settings audit gaps after durable resolution."""
        # A process can stop after mechanical COMMIT but before controller COMMIT.
        # Only the explicitly recorded no-reaction policy permits reconstruction.
        if not any(self._open_settings_audits(rows)):
            return  # inert for old histories and already closed settings audits
        with LocalMatchWriterLock(session.store.match_dir / ".settings_audit.lock", session.match_id), session.store.writer_lock():
            # Re-read under both guards: another reader may have closed the gap,
            # or a writer may have completed between the initial scan and lock.
            rows = _read_jsonl(session.controller_journal_path)
            session._controller_record_sequence = len(rows)
            records, _ = session.store.read_journal()
            for row, end in self._closable_settings_audits(rows, records):
                session._append_controller_record({"record_type": "CONTROLLER_" + end["record_type"],
                    "transaction_id": row["transaction_id"], "reaction_decision_records": [],
                    "recovered_from_mechanical_record": True})

    def load_match(self, match_id: str) -> Gate4PersistentSession:
        """Load saved data under the current typed controller interfaces.

        A step the program was stopped in the middle of is finished with the choice that was written down for it.
        """
        base = super().load_match(match_id)
        # The grid is rebuilt from the map on load; walls raised in the fight come back from its zones (owner
        # 2026-09-27, combat/zones.py sync_walls).
        from .zones import sync_walls

        sync_walls(base.engine)
        session = Gate4PersistentSession(self, base)
        self._reconcile_settings_audit(session, _read_jsonl(session.controller_journal_path))
        return session
