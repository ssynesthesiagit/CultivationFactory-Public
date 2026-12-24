from __future__ import annotations

import gc
import json
from pathlib import Path

import pytest

from combat.gate2_runtime_models import ActionIntent
from combat.gate3_reducer import (
    GATE2_EVENT_TYPES,
    Gate3EventReducer,
    reducer_coverage_document,
)
from combat.gate3_storage import Gate3MatchStore, Gate3Persistence
from combat.saved_fight_format import UnsupportedSavedFight
from tests.factory_character_support import ACTOR, factory_match
from tests.persistence_support import played_again, replays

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


def test_trailing_partial_record_recovers(tmp_path: Path) -> None:
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    session = run_prefix(persistence, 3)
    expected = played_again(session)
    with session.store.journal_path.open("ab") as handle:
        handle.write(b'{"schema":"partial"')
    loaded = persistence.load_match(session.match_id)
    assert replays(loaded) and played_again(loaded) == expected


def test_a_dead_writers_lock_does_not_close_the_fight(tmp_path: Path) -> None:
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    session = run_prefix(persistence, 1)
    session.store.lock_path.write_text("999999")
    assert persistence.load_match(session.match_id).match_id == session.match_id
    assert session.store.lock_path.read_bytes() == b""


# Why: a fight saved by an earlier version closed the list of fights for everybody.
def test_a_fight_from_an_earlier_version_is_listed_and_not_opened(tmp_path: Path) -> None:
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    old, new = run_prefix(persistence, 1), factory_match(persistence, "A-NEWER-FIGHT", maximum_rounds=20)
    lock = json.loads(old.store.match_lock_path.read_text())
    old.store.match_lock_path.write_text(json.dumps({**lock, "storage_schema_version": "TianxiaCombatMatchStorage.v1", "seal": "x"}))
    rows = {row["match_id"]: row["status"] for row in persistence.list_matches()}
    assert rows == {old.match_id: "UNSUPPORTED", new.match_id: "ACTIVE"}
    with pytest.raises(UnsupportedSavedFight):
        persistence.load_match(old.match_id)
