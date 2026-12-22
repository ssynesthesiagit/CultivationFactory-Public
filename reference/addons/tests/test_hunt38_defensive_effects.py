"""Public synthetic H38 mounted-occupancy regression; private replay stays external."""
from types import SimpleNamespace

import pytest

from combat.canonical import canonical_sha256
from combat.ext import end_effect, mounts
from combat.gate5_service import CombatService
from combat.typed_executor import mark_condition_id
from tests.h1_support import ROOT
from tests.r1i_service_support import OWNER, FOE, SECOND, fixture, force_ai_candidate

LINE = 'tianxia.talent.sabers.battlefield_beheading_line'
SHOVE = 'tianxia.talent.sabers.battleline_shove_cut'






def _mount_survives(bundles):
    # Test-owned initial templates, persisted by the ordinary match constructor.
    foe = next(b for b in bundles if b['actor_id'] == FOE)
    horse = foe['summons'][0]['actor_template']
    horse['maximum_hp'] = 500
    horse['saving_throws']['DEX'] = -100
    for bundle in bundles:
        bundle.pop('bundle_sha256', None)
        bundle['bundle_sha256'] = canonical_sha256(bundle)




def test_beheading_line_selects_real_defensive_stance_but_keeps_mounted_relationship(tmp_path):
    combat, table, mid, send, commit = fixture(
        tmp_path, [LINE], foe_talents=['BEASTMASTERY_BASE_RIDER_PACKAGE', 'TAL_EARTH_DEEP_ROOT_STANCE'],
        positions={OWNER: {'x': 3, 'y': 6}, FOE: {'x': 7, 'y': 6}, SECOND: {'x': 11, 'y': 6}},
        bundle_transform=_mount_survives, seed='H38-REAL-STANCE')
    commit(table.state(mid)['menu']['end_turn'])
    while table.state(mid)['menu']['actor_id'] != FOE:
        commit(table.state(mid)['menu']['end_turn'])
    from tests.r1i_service_support import candidate
    commit(candidate(table, mid, 'Deep Root Stance'))
    commit(table.state(mid)['menu']['end_turn'])
    while table.state(mid)['menu']['actor_id'] != OWNER:
        commit(table.state(mid)['menu']['end_turn'])
    cid = candidate(table, mid, 'Battlefield Beheading Line', FOE)
    pause = send(cid)
    assert pause['status'] == 'REACTION_REQUIRED'
    p = pause['reaction']
    assert p['context']['reaction_source_id'] == 'choice:needle.end_effect'
    guard_key = next(k for k, c in combat._load_session(mid).engine.state.actors[FOE].conditions.items()
                     if c.condition_id == 'condition:typed.deep_root')
    option = next(o for o in p['choice']['options'] if o['id'] == guard_key)
    assert 'deep root' in option['label'].lower() and 'Foe' in option['label']
    relationship_keys = {k for k, c in combat._load_session(mid).engine.state.actors[FOE].conditions.items()
                         if c.condition_id in (mounts.MOUNTED, mounts.CARRYING)}
    assert relationship_keys.isdisjoint(o['id'] for o in p['choice']['options'])
    assert send(cid, [{**p['context'], 'selection': 'USE', 'option_ids': [option['id']]}])['status'] == 'COMMITTED'
    fresh = CombatService(ROOT, tmp_path)._load_session(mid)
    rider = fresh.engine.state.actors[FOE]
    assert any(c.condition_id == 'condition:typed.suppressed.deep_root' for c in rider.conditions.values())
    assert not any(c.condition_id == 'condition:typed.deep_root' for c in rider.conditions.values())
    horse = mounts.mount_of(fresh.engine, rider)
    assert horse is not None and mounts.rider_of(fresh.engine, horse) is rider
    assert rider.position == horse.position
    assert fresh.verify()['status'] == fresh.mechanical.replay()['status'] == 'PASS'
