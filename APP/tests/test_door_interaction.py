"""Ordinary door actions through persisted CombatService sessions and cold reload."""
from tests.table_act_support import menu_aim, row_aim
from pathlib import Path
import json
import os
import shutil
import subprocess
import pytest

from combat import senses
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from combat.tabletop import normalize_map, to_battlefield
from combat.diagnostics import CombatGate1Error
from combat.targeting import line_of_effect
from combat.object_interaction import FLAG
from tests.test_zones import SHEET
from tests.persistence_support import replays

ROOT = Path(__file__).resolve().parents[1]
ME, FOE = 'actor:factory.door-owner', 'actor:factory.door-foe'
DOOR = 'object:map.1'


def execute(session, candidate):
    session.mechanical.execute_intent(ActionIntent(intent_id=f'door-{session.engine.state.state_version}',
        decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
        state_version=candidate.state_version, actor_id=candidate.actor_id,
        target_ids=candidate.target_ids, destination=candidate.destination, option_ids=candidate.option_ids))


def setup(tmp_path, *, owner_sheet=None, other_objects=(), walls=(), start=(3, 6), scene=None,
          **door_flags):
    sheet = owner_sheet or {**SHEET, 'aspects_and_talents': {}}
    bundles = [compile_character(sheet, actor_id=actor) for actor in (ME, FOE)]
    service = CombatService(ROOT, tmp_path)
    arena = to_battlefield(normalize_map({'display_name': 'Door yard', 'width_squares': 12,
        'height_squares': 12, 'walls': list(walls), 'objects': [{'id': 1, 'kind': 'door', 'name': 'Wooden door',
            'x': 4, 'y': 6, 'interaction': 'simple_door', 'door_open': 0,
            'door_locked': 0, 'door_jammed': 0, **door_flags}, *other_objects], **(scene or {})}))
    mid = service._finish_factory_match(bundles, [ME, FOE], {ME: 'team:factory', FOE: 'team:opponents'},
        {ME: {'x': start[0], 'y': start[1]}, FOE: {'x': 6, 'y': 6}}, arena, [ME], [FOE],
        control_modes={ME: 'MANUAL', FOE: 'MANUAL'}, match_seed='DOORACT',
        display_name='Door yard', maximum_rounds=5)['match_id']
    session = service._load_session(mid)
    if session.engine.state.current_actor_id != ME:
        execute(session, next(c for c in session.engine.legal_candidates() if c.kind == 'END_TURN'))
    return service, session


def choices(session, operation=None):
    return [c for c in session.engine.legal_candidates()
            if c.source_definition_id.startswith('system:door.' + (operation + '.' if operation else ''))]


def cold(tmp_path, session):
    loaded = CombatService(ROOT, tmp_path)._load_session(session.match_id)
    assert loaded.engine.state.model_dump(mode='json') == session.engine.state.model_dump(mode='json')
    assert replays(loaded)
    return loaded


