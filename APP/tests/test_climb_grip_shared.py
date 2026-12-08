"""Walking-derived climbing grants at the real table and retained bundle boundary."""

import pytest

from combat import flight, movement_speeds, roof_movement
from combat.gate2_runtime_models import Position
from tests import test_walkable_roofs
from tests.auto_worker1_support import LEFT, RIGHT, fight, reload as auto_reload, turn as auto_turn
from tests.h1_support import sheet
from tests.test_auto98_chains_counter import COUNTER, LOOSE_SAVE_DC, attack, cell, counter_prompts
from tests.test_roof_movement import owned_climber
from tests.test_walkable_roofs import OWNER, cold, roof_fight, route
from tests.worker2_support import settle

MONKEY = "TAL_MONKEY_STYLE_MONKEY_GRIP"
SPIDER = "TAL_ATHLETICS_SPIDER_S_TOUCH"


def test_monkey_grip_owned_row_grants_half_live_climb_speed_and_moves(tmp_path):
    combat, table, mid = roof_fight(tmp_path, owner_talents=(MONKEY,), owner_start=(3, 2))
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[OWNER]
    rows = engine.typed_passive_rows[OWNER]
    assert any(r.get("feature_id") == MONKEY and r.get("denominator") == 2 for r in rows)
    assert roof_movement.profile(engine, actor).speed_ft == 15
    assert not roof_movement.profile(engine, actor).ceiling
    candidate = route(combat, table, mid, [(3, 2, 0), (3, 2, 1)], mode="climb")
    assert candidate.movement_cost_ft == 5
    _, _, session = cold(combat, tmp_path, mid)
    actor = session.engine.state.actors[OWNER]
    assert actor.position.z == 1
    assert roof_movement.profile(session.engine, actor).speed_ft == 15


@pytest.mark.parametrize("talent,native,expected", [(MONKEY, 25, 25), (SPIDER, 0, 30)])
def test_owned_grants_move_and_replay_with_independent_speed(tmp_path, monkeypatch, talent, native, expected):
    def character(talents, **kwargs):
        document = sheet(talents, **kwargs)
        if talent in talents:
            document["ability_scores_and_statistics"]["speed"]["climbing_ft"] = native
        return document

    monkeypatch.setattr(test_walkable_roofs, "sheet", character)
    combat, table, mid = roof_fight(tmp_path, owner_talents=(talent,), owner_start=(3, 2))
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[OWNER]
    assert roof_movement.profile(engine, actor).speed_ft == expected
    assert not roof_movement.profile(engine, actor).ceiling
    assert not roof_movement.profile(engine, actor).physical_disabled
    before = actor.movement_remaining_ft
    candidate = route(combat, table, mid, [(3, 2, 0), (3, 2, 1)], mode="climb")
    assert candidate.movement_cost_ft == 5
    _, _, session = cold(combat, tmp_path, mid)
    actor = session.engine.state.actors[OWNER]
    assert actor.position.z == 1 and actor.movement_remaining_ft == before - 5
    assert roof_movement.profile(session.engine, actor).speed_ft == expected


def test_monkey_grip_uses_half_speed_not_full():
    engine, actor = owned_climber([MONKEY])
    assert roof_movement.profile(engine, actor).speed_ft == 15
    actor.speed_ft = 35
    assert roof_movement.profile(engine, actor).speed_ft == 17
    actor.climb_speed_ft = 25
    assert roof_movement.profile(engine, actor).speed_ft == 25
    engine.typed_passive_rows[actor.entity_id] = []
    actor.climb_speed_ft = 0
    assert roof_movement.profile(engine, actor).speed_ft == 0


def test_spider_speed_requires_retained_trait(monkeypatch):
    from combat import typed_reactions
    engine, actor = owned_climber([SPIDER])
    assert roof_movement.profile(engine, actor).speed_ft == 30
    assert not roof_movement.profile(engine, actor).ceiling
    monkeypatch.setattr(typed_reactions, "rules", lambda: {"features": {}})
    assert roof_movement.profile(engine, actor).speed_ft == 30
    engine.typed_passive_rows[actor.entity_id] = [
        row for row in engine.typed_passive_rows[actor.entity_id]
        if row.get("kind") != "movement_speed_grant"
    ]
    assert roof_movement.profile(engine, actor).speed_ft == 0


