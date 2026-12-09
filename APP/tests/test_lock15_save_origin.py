"""Spatial save seams are explicit, scoped, read-only and event-attributable.

Every leg runs on shipped code: fixture bundles add only their own scenario rows (a free shot,
a named three-quarters wall and a DEX save), and the table drive goes through the real menu,
the real service and a cold reload. The one seam these tests reach is the surviving native
save-bonus provider, which is read-only here: it is watched (or paused) to observe the d20
context exactly where the engine publishes it. No hook table and no stripped test module is
imported; the cover rule itself is the engine's own.
"""
import pytest
from combat import typed_executor as te
from combat.canonical import canonical_sha256
from combat.control_flow import ControllerPause
from combat.ext import save_bonus_status
from combat.footprints import ActorFootprintDefinition
from combat.gate2_runtime_models import Position
from combat.gate5_service import CombatService
from combat.save_context import spatial_context
from tests import lock8_support as S
from tests.fixture_actions import free_setup_action
from tests.h1_support import ROOT
from tests.r1i_service_support import FOE, OWNER, SECOND, candidate, fixture, place

SHOT, SHOT_LABEL = 'test:cover-shot', 'Practice shot'
WALL, WALL_LABEL = 'test:spatial_wall', 'Practice dune'
SAVE, SAVE_LABEL = 'test:spatial_save', 'Practice saving throw'


def scenario(bundles):
    """Add only fixture-owned rows: a free shot, a named cover wall and a spatial DEX save."""
    owner = next(b for b in bundles if b['actor_id'] == OWNER)
    shot = {'source_definition_id': SHOT, 'display_name': SHOT_LABEL, 'owner_id': OWNER, 'economy': 'NONE',
            'resolution_kind': 'ATTACK', 'target_kind': 'HOSTILE_ENTITY', 'costs': [], 'range_ft': 60,
            'attack_bonus': 100, 'parameters': {'attack_kind': 'weapon'}}
    wall = free_setup_action(OWNER, WALL, WALL_LABEL, [{'type': 'zone', 'name': WALL_LABEL}],
                             target_kind='CELL', range_ft=60)
    wall['parameters']['any_cell'] = True
    wall['parameters']['typed']['zone_spec'] = {'name': WALL_LABEL, 'shape': 'sphere', 'size_ft': 0,
        'wall': {'length_ft': 5, 'thick_ft': 5, 'cover': 'three_quarters'},
        'duration': {'kind': 'rounds', 'rounds': 10}}
    save = free_setup_action(OWNER, SAVE, SAVE_LABEL,
        [{'type': 'save', 'ability': 'DEX',
          'on_fail': [{'type': 'damage', 'flat': 1, 'damage_types': ['force']}], 'on_success': []}],
        target_kind='HOSTILE_ENTITY', range_ft=60)
    save['parameters']['typed']['numbers'] = {'save_dc': 16, 'cl': 15, 'pb': 4}
    for row in (shot, wall, save):
        owner['action_catalog'].append(row)
        owner['actor_template']['action_ids'].append(row['source_definition_id'])
    owner.pop('bundle_sha256', None)
    owner['bundle_sha256'] = canonical_sha256(owner)


def watch(monkeypatch, reply=None):
    """Record the d20 context at the engine's own save-bonus provider; it proposes nothing extra."""
    seen = []

    def native(engine, subject, ability, dc, source_id, intent):
        seen.append(engine.d20_context())
        return reply(engine, ability) if reply else None
    monkeypatch.setattr(save_bonus_status, 'native_save_bonus', native)
    return seen


def saved(engine, actor_id):
    return [event for event in engine.events
            if event.event_type == 'SAVE_ROLLED' and event.actor_id == actor_id]


def test_actual_native_attack_uses_shared_effect_cover_table_reload(tmp_path):
    combat, table, mid, send, commit = fixture(tmp_path, [], wide=True, seed='L15-COVER',
        bundle_transform=scenario,
        positions={OWNER: {'x': 3, 'y': 4}, FOE: {'x': 8, 'y': 4}, SECOND: {'x': 3, 'y': 9}})
    assert place(table, mid, WALL_LABEL, {'x': 5, 'y': 4})['status'] == 'COMMITTED'
    engine = combat._load_session(mid).engine
    actor, target = engine.state.actors[OWNER], engine.state.actors[FOE]
    before = engine.state.model_dump(mode='json')
    explicit = engine.cover_from(engine._actor_volume(actor), OWNER, target, purpose='attack')
    assert explicit['bonus'] == 5, explicit          # the wall's own printed three-quarters cover
    assert engine.state.model_dump(mode='json') == before
    assert commit(candidate(table, mid, SHOT_LABEL, FOE))['status'] == 'COMMITTED'
    fresh = CombatService(ROOT, tmp_path)._load_session(mid)
    roll = next(event for event in fresh.engine.events
                if event.event_type == 'ATTACK_ROLLED' and event.source_definition_id == SHOT)
    assert roll.payload['cover_bonus'] == explicit['bonus']
    assert roll.payload['target_ac'] == target.armor_class + explicit['bonus']
    assert fresh.verify()['status'] == fresh.mechanical.replay()['status'] == 'PASS'


