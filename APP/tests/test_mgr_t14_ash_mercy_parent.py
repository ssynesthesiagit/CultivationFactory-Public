"""Paid Funeral Ash mercy through table commits, cold reload and replay."""
import pytest

from combat.factory_compiler import compile_character
from tests.h1_support import sheet
from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, turn, reload

FEATURE = 'foundation.red_lotus_ash_returning_v0_2B.refined_ash_mercy_boundary'
SCENE = 'choice:needle.ash_mercy.scene'
CONTEXT = 'choice:needle.ash_mercy.context'
TARGET = 'choice:needle.ash_mercy.target'
POOL = 'resource:foundation.funeral_ash'
CAUTERY = 'foundation.red_lotus_ash_returning_v0_2B.red_lotus_cautery'



def scene(tmp_path, *, stage='Refined', initial=1, defeated=True, pb=4,
          positions=None, extra_fire=False):
    doc = sheet([FEATURE], foundation={'foundation_id': 'red_lotus_ash_returning_v0_2B',
        'stage': stage, 'resource': {'name': 'Funeral Ash', 'resource_id': 'tianxia.resource.test',
                                   'maximum': 1, 'current': initial}}, name='Wren')
    doc['identity']['proficiency_bonus'] = pb
    bundle = compile_character(doc, actor_id=OWNER, reaction_plan={'ask': True})
    foe = sheet([], name='Mara')
    foe['ability_scores_and_statistics']['hit_points']['maximum'] = 1 if defeated else 200
    def deliveries(bundles):
        if extra_fire:
            bundles[3] = compile_character(sheet(['FIRE_TAL_FIREBALL_ART'], name='Second enemy'),
                actor_id='actor:factory.worker2-foe1', reaction_plan={'ask': True})
    combat, table, mid = fixture(tmp_path, [], owner_bundle=bundle, bundle_transform=deliveries,
        ally_talents=['FIRE_TAL_FIREBALL_ART'], foe_sheet=foe, extra_foes=1,
        positions=positions or {OWNER: {'x':3,'y':6}, ALLY: {'x':4,'y':6}, FOE: {'x':8,'y':6}},
        seed='ASH-MERCY', named=True)
    turn(table, mid, ALLY)
    settle(table, mid, candidate(combat, mid, 'Fireball Art', at=(8,6)).candidate_id,
           choices={})
    turn(table, mid, OWNER)
    return combat, table, mid


def mercy(combat, table, mid, *, context='genuine', recipient=ALLY, subject=FOE):
    return settle(table, mid, candidate(combat, mid, 'Ash-Veil Mercy', target=OWNER).candidate_id,
        choices={SCENE: subject, CONTEXT: context, TARGET: recipient})






def test_awakened_owner_has_no_refined_rider(tmp_path):
    combat, table, mid = scene(tmp_path, stage='Awakened')
    prompts = mercy(combat, table, mid)
    engine = reload(tmp_path, mid)
    assert not any(p['context']['reaction_source_id'].startswith('choice:needle.ash_mercy') for p in prompts)
    assert not any(e.source_definition_id == FEATURE for e in engine.events)


def test_wounded_active_creature_does_not_become_helpless_by_label(tmp_path):
    combat, table, mid = scene(tmp_path, defeated=False)
    assert reload(tmp_path, mid).state.actors[FOE].current_hp > 0
    prompts = mercy(combat, table, mid)
    assert not any(p['context']['reaction_source_id'] == SCENE for p in prompts)








@pytest.mark.parametrize('decline', [SCENE, TARGET])
def test_declining_rider_never_refunds_or_repeats_the_paid_use(tmp_path, decline):
    combat, table, mid = scene(tmp_path)
    picks = {SCENE: FOE, CONTEXT: 'genuine', TARGET: ALLY, decline: None}
    settle(table, mid, candidate(combat, mid, 'Ash-Veil Mercy', target=OWNER).candidate_id, choices=picks)
    engine = reload(tmp_path, mid)
    assert engine.state.actors[OWNER].resources[POOL] == 0
    assert len([e for e in engine.events if e.event_type == 'RESOURCE_SPENT'
                and e.payload.get('resource_id') == POOL]) == 1
    assert not any(e.event_type == 'TEMP_HP_GRANTED' and e.source_definition_id == FEATURE for e in engine.events)










