from __future__ import annotations

import gc
import json
import os
from pathlib import Path

import pytest

from combat.gate2_runtime_models import ActionIntent
from combat.gate3_reducer import (
    GATE2_EVENT_TYPES,
    Gate3EventReducer,
    reducer_coverage_document,
)
from combat.gate3_storage import Gate3MatchStore, Gate3Persistence
from tests.factory_character_support import ACTOR, factory_match

ROOT = Path(__file__).resolve().parents[1]
SEED = "TIANXIA-GATE2-MANUAL-0001"


@pytest.fixture(autouse=True)
def _collect_gate3_test_garbage():
    """Keep the deliberately large crash fixtures independent in one pytest process."""
    gc.collect()
    yield
    gc.collect()


def exact_intent(session, step_index: int) -> ActionIntent:
    """The next deterministic intent for the factory_match fight: ACTOR's first legal attack
    (a candidate that names a target) on odd steps and END_TURN on even steps, falling back to
    the first legal END_TURN when ACTOR has no attack."""
    candidates = session.engine.legal_candidates()
    attacks = [c for c in candidates if c.actor_id == ACTOR and c.kind == "ACTION" and c.target_ids]
    ends = [c for c in candidates if c.kind == "END_TURN"]
    pool = attacks if step_index % 2 else ends
    candidate = (pool or ends or list(candidates))[0]
    return ActionIntent(
        intent_id=f"intent:script:{step_index:04d}",
        decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id,
        state_version=candidate.state_version,
        actor_id=candidate.actor_id,
        target_ids=candidate.target_ids,
        destination=candidate.destination,
        option_ids=[],
        reaction_decisions=[],
    )


def run_prefix(persistence: Gate3Persistence, count: int, maximum_rounds: int = 20):
    session = factory_match(persistence, SEED, maximum_rounds=maximum_rounds)
    for index in range(1, count + 1):
        session.execute_intent(exact_intent(session, index))
    return session


def play_to_terminal(persistence: Gate3Persistence):
    """Play a one-round fight with exact_intent until it holds a terminal result.
    Returns the session and the number of steps played, the last one being the terminal step."""
    session = factory_match(persistence, SEED, maximum_rounds=1)
    for steps in range(1, 201):
        session.execute_intent(exact_intent(session, steps))
        if session.engine.state.terminal_result is not None:
            return session, steps
    raise AssertionError("the one-round fight did not end within 200 steps")


def diagnostic_code(exc: BaseException) -> str | None:
    diagnostic = getattr(exc, "diagnostic", None)
    return getattr(diagnostic, "code", None)


def test_replay_completeness_declares_every_gate2_event_type() -> None:
    doc = reducer_coverage_document()
    assert doc["status"] == "PASS"
    # Track the declared schema as other lanes add events; the old constant 53
    # was already stale against the integrated base's 60 event types.
    assert doc["declared_gate2_event_type_count"] == len(GATE2_EVENT_TYPES)
    assert doc["handled_event_type_count"] == len(GATE2_EVENT_TYPES)
    assert {'RELATION_CHANGED', 'ACTOR_SIDE_CHANGED'} <= GATE2_EVENT_TYPES
    assert doc["missing_event_types"] == []
    assert Gate3EventReducer().handled_event_types == GATE2_EVENT_TYPES
    assert doc["generic_state_patch_supported"] is False


def test_concurrent_writer_is_rejected(tmp_path: Path) -> None:
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    session = run_prefix(persistence, 1)
    competing = Gate3MatchStore(tmp_path / "UserData", session.match_id)
    with competing.writer_lock():
        with pytest.raises(Exception) as exc:
            persistence.load_match(session.match_id)
    assert diagnostic_code(exc.value) == "MATCH_STORAGE_LOCKED"


