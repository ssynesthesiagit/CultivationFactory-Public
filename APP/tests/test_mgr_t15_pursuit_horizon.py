"""Pursuit: source-compiled owners, native table movement, cold choices and replay.

Dynamic authority inputs are explicit for the safe CI export.
"""
import json
from hashlib import sha256
from pathlib import Path

import pytest

from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from combat.ext.sky_treading import PURSUIT, PREFIX, TREAD_HOLD
from combat.target_knowledge import can_see
from tests.h1_support import ROOT, sheet
from tests.worker2_support import fixture, turn, OWNER, ALLY, FOE
from tests.cw2_service_support import add_action

INPUTS = (
    'authority/typed_mechanics/rules_text.json',
    'authority/typed_mechanics/reviewed_final.d/riders_c7.json',
    'authority/Tianxia_Typed_Mechanics_Authority_R1.json',
)


def test_exact_printed_authority():
    texts = json.loads((ROOT / INPUTS[0]).read_text())
    # The printed record is the pinned Bible section; the review row and the authority must both be bound to it.
    reviewed = json.loads((ROOT / INPUTS[1]).read_text())['mechanics'][PURSUIT]
    source = json.loads((ROOT / INPUTS[2]).read_text())['mechanics'][PURSUIT]['source']
    assert source['path'] == 'authority/bible/03_paths_and_subpaths/01_body_refining_subpaths.md'
    assert sha256(texts[PURSUIT].encode()).hexdigest() == source['text_sha256'] == reviewed['text_sha256']


def fight(tmp_path, *, features=None, prepare=None, foe_talents=(), team=None, owner_speed=30, foe_x=6,
          ally_team=None, blocked=(), ally_features=(), row=6):
    def build(bundles):
        if prepare:
            prepare(bundles)
    foe = sheet(list(foe_talents), cl=14)
    def terrain(arena):
        if blocked:
            arena.setdefault('terrain_regions', []).append({'region_id': 'pursuit_block', 'terrain_type': 'BLOCKED',
                'movement_cost': 0, 'description': 'Stone obstruction',
                'cells': [{'x': x, 'y': y} for x, y in blocked]})
    return fixture(tmp_path, [], cl=14, owner_path='Body Refining', primary='Stamina',
                   owner_features=features if features is not None else [PURSUIT],
                   owner_speed=owner_speed, foe_sheet=foe, ally_talents=list(ally_features), bundle_transform=build,
                   positions={OWNER: {'x': 2, 'y': row}, ALLY: {'x': 1, 'y': 7}, FOE: {'x': foe_x, 'y': row}},
                   team_overrides={**({FOE: team} if team else {}), **({ALLY: ally_team} if ally_team else {})},
                   battlefield_transform=terrain, named=True)


def cold(tmp_path, mid):
    combat = CombatService(ROOT, tmp_path)
    return combat, TabletopService(combat, tmp_path), combat._load_session(mid)


def commit(tmp_path, mid, cid, *, pick=None, pending=False, decline=False):
    """Recreate both services before every answer, including destination settlement."""
    combat, table, loaded = cold(tmp_path, mid)
    state = table.state(mid)
    menu = state['menu']
    answers, prompts = [], []
    for _ in range(20):
        combat, table, _ = cold(tmp_path, mid)
        result = table.act(mid, cid, menu['decision_id'], menu['state_version'], state['last_sequence'], answers)
        if result['status'] == 'COMMITTED':
            _, _, loaded = cold(tmp_path, mid)
            assert loaded.verify()['status'] == 'PASS'
            assert loaded.mechanical.replay()['status'] == 'PASS'
            return loaded.engine, prompts
        assert result['status'] == 'REACTION_REQUIRED', result
        prompt = result['reaction']; prompts.append(prompt)
        if pending:
            # Pending response must be durable, not an in-memory continuation.
            assert cold(tmp_path, mid)[1].state(mid)
        answer = {**prompt['context'], 'selection': 'DECLINE' if decline else 'USE'}
        options = (prompt.get('choice') or {}).get('options') or []
        if options:
            preferred = (prompt.get('choice') or {}).get('preferred') or []
            choice = pick(prompt, options) if pick else (preferred[0] if preferred else options[0]['id'])
            if choice is None:
                answer['selection'] = 'DECLINE'
            else:
                answer['option_ids'] = [choice]
        answers.append(answer)
    raise AssertionError('Unsettled Pursuit choice')