def test_actual_large_target_exposes_nonanchor_volume():
    e = S.fight(S.bundle('SAND_BASE_SCOURING_HAND'), foe_at=(7, 6))
    target = e.state.actors[S.FOE]
    e.actor_footprints[S.FOE] = ActorFootprintDefinition.rectangle(2, 2, footprint_id='test:large-target',
                                                                 source_definition_id='test:large-target')
    e.grid.blocked.clear()
    e.grid.opaque.clear()
    e.grid.blocked.add((7, 6))
    before = e.state.model_dump(mode='json'), len(e.events), e.roller.counter
    assert e.cover_from([(5, 6)], S.ME, target, target_cells=[(7, 6)])['blocked']
    assert not e.cover_from([(5, 6)], S.ME, target)['blocked']
    assert (e.state.model_dump(mode='json'), len(e.events), e.roller.counter) == before


@pytest.mark.parametrize('shape,expected', [('line', (3, 6)), ('cone', (3, 6)), ('sphere', (8, 6)),
                                            ('cube', (8, 6)), ('cylinder', (8, 6))])
def test_typed_origin_is_vertex_or_area_center(monkeypatch, shape, expected):
    e = S.fight(S.bundle('SAND_BASE_SCOURING_HAND'))
    a = e.state.actors[S.ME]
    t = e.state.actors[S.FOE]
    action = e.action_catalog[S.action_id(e, S.ME, 'Scouring Hand')]
    ctx = te.Context(e, a, action, None, {'area': {'shape': shape, 'size_ft': 20}, 'numbers': {'save_dc': 10}},
                     [t], t, {'_checkpoint_aim': Position(x=8, y=6)})
    seen = watch(monkeypatch)
    te.block_save(ctx, {'type': 'save', 'ability': 'dex', 'on_fail': [], 'on_success': []})
    assert seen and (seen[0]['effect_origin']['x'], seen[0]['effect_origin']['y']) == expected
    assert seen[0]['effect_origin_kind'] == 'point' and seen[0]['area']['shape'] == shape
    assert e.d20_context() is None


def test_secondary_origin_and_unknown_native_nested_scope(monkeypatch):
    e = S.fight(S.bundle('SAND_BASE_SCOURING_HAND'))
    t = e.state.actors[S.FOE]
    ctx = S.ctx_of(e, S.ME, S.FOE, S.action_id(e, S.ME, 'Scouring Hand'))
    ctx.save_geometry = {'origin_ids': [S.FOE], 'range_ft': 10}
    data = spatial_context(ctx)
    assert data['effect_origin'] == t.position.model_dump(mode='json') and data['effect_origin_kind'] == 'actor'
    assert data['area'] is None
    ctx.save_geometry = {'origin_ids': ['missing'], 'range_ft': 10}
    assert spatial_context(ctx)['effect_origin_kind'] == 'unknown'

    def nested(engine, ability):
        if ability == 'DEX':
            outer = engine.d20_context()
            outer['effect_origin']['x'] = 99
            assert engine.d20_context()['effect_origin']['x'] != 99
            engine._roll_save(t, 'CON', 10, 'system:combat.concentration')
            assert engine.d20_context()['effect_origin_kind'] == 'point'
            raise ControllerPause('test save')
        assert engine.d20_context()['effect_origin_kind'] == 'unknown'
        assert engine.d20_context()['effect_origin'] is None
        return None
    watch(monkeypatch, nested)
    with pytest.raises(ControllerPause):
        with e._transaction('test:save', 'test:save', S.FOE):
            e._roll_save(t, 'DEX', 10, 'test:save', roll_context={
                'effect_origin_kind': 'point', 'effect_origin': {'x': 1, 'y': 1}})
    assert e.d20_context() is None


