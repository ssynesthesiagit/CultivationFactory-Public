"""Qi subpaths: real service/table intents, cold reload and mechanical replay."""
import json

import pytest

from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, turn, reload
from tests.cw2_service_support import seal, add_action

P = 'tianxia.subpath.qi.'
WIND = P + 'storm_soul_cultivator.feature.wind_walker'
GALE = P + 'storm_soul_cultivator.feature.gale_burst'
LIVING = P + 'calligraphy_cultivator.feature.living_character'
GREAT = P + 'calligraphy_cultivator.feature.great_character'
HEAVEN = P + 'calligraphy_cultivator.feature.heaven_s_script'


def setup(bundles):
    for b in bundles:
        b['actor_template']['maximum_hp'] = 1000
        seal(b)


def conditions(actor, name):
    return [c for c in actor.conditions.values() if c.condition_id.endswith('.' + name)]


def damage(engine, source, actor):
    return sum(int(e.payload.get('hp_damage') or 0) for e in engine.events
               if e.event_type == 'DAMAGE_COMMITTED' and e.source_definition_id == source and actor in e.target_ids)


# CL scaling is printed (rules_text: 3d6 at CL11, 4d6 at CL17) and typed as
# dice_by_cl in reviewed_final.d/zz_a2_qi_subpaths_4.json, read by the general
# effect_dice path (typed_amounts.effect_dice in typed_executor._damage_roll /
# _half_save_damage). The retired add-on's qi_subpaths_scaling hook rewrote the
# same counts, but the typed table is the live source.
@pytest.mark.parametrize('cl,count,dc,denied', [(3, 2, 100, True), (11, 3, -100, False), (17, 4, 100, True)])
def test_living_flame_scaling_save_and_reaction_duration(tmp_path, cl, count, dc, denied):
    combat, table, mid = fixture(tmp_path, [], owner_features=[LIVING], cl=cl, owner_dc=dc,
                                bundle_transform=setup, seed=f'QI4-FLAME-{cl}-{dc}')
    cast = candidate(combat, mid, 'Living Character: Character of Flame', target=FOE)
    settle(table, mid, cast.candidate_id)
    engine = reload(tmp_path, mid)
    assert damage(engine, cast.source_definition_id, FOE) > 0
    assert bool(conditions(engine.state.actors[FOE], 'reaction_denied')) == denied
    assert engine.state.actors[OWNER].resources['resource:core.qi'] == 99
    rolls = [r for r in engine.rolls if r.reason.startswith('DAMAGE:') and r.actor_id == OWNER]
    assert any(r.expression.startswith(f'{count}d6') for r in rolls)
    assert damage(engine, cast.source_definition_id, ALLY) == 0
    assert not any(e.event_type == 'GM_ADJUDICATION_REQUIRED' and e.source_definition_id == cast.source_definition_id for e in engine.events)
    turn(table, mid, FOE)
    assert not conditions(reload(tmp_path, mid).state.actors[FOE], 'reaction_denied')


@pytest.mark.parametrize('feature,name,dice,sides,dc,fail', [
    (GREAT, 'Great Character: Great Character of Storm', 5, 8, 100, True),
    (HEAVEN, 'Heaven’s Script: Heaven’s Fire', 10, 8, -100, False),
])
def test_printed_creature_wide_characters_apply_only_the_chosen_option(tmp_path, feature, name, dice, sides, dc, fail):
    combat, table, mid = fixture(tmp_path, [], owner_features=[feature], cl=18, owner_dc=dc,
                                bundle_transform=setup, seed=f'QI4-AREA-{feature}-{dc}')
    cast = candidate(combat, mid, name, at=(6, 6))
    settle(table, mid, cast.candidate_id)
    engine = reload(tmp_path, mid)
    # These choices explicitly say each creature; unlike chosen harmful recipients,
    # this printed mandatory area includes an ally standing within the blast.
    area_rolls = [r for r in engine.rolls if r.reason.startswith('DAMAGE:') and r.actor_id == OWNER]
    assert len(area_rolls) == 1
    assert area_rolls[0].expression.startswith(f'{dice}d{sides}')
    area_events = [e for e in engine.events if e.event_type == 'DAMAGE_COMMITTED' and e.source_definition_id == cast.source_definition_id]
    assert len(area_events) == 3
    assert {target for e in area_events for target in e.target_ids} == {OWNER, FOE, ALLY}
    expected_damage = area_rolls[0].total if fail else area_rolls[0].total // 2
    assert all(e.payload['rolled_or_pending_damage'] == expected_damage
               and e.payload['hp_damage'] == expected_damage for e in area_events)
    assert not conditions(engine.state.actors[FOE], 'deafened')
    assert not conditions(engine.state.actors[FOE], 'prone')
    assert bool(conditions(engine.state.actors[FOE], 'reaction_denied')) == (feature == HEAVEN or fail)
    assert not any(e.event_type == 'GM_ADJUDICATION_REQUIRED' and e.source_definition_id == cast.source_definition_id for e in engine.events)
    if feature == HEAVEN:
        turn(table, mid, FOE)
        assert bool(conditions(reload(tmp_path, mid).state.actors[FOE], 'reaction_denied')) == fail
    else:
        turn(table, mid, FOE)
        assert not conditions(reload(tmp_path, mid).state.actors[FOE], 'reaction_denied')