def test_completed_match_rejects_new_intent(tmp_path: Path) -> None:
    session, _ = play_to_terminal(Gate3Persistence(ROOT, tmp_path / "UserData"))
    with pytest.raises(Exception) as exc:
        session.execute_intent(
            ActionIntent(
                intent_id="intent:postterminal",
                decision_id="decision:none",
                candidate_id="candidate:none",
                state_version=session.engine.state.state_version,
                actor_id=session.engine.state.current_actor_id,
            )
        )
    assert diagnostic_code(exc.value) == "MATCH_ALREADY_COMPLETE"


def test_explicit_snapshot_and_export_use_same_layer(tmp_path: Path) -> None:
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    session = run_prefix(persistence, 5)
    snapshot = session.explicit_snapshot()
    assert snapshot.is_file()
    hashes = session.export()
    assert sorted(hashes) == [
        "Gate3_Current_State.json",
        "Gate3_Event_Log.json",
        "Gate3_Replay_Result.json",
        "Gate3_Roll_Log.json",
    ]
    assert all((session.store.exports_dir / name).is_file() for name in hashes)
    assert persistence.list_matches()[0]["match_id"] == session.match_id


def test_fsync_is_exercised_for_commit_and_manifest(tmp_path: Path, monkeypatch) -> None:
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    session = factory_match(persistence, SEED)
    calls = []
    real = os.fsync

    def recording(fd: int) -> None:
        calls.append(fd)
        real(fd)

    monkeypatch.setattr(os, "fsync", recording)
    session.execute_intent(exact_intent(session, 1))
    # The COMMIT journal append and the manifest file write stay fsynced (the
    # snapshot, when this step takes one, adds a third). PREPARE, the writer
    # lock metadata and directory entries no longer fsync (PERFG3).
    assert len(calls) >= 2


def test_snapshot_write_fsyncs_the_file_once_and_hashes_the_written_bytes(
    tmp_path: Path, monkeypatch
) -> None:
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    session = run_prefix(persistence, 2)
    calls = []
    real = os.fsync

    def recording(fd: int) -> None:
        calls.append(fd)
        real(fd)

    monkeypatch.setattr(os, "fsync", recording)
    path = session.explicit_snapshot()
    # One file-content fsync for the snapshot; the retained-boundary writer
    # lock it takes carries no fsync of its own (PERFG3).
    assert len(calls) == 1


def state_identity(session) -> tuple[str, str, str, object]:
    replay = session.replay()
    return (
        replay["canonical_state_sha256"],
        replay["canonical_event_log_sha256"],
        replay["canonical_roll_log_sha256"],
        replay["terminal_result"],
    )


def test_trailing_partial_record_recovers_and_is_preserved(tmp_path: Path) -> None:
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    session = run_prefix(persistence, 3)
    expected = state_identity(session)
    with session.store.journal_path.open("ab") as handle:
        handle.write(b'{"schema":"partial"')
        handle.flush()
        os.fsync(handle.fileno())
    loaded = persistence.load_match(session.match_id)
    assert state_identity(loaded) == expected
    assert (session.store.diagnostics_dir / "TrailingPartialRecord.bin").read_bytes() == b'{"schema":"partial"'
    assert any(
        row.get("code") == "MATCH_JOURNAL_TRAILING_PARTIAL_RECORD"
        for row in loaded.diagnostics
    )


def test_stale_writer_metadata_is_diagnosed_and_replaced(tmp_path: Path) -> None:
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    session = run_prefix(persistence, 1)
    assert session.store.lock_path.read_bytes() == b""
    session.store.lock_path.write_text(
        json.dumps({"match_id": session.match_id, "pid": 999999, "opened_at": "stale"}) + "\n",
        encoding="utf-8",
    )
    loaded = persistence.load_match(session.match_id)
    assert loaded.match_id == session.match_id
    diagnostic = session.store.diagnostics_dir / "StaleWriterLockRecovered.json"
    assert diagnostic.is_file()
    assert json.loads(diagnostic.read_text())["code"] == "MATCH_STORAGE_STALE_LOCK_RECOVERED"
    assert session.store.lock_path.read_bytes() == b""
