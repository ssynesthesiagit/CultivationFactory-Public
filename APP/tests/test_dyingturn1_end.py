"""DYINGTURN1: a downed fighter whose only legal action is the automatic End Turn passes on its own."""
from types import SimpleNamespace

from combat import turn_decisions
from combat.gate5_service import CombatService
from combat.ext import life_state
from tests.tabik_harness_support import _engine, _turn, ME
from tests.h1_support import FOE as H1_FOE


def _dying(e, monkeypatch, who):
    e.state.rules = {**e.state.rules, "zero_hp": "dying_2024"}
    t = e.state.actors[who]
    e._apply_condition(t, life_state.RECOVERY, "test:recovery", who, expires_on="UNTIL_REMOVED",
                       data={"round": 10, "slot": 0, "label": "Scheduled recovery"})
    with e._transaction("test:damage", "test:drop", ME):
        e._commit_damage(t, t.current_hp + 5, "UNTYPED", "test:damage", ME, None, reaction_depth=0)
    assert t.life_state == "DYING" and t.active
    return t


def test_dying_fighter_with_only_end_turn_passes_without_a_decision(monkeypatch):
    e, _ = _engine([])
    _dying(e, monkeypatch, H1_FOE)
    _turn(e, H1_FOE)
    assert e.state.current_actor_id == H1_FOE
    assert {c.kind for c in e.legal_candidates()} == {"END_TURN"}
    assert turn_decisions.passes_without_decision(e, H1_FOE) is True


def test_legacy_zero_hp_defeat_still_passes_without_a_decision():
    e, _ = _engine([])
    t = e.state.actors[H1_FOE]
    # Keep the foe's side in the fight after its legacy defeat.
    ally = t.model_copy(deep=True)
    ally.entity_id = "actor:test.witness"
    ally.position = ally.position.model_copy(update={"y": 5})
    e.state.actors[ally.entity_id] = ally
    with e._transaction("test:damage", "test:drop", ME):
        e._commit_damage(t, t.current_hp + 5, "UNTYPED", "test:damage", ME, None, reaction_depth=0)
    assert not t.active
    assert e.state.terminal_result is None
    e.state.current_actor_id = H1_FOE
    assert turn_decisions.passes_without_decision(e, H1_FOE) is True


def test_conscious_fighter_keeps_its_decision(monkeypatch):
    e, _ = _engine([])
    t = e.state.actors[H1_FOE]
    t.life_state = "CONSCIOUS"
    e.state.current_actor_id = H1_FOE
    assert turn_decisions.passes_without_decision(e, H1_FOE) is False


def test_dying_player_seat_is_local_auto_without_an_ask(monkeypatch):
    e, _ = _engine([])
    _dying(e, monkeypatch, ME)
    _turn(e, ME)
    assert e.state.current_actor_id == ME
    assert turn_decisions.passes_without_decision(e, ME) is True
    service = CombatService.__new__(CombatService)
    session = SimpleNamespace(engine=e)
    metadata = {"participant_control_modes": {ME: "MANUAL"}}
    assert service._mode_for_actor(metadata, session, ME) == "LOCAL_AUTO"