def test_fraction_scales_only_non_bonus_walking_speed(monkeypatch):
    engine, actor = owned_climber([MONKEY])
    actor.speed_ft = 25
    # Isolate the already-restricted live +10 all-Speeds contribution.
    monkeypatch.setattr(movement_speeds, "walking_bonus", lambda engine, actor: 10)
    monkeypatch.setattr(engine, "_effective_speed", lambda actor: 35)
    grant = movement_speeds.land_speed_grant(engine, actor, "climb", 1, 2)
    assert grant == {"climb_speed_ft": 22, "climb_speed_bonus_included_ft": 10,
                     "climb_speed_uses_walk_bonus": 1}
    # One composer now reads capability inputs directly (movement_speeds.resolve
    # was folded into it), so the same grant is judged by the climb reader.
    assert movement_speeds.speed(engine, actor, "climb", native=0, rows=[grant]) == 22


@pytest.mark.parametrize('water_x,spent_ft,swim_left,can_withhold', [
    (4, 10, 20, True),
    (4, 30, 0, False),
    (5, 10, 20, True),
    (6, 10, 20, False),
], ids=['swimming', 'exhausted', 'adjacent-water', 'distant-water'])
def test_chain_counter_uses_swim_only_when_a_first_step_can_spend_it(
        tmp_path, monkeypatch, water_x, spent_ft, swim_left, can_withhold):
    monkeypatch.setenv('CF_EMBED_MENU', '0')

    def swimmer(bundle):
        if bundle['actor_template']['entity_id'] == RIGHT:
            bundle['actor_template'].update(speed_ft=10, swim_speed_ft=30)

    def combat_water(arena):
        rows = range(8) if water_x == 4 else [6]
        arena['terrain_regions'] = [{'region_id': 'water', 'terrain_type': 'WATER', 'movement_cost': 1,
                                    'cells': [{'x': water_x, 'y': y} for y in rows]}]

    combat, table, mid = fight(tmp_path, [COUNTER], left_save_dc=LOOSE_SAVE_DC,
        bundle_edit=swimmer, arena_edit=combat_water,
        positions={LEFT: {'x': 3, 'y': 6}, RIGHT: {'x': 4, 'y': 6 - spent_ft // 5}})
    auto_turn(table, mid, RIGHT)
    move = next(row for row in table.state(mid)['menu']['moves']
                if cell(row['destination']) == (4, 6, 0))
    assert int(move['cost_ft']) == spent_ft
    # Decline the counter on entering reach; use it on the ensuing melee attack.
    settle(table, mid, move['candidate_id'])

    before = auto_reload(combat, mid)
    target = before.state.actors[RIGHT]
    assert target.position == Position(x=4, y=6)
    assert (target.speed_ft, target.swim_speed_ft) == (10, 30)
    assert flight.remaining(before, target, 'walk') == 0
    assert flight.remaining(before, target, 'swim') == swim_left

    (prompt,) = counter_prompts(attack(table, mid, 'withhold'))
    assert {o['id'] for o in prompt['choice']['options']} == (
        {'pull', 'withhold'} if can_withhold else {'pull'})
    after = auto_reload(combat, mid)
    target = after.state.actors[RIGHT]
    reductions = [e.payload['distance_ft'] for e in after.events if e.event_type == 'MOVEMENT_GRANTED'
                  and e.source_definition_id == COUNTER and e.actor_id == RIGHT]
    assert reductions == ([-5] if can_withhold else [])
    assert flight.remaining(after, target, 'swim') == swim_left - (5 if can_withhold else 0)
    if can_withhold:
        assert any(e.event_type == 'PASSIVE_TRIGGERED' and e.source_definition_id == COUNTER
                   and e.payload.get('log') == f'Chain Counter: {target.display_name} has 15 feet of movement left this turn.'
                   for e in after.events)