def move(tmp_path, mid, x, y=6, z=0, **kw):
    _, _, loaded = cold(tmp_path, mid)
    c = next(c for c in loaded.engine.legal_candidates()
             if c.kind == 'MOVE' and (c.destination.x, c.destination.y, c.destination.z) == (x, y, z))
    return commit(tmp_path, mid, c.candidate_id, **kw)


def action(tmp_path, mid, name, *, target=None, **kw):
    _, _, loaded = cold(tmp_path, mid)
    c = next(c for c in loaded.engine.legal_candidates() if c.display_name.startswith(name)
             and (target is None or target in c.target_ids))
    return commit(tmp_path, mid, c.candidate_id, **kw)


def chase_events(engine):
    return [e for e in engine.events if e.event_type == 'REACTION_RESOLVED' and e.source_definition_id == PURSUIT]


def at(options, x, y, z=0, *, jump=None):
    """The Pursuit option whose label names this destination (ids are opaque, not coordinates)."""
    where = f"to {x},{y}" + (f",{z}" if z else "") + " ("
    for option in options:
        text_ = str(option)
        if where in text_ and (jump is None or ('jump' in text_.lower()) == jump):
            return option['id']
    raise AssertionError(f"no Pursuit option to {x},{y},{z}: {options}")


def test_cumulative_native_moves_payment_strike_and_cold_destination(tmp_path):
    combat, table, mid = fight(tmp_path)
    turn(table, mid, FOE)
    engine, prompts = move(tmp_path, mid, 7)
    assert not chase_events(engine)
    stamina = engine.state.actors[OWNER].resources['resource:core.stamina']
    ordinary = engine.state.actors[OWNER].movement_remaining_ft
    engine, prompts = move(tmp_path, mid, 8, pending=True)
    assert len(chase_events(engine)) == 1
    owner = engine.state.actors[OWNER]
    assert owner.resources['resource:core.stamina'] == stamina - 2
    assert not owner.reaction_available and owner.movement_remaining_ft == ordinary
    assert owner.turn_flags[f'once_per_round:typed.{PURSUIT}'] == engine.state.round_number
    moves = [e for e in engine.events if e.event_type == 'MOVEMENT_COMMITTED' and e.source_definition_id == PURSUIT]
    attacks = [e for e in engine.events if e.event_type == 'ATTACK_ROLLED' and e.actor_id == OWNER]
    assert moves and len(attacks) == 1 and moves[-1].sequence < attacks[0].sequence
    assert any(p.get('choice') for p in prompts)


@pytest.mark.parametrize('team,owned', [(None, False), ('team:factory', True), ('team:neutral', True)])
def test_nonowners_allies_and_neutral_creatures_do_not_trigger(tmp_path, team, owned):
    combat, table, mid = fight(tmp_path, team=team, features=[PURSUIT] if owned else [])
    turn(table, mid, FOE)
    engine, _ = move(tmp_path, mid, 8)
    assert not chase_events(engine)


@pytest.mark.parametrize('subject,relation,destination,y,qualifies', [
    (ALLY, 'ENEMY', 3, 7, True), (FOE, 'NEUTRAL', 8, 6, False),
])
def test_native_relation_commands_override_roster_teams(tmp_path, subject, relation, destination, y, qualifies):
    combat, table, mid = fight(tmp_path)
    loaded = combat._load_session(mid)
    combat.change_relations(mid, change={'kind': 'ACTOR_RELATION', 'subject': OWNER,
                            'other': subject, 'relation': relation},
                            expected_state_version=loaded.engine.state.state_version)
    combat, table, _ = cold(tmp_path, mid)
    turn(table, mid, subject)
    engine, _ = move(tmp_path, mid, destination, y=y)
    assert bool(chase_events(engine)) is qualifies


