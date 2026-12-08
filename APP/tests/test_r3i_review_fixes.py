"""Failing-path regressions for the R3 pre-merge review."""
import importlib.util
from pathlib import Path

import pytest

from combat.factory_compiler import compile_character
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService

_spec = importlib.util.spec_from_file_location("_sw_athletics_harness", Path(__file__).with_name("test_review_sw-athletics.py"))
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

ME = H.ME
FAIL, PASS = H.FAIL, H.PASS
STRIKE = H.STRIKE
CAULDRON = 'tianxia.talent.alchemy.court_of_the_three_legged_cauldron'
FURNACE = 'tianxia.talent.alchemy.world_within_the_furnace'
STOCK = 'resource:named.reagent_stock'
BEAUTY = "tianxia.sphere.beauty"
ALLY = "actor:factory.ally"
SHIELD_KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1},
                                        {"item_id": "tianxia.mortal.armor.shield", "name": "Shield", "quantity": 1}]}}
SHIELD_TRAINED = ["tianxia.talent.equipment.shield_training"]


def _axes(talents, *, dc=16, cl=10):
    return H._bundle(H.AXES, [H.HEWING, *talents], H.AXE_KIT, dc=dc, cl=cl)


def _conds(actor):
    return {c.condition_id.removeprefix("condition:"): c for c in actor.conditions.values()}


def _shield_duel(talents, *, dc=16, ally=False):
    """The axe fighter (3,6) against a Factory fighter with a shield (4,6); AC -50 so every attack is rolled to hit and the
    target_ac of each ATTACK_ROLLED shows what the shield still lends (-50 with it, -52 with it broken)."""
    ids = [ME, H.FOE] + ([ALLY] if ally else [])
    bundles = [compile_character(H._sheet(H.AXES, [H.HEWING, *talents], H.AXE_KIT, cl=10, dc=dc), actor_id=ME),
               compile_character(H._sheet(None, SHIELD_TRAINED, SHIELD_KIT), actor_id=H.FOE)]
    starts = {ME: {"x": 3, "y": 6}, H.FOE: {"x": 4, "y": 6}}
    teams = {ME: "team:a", H.FOE: "team:b"}
    if ally:
        bundles.append(compile_character(H._sheet(None, [], H.AXE_KIT), actor_id=ALLY))
        starts[ALLY], teams[ALLY] = {"x": 4, "y": 7}, "team:a"
    engine = Gate4ControllerEngine(H.ROOT, match_seed="a", typed_bundles=tuple(bundles), roster_setup={
        "primary_actor_ids": ids, "team_by_actor": teams, "starting_positions": starts})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    engine.state.actors[H.FOE].armor_class = -50
    H._ready(engine)
    return engine


def _ac_seen(events):
    return [p["target_ac"] for p in H._payloads(events, "ATTACK_ROLLED")]


def _beauty_arena(talents, *, dc=16, ally=False, foe_at=(4, 6), cl=10, foe_talents=(), ally_beauty=False, extra_spheres=()):
    """A Beauty fighter (3,6) [Wisdom save DC dc], a plain Factory foe, and optionally an ally of the Beauty fighter."""
    sheet = H._sheet(BEAUTY, list(talents), H.AXE_KIT, cl=cl, dc=dc)
    sheet["spheres_and_talents"]["sphere_record_ids"].extend(extra_spheres)
    sheet["spheres_and_talents"]["automatic_sphere_component_record_ids"].extend(
        key for key, row in H._mechanics().items() if row.get("kind") == "base_ability" and row.get("sphere_id") in extra_spheres)
    bundles = [compile_character(sheet, actor_id=ME),
               compile_character(H._sheet(BEAUTY if foe_talents else None, list(foe_talents), H.AXE_KIT, dc=50), actor_id=H.FOE)]
    starts, teams = {ME: {"x": 3, "y": 6}, H.FOE: {"x": foe_at[0], "y": foe_at[1]}}, {ME: "team:a", H.FOE: "team:b"}
    if ally:
        bundles.append(compile_character(H._sheet(BEAUTY if ally_beauty else None, [], H.AXE_KIT, dc=dc), actor_id=ALLY))
        starts[ALLY], teams[ALLY] = {"x": 3, "y": 7}, "team:a"
    engine = Gate4ControllerEngine(H.ROOT, match_seed="a", typed_bundles=tuple(bundles), roster_setup={
        "primary_actor_ids": list(starts), "team_by_actor": teams, "starting_positions": starts})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    H._ready(engine)
    return engine


