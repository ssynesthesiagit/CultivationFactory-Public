"""The computer's fighters: what one move is worth to them (combat/ai_worth.py), and what they know when they choose.

Each case plays a real fight between two made-up characters and looks at the move that is chosen, not at its numbers.
"""
import pytest

from combat import ai_tactics, placement_menu
from combat.action_text import BONUS_ACTION, SELF_ACTION, way_out
from combat.ai_worth import Worth
from combat.carry import lay_down
from combat.daoheart.past import about, person
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_context import build_decision_context
from combat.gate4_controller import LocalDeterministicController
from combat.gate4_models import LocalControllerPolicy
from combat.gate5_service import CombatService
from combat.tactics import TacticsController
from combat.target_knowledge import personal_memory
from combat.typed_executor import rules
from combat.work_budget import WorkBudget
from factory_authoring.aspect_dao import character_dao, controller_policy, sheet_dao
from tests.ai_tiers_native_support import ROOT, OWNER, FOE, fight, context_for, selected
from tests.persistence_support import replays

BESIDE = {"x": 4, "y": 6}
FAR = {"x": 10, "y": 5}
AIR_BERSERKER = {"tianxia.aspect.air": 42, "tianxia.aspect.berserker": 12}
ALCHEMIST = ["tianxia.talent.alchemy.court_of_the_three_legged_cauldron_alchemy_domain"]
DARK_SCOUNDREL = {"tianxia.aspect.dark": 8, "tianxia.aspect.scoundrel": 5}


def spent(session):
    actor = session.engine.state.actors[OWNER]
    actor.action_available = actor.bonus_action_available = False
    return actor


# ---- what it does
@pytest.mark.parametrize("bonus, quick, expected", [(0, False, [SELF_ACTION]), (1, False, [BONUS_ACTION, "walk"]), (0, True, [BONUS_ACTION, "walk"])])
def test_held_away_from_everybody_it_breaks_free_and_then_walks_up(tmp_path, bonus, quick, expected):
    combat, _, session = fight(tmp_path, melee=True, foe_at={"x": 7, "y": 5})
    engine, actor, done = session.engine, session.engine.state.actors[OWNER], []
    rule = {**rules()["conditions"]["restrained"], "quick_escape": quick}
    engine._apply_condition(actor, "condition:typed.restrained", "action:typed.test", FOE, expires_on="UNTIL_REMOVED", data={"rule": rule})
    engine._apply_condition(actor, "condition:typed.escape_option", "action:typed.test", FOE, expires_on="UNTIL_REMOVED",
                            data={"guards": list(actor.conditions), "kind": "check", "abilities": ["STR"], "dc": 1, "bonus": bonus})
    for _step in expected:
        choice, candidate = selected(context_for(combat, session))
        engine.execute_intent(choice.intent)
        done.append(candidate.source_definition_id if candidate.kind != "MOVE" else "walk")
    assert done == expected and not actor.conditions