def test_cover_query_points_bodies_large_footprints_and_physical_blockage(monkeypatch):
    e = S.fight(S.bundle('SAND_BASE_SCOURING_HAND'), foe_at=(7, 6),
                ally=S.bundle('SAND_BASE_SCOURING_HAND', actor_id=S.ALLY), ally_at=(5, 6))
    t = e.state.actors[S.FOE]
    before = e.state.model_dump(mode='json'), list(e.events), e.roller.counter
    assert e.cover_from([(3, 6)], S.ME, t) == {'bonus': 2, 'blocked': False}
    assert e.cover_from([(6, 6)], S.ME, t) == {'bonus': 0, 'blocked': False}
    e.grid.cover.add((6, 6))
    e._cover_three_quarters = {(6, 6)}
    assert e.cover_from([(5, 6)], S.ME, t)['bonus'] == 5
    e.grid.opaque.add((6, 6))
    assert e.cover_from([(5, 6)], S.ME, t) == {'bonus': 5, 'blocked': False}
    e.grid.blocked.add((6, 6))
    assert e.cover_from([(5, 6)], S.ME, t)['blocked']
    e.grid.blocked.clear()
    e.grid.opaque.clear()
    assert not e.cover_from([(5, 6)], S.ME, t, target_cells=[(7, 6), (7, 7)])['blocked']
    footprint = ActorFootprintDefinition.rectangle(2, 2, footprint_id='test:large',
                                                   source_definition_id='test:large')
    old = e._footprint
    monkeypatch.setattr(e, '_footprint',
                        lambda who: footprint if getattr(who, 'entity_id', who) == S.ME else old(who))
    assert e.cover_from([(5, 6)], S.ME, t)['bonus'] == 5  # explicit point unaffected by source size
    assert (e.state.model_dump(mode='json'), e.events, e.roller.counter) == before


def test_cover_reduces_only_a_spatial_dexterity_save():
    e = S.fight(S.bundle('SAND_BASE_SCOURING_HAND'), foe_at=(7, 6))
    target = e.state.actors[S.FOE]
    e.grid.cover.add((6, 6))
    e._cover_three_quarters = {(6, 6)}
    rolled = len(saved(e, S.FOE))
    origin = {'effect_origin_kind': 'point', 'effect_origin': {'x': 5, 'y': 6, 'z': 0},
              'effect_origin_cells': [[5, 6, 0]], 'source_actor_id': S.ME}
    e._roll_save(target, 'DEX', 10, 'test:save', roll_context=origin)
    e._roll_save(target, 'CON', 10, 'test:save', roll_context=origin)
    e._roll_save(target, 'DEX', 10, 'test:save',
                 roll_context={'effect_origin_cells': [[5, 6, 0]], 'source_actor_id': S.ME})
    assert e.d20_context() is None
    dex, con, unknown = saved(e, S.FOE)[rolled:]
    assert dex.payload['modifier'] == target.saving_throws['DEX'] + 5
    assert dex.payload['save_bonus_contributions'] == {'cover': 5}
    assert con.payload['modifier'] == target.saving_throws['CON']
    assert 'save_bonus_contributions' not in con.payload     # cover is a Dexterity-save rule only
    assert unknown.payload['modifier'] == target.saving_throws['DEX']
    assert 'save_bonus_contributions' not in unknown.payload  # an unknown origin grants none


@pytest.mark.parametrize('cover', [0, 2, 5])
def test_spatial_save_cover_is_applied_once_and_survives_table_reload(tmp_path, cover):
    terrain = [{'type': 'SIMPLE_COVER', 'cells': [[5, 4]]}] if cover == 2 else []
    combat, table, mid, send, commit = fixture(tmp_path, [], wide=True, seed='L15-SAVE',
        bundle_transform=scenario, map_terrain=terrain,
        positions={OWNER: {'x': 3, 'y': 4}, FOE: {'x': 8, 'y': 4}, SECOND: {'x': 3, 'y': 9}})
    if cover == 5:
        assert place(table, mid, WALL_LABEL, {'x': 5, 'y': 4})['status'] == 'COMMITTED'
    engine = combat._load_session(mid).engine
    assert engine.cover_from([(3, 4)], OWNER, engine.state.actors[FOE])['bonus'] == cover
    assert commit(candidate(table, mid, SAVE_LABEL, FOE))['status'] == 'COMMITTED'
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    event = saved(loaded.engine, FOE)[-1]
    if cover:
        assert event.payload['save_bonus_contributions'] == {'cover': cover}
    else:
        assert 'save_bonus_contributions' not in event.payload
    assert event.payload['modifier'] == loaded.engine.state.actors[FOE].saving_throws['DEX'] + cover
    assert loaded.verify()['status'] == loaded.mechanical.replay()['status'] == 'PASS'