def _act(engine, actor_id, name, target=None, *, destination=None):
    """actor_id takes the legal action of that name (aimed at target when given), on its own turn."""
    engine.state.current_actor_id = actor_id
    actor = engine.state.actors[actor_id]
    actor.action_available, actor.bonus_action_available, actor.reaction_available = True, True, True
    candidate = next(c for c in engine.legal_candidates() if c.actor_id == actor_id and (c.display_name == name or c.display_name.startswith(name + " at ")) and (target is None or target in (c.target_ids or ()))
                     and (destination is None or c.destination == destination))
    before = len(engine.events)
    engine.execute_intent(H.ActionIntent(intent_id=f"i-{actor_id}-{name}-{len(engine.events)}", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                         state_version=candidate.state_version, actor_id=actor_id, target_ids=candidate.target_ids, destination=candidate.destination))
    return engine.events[before:]


def _begin_turn(engine, actor_id):
    """Start actor_id's turn the way the engine does (its turn flags reset, turn-start hooks run)."""
    engine.state.current_slot_index = engine.state.initiative_order.index(actor_id)
    engine.state.current_actor_id = actor_id
    engine._system_start_turn()


def _beauty_cast(suffix, name, *, dc=50, ally=True):
    engine = _beauty_arena(["tianxia.talent.beauty." + suffix], dc=dc, ally=ally)
    _act(engine, ME, "Catch the Eye", H.FOE)
    engine._remove_condition(engine.state.actors[H.FOE], "condition:typed.captivated", "test:preparation")
    return engine, _act(engine, ME, name, H.FOE)


def _picks(engine, ids):
    from combat.gate2_runtime_models import ReactionDecision
    seen = []

    def answer(request):
        if request["reaction_source_id"] == "choice:needle.beauty_targets":
            seen.append(request)
            return ReactionDecision(checkpoint=request["checkpoint"], reactor_id=request["reactor_id"],
                                    reaction_source_id=request["reaction_source_id"], selection="USE", option_ids=tuple(ids)), None
        return None, None

    engine.set_reaction_provider(answer)
    return seen


