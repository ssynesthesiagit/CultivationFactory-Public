"""Unified capacity contracts: sealed new fights and explicit legacy fixtures."""

import pytest

from combat import concentration
from tests.generic_reactions_support import FOE as H1_FOE
from tests.multi_concentration_support import _engine
from tests.test_auto_docket import _my_turn


@pytest.mark.parametrize("same_technique", [False, True])
def test_one_damaging_hit_rolls_once_and_ends_only_newest(same_technique, monkeypatch):
    monkeypatch.setitem(concentration.rules(), "capacity", "unlimited")  # explicitly selected; not the default
    engine, actor = _engine(1)
    expected = ["action:same" if same_technique else f"action:{i}" for i in range(7)]
    for source in expected:
        engine._start_concentration(actor, source)
    actor.saving_throws["CON"] = -100
    mark = len(engine.events)
    assert engine._commit_damage(actor, 1, "BLUDGEONING", "test:hit", H1_FOE, None, reaction_depth=0) == 1
    events = engine.events[mark:]
    assert sum(e.event_type == "SAVE_ROLLED" for e in events) == 1
    ended = [e for e in events if e.event_type == "CONCENTRATION_ENDED"]
    assert len(ended) == 1 and ended[0].payload["reason"] == "FAILED_DAMAGE_CHECK"
    assert concentration.sources(actor) == expected[:-1]