def test_open_close_sight_free_once_and_cold_reload(tmp_path):
    service, session = setup(tmp_path)
    engine = session.engine
    actor = engine.state.actors[ME]
    foe = engine.state.actors[FOE]
    assert not engine._line_of_sight_actor_to_cell(actor, foe.position)
    assert not line_of_effect(engine, actor, destination=foe.position)
    assert (4, 6) in engine.grid.blocked
    candidate, = choices(session, 'open')
    assert candidate.source_definition_id.endswith('.free')
    table = TabletopService(service, tmp_path)
    state = table.state(session.match_id, fog=True)
    assert [6, 6] not in state['fog_perception'][ME]['cells']
    menu = state['menu']
    assert any(g['source_definition_id'] == candidate.source_definition_id for g in menu['actions'])
    execute(session, candidate)
    session = cold(tmp_path, session)
    engine = session.engine
    actor = engine.state.actors[ME]
    assert engine.state.objects[DOOR].component['door_open'] == 1
    assert engine.state.objects[DOOR].component['blocks'] is False
    assert (4, 6) not in engine.grid.blocked
    assert engine._line_of_sight_actor_to_cell(actor, engine.state.actors[FOE].position)
    assert line_of_effect(engine, actor, destination=engine.state.actors[FOE].position)
    assert [6, 6] in TabletopService(CombatService(ROOT, tmp_path), tmp_path).state(session.match_id, fog=True)['fog_perception'][ME]['cells']
    assert actor.action_available
    assert type(actor.turn_flags[FLAG]) is int
    candidate, = choices(session, 'close')
    assert candidate.source_definition_id.endswith('.utilize')
    execute(session, candidate)
    session = cold(tmp_path, session)
    assert session.engine.state.objects[DOOR].component['door_open'] == 0
    assert (4, 6) in session.engine.grid.blocked
    assert not session.engine.state.actors[ME].action_available
    assert not choices(session)
    # A new turn replenishes the single free interaction, even after reload.
    for _ in range(2):
        execute(session, next(c for c in session.engine.legal_candidates() if c.kind == 'END_TURN'))
    session = cold(tmp_path, session)
    candidate, = choices(session, 'open')
    assert candidate.source_definition_id.endswith('.free')


