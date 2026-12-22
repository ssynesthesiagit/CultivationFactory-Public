"""Hunt 29 regressions through persisted manual/AI tables; no browsers or live data."""
import pytest

from tests.hunt28_support import ALLY, FOE, OWNER, fixture, options, owner_turn, reload, send


def named(table, mid, prefix):
    return [o for g in table.state(mid)['menu']['actions'] if g['label'].startswith(prefix) for o in g['options']]


@pytest.mark.parametrize('talent,label,price,primary,auto', [
    ('tianxia.talent.gravity.crushing_field_gravity_well_weight_of_the_mountain_field_arts', 'Weight of the Mountain', 4, 'Qi', False),
    ('TAL_GRAVITY_EXTERNAL_WEIGHT_SHIFT', 'External Weight Shift', 1, 'Stamina', True),
])
def test_gravity_pays_full_printed_price_before_effects(tmp_path, auto, primary, talent, label, price):
    combat, table, mid = fixture(tmp_path, [talent], cp=price, primary=primary)
    cid = next(o['candidate_id'] for o in named(table, mid, label) if o['target_ids'] == [FOE])
    assert send(combat, table, mid, cid, auto)['status'] == 'COMMITTED'
    engine = reload(combat, mid)
    assert engine.state.actors[OWNER].resources['resource:core.' + primary.lower()] == 0
    spends = [e for e in engine.events if e.event_type == 'RESOURCE_SPENT' and e.actor_id == OWNER]
    assert any(e.payload.get('amount') == price for e in spends)
    owner_turn(table, mid, next_turn=True)
    assert not named(table, mid, label)


@pytest.mark.parametrize('talent,label', [('tianxia.talent.gravity.crushing_field_gravity_well_weight_of_the_mountain_field_arts', 'Weight of the Mountain')])
def test_gravity_with_zero_cp_cannot_apply(tmp_path, talent, label):
    combat, table, mid = fixture(tmp_path, [talent], cp=0)
    assert not named(table, mid, label)
    assert send(combat, table, mid, options(table, mid, 'Dodge')[0]['candidate_id'], False)['status'] == 'COMMITTED'
    reload(combat, mid)
