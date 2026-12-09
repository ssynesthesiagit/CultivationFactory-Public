"""DYINGTURN1: a downed fighter whose only legal action is the automatic End Turn passes on its own."""
from types import SimpleNamespace

from combat import turn_decisions
from combat.gate5_service import CombatService
from tests.dark_duel_support import _engine, _turn, ME
from tests.h1_support import FOE as H1_FOE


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


