"""One clicked candidate is validated without building the whole menu (SINGLEINTENT1).

For every row of the full legal menu at several decision points, the single
click check (CombatService._candidate_for_click) accepts the same row. Rows
the menu does not hold -- a stowed-weapon grip refusal, a made-up id, a stale
state version -- are refused with the table's existing error codes.
Synthetic fixtures only; no live model or socket.
"""
import socket
from types import SimpleNamespace

import pytest

from combat import menu_rank
from combat.tabletop import TabletopError
from tests.worker2_support import OWNER, fixture


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(menu_rank, '_CLIENT', SimpleNamespace(
        embed=lambda texts: [[1.0, 0.0] for _ in texts], prefetch=lambda *a, **kw: None))

    def denied(*a, **kw):
        raise AssertionError('No live model or socket in single-intent regressions')
    monkeypatch.setattr(socket.socket, 'connect', denied)


def _cold(combat, mid):
    """A fresh session and an empty derived cache: the click must regenerate one row."""
    combat._derived.clear()
    return combat._load_session(mid)


def test_stowed_weapon_grip_is_refused_by_the_single_check(tmp_path):
    from combat.action_legality import observe
    combat, _table, mid = fixture(
        tmp_path, [], ask=False, seed='SINGLEINTENT1-GRIP',
        foe_position={'x': 3, 'y': 5},
        owner_kit={'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.dao'}]}})
    session = _cold(combat, mid)
    engine = session.engine
    # The weapon's own catalogue source, never the menu: the exact row a
    # client would have clicked while the weapon was still in hand is
    # generated for that one source only.
    source = next(source for source, action in engine.action_catalog.items()
                  if action.owner_id == OWNER and '.weapon.' in source
                  and '#' not in source)
    from combat.lazy_menu import query as lazy_projection
    with lazy_projection(False):
        weapon = next(row for row in engine._generate_legal_candidates(sources=frozenset((source,))))
    assert engine._candidate_survives_gate4_filters(weapon) is True
    # Stow the weapon in this throwaway loaded session only: the hand gate
    # (equipment_hands.require_free_hands via supports_grips) now refuses it.
    actor = engine.state.actors[OWNER]
    actor.equipment_readiness[weapon.source_definition_id] = 0
    assert engine._candidate_survives_gate4_filters(weapon) is False
    # The stale click is refused by the single check, and the refusal is the
    # hand gate's own status and reason (never a made-up id's stale answer).
    with observe(engine) as observations:
        assert combat._candidate_for_click(
            session, weapon.candidate_id, decision_id=weapon.decision_id,
            state_version=weapon.state_version, source=source) is None
    refusal = observations[weapon.source_definition_id].get('result') or {}
    assert refusal.get('available') is False
    assert refusal.get('code') == 'CANDIDATE_UNAVAILABILITY'
    assert 'Dao' in (refusal.get('reason') or '')


def test_table_refuses_made_up_and_stale_clicks(tmp_path):
    combat, table, mid = fixture(tmp_path, [], ask=False, seed='SINGLEINTENT1-STALE')
    menu = table.state(mid)['menu']
    with pytest.raises(TabletopError) as made_up:
        table.act(mid, 'candidate:000000000000000000000000', menu['decision_id'],
                  menu['state_version'], 0, defer_menu=True, source='system:combat.turn')
    assert made_up.value.code == 'TABLETOP_STALE'
    with pytest.raises(TabletopError) as stale:
        table.act(mid, menu['end_turn'], menu['decision_id'],
                  menu['state_version'] - 1, 0, defer_menu=True, source='system:combat.turn')
    assert stale.value.code == 'TABLETOP_STALE'
    # The fight is untouched by either refusal.
    assert table.state(mid)['menu']['decision_id'] == menu['decision_id']
    # A legal click with no cached menu commits.
    combat._derived.clear()
    assert table.act(mid, menu['end_turn'], menu['decision_id'],
                     menu['state_version'], 0, defer_menu=True, source='system:combat.turn')['status'] == 'COMMITTED'


def test_cold_click_accepts_the_empty_menu_recovery_row(tmp_path, monkeypatch):
    """A cold click matches the empty-menu rescue the full menu shows.

    When a game rule strips every native row, the menu still offers the
    engine's rescued End Turn. The warm menu holds that row, so a warm click
    finds it; without the rescue a cold click refused it as stale
    (SINGLEINTENT1F3). Both clicks must commit the same rescued row.
    """
    from combat.gate4_engine import Gate4ControllerEngine

    warm_combat, warm_table, warm_mid = fixture(tmp_path / 'warm', [], ask=False, seed='SINGLEINTENT1-RECOVERY')
    cold_combat, cold_table, cold_mid = fixture(tmp_path / 'cold', [], ask=False, seed='SINGLEINTENT1-RECOVERY')
    # A plug-in that strips every native row: only the system rescue is left.
    monkeypatch.setattr(Gate4ControllerEngine, '_generate_legal_candidates',
                        lambda self, intent=None, *, sources=None: ())
    # Drop the menu cached before the patch: the warm menu must be built under it.
    warm_combat._derived.clear()
    menu = warm_table.state(warm_mid)['menu']
    assert menu['end_turn']
    warm = warm_table.act(warm_mid, menu['end_turn'], menu['decision_id'],
                          menu['state_version'], 0, defer_menu=True, source='system:combat.turn')
    assert warm['status'] == 'COMMITTED'
    # No cached menu for this state: the cold click must reach the same rescue.
    menu = cold_table.state(cold_mid)['menu']
    _cold(cold_combat, cold_mid)
    cold = cold_table.act(cold_mid, menu['end_turn'], menu['decision_id'],
                          menu['state_version'], 0, defer_menu=True, source='system:combat.turn')
    assert cold['status'] == 'COMMITTED'