def test_real_owned_flash_step_completed_teleport(tmp_path):
    """A hostile Flash Step is a qualifying willing own-feature teleport: the pursuer answers it."""
    combat, table, mid = fight(tmp_path, foe_talents=['TAL_ATHLETICS_FLASH_STEP'])
    turn(table, mid, FOE)
    offered = cold(tmp_path, mid)[2].engine.state.actors[OWNER]
    assert offered.reaction_available, "the pursuer must hold a Reaction before the hostile's teleport"
    loaded = cold(tmp_path, mid)[2]
    landing = next((candidate for candidate in loaded.engine.legal_candidates()
                    if candidate.display_name.startswith('Flash Step to ')
                    and (candidate.destination.x, candidate.destination.y) == (2, 11)), None)
    assert landing is not None, "the fixture must offer the open column as a landing"
    # The landing is in the pursuer's sight: the printed trigger needs a visible hostile.
    assert can_see(loaded.engine, loaded.engine.state.actors[OWNER],
                   loaded.engine.state.actors[FOE].model_copy(update={'position': landing.destination})), \
        "the chosen landing must be visible to the pursuer"

    engine, prompts = commit(tmp_path, mid, landing.candidate_id, pending=True)
    receipts = [e for e in engine.events if e.event_type == 'MOVEMENT_COMMITTED' and e.payload.get('teleport')]
    assert receipts, "the Flash Step must land"
    hostile = engine.state.actors[FOE]
    assert (hostile.position.x, hostile.position.y) == (2, 11)
    assert can_see(engine, engine.state.actors[OWNER], hostile), "the landing must be visible to the pursuer"
    chases = chase_events(engine)
    assert len(chases) == 1, "the qualifying teleport must trigger the chase"
    assert receipts[-1].sequence < chases[0].sequence
    owner = engine.state.actors[OWNER]
    assert owner.resources['resource:core.stamina'] == offered.resources['resource:core.stamina'] - 2
    assert not owner.reaction_available, "the chase spends the pursuer's Reaction"
    assert any(p.get('choice') for p in prompts)


def test_owned_reaction_teleport_has_native_row_provenance(tmp_path):
    """A reaction's own teleport is a qualifying willing own-feature teleport too."""
    def prepare(bundles):
        add_action(bundles[0], 'Trigger attack', [{'type': 'attack', 'attack_kind': 'ranged_cultivation',
                   'count': 1, 'on_hit': []}], typed={'numbers': {'cl': 14, 'pb': 5, 'attack_bonus': 100, 'save_dc': 16}})
    combat, table, mid = fight(tmp_path, prepare=prepare,
                               foe_talents=['tianxia.talent.space.blink_guard'])

    def pick(prompt, options):
        if prompt['context']['reaction_source_id'] == 'choice:needle.reaction_teleport':
            # The hop lands where the pursuer still sees the hostile: the printed
            # trigger needs a visible hostile, and the pursuer must be able to close.
            ids = [option['id'] for option in options]
            assert 'cell:5,6' in ids, f"the open row must be a legal landing: {ids}"
            return 'cell:5,6'
        return ((prompt.get('choice') or {}).get('preferred') or [options[0]['id']])[0]

    engine, prompts = action(tmp_path, mid, 'Trigger attack', target=FOE, pick=pick)
    teleports = [e for e in engine.events if e.event_type == 'MOVEMENT_COMMITTED'
                 and e.actor_id == FOE and e.payload.get('teleport')]
    assert teleports, "the reaction's teleport must land and publish its receipt"
    hostile = engine.state.actors[FOE]
    assert (hostile.position.x, hostile.position.y) == (5, 6)
    assert can_see(engine, engine.state.actors[OWNER], hostile), "the landing must be visible to the pursuer"
    assert len(chase_events(engine)) == 1, "the qualifying teleport must trigger the chase"
    assert teleports[-1].sequence < chase_events(engine)[0].sequence
    assert any(p['context']['reaction_source_id'] == 'choice:needle.reaction_teleport' for p in prompts)


def test_declining_threshold_does_not_reoffer_each_later_segment(tmp_path):
    combat, table, mid = fight(tmp_path)
    turn(table, mid, FOE)
    move(tmp_path, mid, 7)
    engine, prompts = move(tmp_path, mid, 8, decline=True)
    assert prompts and not chase_events(engine)
    engine, prompts = move(tmp_path, mid, 8, y=5)
    assert not prompts and not chase_events(engine)
    assert engine.state.actors[OWNER].reaction_available


def test_automatic_owner_uses_same_native_chase_without_manual_question(tmp_path):
    combat, table, mid = fight(tmp_path)
    turn(table, mid, FOE)
    combat.set_controller_mode(mid, actor_id=OWNER, controller_mode='LOCAL_AUTO')
    engine, prompts = move(tmp_path, mid, 8)
    assert not prompts and len(chase_events(engine)) == 1
    assert engine.state.actors[OWNER].position.x > 2