@pytest.mark.parametrize('foe_mode', ['MANUAL', 'LOCAL_AUTO'])
def test_court_zone_save_asks_owner_damage_type_at_table_turn_start(tmp_path, foe_mode):
    owner, foe = ME, H.FOE
    bundles = [compile_character(H._sheet('tianxia.sphere.alchemy',
        [CAULDRON, FURNACE] if a == owner else [], H.AXE_KIT, dc=FAIL, cl=15),
        actor_id=a, reaction_plan={'ask': True}) for a in (owner, foe)]
    # Prepared reagents are genesis fixture data, not a downtime crafting claim.
    for resource in bundles[0]['actor_template']['resources']:
        if resource['resource_id'] == STOCK:
            resource['initial'] = 4
    from combat.canonical import canonical_sha256
    bundles[0]['bundle_sha256'] = canonical_sha256({k:v for k,v in bundles[0].items() if k != 'bundle_sha256'})
    combat = CombatService(H.ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(bundles, [owner, foe], {owner:'team:a', foe:'team:b'},
        {owner:{'x':3,'y':6}, foe:{'x':4,'y':6}},
        combat.factory_arenas(include_retired=True)['battlefield:factory_pillar_arena'], [owner], [foe],
        control_modes={owner:'MANUAL', foe:'MANUAL'}, match_seed='R3I-ZONE',
        display_name='Court zone regression', maximum_rounds=5)['match_id']

    def act(cid, answers=()):
        menu = table.state(mid)['menu']
        return table.act(mid, cid, menu['decision_id'], menu['state_version'], 0, list(answers))

    while table.state(mid)['menu']['actor_id'] != owner:
        assert act(table.state(mid)['menu']['end_turn'])['status'] == 'COMMITTED'
    for name in ('Court of the Three-Legged Cauldron', 'World Within the Furnace: Fire'):
        engine = combat._load_session(mid).engine
        candidate = next(c for c in engine.legal_candidates()
            if c.display_name.startswith(name) and (name.startswith('Court') or c.destination == engine.state.actors[foe].position))
        answers = []
        for _ in range(8):
            result = act(candidate.candidate_id, answers)
            if result['status'] == 'COMMITTED':
                break
            assert result['status'] == 'REACTION_REQUIRED'
            prompt = result['reaction']
            answers.append({**prompt['context'], 'selection':'USE',
                'option_ids':[prompt['choice']['options'][0]['id']]})
        assert result['status'] == 'COMMITTED'
    combat.set_controller_mode(mid, actor_id=foe, controller_mode=foe_mode)
    cid = table.state(mid)['menu']['end_turn']
    before = combat._load_session(mid).engine.state.model_dump(mode='json')
    answers, court = [], None
    for _ in range(8):
        result = act(cid, answers)
        if result['status'] == 'COMMITTED':
            break
        assert result['status'] == 'REACTION_REQUIRED'
        prompt = result['reaction']
        context = prompt['context']
        source = context['reaction_source_id']
        if source == 'choice:needle.cauldron_damage':
            court = prompt
            assert context['reactor_id'] == owner
            assert all(s in prompt['moment'] for s in ('Court of the Three-Legged Cauldron', 'World Within the Furnace',
                combat._load_session(mid).engine.state.actors[foe].display_name))
            assert combat._load_session(mid).engine.state.model_dump(mode='json') == before
            assert act(cid, answers)['reaction'] == prompt
            option = 'force'
        elif source == 'choice:needle.furnace_target':
            option = 'include'
        else:
            option = prompt['choice']['options'][0]['id']
        answers.append({**context, 'selection':'USE', 'option_ids':[option]})
    assert court is not None, 'Court must recognize the generated Alchemy zone trigger'
    assert result['status'] == 'COMMITTED'
    loaded = CombatService(H.ROOT, tmp_path)._load_session(mid)
    assert loaded.engine.state.current_actor_id == foe
    amount = _conds(loaded.engine.state.actors[owner])['typed.alchemy_court_damage'].data['amount']
    damage = [e.payload for e in loaded.engine.events if e.event_type == 'DAMAGE_COMMITTED'
              and foe in e.target_ids and e.payload['damage_type'] == 'FORCE']
    assert len(damage) == 1 and damage[0]['hp_damage'] == amount
    assert any('alchemy_court_spent' in c.condition_id for c in loaded.engine.state.actors[foe].conditions.values())
    assert loaded.mechanical.replay()['status'] == 'PASS'


def test_no_approach_filters_crossing_paths_even_with_legal_endpoints():
    from combat.gate2_runtime_models import Position
    from combat.ext.move_limits import CONDITION

    engine, _ = H._axes_cast(['TAL_AXES_POLEAXE_GATE'],
        STRIKE + 'Hook + Poleaxe Gate: Hold Off')
    actor = H._foe(engine)
    actor.position = Position(x=6, y=6)
    _begin_turn(engine, actor.entity_id)
    protected = H._me(engine).position
    held = next(c for c in actor.conditions.values() if c.condition_id == CONDITION)
    # The unrestricted engine supplies actual paths, including crossing moves
    # whose endpoints are no closer. Restoring the real rider must remove them.
    del actor.conditions[held.instance_id]
    unrestricted = [c for c in engine.legal_candidates() if c.kind.value == 'MOVE']
    actor.conditions[held.instance_id] = held
    initial = engine.grid.distance_ft(actor.position, protected)
    crossing = [c for c in unrestricted if engine.grid.distance_ft(c.destination, protected) >= initial
        and any(engine.grid.distance_ft(p, protected) < initial for p in c.canonical_path)]
    assert crossing, 'Fixture must contain a path that defeats an endpoint-only check'
    legal = [c for c in engine.legal_candidates() if c.kind.value == 'MOVE']
    assert legal
    # Route selection may now choose a different equal-cost path for the same
    # endpoint/candidate id. Enforce the actual bound path, not the old id.
    by_id = {c.candidate_id: c for c in legal}
    for old in crossing:
        if old.candidate_id in by_id:
            assert by_id[old.candidate_id].canonical_path != old.canonical_path
    for candidate in legal:
        distances = [engine.grid.distance_ft(actor.position, protected),
                     *(engine.grid.distance_ft(p, protected) for p in candidate.canonical_path)]
        assert all(after >= before for before, after in zip(distances, distances[1:]))


def test_no_approach_rejects_an_approach_after_moving_farther_away():
    from types import SimpleNamespace
    from combat.gate2_runtime_models import Position
    from combat.ext.move_limits import gate

    engine, _ = H._axes_cast(['TAL_AXES_POLEAXE_GATE'],
        STRIKE + 'Hook + Poleaxe Gate: Hold Off')
    actor = H._foe(engine)
    actor.position = Position(x=6, y=6)
    # Both traversed cells are at least the starting distance away, but the
    # second step approaches after the first stepped away.
    path = [actor.position, Position(x=7,y=6), Position(x=6,y=7)]
    candidate = SimpleNamespace(kind='MOVE', destination=path[-1], canonical_path=path)
    assert gate(engine, actor, candidate, None) is False
    candidate.canonical_path = [actor.position, Position(x=7,y=6), Position(x=7,y=7)]
    candidate.destination = candidate.canonical_path[-1]
    assert gate(engine, actor, candidate, None) is None


@pytest.mark.parametrize('saved', [False, True])
def test_fragile_charm_breaks_on_multiple_type_save_without_damage(saved):
    """Select the intended creature using the reviewed Beauty choice transport
    (fix/hunt26 b4670368, FIX26r.review.md: explicit self recipients now stay
    selected; R23 21d34259 retained explicit Beauty target picks).
    """
    engine = _beauty_arena(['tianxia.talent.beauty.beauty_beyond_form', 'ASH_TAL_ASHEN_BURIAL'],
        dc=FAIL, extra_spheres=('tianxia.sphere.ash',))
    _picks(engine, [H.FOE])
    _act(engine, ME, 'Beauty Beyond Form')
    engine.set_reaction_provider(None)
    foe = engine.state.actors[H.FOE]
    assert 'typed.charmed' in _conds(foe)
    for kind in ('FIRE', 'NECROTIC', 'PSYCHIC'):
        engine._add_modifier(foe, 'test:immunity', 'damage_immunity', 'ADD', kind,
            'ALWAYS', expires_on='UNTIL_REMOVED')
    foe.saving_throws['STR'] = 100 if saved else -100
    before = foe.current_hp
    events = _act(engine, ME, 'Ashen Burial', foe.entity_id)
    saves = [e for e in events if e.event_type == 'SAVE_ROLLED' and e.actor_id == foe.entity_id]
    assert saves and saves[0].payload['success'] == saved
    assert foe.current_hp == before
    assert not any(e.payload.get('hp_damage') or e.payload.get('temporary_hp_absorbed')
        for e in events if e.event_type == 'DAMAGE_COMMITTED' and foe.entity_id in e.target_ids)
    assert 'typed.charmed' not in _conds(foe)


def test_ends_war_recast_rewrite_fate_failure_never_grants_immunity():
    from combat.gate2_runtime_models import ReactionDecision

    rewrite = 'tianxia.subpath.qi.divination_cultivator.feature.rewrite_fate'
    from combat.gate4_engine import Gate4ControllerEngine
    sheet = H._sheet(BEAUTY, ['tianxia.talent.beauty.beauty_that_ends_war', rewrite], H.AXE_KIT,
        dc=FAIL, cl=18)
    sheet['ability_scores_and_statistics']['primary_resource'] = {'name':'Qi', 'maximum':60}
    bundles = [compile_character(sheet, actor_id=ME, reaction_plan={'ask':True}),
        compile_character(H._sheet(None, [], H.AXE_KIT), actor_id=H.FOE)]
    engine = Gate4ControllerEngine(H.ROOT, match_seed='R3I-REWRITE', typed_bundles=bundles,
        roster_setup={'primary_actor_ids':[ME,H.FOE], 'team_by_actor':{ME:'team:a',H.FOE:'team:b'},
            'starting_positions':{ME:{'x':3,'y':6},H.FOE:{'x':4,'y':6}}})
    _begin_turn(engine, ME)
    engine.typed_ask_reactors = {ME}
    # The first cast uses the raw failure. The recast uses the compiled reaction.
    engine.set_reaction_provider(lambda r: (ReactionDecision(checkpoint=r['checkpoint'],
        reactor_id=r['reactor_id'], reaction_source_id=r['reaction_source_id'], selection='DECLINE'), None))
    _act(engine, ME, 'Beauty That Ends War', H.FOE)
    foe = engine.state.actors[H.FOE]
    assert 'typed.charmed' in _conds(foe)
    foe.saving_throws['WIS'] = 100
    requests = []

    def answer(request):
        if request['reaction_source_id'] != 'reaction:typed.' + rewrite:
            return None, None
        requests.append(request)
        return ReactionDecision(checkpoint=request['checkpoint'], reactor_id=ME,
            reaction_source_id=request['reaction_source_id'], selection='USE'), None

    engine.set_reaction_provider(answer)
    events = _act(engine, ME, 'Beauty That Ends War', foe.entity_id)
    assert requests
    # SAVE_ROLLED now reports the final rewritten outcome, while the raw
    # total still proves the foe would have succeeded without Rewrite Fate.
    saves = [e for e in events if e.event_type == 'SAVE_ROLLED' and e.actor_id == foe.entity_id]
    assert any(e.payload['total'] >= e.payload['dc'] and not e.payload['success'] for e in saves)
    assert any(e.event_type == 'REACTION_RESOLVED' and e.source_definition_id == rewrite for e in events)
    assert 'typed.charmed' in _conds(foe)
    assert 'typed.resist_ability' not in _conds(foe)
    assert not any(e.event_type == 'CONDITION_APPLIED' and e.payload['condition_id'] == 'condition:typed.resist_ability' for e in events)
    assert any(c.display_name == 'Beauty That Ends War' and foe.entity_id in c.target_ids
        for c in engine.legal_candidates()) is False  # this cast spent the Action
    engine.state.actors[ME].action_available = True
    assert any(c.display_name == 'Beauty That Ends War' and foe.entity_id in c.target_ids for c in engine.legal_candidates())


@pytest.mark.parametrize('initial_dc,final', [(PASS,'failure'), (FAIL,'success')])
def test_ends_war_recast_immunity_matches_final_outcome(initial_dc, final):
    engine, _ = _beauty_cast('beauty_that_ends_war', 'Beauty That Ends War')
    foe = engine.state.actors[H.FOE]
    action = next(a for a in engine.action_catalog.values() if a.owner_id == ME and a.display_name == 'Beauty That Ends War')
    action.parameters['typed']['numbers']['save_dc'] = initial_dc
    engine._typed_roll_outcome = {foe.entity_id: final}
    events = _act(engine, ME, 'Beauty That Ends War', foe.entity_id)
    immunity = [c for c in foe.conditions.values() if c.condition_id == 'condition:typed.resist_ability']
    assert len(immunity) == (1 if final == 'success' else 0)
    applied = [e for e in events if e.event_type == 'CONDITION_APPLIED' and e.payload['condition_id'] == 'condition:typed.resist_ability']
    assert len(applied) == len(immunity)
    from combat.typed_executor import active_save_pending
    assert not active_save_pending(engine, action.source_definition_id, foe.entity_id)


def test_axe_guard_break_applies_to_oa_during_defenders_reaction_step():
    from combat import typed_reactions
    from combat.gate4_engine import Gate4ControllerEngine
    from combat.gate2_runtime_models import ActionIntent, ReactionDecision, Position

    defender, third = H.FOE, 'actor:factory.third'
    bundles = [_axes([], dc=FAIL),
        # Shield training is named directly: the shield kit lives in this file, not in a rider harness.
        compile_character(H._sheet(BEAUTY, ['tianxia.talent.beauty.unapproachable_poise', 'tianxia.talent.equipment.shield_training'],
            SHIELD_KIT, dc=FAIL), actor_id=defender, reaction_plan={'ask':True}),
        compile_character(H._sheet(None, [], H.AXE_KIT), actor_id=third)]
    engine = Gate4ControllerEngine(H.ROOT, match_seed='R3I-GUARD-OA', typed_bundles=bundles,
        roster_setup={'primary_actor_ids':[ME,defender,third],
            'team_by_actor':{ME:'team:a',third:'team:a',defender:'team:b'},
            'starting_positions':{ME:{'x':3,'y':6},defender:{'x':4,'y':6},third:{'x':5,'y':6}}})
    _begin_turn(engine, defender)
    _act(engine, defender, 'Catch the Eye', third)
    _begin_turn(engine, ME)
    engine.state.actors[defender].armor_class = -50
    _act(engine, ME, STRIKE + 'Split Guard', defender)
    assert 'typed.guard_broken' in _conds(engine.state.actors[defender])
    engine.typed_ask_reactors = {defender}
    steps = []

    def answer(request):
        if request['reaction_source_id'] == 'choice:needle.rider_step':
            steps.append(request)
            ids = ('cell:4,8',)
        else:
            ids = ()
        return ReactionDecision(checkpoint=request['checkpoint'], reactor_id=request['reactor_id'],
            reaction_source_id=request['reaction_source_id'], selection='USE', option_ids=ids), None

    engine.set_reaction_provider(answer)
    candidate = next(c for c in engine.legal_candidates() if c.kind.value == 'END_TURN')
    intent = ActionIntent(intent_id='third-off-turn-attack', actor_id=ME,
        decision_id=candidate.decision_id, candidate_id=candidate.candidate_id, state_version=candidate.state_version)
    # Another creature's off-turn attack provokes the marked defender's actual
    # Poise reaction step. The step avoids that attacker, but provokes our axe OA
    # while the axe user's current-turn Split Guard window is still active.
    before = len(engine.events)
    engine._active_intent = intent
    try:
        typed_reactions.opportunity_attack(engine, engine.state.actors[third], engine.state.actors[defender], intent)
    finally:
        engine._active_intent = None
    events = engine.events[before:]
    assert steps and engine.state.actors[defender].position == Position(x=4,y=8)
    assert engine.state.current_actor_id == ME
    oa = [e for e in events if e.event_type == 'ATTACK_ROLLED' and e.actor_id == ME]
    assert len(oa) == 1
    assert engine.action_catalog[oa[0].source_definition_id].display_name == 'Opportunity Attack'
    assert oa[0].payload['target_ac'] == -52
    assert 'typed.guard_broken' not in _conds(engine.state.actors[defender])
    # It was consumed by that OA, so the following axe attack faces Shield AC.
    events = _act(engine, ME, 'Fu (Short Axe) thrown', defender)
    assert _ac_seen(events) == [-50]


def test_guard_weapon_kind_is_independent_of_attack_labels():
    from combat.gate2_runtime_models import ActionDefinition

    engine = _shield_duel([])
    H._use(engine, STRIKE + 'Split Guard', target=H.FOE)
    saber = compile_character(H._sheet(None, [], {'starting_kit':{'items':[
        {'item_id':'tianxia.mortal.weapon.dao', 'quantity':1}]} }), actor_id=ME)
    row = next(a for a in saber['action_catalog'] if a['parameters'].get('typed', {}).get('source') == 'tianxia.mortal.weapon.dao'
               and '#' not in a['source_definition_id'] and '.weapon.' in a['source_definition_id'] and a['economy'] == 'ACTION')
    # Labels are presentation fixtures; both attacks retain their compiled items.
    action = ActionDefinition.model_validate({**row, 'display_name':'Axe-looking saber attack'})
    engine.action_catalog[action.source_definition_id] = action
    engine.state.actors[ME].action_ids = (*engine.state.actors[ME].action_ids, action.source_definition_id)
    assert _ac_seen(_act(engine, ME, action.display_name, H.FOE)) == [-50]
    assert 'typed.guard_broken' in _conds(engine.state.actors[H.FOE])
    axe = next(a for a in engine.action_catalog.values() if a.owner_id == ME and a.display_name == 'Fu (Short Axe) attack')
    axe = axe.model_copy(update={'display_name':'Plain strike'})
    engine.action_catalog[axe.source_definition_id] = axe
    assert _ac_seen(_act(engine, ME, axe.display_name, H.FOE)) == [-52]
    assert 'typed.guard_broken' not in _conds(engine.state.actors[H.FOE])