def test_candidate_for_click_matches_a_native_row_of_every_kind_including_composed_cells(tmp_path, monkeypatch):
    """One row of every kind, with and without a cell, matches candidate_for_click field for field.

    Covers both the composition draft fixture after its three settings are saved
    (which holds concrete CELL rows for the composed Darkness and Fragrance
    abilities) and an ordinary fight state. Checks engine.candidate_for_click
    directly, under an outer placement_menu.query(), and through a cold
    CombatService._candidate_for_click (the path option_composition.commit ->
    TabletopService._act_locked takes). Both the placement_query() and cold
    service checks fail on 9693f0503c + main because placement_query() collapsed
    concrete CELL rows into placement-picker placeholders.
    """
    from combat.settings_service import COMPOSITION_KIND
    from combat.placement_menu import query as placement_query
    from combat.settings_service import match_batch
    from tests.hunt36_support import LEFT, fight, turn

    talents = [
        'DARK_BASE_DARKNESS', 'TAL_DARK_NUMBING_DARKNESS', 'tianxia.talent.dark.pure_darkness_pitch_black',
        'TAL_DARK_THICK_DARKNESS', 'TAL_DARK_PERSISTENT_DARKNESS',
        'FLOWERS_BASE_FRAGRANCE',
    ]
    comp_combat, comp_table, comp_mid = fight(tmp_path / 'composed', talents, cl=5, seed='SINGLEINTENT1-COMP')
    turn(comp_combat, comp_table, comp_mid)
    menu = comp_table.state(comp_mid)['menu']
    manifest = menu.get('composition') or {}
    wanted_labels = (
        'Shape Darkness: Numbing Darkness',
        'Augment Darkness: Persistent Darkness',
        'Shape Fragrance: Fragrant Veil',
    )
    sources = [next(spec['source'] for spec in manifest.values() if spec['label'] == label)
               for label in wanted_labels]
    match_batch(comp_table, comp_mid, LEFT, sources, 'three-choices', kind=COMPOSITION_KIND)

    ordinary_combat, _ordinary_table, ordinary_mid = fixture(
        tmp_path / 'ordinary', [], ask=False, seed='SINGLEINTENT1-NATIVE',
        owner_kit={'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.dao'}]}})

    for label, combat, mid, expect_cell in (
        ('composed', comp_combat, comp_mid, True),
        ('ordinary', ordinary_combat, ordinary_mid, False),
    ):
        session = _cold(combat, mid)
        engine = session.engine
        native = engine.legal_candidates()
        assert native, f'{label} fixture produced no native candidates'
        if expect_cell:
            assert any(r.destination is not None and r.kind.value != 'MOVE' for r in native), \
                'composed fixture must offer concrete CELL rows'
        key = combat._state_key(session)
        one_of_each = {(r.kind, r.destination is None): r for r in native}
        for row in one_of_each.values():
            expected = row.model_dump(mode='json')
            direct = engine.candidate_for_click(
                row.candidate_id, decision_id=row.decision_id, state_version=row.state_version)
            assert direct is not None, (label, row.candidate_id, row.source_definition_id)
            assert direct.model_dump(mode='json') == expected, (label, row.candidate_id)
            with placement_query():
                under_query = engine.candidate_for_click(
                    row.candidate_id, decision_id=row.decision_id, state_version=row.state_version)
            assert under_query is not None, (label, 'placement_query', row.candidate_id, row.source_definition_id)
            assert under_query.model_dump(mode='json') == expected, (label, 'placement_query', row.candidate_id)
            with monkeypatch.context() as guard:
                guard.setattr(engine, 'candidate_for_click', lambda *a, **kw: pytest.fail('searched unrelated actions'))
                cold = combat._candidate_for_click(
                    session, row.candidate_id, decision_id=row.decision_id, state_version=row.state_version,
                    source=row.source_definition_id, destination=row.destination)
            assert cold is not None, (label, 'cold_service', row.candidate_id, row.source_definition_id)
            assert cold.model_dump(mode='json') == expected, (label, 'cold_service', row.candidate_id)
        # Every row hit directly without building or caching the full menu.
        assert key is None or combat._derived_get(key, 'candidates') is None


def test_landing_menu_matches_the_picker_and_commits_once(tmp_path):
    from combat.paid_relocation import destinations
    from combat.typed_executor import teleport_reach
    from tests.test_mmx108_teleport_map_pick import EMPTY_STEP

    combat, table, mid = fixture(tmp_path, [EMPTY_STEP], ask=False)
    menu = table.state(mid)['menu']
    group = next(g for g in menu['actions'] if g['source_definition_id'].endswith(EMPTY_STEP))
    source = group['source_definition_id']
    group = table.expand_action(mid, source, menu['decision_id'], menu['state_version'])['actions'][0]
    assert not group['destination_choice']
    engine = _cold(combat, mid).engine
    actor, action = engine.state.actors[OWNER], engine.action_catalog[source]
    cells = destinations(engine, actor, teleport_reach(engine, actor, action), action=action)
    assert {tuple(sorted(c.model_dump(mode='json').items())) for c in cells} == {
        tuple(sorted(o['destination'].items())) for o in group['options']}
    chosen = group['options'][-1]
    result = table.act(mid, chosen['candidate_id'], menu['decision_id'], menu['state_version'], 0,
                       source=source, destination=chosen['destination'], gather=True, defer_menu=True)
    assert result['status'] == 'COMMITTED'
    assert _cold(combat, mid).engine.state.actors[OWNER].position.model_dump(mode='json') == chosen['destination']