@pytest.mark.parametrize("held", [False, True])
def test_getting_out_is_weighed_by_what_the_hold_costs(tmp_path, held):
    combat, _, session = fight(tmp_path, melee=True, foe_at={"x": 7, "y": 5})
    engine, actor = session.engine, session.engine.state.actors[OWNER]
    engine._apply_condition(actor, "condition:typed.mark.toll", "action:typed.test", FOE, expires_on="UNTIL_REMOVED",
                            data={"rule": rules()["conditions"]["restrained"]} if held else {})
    engine._apply_condition(actor, "condition:typed.escape_option", "action:typed.test", FOE, expires_on="UNTIL_REMOVED",
                            data={"guards": list(actor.conditions), "kind": "certain",
                                  "on_success": [{"type": "damage", "applies_to": "target", "flat": actor.current_hp // 20}]})
    assert (selected(context_for(combat, session))[1].source_definition_id == SELF_ACTION) is held


def test_the_strongest_affordable_strike_is_used_paid_and_saved(tmp_path):
    combat, mid, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART"], foe_at=FAR)
    combat.controller = LocalDeterministicController()  # the scores alone, without the character's own taste
    before = session.engine.state.actors[OWNER].resources["resource:core.qi"]
    combat.set_controller_mode(mid, actor_id=OWNER, controller_mode="LOCAL_AUTO")
    result = combat.local_step(mid)
    assert result["status"] == "COMMITTED"
    assert "Dao: Fire" in result["record"]["explanation"] and "Fireball" in result["record"]["explanation"]
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert loaded.engine.state.actors[OWNER].resources["resource:core.qi"] < before
    assert replays(loaded)


@pytest.mark.parametrize("flight, foe_at", [(False, {"x": 9, "y": 5}), (True, {"x": 4, "y": 6, "z": 4})])
def test_it_goes_to_an_enemy_it_can_strike_and_then_does_not_pace(tmp_path, flight, foe_at):
    combat, _, session = fight(tmp_path, melee=True, flight=flight, foe_at=foe_at)
    actor, foe = (session.engine.state.actors[key] for key in (OWNER, FOE))
    before = session.engine._distance_actor_to_actor(actor, foe)
    for _step in range(4):
        choice, candidate = selected(context_for(combat, session))
        if candidate.kind != "MOVE":
            break
        assert (candidate.metadata.get("movement_mode") == "fly") is flight
        session.engine.execute_intent(choice.intent)
        after = session.engine._distance_actor_to_actor(actor, foe)
        assert after < before
        before = after
    assert FOE in candidate.target_ids and before <= 5
    spent(session)
    assert selected(context_for(combat, session))[1].kind == "END_TURN"


@pytest.mark.parametrize("lies_at", [(1, 5), (3, 3)], ids=["in_view_of_the_enemy", "behind_a_pillar"])
def test_it_fetches_the_weapon_it_threw(tmp_path, lies_at):
    """Whoever had thrown its last dagger stood still, or went on with bare hands, until the rounds ran out."""
    combat, _, session = fight(tmp_path, melee=True)
    engine = session.engine
    actor = engine.state.actors[OWNER]
    pick = next(aid for aid in actor.action_ids if aid.endswith(".pickup"))
    start, actor.position = actor.position, Position(x=lies_at[0], y=lies_at[1])
    lay_down(engine, actor, {"key": "jian", "name": "Jian", "weapon_action": pick.removesuffix(".pickup")}, "test:thrown")
    actor.position = start
    done = []
    for _step in range(2):
        choice, candidate = selected(context_for(combat, session))
        done.append(candidate.source_definition_id)
        engine.execute_intent(choice.intent)
    assert done == ["system:combat.movement", pick]


def test_it_walks_toward_an_enemy_from_the_other_end_of_a_large_map(tmp_path):
    combat, _, session = fight(tmp_path, melee=True, arena_id="battlefield:map.builtin-frontier-fortress-wall", bench_starts=True)
    actor, foe = (session.engine.state.actors[key] for key in (OWNER, FOE))
    before = session.engine._distance_actor_to_actor(actor, foe)
    for _step in range(3):
        choice, candidate = selected(context_for(combat, session))
        if candidate.kind == "END_TURN":
            break
        session.engine.execute_intent(choice.intent)
    assert before > 250 and session.engine._distance_actor_to_actor(actor, foe) <= before - 25


@pytest.mark.parametrize("hit_points", [60, 1])
def test_alone_it_strikes_rather_than_dodges(tmp_path, hit_points):
    combat, _, session = fight(tmp_path, melee=True, foe_at=BESIDE)
    session.engine.state.actors[OWNER].current_hp = hit_points
    context = context_for(combat, session)
    _, candidate = selected(context)
    assert context.tactics["actions"][candidate.source_definition_id]["attack"]


def test_what_already_strengthens_it_is_not_used_again(tmp_path):
    art = "tianxia.talent.metal.iron_bone_internal_method_hundred_needles_fan#iron_bone_internal_method"
    combat, _, session = fight(tmp_path, [art], melee=True, foe_at=FAR)
    actor = session.engine.state.actors[OWNER]
    used = []
    for _step in range(3):
        actor.action_available = False
        actor.bonus_action_available = True  # it could pay for it again
        choice, candidate = selected(context_for(combat, session))
        if candidate.kind == "END_TURN":
            break
        used.append(candidate.source_definition_id)
        session.engine.execute_intent(choice.intent)
    assert sum(source.endswith("iron_bone_internal_method") for source in used) == 1, used


@pytest.mark.parametrize("player", (LocalDeterministicController, TacticsController))
def test_the_great_form_is_taken_at_once_and_saved_only_while_more_fights_follow(tmp_path, player):
    form = "tianxia.talent.dark.night_sovereign_incarnation_sovereign_form"
    combat, _, session = fight(tmp_path, [form], melee=True, foe_at=FAR)
    actor = session.engine.state.actors[OWNER]

    def takes_it(more_fights, hit_points, foe):
        session.engine.more_fights, actor.current_hp, session.engine.state.actors[FOE].current_hp = more_fights, hit_points, foe
        context = context_for(combat, session)
        chosen = player().choose_primary_action(context).intent.candidate_id
        return next(c for c in context.legal_candidates if c.candidate_id == chosen).source_definition_id.endswith("sovereign_form")

    whole = actor.maximum_hp
    cases = (False, whole, whole // 3), (True, whole, whole // 3), (True, whole, whole), (True, whole // 3, whole // 3)
    assert [takes_it(*case) for case in cases] == [True, False, True, True]


def test_finishing_a_foe_beats_hurting_a_fresh_one(tmp_path):
    combat, _, session = fight(tmp_path, melee=True, foe_at=BESIDE)
    context = context_for(combat, session)
    worth = Worth(context)
    foe = worth.foes[0]
    fresh = worth.harm(10, foe)
    worth.life[foe.entity_id][0] = 10
    assert worth.harm(10, foe) > 2 * fresh


@pytest.mark.parametrize("controller", [LocalDeterministicController, TacticsController])
def test_harm_that_was_seen_to_do_nothing_is_not_tried_again(tmp_path, controller):
    """It went on burning a foe whom no fire can hurt, round after round, with a blade in its hand."""
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART"], melee=True)
    engine, me = session.engine, session.engine.state.actors[OWNER]
    engine.typed_passive_rows[FOE] = [{"block": "defense", "kind": "immunity", "damage_types": ["FIRE"], "feature_id": "test:fireproof"}]

    def choice():
        context = context_for(combat, session)
        intent = controller().choose_primary_action(context).intent
        return intent, next(c for c in context.legal_candidates if c.candidate_id == intent.candidate_id)
    intent, burns = choice()
    assert "FIREBALL" in burns.source_definition_id  # nobody has told it
    engine.execute_intent(intent)
    me.action_available = True
    assert "FIRE" not in choice()[1].source_definition_id


def test_an_art_without_a_weapon_of_its_own_can_be_weighed(tmp_path, monkeypatch):
    """It takes the weapon of the strike, so its data name none: whoever had seen a foe withstand something stopped in the middle of a fight."""
    combat, _, session = fight(tmp_path, ["tianxia.talent.spear.core_piercing_supremacy#formation_piercing_point"], foe_at=FAR,
                             extra_items=["tianxia.mortal.weapon.qiang"])
    monkeypatch.setattr(ai_tactics, "_withstood", lambda *_: {FOE: {"PIERCING"}})
    context = context_for(combat, session)
    assert any("Spear Light" in c.display_name for c in context.legal_candidates)
    assert selected(context)[0].intent


def test_a_way_out_is_weighed_by_the_bonus_it_names(tmp_path):
    """Whoever is poison mist has an escape by Strength and one by Dexterity, each with its own bonus, and stopped at the first look."""
    combat, _, session = fight(tmp_path, ["tianxia.talent.poison.core_venom_formulas_cultivation_severing_toxin#miasma_form"], foe_at=BESIDE)
    engine, me = session.engine, session.engine.state.actors[OWNER]
    engine._apply_condition(me, "condition:typed.grappled", "action:typed.test", FOE, expires_on="UNTIL_REMOVED",
                            data={"rule": rules()["conditions"]["grappled"], "escape_dc": 12})
    ways = [a for a in engine.action_catalog.values() if a.owner_id == OWNER and a.display_name.startswith("Escape grapple: ")]
    assert [way_out(engine, me, a)[0] for a in ways] == [(9 + a.parameters["typed"]["effects"][0]["bonus"]) / 20 for a in ways] and len(ways) == 2


def test_an_enemy_who_is_down_is_neither_an_aim_nor_a_danger(tmp_path):
    # Without this a fighter goes on tripping and stunning somebody who has already fallen, and walks around them.
    combat, _, session = fight(tmp_path, melee=True, foe_at=BESIDE)
    fallen = session.engine.state.actors[FOE]
    fallen.current_hp, fallen.temporary_hp = 0, 12  # borrowed life does not put anybody back on their feet
    context = context_for(combat, session)
    worth, at_it = Worth(context), [c for c in context.legal_candidates if FOE in c.target_ids]
    assert at_it and max(sum(worth.ability(c).values()) for c in at_it) <= 0
    assert worth.here == 0


def test_a_creature_is_called_near_the_enemy_it_shall_strike(tmp_path):
    combat, _, session = fight(tmp_path, ["PUPPETRY_BASE_RAISE_THE_VESSEL"], foe_at=FAR)
    owner, foe = (session.engine.state.actors[key] for key in (OWNER, FOE))
    owner.action_available = False
    choice, called = selected(context_for(combat, session))
    assert called.display_name.startswith("Raise the Vessel")
    feet = session.engine.grid.distance_ft
    assert feet(choice.intent.placement_destination, foe.position) < feet(owner.position, foe.position)


def test_the_last_point_of_a_pool_is_dearer_than_the_one_before(tmp_path):
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART"], foe_at=FAR)
    worth = Worth(context_for(combat, session))
    held = worth.actor.resources["resource:core.qi"]
    assert worth.cost([("resource:core.qi", held)]) - worth.cost([("resource:core.qi", held - 1)]) >= 60


def test_a_healing_art_is_never_used_on_a_foe(tmp_path):
    combat, _, session = fight(tmp_path, melee=True, foe_at=BESIDE)
    context = context_for(combat, session)
    strike = next(c for c in context.legal_candidates if FOE in c.target_ids)
    context.tactics["actions"][strike.source_definition_id].update(damage=0, attack=False, heals=True)
    worth = Worth(context)
    assert sum(worth.ability(strike).values()) < 0


def test_an_aegis_or_a_cleansing_goes_on_its_own_side(tmp_path):
    combat, _, session = fight(tmp_path, ["PROTECTION_BASE_AEGIS", "PROTECTION_BASE_ARMORED_AEGIS", "LIFE_BASE_PURIFY_THE_PULSE"], foe_at=BESIDE)
    context = context_for(combat, session)
    worth = {(c.display_name, c.target_ids): sum(Worth(context).ability(c).values()) for c in context.legal_candidates}
    for name in ("Aegis: Armored Aegis", "Purify the Pulse: Remove Poisoned", "Purify the Pulse: Remove a disease"):
        assert worth[(name, (FOE,))] <= 0 < worth[(name, (OWNER,))], name


def test_what_harms_is_never_worth_using_on_a_friend(tmp_path):
    combat, _, session = fight(tmp_path, ALCHEMIST, foe_at=BESIDE)
    actors = session.engine.state.actors
    actors[FOE].team_id = actors[OWNER].team_id
    actors[FOE].current_hp = 5
    context = context_for(combat, session)
    worth = {c.display_name: sum(Worth(context).ability(c).values()) for c in context.legal_candidates if FOE in c.target_ids}
    assert worth["Field Formula: Corrosive Dregs"] < 0 < worth["Field Formula: Medicinal Smoke"]


def test_what_binds_is_no_preparation_for_its_own_side(tmp_path):
    """Catches: the computer chaining itself or its friend, because a binding harms no Hit Points."""
    combat, _, session = fight(tmp_path, ["tianxia.talent.chains.twin_tether_chain_gang_method_tether_prison"], foe_at=BESIDE)
    actors = session.engine.state.actors
    actors[FOE].team_id = actors[OWNER].team_id
    context = context_for(combat, session)
    worth = {(c.display_name, c.target_ids): sum(Worth(context).ability(c).values()) for c in context.legal_candidates
             if c.display_name in ("Set the Tether", "Twin Tether", "Chain Gang Method")}
    assert {target for _, (target,) in worth} == {OWNER, FOE} and max(worth.values()) < 0


def test_two_daos_go_to_different_places(tmp_path):
    combat, _, session = fight(tmp_path, ["FIRE_BASE_IGNITE"])
    spent(session)
    context = context_for(combat, session)
    places = []
    for aspects in (AIR_BERSERKER, DARK_SCOUNDREL):
        dao = character_dao(aspects)
        policy = LocalControllerPolicy.model_validate(controller_policy(dao, OWNER))
        choice, candidate = selected(context.model_copy(update={"policy": policy}))
        assert "Dao: " + dao["primary_aspect"] in choice.record.explanation
        places.append((candidate.kind, candidate.destination))
    assert places[0] != places[1]


def test_what_a_life_has_shown_leads_the_dao():
    sheet = {"nature": AIR_BERSERKER}
    born, lived = (controller_policy(sheet_dao({**sheet, **more}), OWNER) for more in ({}, {"lived": {"nature": "gen", "lead": "tianxia.aspect.berserker"}}))
    assert born["role"][:2] == ("Dao: Air / Berserker", "default posture: Zhen / Thunder")
    assert lived["role"][:2] == ("Dao: Berserker / Air", "default posture: Gen / Mountain")
    assert lived["dao_aspects"][0] == "tianxia.aspect.berserker" and lived["action_priorities"]["system:combat.dodge"] > born["action_priorities"]["system:combat.dodge"]


# ---- what it knows
def test_what_it_cannot_see_does_not_change_its_choice(tmp_path):
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART", "FIRE_TAL_FLAME_LASH"])
    engine = session.engine
    foe = engine.state.actors[FOE]
    engine._apply_condition(foe, "condition:typed.invisible", "test:concealment", FOE, expires_on=None)
    first = context_for(combat, session)
    foe.position = Position(x=15, y=5)
    foe.current_hp, foe.armor_class = 1, 99
    foe.resources["resource:core.qi"] = 999
    second = context_for(combat, session)
    assert first.actors == second.actors and first.tactics == second.tactics
    assert selected(first)[0].intent.candidate_id == selected(second)[0].intent.candidate_id


def test_what_only_its_side_has_seen_is_not_its_own_knowledge(tmp_path):
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART"])
    engine = session.engine
    viewer, foe = engine.state.actors[OWNER], engine.state.actors[FOE]
    engine._apply_condition(foe, "condition:typed.invisible", "test:concealment", FOE, expires_on=None)
    engine.events = [e.model_copy(update={"payload": {k: v for k, v in e.payload.items()
                     if k != "personal_observations"}}) for e in engine.events]
    contexts = []
    for seen_at in (Position(x=14, y=4), Position(x=17, y=8)):
        engine.state.observations[viewer.team_id] = {FOE: seen_at}
        contexts.append(context_for(combat, session))
    assert not contexts[0].own_knowledge.creatures
    assert contexts[0].actors == contexts[1].actors
    assert selected(contexts[0])[0].intent.candidate_id == selected(contexts[1])[0].intent.candidate_id


def test_what_it_saw_is_saved_with_the_last_event_of_a_fight(tmp_path):
    combat, mid, session = fight(tmp_path, maximum_rounds=1, start_turn=False)
    for index in range(2):
        end = next(c for c in session.engine.legal_candidates() if c.kind == "END_TURN")
        session.submit_intent(ActionIntent(intent_id=f"terminal:end:{index}", decision_id=end.decision_id,
            candidate_id=end.candidate_id, state_version=end.state_version, actor_id=end.actor_id),
            primary_decision_record=None, reaction_provider=None)
    ended = session.engine.events[-1]
    assert ended.event_type == "MATCH_ENDED" and "personal_observations" in ended.payload
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert replays(loaded)
    assert personal_memory(loaded.engine) == personal_memory(session.engine) and personal_memory(loaded.engine)[1][OWNER]["creatures"]


# Why: harm an area deals later (a turn that starts on it, a step across it) counts when the area is laid, and only where it can hurt.
@pytest.mark.parametrize("ground", ["stone", "wood"])
def test_an_area_that_hurts_later_is_worth_laying(tmp_path, ground):
    combat, _, session = fight(tmp_path, ["tianxia.talent.source.light_between_the_seals"], foe_at=FAR)
    combat.controller = LocalDeterministicController()
    session.engine.battlefield_document = {"base_ground": ground, "grounds": []}
    assert selected(context_for(combat, session))[1].display_name.startswith("Light Between the Seals") is (ground == "stone")


# ---- how it works
def test_a_prone_flier_stands_up_before_it_plans_its_flight(tmp_path):
    combat, _, session = fight(tmp_path, ["AIR_BASE_WIND_LASH"], flight=True, foe_at={"x": 3, "y": 7})
    engine = session.engine
    engine._apply_condition(engine.state.actors[OWNER], "condition:typed.prone", "test:posture", OWNER, expires_on=None)
    choice, chosen = selected(context_for(combat, session))
    assert "standing_cost_ft" in chosen.metadata
    engine.execute_intent(choice.intent)
    after = context_for(combat, session)
    assert any(c.metadata.get("flight_tactics") for c in after.legal_candidates if c.kind == "MOVE")


def test_a_spent_work_budget_keeps_every_area_ability_and_every_square(tmp_path, monkeypatch):
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART"], foe_at=FAR)
    engine = session.engine
    policy, _ = combat.policies.for_actor(OWNER)
    context = build_decision_context(engine, policy, for_ai=True, placement_previews=False)
    roots = [c for c in context.legal_candidates if c.metadata.get("placement_picker")]
    cells, looked = placement_menu.cells, []

    def counted(engine, root, *, squares):
        looked.extend(squares)
        return cells(engine, root, squares=squares)
    monkeypatch.setattr(placement_menu, "cells", counted)
    bounded = placement_menu.annotate(engine, context, budget=WorkBudget(0))
    assert roots and [c.candidate_id for c in bounded.legal_candidates] == [c.candidate_id for c in context.legal_candidates]
    assert all(c.metadata.get("placement_evaluation") for c in bounded.legal_candidates if c.metadata.get("placement_picker"))
    assert 0 < len(looked) <= len(roots) * (len(context.actors) + 1), "it looks no further after the budget is spent"
    assert placement_menu.exact(engine, roots[0], Position(x=FAR["x"] - 1, y=FAR["y"], z=0)) is not None


# ---- what it keeps from earlier fights
def test_whoever_was_struck_down_remembers_by_whom_but_not_after_a_friendly_bout(tmp_path):
    combat, mid, _ = fight(tmp_path, melee=True, foe_at=BESIDE, foe_hp=1)
    for actor in (OWNER, FOE):
        combat.set_controller_mode(mid, actor_id=actor, controller_mode="LOCAL_AUTO")
    story = type(combat)(combat.source_root, combat.userdata_root).controller  # at the board a fight runs in a process of its own
    story.canon(mid, {})
    while (engine := combat._load_session(mid).engine).state.terminal_result is None:
        combat.local_step(mid, include_match=False)
    pages = story.remember(engine); page = pages[person(FOE)]
    assert any(pages[person(OWNER)]["feeling"]), "what it felt in that process came back to the Story"
    assert page["won"] == -1 and about([page], [OWNER])[1][OWNER]["felled"]
    assert "felled" not in about([{**page, "bout": True}], [OWNER])[1][OWNER]


# ---- how well it plays
def test_a_fights_level_counts_for_the_computer_and_not_for_a_suggestion(tmp_path, monkeypatch):
    combat, mid, session = fight(tmp_path)
    combat._write_metadata(mid, {**combat._read_metadata(mid, session), "computer_skill": {OWNER: 1}})
    asked = []
    for who, player in (("daoheart", combat.controller), ("tactics", combat.tactics)):
        monkeypatch.setattr(player, "choose_primary_action", lambda ctx, skill=None, who=who, choose=player.choose_primary_action:
                            asked.append((who, skill)) or choose(ctx, **({"skill": skill} if skill else {})))
    for mode in ("MANUAL", "LOCAL_AUTO"):
        combat.set_controller_mode(mid, actor_id=OWNER, controller_mode=mode)
        session = combat._load_session(mid)
        combat._local_choice(session, combat._legal_candidates(session, knowledge_only=True))
    assert asked == [("tactics", None), ("daoheart", 1)]


def test_a_fighter_gets_in_reach_before_paying_for_a_stance_and_its_strike():
    from combat.gate4_policy import PolicyLibrary
    from tests.h1_support import duel, FOE

    engine = duel("tianxia.talent.phasing.phase_shear_strike", cl=10, primary="Chakra")
    foe = engine.state.actors[FOE]
    foe.current_hp = foe.maximum_hp = 100
    foe.position = foe.position.model_copy(update={"x": 9})
    policy = PolicyLibrary(ROOT).fallback()
    for expected in ("MOVE", "Slip the Body", "Phase-Shear Strike"):
        choice, move = selected(build_decision_context(engine, policy, for_ai=True))
        assert (move.kind if move.kind == "MOVE" else move.display_name) == expected
        engine.execute_intent(choice.intent)


def test_scouting_does_not_cost_the_rest_of_the_fight():
    from combat.gate4_policy import PolicyLibrary
    from tests.test_powers_path_spirit import spirit, press

    fight = spirit()
    policy = PolicyLibrary(ROOT).fallback()
    context = build_decision_context(fight.e, policy, for_ai=True)
    plan = Worth(context)
    project = next(c for c in context.legal_candidates if plan.actions.get(c.source_definition_id, {}).get("bars_offence"))
    assert sum(plan.ability(project).values()) <= 0
    press(fight, project.display_name)
    context = build_decision_context(fight.e, policy, for_ai=True)
    assert context.tactics["actions"][selected(context)[1].source_definition_id]["return_to_body"]


def test_defence_is_worth_using_even_when_it_damages_later():
    from combat.gate4_policy import PolicyLibrary
    from tests.h1_support import duel

    engine = duel("tianxia.talent.blood.blood_emperor_incarnation_vital_tide_apex", cl=15, primary="Stamina")
    context = build_decision_context(engine, PolicyLibrary(ROOT).fallback(), for_ai=True)
    plan = Worth(context)
    form = next(c for c in context.legal_candidates if c.kind == "BONUS_ACTION" and c.metadata.get("expected_damage"))
    parts = plan.ability(form)
    assert not parts["harm"] and sum(parts.values()) > 0  # the blood takes its toll from the next turn on
    assert not plan.actions[form.source_definition_id]["attack"]


def test_a_recent_wound_matters_even_when_there_is_no_target():
    from combat.gate4_policy import PolicyLibrary
    from tests.foundation_fight import Fight, FOE, ME
    from tests.test_mythic_realms import _talents, _turn_of

    f = Fight(_talents("fire", 5)[-2:], cl=23)
    f.foe_hits(f.me.current_hp - 4)
    f.e._apply_condition(f.foe, "condition:typed.invisible", "test:concealment", FOE, expires_on=None)
    _turn_of(f.e, ME)
    context = build_decision_context(f.e, PolicyLibrary(ROOT).fallback(), for_ai=True)
    assert not context.tactics["foes"]
    image = next(c for c in context.legal_candidates if c.display_name == "Unfold Dao Image")
    assert sum(Worth(context).ability(image).values()) > 0


def planned(engine):
    from combat.gate4_policy import PolicyLibrary
    return selected(build_decision_context(engine, PolicyLibrary(ROOT).fallback(), for_ai=True))


def test_a_hold_is_cast_again_once_everybody_has_broken_free():
    """Catches: a computer that guards its concentration on a hold for the rest of the fight when nobody is held any more."""
    from tests.h1_support import duel, script, ME, FOE

    engine = duel("tianxia.talent.air.nothing_underfoot_vector_storm", cl=10)
    actor, foe, chosen = engine.state.actors[ME], engine.state.actors[FOE], []
    for _time in range(2):
        actor.bonus_action_available = False
        script(engine, [1] * 20)
        choice, move = planned(engine)
        engine.execute_intent(choice.intent)
        actor.action_available = True
        chosen += [move.display_name, planned(engine)[1].display_name]
        for condition in [*foe.conditions.values()]:
            engine._remove_condition(foe, condition.condition_id, "test")
    assert [name.startswith("Nothing Underfoot") for name in chosen] == [True, False, True, False], chosen


def test_taking_note_of_a_venom_is_not_worth_a_turn_of_the_fight():
    """Catches: a computer that spends its turns appraising, priced like a blessing, instead of fighting."""
    from tests.h1_support import duel

    engine = duel("POISON_BASE_APPRAISE_THE_VENOM", cl=10)
    assert "Appraise the Venom" in {move.display_name for move in engine.legal_candidates()}
    assert planned(engine)[1].display_name == "Deliver the Dose"


def test_a_blow_that_hangs_on_a_contest_is_worth_its_damage():
    """Catches: a computer that never shoves, because what the won contest deals counts for nothing."""
    from tests.h1_support import duel

    shove = next(move for move in duel("BRUTE_BASE_BRUTAL_SHOVE", cl=10).legal_candidates() if move.display_name == "Brutal Shove")
    assert shove.metadata["expected_damage"] >= 10  # 3d6 at Cultivation Level 10


def test_a_mark_is_worth_what_it_adds_to_later_blows_and_opens_beyond_what_is_at_hand():
    """Catches: a turn given to a mark because of the whole art it makes possible, or a mark that is worth nothing."""
    from tests.h1_support import FOE, duel
    from tests.test_sol175_search import context

    engine = duel(["HARVESTING_GATHERING_BASE_READ_THE_SIGN", *("tianxia.talent.harvesting_gathering." + art for art in (
        "what_the_hill_was_holding", "nothing_left_but_the_pit"))], cl=17)
    beast = engine.state.actors[FOE]
    beast.creature_types, beast.current_hp = ("Beast",), 100
    beast.maximum_hp = 100
    view = context(engine)
    worth = {move.display_name.split(":")[0]: sum(Worth(view).ability(move).values()) for move in view.legal_candidates if move.target_ids == (FOE,)}
    assert worth["Read the Sign"] > worth["Reaping Stroke"]
    assert planned(engine)[1].display_name.startswith("What the Hill Was Holding")


def test_shelter_is_sought_only_from_what_an_enemy_has_shown():
    """Catches: turns and points spent on Resistance to acid against a swordsman, or on giving an enemy Advantage against poison."""
    from combat.gate4_policy import PolicyLibrary
    from tests.h1_support import duel, ME, FOE

    def sheltering(*suffered):
        engine = duel(["tianxia.talent.harvesting_gathering.beast_core_dressing_hazardous_harvest_spirit_sealing_wax#hazardous_harvest",
                       "POISON_BASE_APPRAISE_THE_VENOM", "tianxia.talent.poison.antidote_art_1_cp_on_appraise_the_venom"], cl=10)
        for kind in suffered:
            engine._commit_damage(engine.state.actors[ME], 5, kind, "test", FOE, None, reaction_depth=0)
        context = build_decision_context(engine, PolicyLibrary(ROOT).fallback(), for_ai=True)
        worth = Worth(context)
        named = [(engine.action_catalog[c.source_definition_id].display_name.split(": ")[-1], c) for c in context.legal_candidates if c.source_definition_id in engine.action_catalog]
        return {(name, c.target_ids[0]) for name, c in named if name.startswith(("Resist", "Advantage vs")) and sum(worth.ability(c).values()) > 0}
    assert not sheltering()
    assert sheltering("POISON") == {("Resist Poison", ME), ("Advantage vs Poison", ME)}


def test_what_a_friend_gets_besides_is_no_gain_on_the_enemy_aimed_at():
    """Catches: turns spent reading an enemy's blood because a friend would be made resistant to poison by it."""
    from combat.gate4_policy import PolicyLibrary
    from combat.tactics.exchange import technique
    from combat.tactics.planner import Turn
    from tests.h1_support import duel, FOE

    engine = duel(["POISON_BASE_APPRAISE_THE_VENOM", "tianxia.talent.poison.antidote_art_1_cp_on_appraise_the_venom",
                   "tianxia.talent.poison.mild_inoculation"], cl=10)
    context = build_decision_context(engine, PolicyLibrary(ROOT).fallback(), for_ai=True)
    looks = [c for c in context.legal_candidates if c.target_ids == (FOE,) and "Appraise" in engine.action_catalog[c.source_definition_id].display_name]
    assert looks
    for look in looks:
        assert not Worth(context).ability(look).get("control") and not technique(Turn(context, 5), look).parts.get("control")


def test_an_area_that_stays_is_worth_its_later_turns():
    """Catches: an area that harms only from the next turn on counted as a cost and never as harm to the enemies in it."""
    from tests.h1_support import duel, ME, FOE

    engine = duel("tianxia.talent.hunger.the_long_table_banquet", cl=15)
    actor, foe = engine.state.actors[ME], engine.state.actors[FOE]
    foe.current_hp = foe.maximum_hp = 100
    actor.resources["resource:named.satiety"], actor.bonus_action_available = 3, False
    move = planned(engine)[1]
    assert move.display_name.startswith("The Long Table"), move.display_name


def test_it_closes_the_seal_on_the_point_it_has_laid(monkeypatch):
    """It laid the same Point again and again: what stands on a foe adds nothing, and the mark a row asks for is there."""
    from combat.typed_executor import bears_mark
    from tests.foundation_fight import ME, Fight
    monkeypatch.setattr("combat.control_modes.ai_controlled", lambda engine, chooser: chooser.entity_id == ME)
    fight = Fight(["PRESSURE_POINTS_BASE_TOUCH_THE_POINT", "tianxia.talent.pressure_points.seal_talents_consume_1_point_on_target#breath_seal"])
    seen = []
    for _ in range(2):
        fight.me_hits("Precision Contact")
        seen.append(bears_mark(fight.foe, ME, "Point"))
        fight.next_round()
    assert seen == [True, False]
