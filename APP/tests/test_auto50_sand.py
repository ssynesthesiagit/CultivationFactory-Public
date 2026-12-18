"""AUTO50 Sand rules at the committed table and cold-reload boundary."""
import pytest
from tests.cw2_service_support import add_action, seal
from tests.worker2_support import OWNER, ALLY, FOE, candidate, fixture, reload, settle, turn

P = 'tianxia.talent.sand.glass_burial_mirage_arts#sand_coffin'




def prepare_sand(bundles):
    for b in bundles:
        add_action(b, 'Prepare Sand Terrain', [{'type': 'zone', 'terrain': ['shallow sand terrain'],
            'applies_to': 'self', 'distance_ft': 5, 'duration': 'one_minute'}], target='SELF',
            typed={'aspect': 'tianxia.aspect.sand',
                   'area': {'shape': 'sphere', 'size_ft': 15, 'centered_on_self': True},
                   'zone_spec': {'name': 'Prepared Sand Terrain', 'size_ft': 15, 'centered_on_self': True,
                                 'terrain': ['shallow sand terrain'],
                                 'visual': {'material': 'sand'}, 'duration': {'kind': 'rounds', 'amount': 10}}})




@pytest.mark.parametrize('success', [False, True])
def test_sand_coffin_applies_only_the_printed_save_outcome_and_expiry(tmp_path, success):
    def prepare(bundles):
        prepare_sand(bundles)
        add_action(bundles[0], 'Prepare Burial', [{'type': 'sand_bury', 'applies_to': 'target',
            'duration': 'one_minute'}])
        bundles[2]['actor_template']['saving_throws'].update(STR=100 if success else -100, CON=100 if success else -100)
        seal(bundles[2])
    combat, table, mid = fixture(tmp_path, [P], bundle_transform=prepare)
    settle(table, mid, candidate(combat, mid, 'Prepare Sand Terrain').candidate_id)
    settle(table, mid, candidate(combat, mid, 'Prepare Burial', target=FOE).candidate_id)
    settle(table, mid, candidate(combat, mid, 'Sand Coffin', target=FOE).candidate_id)
    e = reload(tmp_path, mid)
    names = {c.condition_id for c in e.state.actors[FOE].conditions.values()}
    assert ('condition:typed.restrained' in names) != success
    assert ('condition:typed.silenced' in names) != success
    assert ('condition:typed.reaction_denied' in names) == success
    turn(table, mid, FOE)
    names = {c.condition_id for c in reload(tmp_path, mid).state.actors[FOE].conditions.values()}
    assert ('condition:typed.reaction_denied' in names) == success
    turn(table, mid, OWNER)
    e = reload(tmp_path, mid)
    assert not any(c.condition_id == 'condition:typed.reaction_denied' for c in e.state.actors[FOE].conditions.values())
    if not success:
        assert any(c.condition_id == 'condition:typed.silenced' for c in e.state.actors[FOE].conditions.values())
        settle(table, mid, table.state(mid)['menu']['end_turn'])
        assert not any(c.condition_id == 'condition:typed.silenced' for c in reload(tmp_path, mid).state.actors[FOE].conditions.values())


