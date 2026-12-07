"""CLICKWORK1 (owner 2026-12-07): one click does only the work that click needs.

Each check pins the old answer and the narrower work behind it:
- one submitted route is priced in one pure pass (perception shared across its
  steps), at the same price and with the same candidate as before;
- a refused action's button reason is built only for the refusal the pass
  keeps, with the same text as before;
- a preview on a projected engine (composition prepare) builds the player's
  menu once and hands it to every check, instead of once per check;
- the table's menu scores never build the AI tier profile, and stay the same;
- the table's scores do not depend on the AI profile at all: its Mastermind
  placement refinement budget must not shape the previews being scored
  (CLICKWORK1F3, the cut-6 menu reorder).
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
from tests.h1_support import ME, ROOT, bundle, duel, ready, sheet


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


HOLD = 'system:combat.hold_position'
_PROJECTS = {"left": "11111111", "ally": "22222222", "right": "33333333"}


def _table_fight(tmp_path, talents, *, kit=None):
    """A small table fight built here from ``tests.h1_support`` sheets.

    The old hunt6 fixture reached a test module that moved to
    ``reference/addons/tests`` on stripped main; this file must not import it
    (CLICKWORK1F3). Left acts first; the other two are sheet-only creatures.
    """
    import json
    import zipfile

    from combat.gate5_service import FACTORY_ACTOR_PREFIX, CombatService
    from combat.tabletop_service import TabletopService

    left = FACTORY_ACTOR_PREFIX + _PROJECTS["left"]
    ally = FACTORY_ACTOR_PREFIX + _PROJECTS["ally"]
    right = FACTORY_ACTOR_PREFIX + _PROJECTS["right"]
    for name in ("left", "ally", "right"):
        document = sheet([] if name == "right" else talents, cl=15, kit=kit)
        document["identity"]["display_name"] = name.title()
        folder = tmp_path / "portable_characters" / _PROJECTS[name]
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(document))
    combat = CombatService(ROOT, tmp_path)
    combat.tabletop_maps.save({"display_name": "Hunt6 yard", "width_squares": 12, "height_squares": 8,
                               "walls": [], "starts": {"team1": [[3, 4], [3, 5]], "team2": [[4, 4]]}})
    mid = combat.create_factory_match(project_ids=[_PROJECTS["left"], _PROJECTS["ally"]],
                                      opponent_actor_ids=[right],
                                      control_modes={a: "MANUAL" for a in (left, ally, right)},
                                      arena_id="battlefield:map.hunt6-yard",
                                      match_seed="CLICKWORK1-TABLE")["match_id"]
    table = TabletopService(combat, tmp_path)
    from tests.iron_fist_support import answering_iron_fist

    for _ in range(8):
        state = table.state(mid)
        menu = state["menu"]
        if menu["actor_id"] == left:
            break
        result = answering_iron_fist(
            lambda answers: table.act(mid, menu["end_turn"], menu["decision_id"],
                                      menu["state_version"], state["last_sequence"], answers))()
        assert result["status"] == "COMMITTED"
    else:
        raise AssertionError("the left fighter never acted first")
    return combat, table, mid, left, right


def test_a_projected_preview_builds_the_player_menu_once(tmp_path, monkeypatch):
    # Composition prepare previews on a disposable projection, which has no saved-state key:
    # the mode check, the decision model and the preview binding each generated the whole menu.
    from combat.gate4_engine import Gate4ControllerEngine
    _offline_ranking(monkeypatch)
    combat, _, mid, LEFT, _ = _table_fight(tmp_path, [])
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
    spear_kit = {"starting_kit": {"items": [
        {"item_id": "tianxia.mortal.weapon.qiang", "name": "Qiang (Spear)", "quantity": 1}]}}
    _offline_ranking(monkeypatch)
    _, _, mid, LEFT, _ = _table_fight(tmp_path, [], kit=spear_kit)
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


def _mastermind_area_engine():
    """A Mastermind actor with a square-aimed area action and two foes 25 ft apart.

    A preview centred between the foes hits both; centred on either foe hits
    one. The unbounded preview search finds the between square by refining
    around its best seed; a spent refinement budget (the owner's long menu,
    simulated by patching the allowance to zero in the test) cannot.
    """
    from combat.gate2_runtime_content import AN, LEE
    from combat.gate4_engine import Gate4ControllerEngine

    engine = Gate4ControllerEngine(
        ROOT, match_seed='clickwork1-budget', typed_bundles=(bundle(["FIRE_TAL_FIREBALL_ART"]),),
        roster_setup={
            "primary_actor_ids": [ME, AN, LEE],
            "team_by_actor": {ME: "team:a", AN: "team:b", LEE: "team:b"},
            "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 9, "y": 6}, LEE: {"x": 14, "y": 6}},
        })
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    for foe in (AN, LEE):
        engine.state.actors[foe].armor_class = 10
    ready(engine)
    engine.state.actors[ME].ai_tier = "MASTERMIND"
    return engine


def test_native_scores_ignore_the_ai_profile(monkeypatch):
    """Table scores are the same with and without the AI profile build.

    On main, ``native_scores`` built the Mastermind profile, read its tier
    placement budget while annotating previews, then erased ``tactics`` —
    the erased budget still decided which square each picker was scored at
    (CLICKWORK1F3: the owner's cut-6 rank 5 moved when the profile build was
    skipped). The scores must not depend on the profile build at all.
    """
    from types import SimpleNamespace

    from combat import ai_mastermind, gate4_context, menu_rank
    from combat.gate4_controller import LocalDeterministicController
    from combat.gate4_policy import PolicyLibrary
    from combat.target_knowledge import actors_for

    engine = _mastermind_area_engine()
    actor = engine.state.actors[ME]
    policy, _ = PolicyLibrary(ROOT).for_actor(ME)
    plain = gate4_context.build_decision_context(
        engine, policy, for_ai=True, ai_veto=False, own_profile=False)
    pickers = [c for c in plain.legal_candidates if c.metadata.get("placement_picker")]
    assert pickers and all(c.metadata.get("placement_evaluation") for c in pickers)
    combat = SimpleNamespace(policies=PolicyLibrary(ROOT), controller=LocalDeterministicController())
    known = {a.entity_id for a in actors_for(engine, actor)} | {ME}
    # With the profile build available and its shared placement budget spent,
    # as in a long menu: main's presentation scores came from this build.
    monkeypatch.setattr(ai_mastermind, "PLACEMENT_STEPS", 0)
    with_profile = menu_rank.native_scores(combat, engine, known)
    # And with no profile build at all.
    monkeypatch.setattr(ai_tactics, "owned_profile", lambda *args, **kwargs: {})
    without_profile = menu_rank.native_scores(combat, engine, known)
    assert with_profile and with_profile == without_profile
