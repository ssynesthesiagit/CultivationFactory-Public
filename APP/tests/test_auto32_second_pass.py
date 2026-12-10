"""Scoped Night resistance and permanent Darkness use real table snapshots."""
import pytest

from combat.flight import profile
from combat.typed_executor import active
from combat.gate5_service import CombatService
from tests.cw2_service_support import add_action, seal
from tests.worker2_support import OWNER, FOE, ROOT, fixture, candidate, settle, reload, turn, act

NIGHT = 'TAL_DARK_ONE_WITH_THE_NIGHT'


@pytest.mark.parametrize('case,mundane,kind,expected', [
    ('owned', True, 'bludgeoning', 4), ('owned', False, 'slashing', 8),
    ('owned', None, 'piercing', 8), ('owned', True, 'radiant', 8),
    ('unowned', True, 'bludgeoning', 8), ('legacy', False, 'piercing', 4),
    ('expired', True, 'bludgeoning', 8)])
def test_night_resistance_matches_nonmagical_physical_packets(tmp_path, case, mundane, kind, expected):
    def prepare(bundles):
        for bundle, initiative in zip(bundles, [100, -100, 0]):
            bundle['actor_template']['initiative_bonus'] = initiative
            bundle['actor_template']['maximum_hp'] = 300
            seal(bundle)
        add_action(bundles[2], 'Deal packet', [{'type': 'damage', 'flat': 8,
            'damage_types': [kind], 'applies_to': 'target'}],
            typed={} if mundane is None else {'mundane': mundane})
        add_action(bundles[2], 'Break concentration', [{'type': 'condition', 'condition': 'incapacitated',
            'applies_to': 'target', 'expires_on': 'END_OF_HOLDER_NEXT_TURN'}])
        if case == 'legacy':
            for action in bundles[0]['action_catalog']:
                typed = action.get('parameters', {}).get('typed', {})
                if typed.get('source') == NIGHT:
                    state = next(e for e in typed['effects'] if e['type'] == 'state')
                    state.pop('nonmagical_resistance', None)
                    typed['effects'] = [{'type': 'resistance', 'applies_to': 'self',
                        'damage_types': ['bludgeoning', 'piercing', 'slashing'],
                        'duration': 'concentration'}, state]
            seal(bundles[0])
    combat, table, mid = fixture(tmp_path, [] if case == 'unowned' else [NIGHT], bundle_transform=prepare)
    if case != 'unowned':
        settle(table, mid, candidate(combat, mid, 'One With The Night').candidate_id)
        reload(tmp_path, mid)
    turn(table, mid, FOE)
    if case == 'expired':
        settle(table, mid, candidate(combat, mid, 'Break concentration', target=OWNER).candidate_id)
        assert not any(c.condition_id.endswith('state.one_with_the_night')
                       for c in reload(tmp_path, mid).state.actors[OWNER].conditions.values())
    settle(table, mid, candidate(combat, mid, 'Deal packet', target=OWNER).candidate_id)
    engine = reload(tmp_path, mid)
    damage = next(e for e in reversed(engine.events) if e.event_type == 'DAMAGE_COMMITTED')
    assert damage.target_ids == (OWNER,)
    assert damage.payload['hp_damage'] == expected


@pytest.mark.parametrize('eternal', [True, False])
def test_eternal_darkness_native_stationary_clock_and_payment_reload(tmp_path, eternal):
    def prepare(bundles):
        for bundle, initiative in zip(bundles, [100, -100, 0]):
            bundle['actor_template']['initiative_bonus'] = initiative
            seal(bundle)
        add_action(bundles[0], 'Suppress magical area', [{'type': 'suppress_area',
            'magical_only': True, 'until': 'start_of_your_next_turn'}], target='CELL')
        bundles[0]['action_catalog'][-1]['parameters']['any_cell'] = True
        seal(bundles[0])
    talents = ['TAL_DARK_ROLLING_BLACKOUT', 'TAL_DARK_CLINGING_DARKNESS']
    if eternal:
        talents.append('TAL_DARK_ETERNAL_DARKNESS')
    combat, table, mid = fixture(tmp_path, talents, bundle_transform=prepare)
    if eternal:
        settle(table, mid, candidate(combat, mid, 'Augment Darkness: Eternal Darkness').candidate_id)
    settle(table, mid, candidate(combat, mid, 'Darkness' + (' + Eternal Darkness' if eternal else ''), at=(3, 6)).candidate_id)
    engine = reload(tmp_path, mid)
    zone = next(z for z in engine.state.zones.values() if z.active)
    assert zone.duration_rounds == (None if eternal else 10)
    assert zone.concentration_link != eternal
    assert bool(engine.state.actors[OWNER].concentration) != eternal
    assert engine.state.actors[OWNER].resources['resource:core.qi'] == (98 if eternal else 100)
    if eternal:
        assert zone.trigger_profile['source_profile']['mundane'] == 0
    if eternal:
        settle(table, mid, candidate(combat, mid, 'Suppress magical area', at=(3, 6)).candidate_id)
        zone = next(z for z in reload(tmp_path, mid).state.zones.values() if z.active)
        assert zone.trigger_profile.get('suppressed')
        assert not zone.affected_cells


@pytest.mark.parametrize('owned', [True, False])
def test_night_flight_table_commit_reload_and_concentration_binding(tmp_path, owned):
    combat, table, mid = fixture(tmp_path, [NIGHT] if owned else [], seed='AUTO32', owner_speed=45)
    if owned:
        cast = candidate(combat, mid, 'One With The Night')
        assert act(table, mid, cast.candidate_id)['status'] == 'COMMITTED'
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    actor = loaded.engine.state.actors[OWNER]
    assert loaded.engine._effective_speed(actor) == 45
    assert profile(loaded.engine, actor).speed_ft == (30 if owned else 0)
    assert profile(loaded.engine, actor).hover == owned
    if owned:
        state = active(loaded.engine, actor, 'one_with_the_night')
        assert state.expires_on == 'CONCENTRATION_END'
        assert actor.concentration.source_definition_id == state.source_definition_id
        start = actor.position
        move = next(c for c in loaded.engine.legal_candidates() if c.destination and c.destination.z == 1
                    and (c.destination.x, c.destination.y) == (start.x, start.y))
        assert act(table, mid, move.candidate_id)['status'] == 'COMMITTED'
        loaded = CombatService(ROOT, tmp_path)._load_session(mid)
        actor = loaded.engine.state.actors[OWNER]
        assert actor.position.z == 1
        assert profile(loaded.engine, actor).hover
        # Supplementary pure-query check on a detached copy: a stale state in
        # an older save must never grant flight after Concentration has ended.
        detached = actor.model_copy(deep=True)
        detached.concentration = None
        assert profile(loaded.engine, detached).speed_ft == 0
    assert loaded.mechanical.replay()['status'] == 'PASS'