@pytest.mark.parametrize('destination,qualifies', [(14, True), (15, False)])
def test_sixty_foot_trigger_boundary_uses_completed_position(tmp_path, destination, qualifies):
    combat, table, mid = fight(tmp_path, foe_x=destination-2, row=2)
    turn(table, mid, FOE)
    engine, _ = move(tmp_path, mid, destination, y=2)
    assert bool(chase_events(engine)) is qualifies


def test_chase_avoids_every_creatures_opportunity_attacks(tmp_path):
    combat, table, mid = fight(tmp_path, ally_team='team:opponents')
    turn(table, mid, FOE)
    engine, _ = move(tmp_path, mid, 8)
    assert len(chase_events(engine)) == 1
    assert engine.state.actors[ALLY].reaction_available
    assert not any(e.event_type == 'ATTACK_ROLLED' and e.actor_id == ALLY for e in engine.events)


def test_closer_destination_outside_unarmed_reach_grants_no_strike(tmp_path):
    combat, table, mid = fight(tmp_path)
    turn(table, mid, FOE)
    def pick(prompt, options):
        return (at(options, 3, 6) if prompt['context']['reaction_source_id'] == 'choice:needle.pursuit_without_horizon'
                else ((prompt.get('choice') or {}).get('preferred') or [options[0]['id']])[0])
    engine, _ = move(tmp_path, mid, 8, pick=pick)
    assert len(chase_events(engine)) == 1
    assert engine.state.actors[OWNER].position.x == 3
    assert not any(e.event_type == 'ATTACK_ROLLED' and e.actor_id == OWNER for e in engine.events)


def test_blocked_destination_is_not_offered_and_native_route_goes_around_it(tmp_path):
    combat, table, mid = fight(tmp_path, blocked=[(3, 7)])
    turn(table, mid, FOE)
    def pick(prompt, options):
        if prompt['context']['reaction_source_id'] == 'choice:needle.pursuit_without_horizon':
            with pytest.raises(AssertionError):
                at(options, 3, 7)
            return at(options, 4, 7)
        return ((prompt.get('choice') or {}).get('preferred') or [options[0]['id']])[0]
    engine, _ = move(tmp_path, mid, 8, pick=pick)
    receipt = next(e for e in engine.events if e.event_type == 'MOVEMENT_COMMITTED' and e.source_definition_id == PURSUIT)
    assert all((p['x'], p['y']) != (3, 7) for p in receipt.payload['path'])
    assert (engine.state.actors[OWNER].position.x, engine.state.actors[OWNER].position.y) == (4, 7)


@pytest.mark.parametrize('control', ['blinded', 'poor', 'immobile'])
def test_visibility_resources_and_failed_closer_movement(tmp_path, control):
    """Each control must be a real condition of the fight, not an inert fixture."""
    def prepare(bundles):
        if control == 'poor':
            effect = {'type': 'spend_resource', 'resource_id': 'resource:core.stamina', 'flat': 99, 'applies_to': 'self'}
        elif control == 'blinded':
            # A counted duration: the condition must still hold on the hostile's turn.
            effect = {'type': 'condition', 'condition': 'blinded', 'applies_to': 'self',
                      'duration': {'kind': 'rounds', 'amount': 1}}
        else:
            # Restrained forbids movement outright; a Speed of zero is not a fixture
            # the compiler can express (combat/factory_compiler.py reads walking_ft or 30).
            effect = {'type': 'condition', 'condition': 'restrained', 'applies_to': 'self',
                      'duration': {'kind': 'rounds', 'amount': 1}}
        add_action(bundles[0], 'Prepare control', [effect], target='SELF')
    combat, table, mid = fight(tmp_path, prepare=prepare)
    action(tmp_path, mid, 'Prepare control')
    turn(table, mid, FOE)
    before = cold(tmp_path, mid)[2].engine.state.actors[OWNER]
    engine, _ = move(tmp_path, mid, 8)
    owner = engine.state.actors[OWNER]
    if control == 'immobile':
        assert engine._effective_speed(before) == 0, "the fixture must forbid movement outright"
        assert len(chase_events(engine)) == 1
        assert owner.resources['resource:core.stamina'] == before.resources['resource:core.stamina'] - 2
        assert owner.position == before.position
        assert not any(e.event_type == 'ATTACK_ROLLED' and e.actor_id == OWNER for e in engine.events)
    else:
        assert not chase_events(engine)
        assert owner.resources['resource:core.stamina'] == before.resources['resource:core.stamina']
        if control == 'blinded':
            assert not can_see(engine, owner, engine.state.actors[FOE]), "a blinded pursuer cannot see the hostile"


