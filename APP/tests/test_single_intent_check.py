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
from combat.gate5_service import CombatService
from combat.settings_service import is_setting_action
from combat.tabletop import TabletopError
from tests.h1_support import ROOT
from tests.worker2_support import OWNER, fixture
from tools.economy_none_inventory import IMMEDIATE, actions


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


def _assert_single_matches_full(combat, session, rows):
    for row in rows:
        single = combat._candidate_for_click(
            session, row.candidate_id, decision_id=row.decision_id,
            state_version=row.state_version)
        assert single is not None, row.candidate_id
        assert single.model_dump(mode='json') == row.model_dump(mode='json'), row.candidate_id


def test_single_check_matches_full_menu_at_several_decision_points(tmp_path):
    combat, table, mid = fixture(
        tmp_path, [], ask=False, seed='SINGLEINTENT1',
        owner_kit={'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.dao'}]}})
    for point in range(3):
        session = _cold(combat, mid)
        full = combat._legal_candidates(session)
        assert full, 'fixture produced no menu'
        session = _cold(combat, mid)
        _assert_single_matches_full(combat, session, full)
        # The single check must not have built or cached the whole menu.
        key = combat._state_key(session)
        assert key is None or combat._derived_get(key, 'candidates') is None
        if point == 2:
            break
        end_turn = next(row for row in full if row.kind.value == 'END_TURN')
        result = table.act(mid, end_turn.candidate_id, end_turn.decision_id,
                           end_turn.state_version, 0, defer_menu=True)
        assert result['status'] == 'COMMITTED'


def test_single_check_matches_speedbench_menu(tmp_path):
    from tools.speedbench_scenarios import build as speedbench_build
    data = tmp_path / 'speedbench-data'
    mid, checkpoints = speedbench_build(data, actors=4, records=0)
    combat = CombatService(ROOT, checkpoints[0][0])
    session = _cold(combat, mid)
    full = combat._legal_candidates(session)
    assert any(row.kind.value == 'MOVE' for row in full)
    assert any(row.kind.value == 'ACTION' for row in full)
    # Every non-move row, plus a sample of moves (endpoint rows are many).
    rows = [row for row in full if row.kind.value != 'MOVE']
    rows += [row for row in full if row.kind.value == 'MOVE'][:3]
    session = _cold(combat, mid)
    _assert_single_matches_full(combat, session, rows)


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
            state_version=weapon.state_version) is None
    refusal = observations[weapon.source_definition_id].get('result') or {}
    assert refusal.get('available') is False
    assert refusal.get('code') == 'CANDIDATE_UNAVAILABILITY'
    assert 'Dao' in (refusal.get('reason') or '')


def test_table_refuses_made_up_and_stale_clicks(tmp_path):
    combat, table, mid = fixture(tmp_path, [], ask=False, seed='SINGLEINTENT1-STALE')
    menu = table.state(mid)['menu']
    with pytest.raises(TabletopError) as made_up:
        table.act(mid, 'candidate:000000000000000000000000', menu['decision_id'],
                  menu['state_version'], 0, defer_menu=True)
    assert made_up.value.code == 'TABLETOP_STALE'
    with pytest.raises(TabletopError) as stale:
        table.act(mid, menu['end_turn'], menu['decision_id'],
                  menu['state_version'] - 1, 0, defer_menu=True)
    assert stale.value.code == 'TABLETOP_STALE'
    # The fight is untouched by either refusal.
    assert table.state(mid)['menu']['decision_id'] == menu['decision_id']


