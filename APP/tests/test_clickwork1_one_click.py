"""CLICKWORK1 (owner 2026-12-07): one click does only the work that click needs.

Each check pins the old answer and the narrower work behind it:
- one submitted route is priced in one pure pass (perception shared across its
  steps), at the same price and with the same candidate as before;
- a refused action's button reason is built only for the refusal the pass
  keeps, with the same text as before;
- a preview on a projected engine (composition prepare) builds the player's
  menu once and hands it to every check, instead of once per check;
- the table's menu scores never build the AI tier profile, and stay the same.
"""
from copy import deepcopy

import pytest

from combat import ai_tactics, read_queries, roof_movement, senses
from combat.action_legality import observe, plugin_denial
from combat.ext import equipment_hands, martial_focus_action, special_attacks
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import ActionDefinition, EconomyKind, Position
from combat.granted_movement import native_path_cost
from combat.movement_routes import explicit_candidate
from combat.tabletop import normalize_map, to_battlefield
from tests.h1_support import ME, ROOT, duel


def _engine_at_wall(*, wall_x=4, climb_speed=0, height_ft=10):
    """The roof yard fixture as data (its old test module moved with the add-ons)."""
    document = normalize_map({
        'display_name': 'Roof movement regression yard', 'width_squares': 18, 'height_squares': 12,
        'background': {'style': 'wood'},
        'walls': [{'shape': 'rect', 'points': [[wall_x, 3], [wall_x + 5, 8]], 'filled': False}],
        'roofs': {'height_ft': height_ft, 'climb_check': 'none'},
    })
    engine = Gate2Engine(ROOT, match_seed='roof-movement-regressions', battlefield=to_battlefield(document))
    actor = engine.state.actors[engine.state.current_actor_id]
    for index, other in enumerate(engine.state.actors.values()):
        other.position = Position(x=index, y=11)
    actor.position = Position(x=wall_x - 1, y=5)
    actor.speed_ft = actor.movement_remaining_ft = 30
    actor.climb_speed_ft = climb_speed
    actor.fly_speed_ft = 0
    actor.turn_flags = {}
    return engine, actor

# The roof fixture's known-good climb (tests/test_roof_movement.py) and a ground walk.
ROOF = (Position(x=3, y=5), Position(x=3, y=5, z=1), Position(x=3, y=5, z=2),
        Position(x=4, y=5, z=2), Position(x=5, y=5, z=2), Position(x=6, y=5, z=2))
WALK = (Position(x=3, y=5), Position(x=2, y=5), Position(x=1, y=5), Position(x=0, y=5))
REFUSED = 'test:clickwork1.refused'


def _explainers(monkeypatch, weapon_reason):
    """The three direct explainers plugin_denial asks, with only the weapon one recording."""
    monkeypatch.setattr(equipment_hands, 'explain_weapon_hands', weapon_reason)
    monkeypatch.setattr(martial_focus_action, 'regain_refused', lambda *args: None)
    monkeypatch.setattr(special_attacks, 'rest_left_explained', lambda *args: None)


@pytest.mark.parametrize('mode,path,cost', [('climb', ROOF, 25), ('walk', WALK, 15)])
def test_one_route_is_priced_in_one_pass_at_the_same_price(monkeypatch, mode, path, cost):
    engine, actor = _engine_at_wall(climb_speed=20, height_ft=10)
    assert actor.position == path[0]
    with read_queries.sharing_off():
        unshared = explicit_candidate(engine, actor.entity_id, path, mode)
    seen = []
    original = senses.perceives

    def counted(*args, **kwargs):
        seen.append(read_queries.enumeration_cache(engine))
        return original(*args, **kwargs)

    monkeypatch.setattr(senses, 'perceives', counted)
    shared = explicit_candidate(engine, actor.entity_id, path, mode)
    # Every perception question of this one route belongs to one pass (main asked
    # each step afresh, outside any pass), and the pass closes with the call.
    assert seen and seen[0] is not None and all(cache is seen[0] for cache in seen)
    assert read_queries.enumeration_cache(engine) is None
    assert shared.model_dump(mode='json') == unshared.model_dump(mode='json')
    monkeypatch.setattr(senses, 'perceives', original)
    assert shared.movement_cost_ft == cost == native_path_cost(engine, actor, path, mode=mode)
    if mode == 'climb':
        assert roof_movement.routes(engine, actor)[path[-1]][1] == cost


def test_a_refusal_is_explained_only_when_the_pass_keeps_it(monkeypatch):
    engine = duel([])
    actor = engine.state.actors[ME]
    action = engine.action_catalog['system:combat.dodge']
    asked = []

    def reason(engine_, actor_, candidate, action_):
        asked.append(candidate)
        return f'Refused at {candidate}.'

    _explainers(monkeypatch, reason)
    plugin_denial('candidate_unavailability', engine, actor, action, 'outside', stage=2)
    assert asked == []  # no explanation query is open
    with observe(engine) as observations:
        plugin_denial('candidate_unavailability', engine, actor, action, 'first', stage=2)
        plugin_denial('candidate_unavailability', engine, actor, action, 'second', stage=2)
        plugin_denial('candidate_unavailability', engine, actor, action, 'earlier', stage=1)
        kept = deepcopy(observations[action.source_definition_id])
        plugin_denial('candidate_unavailability', engine, actor, action, 'further', stage=3)
    # Main asked for all four; the second and the earlier-stage texts were dropped unread.
    assert asked == ['first', 'further']
    assert kept == {'stage': 2, 'result': {'available': False, 'code': 'CANDIDATE_UNAVAILABILITY',
                                           'reason': 'Refused at first.'}}
    assert observations[action.source_definition_id] == {'stage': 3, 'result': {
        'available': False, 'code': 'CANDIDATE_UNAVAILABILITY', 'reason': 'Refused at further.'}}