def test_unavailable_door_refusal_flows_from_table_response_to_door_helper(tmp_path):
    service, session = setup(tmp_path)
    table = TabletopService(service, tmp_path)

    def commit(source):
        state = table.state(session.match_id)
        group = next(row for row in state['menu']['actions'] if row['source_definition_id'] == source)
        option = group['options'][0]
        return table.act(session.match_id, option['candidate_id'], state['menu']['decision_id'],
                         state['menu']['state_version'], 0, [], **menu_aim(state['menu'], option['candidate_id']))

    assert commit('system:door.open.free')['status'] == 'COMMITTED'
    assert commit('system:combat.dodge')['status'] == 'COMMITTED'
    response = table.state(session.match_id)
    assert any(row['id'] == DOOR for row in response['objects'])
    reason_key = f'act:system:door.close.utilize:{DOOR}'
    assert response['unavailable_reasons'][reason_key] == 'Your action has already been used this turn.'
    response_path = tmp_path / 'unavailable-door-table-response.json'
    response_path.write_text(json.dumps(response), encoding='utf-8')
    node = shutil.which('node')
    assert node, 'Node.js is required for the door helper regression'
    env = {**os.environ, 'DOOR_TABLE_RESPONSE_PATH': str(response_path)}
    result = subprocess.run([node, '--test', str(ROOT / 'static/tabletop/door-interaction.test.mjs')],
                            cwd=ROOT, env=env, text=True, capture_output=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_table_response_scopes_each_door_and_preserves_reach_guidance(tmp_path):
    service, session = setup(tmp_path, other_objects=[
        {'id': 2, 'kind': 'door', 'name': 'Far door', 'x': 10, 'y': 6,
         'interaction': 'simple_door', 'door_open': 0, 'door_locked': 0, 'door_jammed': 0},
        {'id': 3, 'kind': 'crate', 'name': 'Far crate', 'x': 10, 'y': 7},
    ])
    table = TabletopService(service, tmp_path)
    response = table.state(session.match_id)
    assert any(group['source_definition_id'] == 'system:door.open.free'
               and DOOR in [target for option in group['options'] for target in option['target_ids']]
               for group in response['menu']['actions'])
    far_door = 'object:map.2'
    reason_key = f'act:system:door.open.free:{far_door}'
    assert response['unavailable_reasons'][reason_key] == (
        'No eligible target or position is currently available for this action.')
    assert not any(key.endswith(':object:map.3') for key in response['unavailable_reasons'])
    response_path = tmp_path / 'multi-door-table-response.json'
    response_path.write_text(json.dumps(response), encoding='utf-8')
    node = shutil.which('node')
    assert node, 'Node.js is required for the door helper regression'
    env = {**os.environ, 'DOOR_MULTI_TABLE_RESPONSE_PATH': str(response_path)}
    result = subprocess.run([node, '--test', str(ROOT / 'static/tabletop/door-interaction.test.mjs')],
                            cwd=ROOT, env=env, text=True, capture_output=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_door_free_group_carries_object_target_kind_for_the_bar(tmp_path):
    service, session = setup(tmp_path)
    table = TabletopService(service, tmp_path)
    state = table.state(session.match_id)
    group = next(row for row in state['menu']['actions'] if row['source_definition_id'] == 'system:door.open.free')
    assert group['target_kind'] == 'OBJECT'


@pytest.mark.parametrize('flag,word', [('door_locked', 'Locked'), ('door_jammed', 'Stuck')])
def test_locked_or_stuck_not_offered_and_table_explains(tmp_path, flag, word):
    service, session = setup(tmp_path, **{flag: 1})
    assert not choices(session)
    state = TabletopService(service, tmp_path).state(session.match_id)
    assert word in next(o['detail'] for o in state['objects'] if o['id'] == DOOR)
    # Unknown candidate rejection is generic; the menu/status assertions above
    # cover door eligibility. This does not test the door resolver's guards.
    example = next(c for c in session.engine.legal_candidates() if c.kind == 'END_TURN')
    intent = ActionIntent(intent_id='blocked-door', decision_id=example.decision_id,
        candidate_id='forged-door', state_version=example.state_version, actor_id=ME, target_ids=(DOOR,))
    before = session.engine.state.model_dump(mode='json')
    with pytest.raises(CombatGate1Error, match='not legal'):
        session.mechanical.execute_intent(intent)
    assert session.engine.state.model_dump(mode='json') == before
    cold(tmp_path, session)


@pytest.mark.parametrize('first', ['grab', 'door'])
def test_grab_and_door_share_free_budget_after_commit_reload_and_reset(tmp_path, first):
    _, session = setup(tmp_path)

    def grabs():
        return [c for c in session.engine.legal_candidates()
                if c.source_definition_id.endswith('.improvised.grab')]

    candidate = grabs()[0] if first == 'grab' else choices(session, 'open')[0]
    execute(session, candidate)
    session = cold(tmp_path, session)
    actor = session.engine.state.actors[ME]
    assert actor.action_available
    assert actor.turn_flags[FLAG] == actor.turns_started
    assert type(actor.turn_flags[FLAG]) is int
    assert not grabs()  # No second free grab after either consumer.
    candidate, = choices(session, 'open' if first == 'grab' else 'close')
    assert candidate.source_definition_id.endswith('.utilize')
    menu = TabletopService(CombatService(ROOT, tmp_path), tmp_path).state(session.match_id)['menu']
    displayed = next(a for a in menu['actions'] if a['source_definition_id'] == candidate.source_definition_id)
    assert 'Utilize action' in displayed['label']
    execute(session, candidate)
    assert not session.engine.state.actors[ME].action_available
    for _ in range(2):
        execute(session, next(c for c in session.engine.legal_candidates() if c.kind == 'END_TURN'))
    assert FLAG not in session.engine.state.actors[ME].turn_flags
    assert choices(session)[0].source_definition_id.endswith('.free')
    if first == 'door':
        assert grabs()  # Door use alone must not suppress grabbing next turn.


def test_close_is_a_free_table_action_and_can_reopen_with_utilize(tmp_path):
    service, session = setup(tmp_path, door_open=1)
    candidate, = choices(session, 'close')
    assert candidate.source_definition_id.endswith('.free')
    table = TabletopService(service, tmp_path)
    menu = table.state(session.match_id)['menu']
    result = table.act(session.match_id, candidate.candidate_id, menu['decision_id'], menu['state_version'], 0, [], **row_aim(candidate))
    assert result['status'] == 'COMMITTED'
    session = service._load_session(session.match_id)
    session = cold(tmp_path, session)
    assert session.engine.state.objects[DOOR].component['door_open'] == 0
    assert session.engine.state.actors[ME].action_available
    candidate, = choices(session, 'open')
    assert candidate.source_definition_id.endswith('.utilize')
    execute(session, candidate)
    cold(tmp_path, session)


def test_close_refuses_occupied_opening_and_door_is_out_of_reach(tmp_path):
    _, session = setup(tmp_path)
    execute(session, choices(session, 'open')[0])
    move = next(c for c in session.engine.legal_candidates() if c.kind == 'MOVE'
                and c.destination.x == 4 and c.destination.y == 6)
    execute(session, move)
    session = cold(tmp_path, session)
    assert not choices(session, 'close')
    move = next(c for c in session.engine.legal_candidates() if c.kind == 'MOVE'
                and c.destination.x == 2 and c.destination.y == 6)
    execute(session, move)
    session = cold(tmp_path, session)
    assert not choices(session, 'close')


def test_roster_creature_gets_general_interaction_without_compiled_ability(tmp_path):
    from tests.h1_support import FOE as H1_FOE
    from tests.generic_reactions_support import foe_bundle
    service = CombatService(ROOT, tmp_path)
    bundle = compile_character({**SHEET, 'aspects_and_talents': {}}, actor_id=ME)
    arena = to_battlefield(normalize_map({'width_squares': 12, 'height_squares': 12,
        'objects': [{'id': 1, 'kind': 'door', 'x': 4, 'y': 6,
                     'interaction': 'simple_door', 'door_open': 0, 'door_locked': 0, 'door_jammed': 0}]}))
    mid = service._finish_factory_match([bundle, foe_bundle()], [ME, H1_FOE], {ME: 'team:factory', H1_FOE: 'team:opponents'},
        {ME: {'x': 6, 'y': 6}, H1_FOE: {'x': 3, 'y': 6}}, arena, [ME], [H1_FOE],
        control_modes={ME: 'MANUAL', H1_FOE: 'MANUAL'}, match_seed='DOORACT-ROSTER',
        display_name='Roster door', maximum_rounds=5)['match_id']
    session = service._load_session(mid)
    if session.engine.state.current_actor_id != H1_FOE:
        execute(session, next(c for c in session.engine.legal_candidates() if c.kind == 'END_TURN'))
    candidate, = choices(session, 'open')
    assert candidate.source_definition_id not in session.engine.state.actors[H1_FOE].action_ids
    execute(session, candidate)
    cold(tmp_path, session)


def test_a_computer_player_opens_the_door_between_it_and_its_enemy(tmp_path):
    walls = [{'shape': 'rect', 'points': [[4, top], [5, bottom]], 'filled': True} for top, bottom in ((0, 6), (7, 12))]
    service, session = setup(tmp_path, walls=walls, start=(1, 2))
    mid = session.match_id
    service.set_controller_mode(mid, actor_id=ME, controller_mode='LOCAL_AUTO')
    for _ in range(12):
        if service._load_session(mid).engine.state.objects[DOOR].component['door_open']:
            break
        service.local_step(mid, include_match=False)
    engine = service._load_session(mid).engine
    assert engine.state.objects[DOOR].component['door_open'] and engine.state.round_number == 1
    assert engine._distance_actor_to_actor(engine.state.actors[ME], engine.state.actors[FOE]) <= 20


@pytest.mark.parametrize('lamp_x, seen', [(2, True), (8, False)])
def test_a_shut_door_at_night_is_seen_by_the_light_on_the_players_own_side(tmp_path, lamp_x, seen):
    """The door fills its square, so no lamp lights the square itself: a player could not see the door to open it."""
    walls = [{'shape': 'rect', 'points': [[x, y], [x, y]], 'blocks': 'sight', 'filled': True, 'height_ft': 20}
             for x, y in ((4, row) for row in range(12) if row != 6)]
    service, session = setup(tmp_path, walls=walls, start=(1, 6), scene={
        'ambient': {'time_of_day': 'night'},
        'lights': [{'id': 'lamp', 'name': 'Lamp', 'x': lamp_x, 'y': 6, 'bright_ft': 15, 'dim_ft': 30}]})
    assert senses.perceives_object(session.engine, session.engine.state.actors[ME],
                                   session.engine.state.objects[DOOR]) is seen
