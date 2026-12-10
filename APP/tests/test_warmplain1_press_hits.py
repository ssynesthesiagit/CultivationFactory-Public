"""The warm worker fills the press's plain candidate key during think time (WARMPLAIN1).

The screen read uses the lazy flavour of the same derived store; the press
checks its click with ``combat.decision(..., table_header=True)`` and no
capture/query switches, which reads the plain ``candidates`` key. Nothing
filled that key before the press, so every click paid a cold full pass.
"""
import logging
from types import SimpleNamespace

import pytest

from combat import menu_rank
from tests.worker2_support import fixture


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv('CF_EMBED_MENU', '0')
    monkeypatch.setattr(menu_rank, '_CLIENT', SimpleNamespace(
        embed=lambda texts: (_ for _ in ()).throw(AssertionError('No live model')),
        prefetch=lambda *a, **kw: None))


def test_press_decision_hits_the_plain_key_warmed_for_this_turn(tmp_path, monkeypatch, caplog):
    from combat.gate4_engine import Gate4ControllerEngine

    combat, table, mid = fixture(tmp_path, [], ask=False, seed='WARMPLAIN1-press')
    combat._derived.clear()
    version = combat._load_session(mid).engine.state.state_version

    calls = []
    original = Gate4ControllerEngine.legal_candidates

    def counting(engine):
        calls.append(engine.state.state_version)
        return original(engine)

    monkeypatch.setattr(Gate4ControllerEngine, 'legal_candidates', counting)

    # The worker finishes for this manual turn (lazy flavour, publish, then plain).
    table._warm_requests[mid] = version
    with caplog.at_level(logging.ERROR, logger='combat.tabletop_service'):
        table._warm_menus()
    assert not any('Background menu preparation failed' in record.getMessage()
                   for record in caplog.records)

    # The press: a fresh session for the same saved state, no switches.
    press_session = combat._load_session(mid)
    key = combat._state_key(press_session)
    assert key is not None
    assert combat._derived_get(key, 'candidates') is not None

    calls.clear()
    decision = combat.decision(mid, session=press_session, table_header=True)
    assert decision['context']['legal_candidates']
    assert calls == []


def test_older_state_put_does_not_evict_newer_state(tmp_path):
    from combat.gate5_service import CombatService
    from tests.h1_support import ROOT

    combat = CombatService(ROOT, tmp_path)
    older = ('match:warmplain1', (('older-journal',), (), (), ()))
    newer = ('match:warmplain1', (('newer-journal',), (), (), ()))
    combat._derived_put(newer, 'candidates', 'newer-state')
    combat._derived_put(older, 'candidates', 'older-state')
    assert combat._derived_get(newer, 'candidates') == 'newer-state'
    assert combat._derived_get(older, 'candidates') == 'older-state'
