import pytest

from combat.gate3_reducer import Gate3EventReducer, enrich_committed_events
from tests.dark_duel_support import _engine, _turn, ME
from tests.h1_support import FOE as H1_FOE
from tests.dark_duel_support import intent


def damage(e, target):
    return e._commit_damage(target, target.current_hp + 5, "UNTYPED", "test:damage", ME, None, reaction_depth=0)


def test_default_defeat_and_legacy_serialization_unchanged():
    e, _ = _engine([])
    t = e.state.actors[H1_FOE]
    assert "life_state" not in t.model_dump(mode="json")
    damage(e, t)
    assert not t.active and t.current_hp == 0
    assert any(ev.event_type == "ENTITY_DEFEATED" for ev in e.events)
    assert not any(ev.event_type == "LIFE_STATE_CHANGED" for ev in e.events)