@pytest.mark.parametrize('teleport', [False, True])
def test_imposed_displacement_never_triggers(tmp_path, teleport):
    def prepare(bundles):
        effect = ({'type': 'teleport', 'applies_to': 'target', 'distance_ft': 10, 'unwilling': True,
                   'forced': True, 'choose_subject_destination': True} if teleport else
                  {'type': 'forced_movement', 'applies_to': 'target', 'distance_ft': 10, 'direction': 'away'})
        add_action(bundles[0], 'Impose displacement', [effect])
    combat, table, mid = fight(tmp_path, prepare=prepare)
    engine, _ = action(tmp_path, mid, 'Impose displacement', target=FOE)
    assert not chase_events(engine)
    assert any(e.event_type == 'MOVEMENT_COMMITTED' and e.actor_id == FOE and e.payload.get('forced')
               for e in engine.events)


def test_off_turn_free_tread_3d_chase_and_expiry(tmp_path):
    features = [PURSUIT, PREFIX + 'tread_the_empty_sky', PREFIX + 'thousand_mile_legs']
    combat, table, mid = fight(tmp_path, features=features)
    # Actual high jump, normal paid Tread, then the hostile's turn while suspended.
    engine, _ = move(tmp_path, mid, 4, z=1)
    assert engine.state.actors[OWNER].position.z == 1
    turn(table, mid, FOE)
    before = cold(tmp_path, mid)[2].engine.state.actors[OWNER].resources['resource:core.stamina']
    def pick(prompt, options):
        if prompt['context']['reaction_source_id'] == 'choice:needle.pursuit_without_horizon':
            return at(options, 7, 6, 1)
        return ((prompt.get('choice') or {}).get('preferred') or [options[0]['id']])[0]
    engine, prompts = move(tmp_path, mid, 8, pick=pick, pending=True)
    owner = engine.state.actors[OWNER]
    assert owner.position.z == 1 and owner.position.x == 7
    assert owner.resources['resource:core.stamina'] == before - 2
    assert any(p['context']['reaction_source_id'] == 'choice:needle.pursuit_tread' for p in prompts)
    assert any(c.condition_id == TREAD_HOLD for c in owner.conditions.values())
    # Decline renewal during the next owner turn, then its deadline settles falling.
    for _ in range(8):
        combat, table, loaded = cold(tmp_path, mid)
        if loaded.engine.state.current_actor_id == OWNER:
            break
        commit(tmp_path, mid, table.state(mid)['menu']['end_turn'], pick=lambda p, opts: None)
    combat, table, _ = cold(tmp_path, mid)
    engine, _ = commit(tmp_path, mid, table.state(mid)['menu']['end_turn'], pick=lambda p, opts: None)
    assert engine.state.actors[OWNER].position.z == 0
    assert not any(c.condition_id == TREAD_HOLD for c in engine.state.actors[OWNER].conditions.values())


