"""Source second pass through CombatService, execute_intent and cold replay."""
import pytest
from combat.canonical import canonical_sha256
from combat.tabletop import normalize_map, to_battlefield
from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, turn, reload
from tests.h1_support import sheet

LOCK = 'tianxia.talent.source.source_lock'
NAIL = 'tianxia.talent.source.world_nail_source_seal'
SCRIPTURE = 'tianxia.talent.source.source_heaven_sealing_scripture'
PULSE = 'SOURCE_BASE_SOURCE_PULSE'
CIRCUIT = 'tianxia.talent.source.source_circuit'
THREAD = 'PUPPETRY_BASE_THREAD_THE_OBJECT'


def arena(*, mineral=True, door=False, walls=(), object_overrides=None):
    return to_battlefield(normalize_map({'display_name': 'Source checks', 'width_squares': 8, 'height_squares': 9,
        'walls': list(walls),
        'materials': [{'material': 'terrain:loose rubble', 'cells': [[x,y] for x in range(8) for y in range(9)]}] if mineral else [],
        'objects': [{'id': 1, 'kind': 'door', 'x': 4, 'y': 5, 'material': 'iron', 'size': 'medium', 'hp': 500,
                     'weight_lb': 5, 'interaction': 'simple_door', 'door_open': 0, 'door_locked': 0, 'door_jammed': 0, **(object_overrides or {})}] if door else []}))


def high_attacks(bundles):
    for bundle in bundles:
        for action in bundle['action_catalog']:
            typed=action.get('parameters',{}).get('typed') or {}
            if typed.get('source')==PULSE:
                typed['numbers']['attack_bonus']=100
        bundle.pop('bundle_sha256',None)
        bundle['bundle_sha256']=canonical_sha256(bundle)


@pytest.mark.parametrize('strong_first',[False,True])
def test_two_casters_pulse_reductions_use_strongest_live_effect(tmp_path,strong_first):
    foe=sheet([],cl=15);foe['ability_scores_and_statistics']['hit_points']['maximum']=500
    combat,table,mid=fixture(tmp_path,[PULSE,CIRCUIT],ally_talents=[PULSE],foe_sheet=foe,bundle_transform=high_attacks,seed=f'PULSE-{strong_first}')
    if strong_first:
        settle(table,mid,candidate(combat,mid,'Source Circuit',target=OWNER).candidate_id)
    settle(table,mid,candidate(combat,mid,'Source Pulse',target=FOE).candidate_id)
    first=reload(tmp_path,mid)
    assert first._effective_speed(first.state.actors[FOE])==(10 if strong_first else 20)
    turn(table,mid,ALLY)
    settle(table,mid,candidate(combat,mid,'Source Pulse',target=FOE).candidate_id)
    after=reload(tmp_path,mid)
    assert after._effective_speed(after.state.actors[FOE])==(10 if strong_first else 20)
    explanation=after.movement_explanation(FOE)
    grouped=[row for row in explanation['reasons'] if row['code']=='SPEED_PENALTY'
             and 'Source Pulse' in row['message']]
    assert len(grouped)==1 and grouped[0]['delta_ft']==(-20 if strong_first else -10), grouped
    assert len([c for c in after.state.actors[FOE].conditions.values() if c.condition_id=='condition:typed.source_pulse_slow'])==2
    turn(table,mid,OWNER)
    expired=reload(tmp_path,mid)
    assert expired._effective_speed(expired.state.actors[FOE])==20,'the second caster\'s independent expiry remains'
    turn(table,mid,ALLY)
    clean=reload(tmp_path,mid)
    assert clean._effective_speed(clean.state.actors[FOE])==30


SEAM='tianxia.talent.source.pulse_through_the_seam'


def test_ai_pulse_with_both_sides_in_range_harms_only_enemy(tmp_path):
    combat,table,mid=fixture(tmp_path,[PULSE],battlefield=arena(),bundle_transform=high_attacks)
    before=reload(tmp_path,mid)
    choices=[c for c in before.legal_candidates() if c.source_definition_id in before.action_catalog
             and before.action_catalog[c.source_definition_id].display_name=='Source Pulse'
             and not c.metadata.get('object_target')]
    assert choices and all(c.target_ids==(FOE,) for c in choices)
    combat.set_controller_mode(mid,actor_id=OWNER,controller_mode='LOCAL_AUTO')
    settle(table,mid,None,auto=True)
    after=reload(tmp_path,mid)
    assert any(e.event_type=='ATTACK_ROLLED' and e.target_ids==(FOE,) and PULSE in e.source_definition_id for e in after.events)
    assert after.state.actors[ALLY].current_hp==before.state.actors[ALLY].current_hp
    assert after.state.actors[OWNER].current_hp==before.state.actors[OWNER].current_hp
    assert not any(c.condition_id=='condition:typed.source_pulse_slow'
                   for c in after.state.actors[ALLY].conditions.values())


@pytest.mark.parametrize('overrides', [
    {'material': 'wood'}, {'artifact': True}, {'unattended': False}, {'size': 'large'},
])
def test_recorded_nonmineral_and_protected_objects_are_not_seal_targets(tmp_path, overrides):
    combat, table, mid = fixture(tmp_path, [LOCK, NAIL], battlefield=arena(
        mineral=False, door=True, object_overrides=overrides))
    before = reload(tmp_path, mid)
    obj = before.state.objects['object:map.1']
    assert not obj.destroyed
    assert obj.component['material'] == overrides.get('material', 'iron')
    assert obj.component['artifact'] == overrides.get('artifact', False)
    assert obj.unattended == overrides.get('unattended', True)
    assert obj.component['size'] == overrides.get('size', 'medium')
    assert not [c for c in before.legal_candidates()
                if 'source_lock' in c.source_definition_id or 'world_nail_source_seal' in c.source_definition_id]
    # Commit through execute_intent, then reopen and regenerate the menu.
    settle(table, mid, table.state(mid)['menu']['end_turn'])
    turn(table, mid, OWNER)
    after = reload(tmp_path, mid)
    assert not [c for c in after.legal_candidates()
                if 'source_lock' in c.source_definition_id or 'world_nail_source_seal' in c.source_definition_id]


