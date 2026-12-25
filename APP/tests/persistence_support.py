"""Small test helpers for current saved-data integrity and committed turns.

Also holds the synthetic refused-reaction session re-homed from
tests/test_reaction_atomic.py (STRIP0A moved that file to reference/addons/;
its remaining tests need stripped add-ons, this typed-data fixture does not).
"""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest

from combat.diagnostics import CombatGate1Error
from combat.gate2_runtime_models import (
    ActionDefinition, ActionIntent, ActorTemplate, EconomyKind, ResourceDefinition,
)
from combat.gate3_reducer import canonical_state_document
from combat.gate3_storage import Gate3MatchStore, Gate3Persistence
from combat.gate4_persistence import Gate4Persistence

ROOT = Path(__file__).resolve().parents[1]


def inventory(root: Path) -> dict[str, str]:
    """Snapshot saved file bytes so a read-only test can detect an accidental write."""
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob("*")) if path.is_file()}


def played_again(session) -> dict:
    """The saved fight as its steps give it, played from the start."""
    persistence, store = session.persistence, Gate3MatchStore(session.persistence.userdata_root, session.match_id)
    state = persistence._load_lock_genesis(store)[1].state.model_copy(deep=True)
    for record in persistence._commit_records(store.read_journal()[0]):
        persistence._apply_commit(state, record)
    return canonical_state_document(state)


def last_events(persistence, match_id: str) -> list[dict]:
    """What the last saved step of the fight wrote down."""
    return persistence._commit_records(Gate3MatchStore(persistence.userdata_root, match_id).read_journal()[0])[-1]["events"]


def snapshot(mechanical) -> Path:
    """The state as it stands, kept as a checkpoint."""
    with mechanical.command_boundary():
        return mechanical.store.write_snapshot(
            mechanical.engine.state, commanded_cui_this_turn=bool(mechanical.engine._commanded_cui_this_turn),
            journal_record_sequence=len(mechanical._records))


def replays(session) -> bool:
    return played_again(session) == canonical_state_document(session.engine.state)


@contextmanager
def stopped_halfway():
    """The program is killed after a step is written down and before it is played."""
    with patch.object(Gate3Persistence, "execute_recorded_intent", side_effect=KeyboardInterrupt), pytest.raises(KeyboardInterrupt):
        yield


def end_turn(session) -> None:
    """Commit an offered END_TURN through the ordinary persistent-session path."""
    candidate = next(c for c in session.engine.legal_candidates() if c.kind.value == "END_TURN")
    intent = ActionIntent(
        intent_id=f"test:{session.engine.state.state_version}",
        decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
        state_version=candidate.state_version, actor_id=candidate.actor_id,
        target_ids=candidate.target_ids, destination=candidate.destination,
        option_ids=candidate.option_ids,
    )
    session.submit_intent(intent, primary_decision_record=None, reaction_provider=None)


# ------------------------------------------------------------------ refused reaction session
# The "immediate" case of the old test_reaction_atomic fixture: one typed
# damage action against a reactor whose technique_targets reaction deals
# damage, grants itself temporary HP and knocks the attacker prone.
REFUSAL_ATTACKER = "actor:synthetic.late_attacker"
REFUSAL_REACTOR = "actor:synthetic.late_reactor"
REFUSAL_ACTION = "test:atomic.late_trigger"
REFUSAL_RESPONSE = "test:atomic.late_response"
_REFUSAL_QI = "resource:core.qi"


def _refusal_bundle(actor_id):
    damage = {"type": "damage", "flat": 2, "damage_types": ["force"]}
    action = ActionDefinition(source_definition_id=REFUSAL_ACTION, display_name="Synthetic late trigger",
        owner_id=REFUSAL_ATTACKER, economy=EconomyKind.ACTION, resolution_kind="TYPED",
        target_kind="HOSTILE_ENTITY", range_ft=60, parameters={"typed": {
            "effects": [damage], "numbers": {"pb": 2, "save_dc": 15},
            "duration": {"kind": "instant"}, "riders": []}})
    template = ActorTemplate(entity_id=actor_id, display_name=actor_id, team_id=actor_id,
        primary_combatant=True, armor_class=12, maximum_hp=30, speed_ft=30,
        initiative_bonus=100 if actor_id == REFUSAL_ATTACKER else 0, dexterity_score=12,
        proficiency_bonus=2, saving_throws={key: 0 for key in ("STR", "DEX", "CON", "INT", "WIS", "CHA")},
        resources=(ResourceDefinition(resource_id=_REFUSAL_QI, initial=3, maximum=3),),
        action_ids=(REFUSAL_ACTION,) if actor_id == REFUSAL_ATTACKER else (), reaction_ids=())
    rows = []
    if actor_id == REFUSAL_REACTOR:
        rows.append({"feature_id": REFUSAL_RESPONSE, "name": REFUSAL_RESPONSE, "block": "generic",
                     "kind": "technique_targets",
                     "costs": [{"resource_id": _REFUSAL_QI, "amount": 1}], "range_ft": 60, "once": "turn",
                     "effects": [{"type": "damage", "flat": 2, "damage_types": ["force"], "applies_to": "attacker"},
                                 {"type": "temp_hp", "flat": 3, "applies_to": "self"},
                                 {"type": "condition", "condition": "prone", "applies_to": "attacker"}]})
    inert = [{"feature_id": actor_id + ":synthetic_inert", "block": "synthetic_inert"}]
    return {"actor_id": actor_id, "actor_template": template.model_dump(mode="json"),
            "action_catalog": [action.model_dump(mode="json")] if actor_id == REFUSAL_ATTACKER else [],
            "typed_reactions": rows or inert, "typed_passives": inert}


def refused_reaction_session(path):
    """A Gate4 session whose reactor answers the synthetic action immediately."""
    bundles = tuple(_refusal_bundle(actor_id) for actor_id in (REFUSAL_ATTACKER, REFUSAL_REACTOR))
    return Gate4Persistence(ROOT, path).create_match(
        match_seed="SYNTHETIC-LATE-REACTION-ATOMIC", typed_bundles=bundles,
        roster_setup={"primary_actor_ids": [REFUSAL_ATTACKER, REFUSAL_REACTOR],
                      "starting_positions": {REFUSAL_ATTACKER: {"x": 3, "y": 6},
                                             REFUSAL_REACTOR: {"x": 4, "y": 6}}})


def intent_for(candidate, intent_id="test:atomic.late_intent"):
    return ActionIntent(intent_id=intent_id, decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id, state_version=candidate.state_version,
        actor_id=candidate.actor_id, target_ids=candidate.target_ids, destination=candidate.destination)


def submit_refused(session, intent):
    """Submit expecting the whole action to be refused with a stated reason."""
    with pytest.raises(CombatGate1Error) as refused:
        session.submit_intent(intent, primary_decision_record=None, reaction_provider=None)
    assert "refus" in str(refused.value).lower()