def test_pursuit_never_offers_a_non_closer_jump_even_with_free_tread(tmp_path):
    features = [PURSUIT, PREFIX + 'tread_the_empty_sky', PREFIX + 'thousand_mile_legs']
    _, table, mid = fight(tmp_path, features=features)
    turn(table, mid, FOE)

    def answer(prompt, options):
        return ((prompt.get('choice') or {}).get('preferred') or [options[0]['id']])[0]

    def pick(prompt, options):
        if prompt['context']['reaction_source_id'] == 'choice:needle.pursuit_without_horizon':
            # The destination squares must survive the pending pause: another
            # service reloads the saved prompt from disk and shows the same squares.
            _, reloaded, _ = cold(tmp_path, mid)
            saved = reloaded._pending_action(mid, reloaded.state(mid)['menu'])
            assert saved, "the chase destination pause must be durable"
            assert saved['reaction']['choice']['options'] == prompt['choice']['options']
            board = prompt['choice']['space_map']
            assert next(t for t in board['tokens'] if t['id'] == FOE)['position'] == {'x': 8, 'y': 6}
            assert saved['reaction']['choice']['space_map'] == board
        return answer(prompt, options)

    before_move = cold(tmp_path, mid)[2].engine
    offered_owner = before_move.state.actors[OWNER]
    from combat.ext.sky_treading import _pursuit_gap
    from combat.ext.granted_movement import choices

    engine, prompts = move(tmp_path, mid, 8, pick=pick, pending=True)
    offered = next(p for p in prompts
                   if p['context']['reaction_source_id'] == 'choice:needle.pursuit_without_horizon')
    options = offered['choice']['options']
    assert options
    # Every offered route states where it ends, both as a square and on the map.
    assert all(option.get('cell') for option in options), [option for option in options if not option.get('cell')]
    assert offered['choice']['map_pick']['cells'] == [option['cell'] for option in options]
    assert offered['choice']['space_map']['chooser_id'] == OWNER
    owner, hostile = engine.state.actors[OWNER], engine.state.actors[FOE]
    # The trigger is measured from the pursuer's square when the hostile finished moving.
    start_gap = _pursuit_gap(engine, owner, hostile, type(offered_owner.position)(x=2, y=6))
    assert all(_pursuit_gap(engine, owner, hostile, type(offered_owner.position)(
        x=option['cell']['x'], y=option['cell']['y'], z=option['cell'].get('z', 0))) < start_gap
               for option in options)

    candidates = choices(before_move, offered_owner, int(before_move._effective_speed(offered_owner)))
    jump_candidates = [candidate for candidate in candidates
                       if candidate.metadata.get('movement_mode') == 'jump']
    assert jump_candidates, "fixture must offer a native jump candidate"
    non_closing_jump_cells = {
        (candidate.destination.x, candidate.destination.y, candidate.destination.z)
        for candidate in jump_candidates
        if _pursuit_gap(before_move, offered_owner, hostile,
                        candidate.destination) >= _pursuit_gap(
                            before_move, offered_owner, hostile, offered_owner.position)
    }
    assert non_closing_jump_cells, "fixture must include a non-closing jump leg"
    assert not any((option['cell']['x'], option['cell']['y'], option['cell'].get('z', 0))
                   in non_closing_jump_cells for option in options)
    assert len(chase_events(engine)) == 1


@pytest.mark.parametrize('continue_flight', [False, True])
def test_off_turn_native_jump_retains_free_tread_permission(tmp_path, continue_flight):
    combat, table, mid = fight(tmp_path, features=[PURSUIT, PREFIX + 'tread_the_empty_sky',
                                                 PREFIX + 'thousand_mile_legs'])
    turn(table, mid, FOE)
    before = cold(tmp_path, mid)[2].engine.state.actors[OWNER].resources['resource:core.stamina']
    def pick(prompt, options):
        if prompt['context']['reaction_source_id'] == 'choice:needle.pursuit_without_horizon':
            return at(options, 4, 6, 1, jump=True)
        if prompt['context']['reaction_source_id'] == 'choice:needle.pursuit_continue':
            board = prompt['choice']['space_map']
            assert board['origin'] == {'x': 4, 'y': 6}
            assert next(t for t in board['tokens'] if t['id'] == OWNER)['position'] == {'x': 4, 'y': 6}
            _, reloaded, _ = cold(tmp_path, mid)
            saved = reloaded._pending_action(mid, reloaded.state(mid)['menu'])
            assert saved['reaction']['choice']['space_map'] == board
            return at(options, 7, 6, 1) if continue_flight else None
        return ((prompt.get('choice') or {}).get('preferred') or [options[0]['id']])[0]
    engine, prompts = move(tmp_path, mid, 8, pick=pick, pending=True)
    owner = engine.state.actors[OWNER]
    assert (owner.position.x, owner.position.y, owner.position.z) == (7 if continue_flight else 4, 6, 1)
    assert owner.resources['resource:core.stamina'] == before - 2
    assert any(p['context']['reaction_source_id'] == 'choice:needle.pursuit_tread' for p in prompts)
    assert any(e.event_type == 'MOVEMENT_COMMITTED' and e.source_definition_id == PURSUIT
               and e.payload.get('movement_mode') == 'jump' for e in engine.events)
    moves = [e for e in engine.events if e.event_type == 'MOVEMENT_COMMITTED' and e.source_definition_id == PURSUIT]
    assert sum(int(e.payload['granted_cost_ft']) for e in moves) <= engine._effective_speed(owner)
    strikes = [e for e in engine.events if e.event_type == 'ATTACK_ROLLED' and e.actor_id == OWNER]
    assert len(strikes) == int(continue_flight)
    if strikes:
        assert moves[-1].sequence < strikes[0].sequence