def test_manual_mountain_reminder_is_self_contained_in_reloaded_table_feed(tmp_path):
    combat, table, mid = fixture(tmp_path, [], owner_features=[GREAT], cl=18,
                                bundle_transform=setup, seed='QI4-MOUNTAIN-MANUAL')
    cast = candidate(combat, mid, 'Great Character: Great Character of Mountain')
    settle(table, mid, cast.candidate_id)
    engine = reload(tmp_path, mid)
    reminder = next(e.payload['rider'] for e in engine.events
                    if e.event_type == 'GM_RIDER' and e.source_definition_id == cast.source_definition_id)
    assert '15 feet wide. 10 feet high. 1 foot thick.' in reminder
    assert 'AC: 17' in reminder and '5 × your Qi Cultivation CL' in reminder
    assert 'Damage Threshold: Your Proficiency Bonus' in reminder and '1 minute' in reminder
    assert 'moves to the nearest legal side of its choice' in reminder
    # This is the same live presentation projection used by the table after a
    # cold session load, so source lookup and hidden compiled data cannot mask it.
    table_text = json.dumps(combat.presentation(mid), ensure_ascii=False)
    assert reminder in table_text


@pytest.mark.parametrize('feature,name,needles', [
    (GREAT, 'Great Character: Great Character of River', ('30-foot-long, 5-foot-wide', 'Strength saving throw', '4d8', '15 feet', '5 feet')),
    (GREAT, 'Great Character: Great Character of Gate', ('120 feet', 'start of your next turn', 'once per turn', 'sealed Formation')),
    (GREAT, 'Great Character: Great Character of Silence', ('15-foot-radius sphere', '1 minute', 'Charisma saving throw', 'Thunder damage')),
    (HEAVEN, 'Heaven’s Script: Heaven’s River', ('60-foot-long, 10-foot-wide', 'Strength saving throw', '8d8', '30 feet', '10 feet')),
    (HEAVEN, 'Heaven’s Script: Heaven’s Gate', ('300 feet', '1 minute', 'Concentration', 'up to 30 feet')),
    (HEAVEN, 'Heaven’s Script: Heaven’s Seal', ('Charisma saving throw', 'end of its next turn', 'start of its next turn', 'higher-authority')),
])
def test_manual_option_resolution_is_self_contained_in_reloaded_table_feed(tmp_path, feature, name, needles):
    combat, table, mid = fixture(tmp_path, [], owner_features=[feature], cl=18,
                                bundle_transform=setup, seed=f'QI4-MANUAL-{name}')
    cast = candidate(combat, mid, name)
    settle(table, mid, cast.candidate_id)
    engine = reload(tmp_path, mid)
    reminder = next(e.payload['rider'] for e in engine.events
                    if e.event_type == 'GM_RIDER' and e.source_definition_id == cast.source_definition_id)
    assert all(needle in reminder for needle in needles), reminder
    table_text = json.dumps(combat.presentation(mid), ensure_ascii=False)
    assert reminder in table_text


# Same typed dice_by_cl scaling as Living Flame above (printed: 4d8 at CL11,
# 5d8 at CL17), read by the general effect_dice path, not the retired add-on hook.
def test_gale_scaling_and_automatic_harmful_recipient_policy(tmp_path):
    from combat.gate4_adapters import ManualControllerAdapter
    from combat.typed_amounts import effect_dice
    cl, count = 6, 3
    combat, table, mid = fixture(tmp_path, [], owner_features=[GALE], cl=cl, owner_dc=100,
                                bundle_transform=setup, seed=f'QI4-GALE-{cl}',
                                positions={OWNER: {'x': 3, 'y': 6}, ALLY: {'x': 4, 'y': 6}, FOE: {'x': 5, 'y': 6}})
    cast = candidate(combat, mid, 'Gale Burst', at=(6, 6))
    combat.set_controller_mode(mid, actor_id=OWNER, controller_mode='LOCAL_AUTO')
    controller = combat.controller
    from tests.fixed_controller import FixedPrimary
    combat.controller = FixedPrimary(combat, mid, cast.candidate_id,
        reaction_chooser=lambda context: controller.choose_reaction(context).decision)
    settle(table, mid, cast.candidate_id, auto=True)
    engine = reload(tmp_path, mid)
    assert damage(engine, cast.source_definition_id, FOE) > 0
    assert damage(engine, cast.source_definition_id, ALLY) == 0
    assert engine.state.actors[ALLY].position.x == 4
    assert conditions(engine.state.actors[FOE], 'prone')
    assert any(r.reason.startswith('DAMAGE:') and r.expression.startswith(f'{count}d8') for r in engine.rolls)
    # One fight; the higher realms' dice come off the compiled action through the engine's own selector.
    damage_row = engine.action_catalog[cast.source_definition_id].parameters['typed']['effects'][1]['on_fail'][0]
    assert [effect_dice(damage_row, {'cl': level})['count'] for level in (11, 17)] == [4, 5]