def test_a_real_pass_explains_a_refused_action_once_with_the_same_reason(monkeypatch):
    engine = duel([])
    engine.action_catalog[REFUSED] = ActionDefinition(
        source_definition_id=REFUSED, display_name='Refused test touch', owner_id=ME,
        economy=EconomyKind.ACTION, resolution_kind='TYPED', target_kind='HOSTILE_ENTITY_OR_SELF', range_ft=5)
    engine.state.actors[ME].action_ids += (REFUSED,)
    refused, asked = [], []

    def allowed(engine_, actor_, candidate, action_):
        if candidate is None or candidate.source_definition_id != REFUSED:
            return original_allowed(engine_, actor_, candidate, action_)
        refused.append(candidate.target_ids)
        return False

    def reason(engine_, actor_, candidate, action_):
        if action_ is None or action_.source_definition_id != REFUSED:
            return original_reason(engine_, actor_, candidate, action_)
        asked.append(candidate.target_ids if candidate is not None else None)
        return 'Refused for this test.'

    # The stripped engine calls its candidate rules and explainers directly
    # (_candidate_rules / plugin_denial), so the refused source is refused by
    # the hands rule and explained by the weapon-hands explainer.
    original_allowed = equipment_hands.require_free_hands
    original_reason = equipment_hands.explain_weapon_hands
    monkeypatch.setattr(equipment_hands, 'require_free_hands', allowed)
    monkeypatch.setattr(equipment_hands, 'explain_weapon_hands', reason)
    with observe(engine) as observations:
        offered = engine.legal_candidates()
    assert refused and not any(c.source_definition_id == REFUSED for c in offered)
    assert asked == refused[:1]
    expected = {'available': False, 'code': 'CANDIDATE_UNAVAILABILITY', 'reason': 'Refused for this test.'}
    assert observations[REFUSED] == {'stage': 2, 'result': expected}
    # The reader the table and sheet use gives the same reason.
    assert engine.action_availability(ME, REFUSED) == expected


def _offline_ranking(monkeypatch):
    from types import SimpleNamespace
    from combat import menu_rank
    # No live model server: table reads during set-up rank with a fixed stand-in.
    monkeypatch.setattr(menu_rank, '_CLIENT', SimpleNamespace(
        embed=lambda texts: [[1.0, 0.0] for _ in texts], prefetch=lambda *a, **kw: None))


def test_a_projected_preview_builds_the_player_menu_once(tmp_path, monkeypatch):
    # Composition prepare previews on a disposable projection, which has no saved-state key:
    # the mode check, the decision model and the preview binding each generated the whole menu.
    from combat.gate4_engine import Gate4ControllerEngine
    from tests.test_tabletop_hunt6 import HOLD, LEFT, table_fight
    _offline_ranking(monkeypatch)
    combat, _, mid = table_fight(tmp_path, [])
    session = combat._load_session(mid)
    assert session.engine.state.current_actor_id == LEFT
    candidate = next(c for c in combat._legal_candidates(session) if c.source_definition_id == HOLD)
    payload = candidate.model_dump(mode='json', include={
        'candidate_id', 'decision_id', 'state_version', 'actor_id', 'target_ids', 'destination', 'option_ids'})
    probe = combat._clone_engine(combat.source_root, session.engine)
    full = []
    original = Gate4ControllerEngine._generate_legal_candidates

    def counted(self, intent=None, *, sources=None):
        if intent is None and sources is None:
            full.append(self)
        return original(self, intent, sources=sources)

    monkeypatch.setattr(Gate4ControllerEngine, '_generate_legal_candidates', counted)
    result = combat.preview(mid, payload, [], session=session, projected_engine=probe)
    assert result['status'] == 'PREVIEW_COMPLETE'
    assert result['intent']['candidate_id'] == candidate.candidate_id
    assert [engine for engine in full if engine is probe] == [probe]  # main: three builds


def test_table_scores_build_no_ai_profile_and_stay_the_same(tmp_path, monkeypatch):
    from combat import gate5_service, menu_rank
    from combat.gate5_service import CombatService
    from combat.target_knowledge import actors_for
    from tests.test_auto_martial import SPEAR_KIT
    from tests.test_tabletop_hunt6 import LEFT, table_fight
    _offline_ranking(monkeypatch)
    _, _, mid = table_fight(tmp_path, [], kit=SPEAR_KIT)
    # A cold service: the set-up reads already ranked (and cached) this boundary's menu.
    cold = CombatService(ROOT, tmp_path)
    session = cold._load_session(mid)
    assert session.engine.state.current_actor_id == LEFT
    known = {a.entity_id for a in actors_for(session.engine, session.engine.state.actors[LEFT])} | {LEFT}
    built = []
    original = ai_tactics.owned_profile

    def counted(*args, **kwargs):
        built.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(ai_tactics, 'owned_profile', counted)
    scores = menu_rank.native_scores(cold, session.engine, known, session=session)
    assert scores and not built  # main built the AI profile here, then scored without it
    # The scores the table had when the ranking context did build the profile.
    build = gate5_service.build_decision_context
    monkeypatch.setattr(gate5_service, 'build_decision_context',
                        lambda *args, own_profile=True, **kwargs: build(*args, **kwargs))
    fresh = CombatService(ROOT, tmp_path)
    again = fresh._load_session(mid)
    before = menu_rank.native_scores(fresh, again.engine, known, session=again)
    assert built
    assert before == scores