def test_cold_manual_act_validates_one_candidate_without_building_the_menu(tmp_path):
    """A cold manual click (SINGLEINTENT1F1): the identity header answers
    without enumerating, and the single-candidate check decides the row. A
    legal cold click is a hit and builds no menu; a refused (made-up) click
    is a miss, so it reads the full menu -- the one place the empty-menu
    rescue is decided -- and is refused there. A legal cold click commits."""
    combat, table, mid = fixture(tmp_path, [], ask=False, seed='SINGLEINTENT1-COLD-ACT')
    menu = table.state(mid)['menu']
    # Refused cold click: a made-up id reaches the single check (not a
    # full decision read) and is refused as stale. A miss pays for the full
    # menu, so the candidates entry is now cached for this state.
    session = _cold(combat, mid)
    key = combat._state_key(session)
    assert key is not None
    with pytest.raises(TabletopError) as refused:
        table.act(mid, 'candidate:000000000000000000000000', menu['decision_id'],
                  menu['state_version'], 0, defer_menu=True)
    assert refused.value.code == 'TABLETOP_STALE'
    assert combat._derived_get(key, 'candidates') is not None
    # A legal cold click commits through the same single-row check.
    combat._derived.clear()
    result = table.act(mid, menu['end_turn'], menu['decision_id'],
                       menu['state_version'], 0, defer_menu=True)
    assert result['status'] == 'COMMITTED'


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
                          menu['state_version'], 0, defer_menu=True)
    assert warm['status'] == 'COMMITTED'
    # No cached menu for this state: the cold click must reach the same rescue.
    menu = cold_table.state(cold_mid)['menu']
    _cold(cold_combat, cold_mid)
    cold = cold_table.act(cold_mid, menu['end_turn'], menu['decision_id'],
                          menu['state_version'], 0, defer_menu=True)
    assert cold['status'] == 'COMMITTED'


def test_cold_click_refuses_a_vetoed_end_turn_while_actions_remain(tmp_path, monkeypatch):
    """A Gate 4 veto on End Turn is refused by warm and cold clicks alike.

    The empty-menu rescue applies only when the guarded menu is empty. With
    another action still legal the menu omits the vetoed End Turn, so the
    cold click must not restore it from the system bookkeeping rows
    (SINGLEINTENT1F5).
    """
    from combat.gate4_engine import Gate4ControllerEngine

    combat, table, mid = fixture(tmp_path, [], ask=False, seed='SINGLEINTENT1-VETO-END')
    menu = table.state(mid)['menu']
    end_turn, decision_id, state_version = menu['end_turn'], menu['decision_id'], menu['state_version']
    original = Gate4ControllerEngine._candidate_survives_gate4_filters

    def veto_end_turn(self, candidate, **kwargs):
        return candidate.kind.value != 'END_TURN' and original(self, candidate, **kwargs)

    monkeypatch.setattr(Gate4ControllerEngine, '_candidate_survives_gate4_filters', veto_end_turn)
    # Warm: the menu is built under the veto, still offers another action,
    # and the click on the omitted End Turn is refused.
    combat._derived.clear()
    warm_menu = table.state(mid)['menu']
    assert warm_menu['actions']
    assert warm_menu['end_turn'] is None
    with pytest.raises(TabletopError) as warm:
        table.act(mid, end_turn, decision_id, state_version, 0, defer_menu=True)
    assert warm.value.code == 'TABLETOP_STALE'
    # Cold: no cached menu; the miss reads the full menu and still refuses.
    _cold(combat, mid)
    with pytest.raises(TabletopError) as cold:
        table.act(mid, end_turn, decision_id, state_version, 0, defer_menu=True)
    assert cold.value.code == 'TABLETOP_STALE'
    # Neither refusal committed anything: same decision and state version.
    after = table.state(mid)['menu']
    assert after['decision_id'] == decision_id
    assert after['state_version'] == state_version


def test_candidate_for_click_matches_a_native_row_of_every_kind_including_composed_cells(tmp_path):
    """One row of every kind and ability in engine.legal_candidates() matches candidate_for_click field for field.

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
        one_of_each = {(r.kind, r.source_definition_id, r.destination is None): r for r in native}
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
            cold = combat._candidate_for_click(
                session, row.candidate_id, decision_id=row.decision_id, state_version=row.state_version)
            assert cold is not None, (label, 'cold_service', row.candidate_id, row.source_definition_id)
            assert cold.model_dump(mode='json') == expected, (label, 'cold_service', row.candidate_id)
        # Every row hit directly without building or caching the full menu.
        assert key is None or combat._derived_get(key, 'candidates') is None


def test_no_immediate_activation_claims_to_store_a_setting():
    """The instant toggle path trusts is_setting_action; no compiled NONE row may also be an immediate activation."""
    contradictions = sorted({action.source_definition_id for _, action in actions() if is_setting_action(action)
                             and {e.get('type') for e in ((action.parameters or {}).get('typed') or {}).get('effects') or []} & IMMEDIATE})
    assert contradictions == []