HEAVEN = 'tianxia.tradition.spirit.compass_breaking_hand.feature.heaven_has_no_fixed_north'
CHOSEN = 'condition:typed.compass_chosen_bearing'


def test_chosen_bearing_award_gained_during_the_chase_survives_commit_and_reload(tmp_path):
    """Movement gained while the chase resolves belongs to the ordinary pool (F13 finding 1)."""
    from tests.cw2_service_support import seal
    from tests.worker2_support import settle

    def prepare(bundles):
        add_action(bundles[0], 'Trigger attack',
                   [{'type': 'attack', 'attack_kind': 'ranged_cultivation', 'count': 1, 'on_hit': []}],
                   typed={'numbers': {'cl': 14, 'pb': 5, 'attack_bonus': 100, 'save_dc': 16}})
        # The Compass-Breaking Hand ally pays Resonance for its Compass Domain.
        bundles[1]['actor_template']['resources'].append(
            {'resource_id': 'resource:core.resonance', 'initial': 60, 'maximum': 60})
        seal(bundles[1])

    combat, table, mid = fight(tmp_path, prepare=prepare,
                               foe_talents=['tianxia.talent.space.blink_guard'],
                               ally_features=[HEAVEN])
    # The ally raises its Compass Domain on its own turn.
    turn(table, mid, ALLY)
    action(tmp_path, mid, 'Heaven Has No Fixed North')
    # The owner starts its turn inside that Domain and declares a Depart Chosen Bearing.
    for _ in range(8):
        combat, table, loaded = cold(tmp_path, mid)
        if loaded.engine.state.current_actor_id == OWNER:
            break
        settle(table, mid, table.state(mid)['menu']['end_turn'],
               picks={'choice:needle.compass.chosen': 'depart'})
    else:
        raise AssertionError("the owner's turn did not start")
    start = cold(tmp_path, mid)[2].engine.state.actors[OWNER]
    [chosen] = [condition for condition in start.conditions.values() if condition.condition_id == CHOSEN]
    assert chosen.data['kind'] == 'depart'
    ordinary = start.movement_remaining_ft
    start_x, start_y = start.position.x, start.position.y

    def pick(prompt, options):
        if prompt['context']['reaction_source_id'] == 'choice:needle.reaction_teleport':
            # The hop lands where the pursuer still sees the hostile: the printed
            # trigger needs a visible hostile, and the chase must still close.
            ids = [option['id'] for option in options]
            assert 'cell:5,6' in ids, f"the open row must be a legal landing: {ids}"
            return 'cell:5,6'
        if prompt['context']['reaction_source_id'] == 'choice:needle.pursuit_without_horizon':
            # Chase as far as the grant allows: the Depart Bearing needs 10 feet.
            return max(options, key=lambda option: ((option['cell']['x'] - start_x) ** 2
                                                    + (option['cell']['y'] - start_y) ** 2))['id']
        return ((prompt.get('choice') or {}).get('preferred') or [options[0]['id']])[0]

    # The hostile answers the owner's attack with its own reaction teleport, which triggers the chase.
    engine, _ = action(tmp_path, mid, 'Trigger attack', target=FOE, pick=pick, pending=True)
    moves = [e for e in engine.events
             if e.event_type == 'MOVEMENT_COMMITTED' and e.source_definition_id == PURSUIT]
    assert moves, "the hostile's reaction teleport must trigger the chase"
    assert len(moves[-1].payload['path']) >= 3, "the chase must move at least 10 feet"
    owner = engine.state.actors[OWNER]
    assert (owner.position.x, owner.position.y) != (start_x, start_y)
    awards = [e for e in engine.events if e.event_type == 'MOVEMENT_GRANTED'
              and e.actor_id == OWNER and e.payload.get('distance_ft') == 10]
    assert awards, "completing the Depart Chosen Bearing must award 10 feet"
    assert any(condition.condition_id == CHOSEN and (condition.data or {}).get('done')
               for condition in owner.conditions.values())
    # The award is ordinary movement; the discarded grant never overwrites it.
    assert owner.movement_remaining_ft == ordinary + 10
    reloaded = cold(tmp_path, mid)[2]
    assert reloaded.verify()['status'] == 'PASS'
    assert reloaded.mechanical.replay()['status'] == 'PASS'
    assert reloaded.engine.state.actors[OWNER].movement_remaining_ft == ordinary + 10
