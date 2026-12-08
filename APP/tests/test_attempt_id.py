"""The Ask-me pending attempt id is deterministic and still binds one aim."""
import shutil

import pytest

from combat.gate5_service import CombatService
from combat.tabletop import TabletopError
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT
from tests.test_hidden_targeting import hidden_fight

FIRE = 'FIRE_TAL_FIREBALL_ART'


def _fight(tmp_path, monkeypatch):
    return hidden_fight(tmp_path, monkeypatch, left_abilities=(FIRE, 'DARK_BASE_DARKNESS'),
                        left_primary='Stamina', greater_darkness=False)


def _aim(table, mid):
    state = table.state(mid)
    group = next(g for g in state['menu']['actions'] if g['label'] == 'Fireball Art')
    request = {'candidate_id': group['options'][0]['candidate_id'],
               'decision_id': state['menu']['decision_id'],
               'state_version': state['menu']['state_version'],
               'after': state['last_sequence']}
    return table.act(mid, **request), request


def _table(tmp_path):
    return TabletopService(CombatService(ROOT, tmp_path), tmp_path)


def test_same_saved_state_gives_the_same_attempt_id(tmp_path, monkeypatch):
    """Replaying one saved state must answer byte for byte, attempt id included."""
    combat, table, mid = _fight(tmp_path, monkeypatch)
    match_dir = combat._match_dir(mid)
    saved = tmp_path / 'saved-state'
    shutil.copytree(match_dir, saved)
    first, request = _aim(table, mid)
    assert first['status'] == 'REACTION_REQUIRED'
    assert first['reaction']['cancel_action']['pending_id'].startswith('attempt:')
    # Put the match back exactly as it was saved, then replay the same click.
    shutil.rmtree(match_dir)
    shutil.copytree(saved, match_dir)
    second, replayed = _aim(_table(tmp_path), mid)
    assert replayed == request
    assert second == first


def test_renewed_aim_gets_a_new_id_and_the_old_cancel_is_refused(tmp_path, monkeypatch):
    combat, table, mid = _fight(tmp_path, monkeypatch)
    first, _ = _aim(table, mid)
    stale = first['reaction']['cancel_action']
    assert table.cancel_placement(mid, **stale)['status'] == 'CANCELLED'
    second, _ = _aim(table, mid)
    fresh = second['reaction']['cancel_action']
    assert fresh['pending_id'] != stale['pending_id'], 'a renewed aim binds its own attempt id'
    with pytest.raises(TabletopError):
        table.cancel_placement(mid, **stale)
    # The id is saved with the pending aim, so a new service reads the same one.
    assert _table(tmp_path).state(mid)['pending_action']['pending_id'] == fresh['pending_id']
    assert table.cancel_placement(mid, **fresh)['status'] == 'CANCELLED'
