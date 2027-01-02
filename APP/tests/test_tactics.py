"""The local player's decisions, from isolated tactical problems to a durable match."""
from __future__ import annotations

from dataclasses import replace
import json

import pytest

from combat.gate2_runtime_models import LegalCandidate, Position
from combat.gate4_models import DecisionContext, LocalControllerPolicy, TeamBehavior, VisibleActor
from combat.gate5_service import CombatService
from combat.computer_players import assignment, effort
from combat.daoheart.skill import ANIMAL
from combat.tactics import TacticsController
from combat.tactics.bearing import Bearing
from combat.tactics.calibration import family, forecast
from combat.tactics.exchange import follow_value, technique
from combat.tactics.planner import Turn
from factory_authoring.aspect_dao import character_dao, controller_policy
from tests.ai_tiers_native_support import FOE, OWNER, ROOT, context_for, fight
from tests.persistence_support import replays

WATER, FIRE = "tianxia.aspect.water", "tianxia.aspect.fire"
POOL = "resource:uses.breath"
FRIEND = "actor:factory.helper"
OTHER = "actor:factory.second"


def fighter(actor, team, x, hp=50):
    return VisibleActor(entity_id=actor, display_name="Pupil", team_id=team, primary_combatant=True,
                        active=True, current_hp=hp, maximum_hp=50, temporary_hp=0, armor_class=15,
                        position=Position(x=x, y=6), speed_ft=30, movement_remaining_ft=30,
                        action_available=True, bonus_action_available=True, reaction_available=True,
                        resources={POOL: 2}, conditions=())


def option(art, target=FOE, slot="ACTION", *, actor=OWNER, **metadata):
    return LegalCandidate(candidate_id=art, decision_id="question", state_version=9, kind=slot,
                          actor_id=actor, source_definition_id=art, display_name=art,
                          target_ids=(target,) if target else (), metadata=metadata)


def strike(power, *, pool=0, slot="ACTION", aspect=None):
    return dict(damage=power, attack=True, ready=True, hit_percent=90, range=30, aspect=aspect,
                costs=[(POOL, pool)] if pool else [], economy=slot)


def situation(arts, *, actor=OWNER, aspects=None, events=(), options=None, friends=(), hp=50):
    policy = controller_policy(character_dao(aspects or {WATER: 4}), actor)
    choices = tuple(options or [option(k, actor=actor, slot=v["economy"]) for k, v in arts.items()])
    return DecisionContext(match_id="practice", state_version=9, decision_id="question", active_actor_id=actor,
                           round_number=2, current_slot_index=0, zones=(), recent_events=tuple(events),
                           legal_candidates=choices + (option("end", None, "END_TURN", actor=actor),),
                           actors=(fighter(actor, "us", 4, hp), fighter(FOE, "them", 8), *friends),
                           policy=LocalControllerPolicy.model_validate(policy), team_behavior=TeamBehavior(),
                           tactics={"foes": [[FOE, 50, 50, 15]], "maximums": {POOL: 2}, "actions": arts})


def chosen(ctx, level=5):
    return TacticsController().choose_primary_action(ctx, skill=level).intent.candidate_id


@pytest.mark.parametrize("level", range(1, 6))
def test_dao_is_a_choice_between_real_techniques_at_every_level(level):
    arts = {"river": strike(18, aspect=WATER), "spark": strike(18, aspect=FIRE)}
    for aspect, technique_id in ((WATER, "river"), (FIRE, "spark")):
        ctx = situation(arts, aspects={aspect: 5})
        before = ctx.model_dump_json()
        assert chosen(ctx, level) == technique_id
        assert chosen(ctx.model_copy(update={"legal_candidates": ctx.legal_candidates[::-1]}), level) == technique_id
        assert ctx.model_dump_json() == before


def test_stress_uses_the_changed_posture_and_recovers():
    aspects = {"tianxia.aspect.air": 42, "tianxia.aspect.berserker": 12}
    healthy = situation({"hit": strike(12)}, aspects=aspects)
    hurt = situation({"hit": strike(12)}, aspects=aspects, hp=6)
    before, danger = Bearing.read(healthy), Bearing.read(hurt)
    assert not before.stress and danger.stress
    assert danger.posture == hurt.policy.posture_labels["stress"]
    assert danger.bands == hurt.policy.stress_range_bands_ft
    assert before != danger and Bearing.read(healthy) == before


def test_pupils_of_the_same_dao_have_distinct_repeatable_preferences():
    arts = {f"form-{n}": strike(24, aspect=WATER) for n in range(4)}
    pupils = [situation(arts, actor=f"actor:factory.pupil-{i}") for i in range(24)]
    picks = [chosen(ctx) for ctx in pupils]
    assert len(set(picks)) >= 3
    assert picks == [chosen(ctx.model_copy(update={"match_id": "next-season", "state_version": 83})) for ctx in pupils]


def test_failure_changes_the_plan_but_one_miss_is_not_proof_of_resistance():
    attempts = [{"event_type": "INTENT_ACCEPTED", "actor_id": OWNER, "source_definition_id": "arc",
                 "target_ids": [FOE]}] * 3
    arts = {"arc": strike(20), "hook": strike(15)}
    assert chosen(situation(arts, events=attempts[:1]), 2) == "arc"
    after = situation(arts, events=attempts)
    assert chosen(after, 1) == "arc"
    assert all(chosen(after, level) == "hook" for level in range(2, 6))
    hit = {"event_type": "DAMAGE_COMMITTED", "actor_id": OWNER, "source_definition_id": "arc",
           "target_ids": [FOE], "payload": {"hp_damage": 8}}
    assert chosen(situation(arts, events=[*attempts, hit])) == "arc"


def test_two_slot_combination_changes_the_choice_and_never_borrows_a_charge():
    arts = {"expensive": strike(22, pool=2), "economical": strike(17, pool=1),
            "return": strike(16, pool=1, slot="BONUS_ACTION")}
    ctx = situation(arts)
    assert chosen(ctx, 2) == "expensive"
    for level in (3, 4, 5):
        assert chosen(ctx, level) in {"economical", "return"}
    plan = Turn(ctx, 5)
    big, small, extra = (technique(plan, c) for c in ctx.legal_candidates[:3])
    assert follow_value(plan, big, extra) == follow_value(plan, small, big) == 0
    assert follow_value(plan, small, extra) > 0
    assert plan.me.resources == {POOL: 2}


def test_safe_attack_and_rescuing_a_fallen_friend():
    arts = {"wave": strike(120), "single": strike(8)}
    choices = [option("wave", unavoidable_allies_in_area=1), option("single")]
    friend = fighter(FRIEND, "us", 6, 0)
    ctx = situation(arts, options=choices, friends=[friend])
    assert chosen(ctx) == "single"
    help_ally = option("aid", FRIEND, useful_recovery=[{"target_id": FRIEND, "healing_hp": 12, "temporary_hp": 0}])
    ctx = situation({**arts, "aid": {"heals": True}}, options=[*choices, help_ally], friends=[friend])
    assert all(chosen(ctx, level) == "aid" for level in range(1, 6))


def test_unseen_enemy_motion_and_private_stats_cannot_affect_the_plan(tmp_path):
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART", "FIRE_TAL_FLAME_LASH"])
    engine = session.engine
    foe = engine.state.actors[FOE]
    engine._apply_condition(foe, "condition:typed.invisible", "test:concealment", FOE, expires_on=None)
    before = context_for(combat, session)
    foe.position = Position(x=15, y=5)
    foe.current_hp, foe.armor_class = 1, 99
    foe.resources["resource:core.qi"] = 999
    after = context_for(combat, session)
    for n in range(1, 6):
        assert chosen(before, n) == chosen(after, n)


def test_real_master_fight_survives_a_restart_and_replays(tmp_path):
    service, mid, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART"], foe_at={"x": 10, "y": 5})
    meta = service._read_metadata(mid, session)
    service._write_metadata(mid, {**meta, "computer_players": {OWNER: "tactics"}, "computer_skill": {OWNER: 5}})
    service.set_controller_mode(mid, actor_id=OWNER, controller_mode="LOCAL_AUTO")
    again = CombatService(ROOT, tmp_path)
    session = again._load_session(mid)
    assert session.engine.computer_skill[OWNER] == 5
    ctx = again.ai_decision_context(session, progress_guard=True)
    expected = TacticsController().choose_primary_action(ctx)
    result = again.local_step(mid, session=session, include_match=False)
    assert result["status"] == "COMMITTED"
    assert result["record"]["controller_id"] == TacticsController.controller_id
    assert result["record"]["selected_candidate_id"] == expected.intent.candidate_id
    assert "Dao: Fire" in result["record"]["explanation"]
    assert replays(CombatService(ROOT, tmp_path)._load_session(mid))


def test_fitted_art_is_shared_between_characters_but_not_between_modes():
    same = ["action:typed.fabc.HARVESTING_GATHERING_BASE_READ_THE_SIGN",
            "action:typed.abc1.HARVESTING_GATHERING_BASE_READ_THE_SIGN"]
    assert family(same[0]) == family(same[1]) != family(same[1] + "#other")
    assert forecast(same[0], 60, False, 1., 20, 13)[0] < .1



def test_intercepted_strikes_make_the_master_switch_target_until_the_guardian_reacts():
    arts = {"unguarded": {**strike(17), "attack_bonus": 12}, "guarded": {**strike(21), "attack_bonus": 12}}
    intercept = {"event_type": "ATTACK_RETARGETED", "actor_id": OWNER, "target_ids": [OTHER],
                 "payload": {"original_target_id": FOE}}
    ctx = situation(arts, events=[intercept], friends=[fighter(OTHER, "them", 9)],
                    options=[option("unguarded", OTHER), option("guarded", FOE)])
    ctx.tactics["foes"].append([OTHER, 50, 50, 15])
    assert chosen(ctx, 3) == "guarded"
    assert chosen(ctx, 4) == "unguarded"
    spent = {"event_type": "REACTION_RESOLVED", "actor_id": OTHER}
    assert chosen(ctx.model_copy(update={"recent_events": (intercept, spent)}), 4) == "guarded"


def test_grandmaster_can_switch_the_follow_up_on_a_hit_or_retry_on_a_miss():
    from combat.tactics.exchange import Blow, Offer, continuation

    ctx = situation({"attack": strike(18)})
    attack = Offer("ACTION", "attack", (), blows=(Blow(FOE, .5, 40, 15, 50, 1),))
    retry = Offer("BONUS_ACTION", "retry", (), {"harm": 145}, (Blow(FOE, .9, 15, 15, 50, 1),))
    switch = Offer("BONUS_ACTION", "switch", (), {"harm": 90}, (Blow(OTHER, .9, 10, 50, 50, 1),))
    line, pivot = continuation(Turn(ctx, 5), attack, [retry, switch])
    assert line == 90 and line + pivot == pytest.approx(.5 * (90 + 145))
    assert continuation(Turn(ctx, 4), attack, [retry, switch])[1] == 0


def test_real_number_five_and_instinct_are_separate_when_creating_a_match(tmp_path):
    from tests.test_factory_live_match import _install

    for name in ("left", "right"):
        _install(tmp_path, name, hit_points=8)
    sheet = tmp_path / "character_sheets" / "right.json"
    sheet.write_text(json.dumps({**json.loads(sheet.read_text()), "instinct": True}))
    service = CombatService(ROOT, tmp_path)
    left, right = "actor:factory.left", "actor:factory.right"
    mid = service.create_factory_match(project_ids=["left"], opponent_actor_ids=[right],
                                       computer_skill={left: 5, right: 5}, match_seed="tactics-instinct")["match_id"]
    assert CombatService(ROOT, tmp_path)._load_session(mid).engine.computer_skill == {left: 5, right: ANIMAL}


def test_lookahead_rejects_a_dash_that_gives_away_the_first_strike():
    arts = {"bolt": {**strike(14), "range": 60}, "system:combat.dash": {"economy": "ACTION"},
            "guard": {"economy": "ACTION", "defense": True}}
    options = [option("system:combat.dash", OWNER), option("guard", OWNER)]
    ctx = situation(arts, options=options)
    me, foe = ctx.actors
    me = me.model_copy(update={"movement_remaining_ft": 0})
    foe = foe.model_copy(update={"position": Position(x=23, y=6)})
    ctx = ctx.model_copy(update={"actors": (me, foe), "round_number": 1})
    assert chosen(ctx, 5) == "guard"
    assert chosen(ctx.model_copy(update={"round_number": 2}), 5) == "system:combat.dash"


def test_unpayable_control_and_damage_to_bystanders_are_never_a_combo():
    from combat.tactics.exchange import Offer

    attacks = {"burst": strike(25, slot="BONUS_ACTION"), "pin": strike(12)}
    ctx = situation(attacks, options=[option("burst", slot="BONUS_ACTION", nonenemy_area_count=1), option("pin")])
    assert chosen(ctx) == "pin"
    assert not follow_value(Turn(ctx, 5), Offer("ACTION", "pin", ((POOL, 1),)),
                            Offer("BONUS_ACTION", "burst", ((POOL, 2),), {"harm": 999}))



def reflection_events():
    return [
        {"event_type": "INTENT_ACCEPTED", "actor_id": OWNER, "target_ids": [FOE],
         "source_definition_id": "flash"},
        {"event_type": "REACTION_RESOLVED", "actor_id": FOE, "target_ids": [OWNER],
         "payload": {"kind": "technique_targets"}},
        {"event_type": "DAMAGE_COMMITTED", "actor_id": OWNER, "target_ids": [OWNER],
         "source_definition_id": "flash", "payload": {"hp_damage": 12}},
        {"event_type": "TURN_STARTED", "actor_id": FOE},
    ]


def test_reflection_is_seen_in_play_not_assumed_from_the_enemy_sheet():
    arts = {"flash": strike(32), "steel": {**strike(16), "physical": True}}
    events = reflection_events()
    assert chosen(situation(arts)) == "flash"
    assert all(chosen(situation(arts, events=events), level) == "steel" for level in range(1, 6))
    events.append({"event_type": "REACTION_RESOLVED", "actor_id": FOE, "payload": {"checkpoint": "OWN_HIT"}})
    assert chosen(situation(arts, events=events)) == "steel"
    # Paying HP for something else is no evidence of a reflection.
    events[2]["source_definition_id"] = "blood-payment"
    assert chosen(situation(arts, events=events)) == "flash"


def test_small_opening_can_draw_out_a_defence_but_the_follow_up_needs_a_real_reaction():
    arts = {"flash": strike(40), "tap": strike(3, slot="BONUS_ACTION")}
    events = reflection_events()
    assert chosen(situation(arts, events=events)) == "tap"
    after = [*events, {"event_type": "REACTION_RESOLVED", "actor_id": FOE,
                       "payload": {"kind": "technique_targets"}}]
    assert chosen(situation(arts, events=after)) == "flash"
    # The enemy might hold its reaction. Reconsider after the tap.
    assert chosen(situation({"flash": arts["flash"]}, events=events)) == "end"


def test_armour_reaction_changes_the_attack_to_a_save():
    arts = {"bow": {**strike(35), "attack_bonus": 10}, "gust": {**strike(18), "hit_percent": 75, "half": True}}
    events = [{"event_type": "REACTION_RESOLVED", "actor_id": FOE,
               "payload": {"checkpoint": "ATTACK_HIT_BEFORE_DAMAGE", "ac_bonus": 10}},
              {"event_type": "TURN_STARTED", "actor_id": FOE}]
    assert chosen(situation(arts), 4) == "bow"
    assert chosen(situation(arts, events=events), 4) == "gust"


def test_a_hammer_is_not_an_excuse_to_hit_a_scenery_object():
    arts = {"hammer": {**strike(24), "control": 6, "aim": "OBJECT"}, "guard": {"defense": True}}
    ctx = situation(arts, options=[option("hammer", "object:map.4"), option("guard", OWNER)])
    assert chosen(ctx) == "guard"


def test_selects_a_step_to_open_a_sphere_on_two_visible_foes_without_catching_an_ally():
    from combat.tactics.ground import Ground

    sphere = {**strike(23), "aim": "CELL", "range": 10,
              "area": {"shape": "sphere", "size": 5, "safe": False, "exclude_self": False, "centred": False}}
    others = [fighter(OTHER, "them", 9)]
    ctx = situation({"sun": sphere}, friends=others)
    ctx.tactics["foes"].append([OTHER, 50, 50, 15])
    step = Position(x=6, y=6)
    ground = Ground(Turn(ctx, 5), 0)
    assert not ground.blast_at(ctx.actors[0].position) and ground.blast_at(step) > 0
    joined = ctx.model_copy(update={"actors": (*ctx.actors, fighter(FRIEND, "us", 7))})
    # The far target's centre is out of reach. A midpoint at eight would hit a friend.
    assert not Ground(Turn(joined, 5), 0).blast_at(step)
    assert not Ground(Turn(ctx, 2), 0).blast_at(step)


@pytest.mark.parametrize("blows, better", [(12, "blade"), (40, "order")])
def test_a_servants_blows_weigh_as_much_as_ones_own(blows, better):
    """It called and commanded servants turn after turn while its own blade would have done twice as much."""
    servant = fighter(OTHER, "us", 7).model_copy(update={"primary_combatant": False})
    order = dict(damage=0, commands=blows, ready=True, range=60, costs=[], economy="ACTION")
    assert chosen(situation({"blade": strike(20), "order": order}, friends=[servant])) == better


def test_two_ends_of_a_flash_step_and_a_chain_share_the_damage_price():
    from combat.tactics.exchange import recipients

    ctx = situation({"flash": strike(20)}, friends=[fighter(OTHER, "them", 5)])
    ctx.tactics["foes"].append([OTHER, 50, 50, 15])
    turn = Turn(ctx, 5)
    move = option("flash", OWNER, "BONUS_ACTION").model_copy(update={"destination": Position(x=9, y=6)})
    pulses = {"pulses": [["start", 5, "any"], ["end", 5, "any"]]}
    assert recipients(turn, pulses, move, []) == {FOE: .5, OTHER: .5}
    assert recipients(turn, {"pulses": [["target", 15, 1]]}, option("chain"), [FOE]) == {FOE: .5, OTHER: .5}
    assert recipients(turn, {"pulses": [["target", 5, 1]]}, option("chain"), [FOE]) == {FOE: .5}


def test_one_and_two_turn_threat_estimates_and_the_value_of_a_rescue():
    from combat.tactics.pressure import combine
    from combat.tactics.replies import LOSS, forecast as reply_curve, lethal, situations

    curve = reply_curve(situations(30, True, 30, .35, True))
    assert sum(curve) == pytest.approx(1.)
    assert 0 < lethal(curve, .6) < lethal(curve, .1)
    assert lethal(combine([curve, curve]), .4) > lethal(curve, .4)
    assert combine([]) == (1.,) + (0.,) * (len(LOSS) - 1)
    plan = Turn(situation({"tap": strike(10)}, hp=5), 5)
    assert plan.danger.saved(plan.me, 25) > plan.danger.saved(plan.me, 0) == 0.


def test_draw_opens_a_throw_without_faking_an_attack_or_repeating_the_draw():
    arts = {"dagger": {"economy": "NONE", "draw": "blade", "free": True},
            "throw": {**strike(8), "throws": "blade", "ranged": True, "ready": False},
            "guard": {"defense": True, "economy": "ACTION"}}
    ctx = situation(arts, options=[option("guard", OWNER)])
    assert chosen(ctx) == "guard"
    spare = option("dagger", OWNER, "BONUS_ACTION").model_dump(mode="json")
    ctx.tactics["spare_draws"] = [spare]
    assert chosen(ctx) == "dagger"
    assert all(c.candidate_id != "dagger" for c in ctx.legal_candidates)
    drawn = {"event_type": "INTENT_ACCEPTED", "actor_id": OWNER, "source_definition_id": "dagger"}
    assert chosen(ctx.model_copy(update={"recent_events": (drawn,)})) == "guard"


def test_a_weapon_pair_requires_both_grips_and_a_matching_opener():
    arts = {"open": {**strike(10), "opens": ["right"]}, "solo": strike(13),
            "second": {**strike(12, slot="BONUS_ACTION"), "uses": ["right"], "paired": True, "ready": False}}
    ctx = situation(arts, options=[option("open"), option("solo")])
    assert chosen(ctx, 1) == "solo"
    assert chosen(ctx, 5) == "open"
    arts["second"]["uses"] = ["other"]
    assert chosen(ctx) == "solo"
    arts["second"].update(uses=["right"], paired=False)
    assert chosen(ctx) == "solo"


@pytest.mark.parametrize("left", [True, False])
def test_attacks_left_of_the_attack_action_are_worth_a_walk(left):
    sword = {"sword.attack_action_rest": {**strike(12, slot="NONE"), "range": 5, "ready": left}}
    near = option("step", None, "MOVE").model_copy(update={"destination": Position(x=7, y=6)})
    ctx = situation(sword, options=[near])
    me = ctx.actors[0].model_copy(update={"action_available": False, "bonus_action_available": False})
    assert chosen(ctx.model_copy(update={"actors": (me, *ctx.actors[1:])})) == ("step" if left else "end")


def test_flanking_needs_a_melee_attack_against_the_flanked_target():
    from combat.tactics.ground import Ground

    ctx = situation({"palm": {**strike(16), "melee": True}})
    near = option("step", None, "MOVE").model_copy(update={"destination": Position(x=7, y=6)})
    ctx.tactics["flank_positions"] = {"7,6,0": [FOE]}

    def score():
        turn = Turn(ctx, 3)
        palm = technique(turn, ctx.legal_candidates[0])
        return Ground(turn, palm.total, [palm]).assess(near)

    assert score()["flank"] > 0
    ctx.tactics["flank_positions"]["7,6,0"] = [OTHER]
    assert not score().get("flank")
    ctx.tactics["flank_positions"]["7,6,0"] = [FOE]
    ctx.tactics["actions"]["palm"]["ranged"] = True
    assert not score().get("flank")


def test_a_standoff_is_reevaluated_until_somebody_connects():
    ended = {"event_type": "TURN_ENDED", "actor_id": OWNER}
    hit = {"event_type": "DAMAGE_COMMITTED", "actor_id": FOE, "target_ids": [OWNER],
           "source_definition_id": "hammer", "payload": {"hp_damage": 4}}
    ctx = situation({"guard": {"defense": True, "economy": "ACTION"}}, events=[ended, ended])
    plan = Turn(ctx, 5)
    assert plan.log.waiting == 2
    assert technique(plan, ctx.legal_candidates[0]).parts["guard"] == 3
    cleared = ctx.model_copy(update={"recent_events": (ended, ended, hit)})
    assert Turn(cleared, 5).log.waiting == 0


@pytest.mark.parametrize("level", range(1, 6))
def test_guardian_protects_a_friend_and_retribution_answers_its_own_attacker(level):
    # Same fighter, same unaligned technique, same enemies and damage.
    # Only the invested Dao changes. No technique name encodes a school.
    def answer(dao, swap=False):
        encounters = [(FOE, OWNER), (OTHER, FRIEND)] if not swap else [(FOE, FRIEND), (OTHER, OWNER)]
        events = [{"event_type": "DAMAGE_COMMITTED", "actor_id": who, "target_ids": [target],
                   "source_definition_id": "hit", "payload": {"hp_damage": 7}} for who, target in encounters]
        options = [option("strike", i).model_copy(update={"candidate_id": i}) for i in (FOE, OTHER)]
        ctx = situation({"strike": strike(16)}, events=events, aspects={"tianxia.aspect." + dao: 5},
                        friends=[fighter(FRIEND, "us", 5), fighter(OTHER, "them", 8)], options=options)
        ctx.tactics["foes"].append([OTHER, 50, 50, 15])
        return chosen(ctx, level)
    assert answer("guardian") == answer("retribution", swap=True) == OTHER
    assert answer("retribution") == answer("guardian", swap=True) == FOE


def test_a_projection_cannot_attack_and_a_visible_enemy_body_is_a_real_opening(monkeypatch):
    from combat import senses
    from combat.ai_tactics import _exposed_bodies
    from tests import test_powers_path_spirit as spirit

    encounter = spirit.spirit()
    spirit.press(encounter, "Astral Projection")
    engine = encounter.e
    assert not _exposed_bodies(engine, encounter.me)
    assert not _exposed_bodies(engine, encounter.ally)
    seen = _exposed_bodies(engine, encounter.foe)
    assert len(seen) == 1
    identifier = next(iter(seen))
    assert identifier in engine.state.objects
    assert seen[identifier] == [encounter.me.position.x, encounter.me.position.y, encounter.me.position.z]
    monkeypatch.setattr(senses, "perceives_object", lambda *_: False)
    assert not _exposed_bodies(engine, encounter.foe)

    arts = {"thread": {**strike(12), "aim": "OBJECT"},
            "project": {"setup": True, "control": 10, "bars_offence": True, "economy": "ACTION"},
            "guard": {"defense": True, "economy": "ACTION"}}
    ctx = situation(arts, options=[option("thread", identifier, object_target=True),
                                   option("project", OWNER), option("guard", OWNER)])
    assert chosen(ctx) == "guard"
    ctx.tactics["exposed_bodies"] = seen
    assert chosen(ctx) == "thread"
    ctx.tactics["actions"]["thread"]["attack"] = False
    assert chosen(ctx) == "guard"


def test_failed_saves_inform_other_spells_using_the_same_defence():
    from combat.tactics.exchange import estimate

    arts = {"mist": {**strike(18), "save": "dex"}, "net": {**strike(18), "save": "dex"},
            "fear": {**strike(18), "save": "wis"}}
    saves = [{"event_type": "SAVE_ROLLED", "actor_id": FOE, "source_definition_id": "mist",
              "payload": {"source_actor_id": OWNER, "success": False}}] * 3
    def odds(events, art):
        return estimate(Turn(situation(arts, events=events), 4), art, arts[art], FOE, 18).chance
    assert odds(saves, "net") > odds([], "net")
    assert odds(saves, "fear") == odds([], "fear")


def test_a_counter_is_learned_only_when_it_interrupts_an_attack():
    acts = {"arc": {**strike(28), "attack_bonus": 12}, "frost": strike(13)}
    hit = {"event_type": "DAMAGE_COMMITTED", "actor_id": FOE, "target_ids": [OWNER],
           "source_definition_id": "ambush", "payload": {"hp_damage": 16}}
    check = {"event_type": "REACTION_RESOLVED", "actor_id": FOE, "target_ids": [OWNER],
             "source_definition_id": "ambush", "payload": {"checkpoint": "D20_PENDING"}}
    start = {"event_type": "INTENT_ACCEPTED", "actor_id": OWNER, "source_definition_id": "arc",
             "target_ids": [FOE]}
    refresh = {"event_type": "TURN_STARTED", "actor_id": FOE}
    assert chosen(situation(acts, hp=10, events=[hit, check, refresh])) == "arc"
    assert chosen(situation(acts, hp=10, events=[start, hit, check])) == "arc"
    assert chosen(situation(acts, hp=10, events=[start, hit, check, refresh])) == "frost"


def test_an_optional_rider_needs_a_use_and_a_matching_target():
    arts = {"plain": strike(12), "interrupt": dict(strike(12), plain="plain", control=7,
                                                   rider_limit=["discipline", 1], break_focus=True)}
    start = {"event_type": "CONCENTRATION_STARTED", "actor_id": FOE}
    end = {**start, "event_type": "CONCENTRATION_ENDED"}
    assert chosen(situation(arts)) == "plain"
    assert chosen(situation(arts, events=[start])) == "interrupt"
    assert chosen(situation(arts, events=[start, end])) == "plain"
    arts["interrupt"]["rider_limit"][1] = 0
    assert chosen(situation(arts, events=[start])) == "plain"
    # A harmless rider cannot disqualify the only usable attack.
    assert chosen(situation(arts, options=[option("interrupt")])) == "interrupt"


def test_a_single_modifier_use_cannot_enhance_both_halves_of_a_pair():
    arts = {"lead": dict(strike(11), rider_limit=["once", 1]),
            "answer": dict(strike(12, slot="BONUS_ACTION"), rider_limit=["once", 1])}
    turn = Turn(situation(arts), 5)
    a, b = [technique(turn, c) for c in turn.ctx.legal_candidates[:2]]
    assert follow_value(turn, a, b) == 0
    for art in arts.values():
        art["rider_limit"][1] = 2
    assert follow_value(Turn(situation(arts), 5), a, b) > 0


def test_learn_damage_per_activation_not_per_packet():
    attack = {"event_type": "INTENT_ACCEPTED", "actor_id": OWNER, "target_ids": [FOE],
              "source_definition_id": "flurry"}
    damage = {**attack, "event_type": "DAMAGE_COMMITTED",
              "payload": {"rolled_or_pending_damage": 12, "hp_damage": 6}}
    events = [attack, damage, damage, attack, damage]
    turn = Turn(situation({"flurry": strike(12)}, events=events), 5)
    assert turn.log.hits["flurry", FOE] == 2
    assert turn.log.output["flurry", FOE] == 18
    assert ("flurry", FOE) in turn.log.resisted


def test_estimate_only_the_executable_choice_and_only_the_extra_shield(tmp_path):
    talent = "tianxia.talent.music.rallying_song_bonus_action_1_cp_or_expend_focus"
    combat, _, session = fight(tmp_path, talents=(talent,))
    actor = session.engine.state.actors[OWNER]
    actor.current_hp -= 20

    def shields():
        before = session.engine.state.model_dump_json()
        ctx = context_for(combat, session)
        assert before == session.engine.state.model_dump_json()
        return {c.metadata["useful_recovery"][0]["temporary_hp"] for c in ctx.legal_candidates
                if talent in c.source_definition_id and c.metadata.get("useful_recovery")}

    assert shields() == {15}
    actor.temporary_hp = 4
    assert shields() == {11}
    actor.temporary_hp = 15
    assert shields() == {0}


def test_keep_enough_for_a_guard_unless_the_attack_can_finish_the_duel():
    arts = {"thrust": strike(12), "surge": strike(16, pool=2)}
    ctx = situation(arts)
    ctx.tactics["maximums"][POOL] = 30
    assert chosen(ctx) == "surge"
    ctx.tactics["guards"] = {POOL: [3, 5.5]}
    assert chosen(ctx) == "thrust"
    ctx.tactics["actions"]["surge"]["damage"] = 80
    assert chosen(ctx) == "surge"


def test_grandmaster_budgets_several_future_blocks_without_hoarding_a_large_pool():
    ctx = situation({"thrust": strike(16), "surge": strike(20, pool=1)})
    ctx.tactics["maximums"][POOL] = 30
    ctx.tactics["guards"] = {POOL: [2, 5.5]}

    def holding(n):
        pupil = ctx.actors[0].model_copy(update={"resources": {POOL: n}})
        return ctx.model_copy(update={"actors": (pupil, ctx.actors[1])})

    # Six charges cover two full immediate blocks even after the purchase.
    # A third full block is worth more than the small damage improvement.
    assert chosen(holding(6), 4) == "surge"
    assert chosen(holding(6)) == "thrust"
    assert chosen(holding(30)) == "surge"
    ctx.tactics["guards"] = {}
    assert chosen(holding(6)) == "surge"


def test_grandmaster_can_step_out_of_a_rush_after_firing_and_hold_the_new_ground():
    from combat.ai_observation import KnownCreature, OwnKnowledgeFrame
    from combat.tactics.ground import Ground

    step = option("back", None, "MOVE").model_copy(update={
        "destination": Position(x=2, y=6), "movement_cost_ft": 10})
    fired = {"event_type": "INTENT_ACCEPTED", "actor_id": OWNER,
             "source_definition_id": "dart", "target_ids": [FOE]}
    start = {"event_type": "TURN_STARTED", "actor_id": OWNER, "sequence": 3}
    ctx = situation({"dart": dict(strike(21), ranged=True, range=70)}, events=[start, fired], options=[step])
    spent = ctx.actors[0].model_copy(update={"action_available": False})
    ctx = ctx.model_copy(update={"actors": (spent, fighter(FOE, "them", 10))})
    assert chosen(ctx) == "back"
    assert chosen(ctx, 4) == "end"
    # A known hazard vetoes the speculative gain. A shorter weapon also
    # loses the benefit because we could no longer fire on our next turn.
    ground = Ground(Turn(ctx, 5), 0)
    assert ground.assess(step)["withdraw"] > 0
    danger = step.model_copy(update={"metadata": {"hazard_exposure": True}})
    assert "withdraw" not in ground.assess(danger)
    ctx.tactics["actions"]["dart"]["range"] = 5
    assert chosen(ctx) == "end"
    ctx.tactics["actions"]["dart"]["range"] = 70

    sight = KnownCreature(entity_id=FOE, name="Rival", position=(10, 6, 0), observed_sequence=7,
                          mode="LAST_OBSERVED", relation="ENEMY")
    moved = {"event_type": "MOVEMENT_COMMITTED", "actor_id": OWNER, "sequence": 9,
             "payload": {"destination": {"x": 2, "y": 6}}}
    here = spent.model_copy(update={"position": step.destination})
    retrace = step.model_copy(update={"candidate_id": "retrace", "destination": spent.position})
    lost = ctx.model_copy(update={"own_knowledge": OwnKnowledgeFrame(position=(2, 6, 0), creatures=(sight,)),
                                  "actors": (here, ctx.actors[1]), "recent_events": (start, fired, moved),
                                  "legal_candidates": (retrace, ctx.legal_candidates[-1]),
                                  "search_move_candidate_id": "retrace",
                                  "tactics": dict(ctx.tactics, foes=[], guesses=[FOE])})
    assert chosen(lost) == "end"
    assert chosen(lost, 4) == "retrace"
    ready = here.model_copy(update={"action_available": True})
    later = lost.model_copy(update={"actors": (ready, ctx.actors[1]), "recent_events": (start,)})
    assert chosen(later) == "retrace"


def test_opening_intercept_considers_only_the_enemy_able_to_close_the_gap():
    from combat.tactics.ground import Ground

    art = dict(strike(21), ranged=True, range=70)
    ctx = situation({"dart": art}, options=[option("advance", None, "MOVE")])
    ctx = ctx.model_copy(update={"actors": (ctx.actors[0], fighter(FOE, "them", 33), fighter(OTHER, "them", 50)),
                                 "round_number": 1})
    ctx.tactics["foes"].append([OTHER, 50, 50, 15])
    turn = Turn(ctx, 5)
    ground = Ground(turn, 0)
    close = Position(x=8, y=6)
    assert ground.intercept(close, 125) > ground.intercept(turn.me.position, 145)
    assert set(ground.lanes) == {(FOE, 125), (FOE, 145)}
    assert ground.intercept(close, 125) == ground.lanes[FOE, 125]
    # If we have already waited through two turns, the approach is no
    # longer an opening. The normal transit and attack rules take over.
    turn.log.waiting = 2
    path = {}
    ground.opening_step(close, path, 145, 125)
    assert not path


def test_checks_a_recent_approach_then_resumes_search_without_a_secret_location():
    from combat.ai_observation import KnownCreature, OwnKnowledgeFrame

    sighting = KnownCreature(entity_id=FOE, name="Rival", position=(13, 6, 0), observed_sequence=7,
                             mode="LAST_OBSERVED", relation="ENEMY")
    frame = OwnKnowledgeFrame(position=(4, 6, 0), creatures=(sighting,))
    path = tuple(Position(x=n, y=6) for n in (5, 6, 7, 8))
    step = option("short", None, "MOVE").model_copy(update={
        "destination": path[1], "canonical_path": path[:2], "movement_cost_ft": 10})
    long = option("long", None, "MOVE").model_copy(update={
        "destination": path[3], "canonical_path": path, "movement_cost_ft": 20})
    start = {"event_type": "TURN_STARTED", "actor_id": OWNER, "sequence": 11}
    moved = {"event_type": "MOVEMENT_COMMITTED", "actor_id": OWNER, "sequence": 13,
             "payload": {"destination": {"x": 6, "y": 6}}}
    ctx = situation({"guard": {"defense": True, "economy": "ACTION"}}, events=[start],
                    options=[long, step, option("guard", OWNER)])
    ctx = ctx.model_copy(update={"own_knowledge": frame, "search_move_candidate_id": "long"})
    ctx.tactics["foes"] = []
    assert chosen(ctx) == "short"
    assert chosen(ctx.model_copy(update={"recent_events": (start, moved)})) == "guard"
    again = {**start, "sequence": 25}
    assert chosen(ctx.model_copy(update={"recent_events": (start, moved, again)})) == "long"
    inactive = frame.model_copy(update={"creatures": ()})
    assert chosen(ctx.model_copy(update={"own_knowledge": inactive})) == "long"

def test_measured_chance_of_a_finish_never_rises_with_more_life_to_remove():
    from combat.tactics.calibration import model
    from combat.tactics.finishes import THRESHOLDS, probability

    for curve in model()["finishes"].values():
        assert len(curve) == len(THRESHOLDS)
        chances = [probability(curve, i / 30) for i in range(301)]
        assert chances == sorted(chances, reverse=True)
        assert chances[0] == 1 and chances[-1] == 0


def test_alternatives_survive_a_crowd_of_expensive_variants():
    arts = {f"price-{i}": strike(17 + i, slot="BONUS_ACTION", pool=2) for i in range(15)}
    arts["reserve"] = strike(9, slot="BONUS_ACTION")
    turn = Turn(situation(arts), 5)
    answers = turn.answers([technique(turn, c) for c in turn.ctx.legal_candidates[:-1]], "BONUS_ACTION", 3)
    assert len(answers) == 3
    assert "reserve" in {o.source for o in answers}


def test_the_search_crosses_back_instead_of_following_the_perimeter_forever():
    from combat.ai_observation import OwnKnowledgeFrame

    def step(name, x):
        return option(name, None, "MOVE").model_copy(update={"source_definition_id": "system:combat.movement",
            "candidate_id": name, "destination": Position(x=x, y=6), "movement_cost_ft": 15})

    ended = {"event_type": "TURN_ENDED", "actor_id": OWNER}
    ctx = situation({"guard": {"defense": True, "economy": "ACTION"}}, events=[ended, ended],
                    options=[step("edge", 1), step("inland", 7), option("guard", OWNER)])
    ctx.tactics.update(foes=[], map_centre=[13, 6, 0])
    ctx = ctx.model_copy(update={"own_knowledge": OwnKnowledgeFrame(position=(4, 6, 0)),
                                 "round_number": 4, "search_move_candidate_id": "edge"})
    assert chosen(ctx) == "inland"
    assert chosen(ctx.model_copy(update={"round_number": 6})) == "edge"


def test_after_firing_keep_a_clear_shot_and_remember_an_enemy_approach():
    from combat.tactics.ground import Ground

    move = {"event_type": "MOVEMENT_COMMITTED", "actor_id": FOE, "payload": {"distance_ft": 20}}
    events = [{"event_type": "TURN_STARTED", "actor_id": FOE}, move, move,
              {**move, "payload": {"distance_ft": 50, "forced": True}},
              {"event_type": "TURN_STARTED", "actor_id": OWNER},
              {"event_type": "INTENT_ACCEPTED", "actor_id": OWNER, "source_definition_id": "dart"}]
    ctx = situation({"dart": dict(strike(15), ranged=True)}, events=events)
    ctx = ctx.model_copy(update={"actors": (ctx.actors[0].model_copy(update={"action_available": False}),
                                             ctx.actors[1])})
    turn = Turn(ctx, 5)
    assert turn.log.pace[FOE] == 40
    ground = Ground(turn, 0)
    near = option("walk", None, "MOVE").model_copy(update={"destination": Position(x=7, y=6)})
    assert ground.assess(near)["sightline"] < 0
    assert "sightline" not in ground.assess(near.model_copy(update={"destination": Position(x=6, y=6)}))


def guarded(*, paid=True, again=True, landed=0):
    guard = "tianxia.path.body_refining.feature.stamina_guard" if paid else "unknown"
    events = [{"event_type": "INTENT_ACCEPTED", "actor_id": OWNER, "source_definition_id": "wave",
               "target_ids": [FOE]},
              {"event_type": "REACTION_RESOLVED", "actor_id": FOE, "source_definition_id": guard,
               "payload": {"checkpoint": "DAMAGE_APPLICATION", "pending_before": 6, "pending_after": landed}},
              {"event_type": "DAMAGE_COMMITTED", "actor_id": OWNER, "source_definition_id": "wave",
               "target_ids": [FOE], "payload": {"rolled_or_pending_damage": 6, "hp_damage": landed}}]
    arts = {"wave": {**strike(8), "half": True}, "fist": strike(7, slot="BONUS_ACTION")}
    return situation(arts, events=events * 2 + ([{"event_type": "TURN_STARTED", "actor_id": FOE}] if again else []))


def test_a_block_is_not_a_miss_or_permanent_resistance():
    for landed in (0, 2):
        turn = Turn(guarded(landed=landed), 5)
        assert turn.log.block[FOE] == 6 - landed
        assert turn.log.attempted["wave", FOE] == 0
        assert not turn.log.hits["wave", FOE] and not turn.log.reductions["wave", FOE]


def test_press_a_paid_guard_once_and_only_after_seeing_it():
    turn = Turn(guarded(), 5)
    wave = technique(turn, option("wave"))
    fist = technique(turn, option("fist", slot="BONUS_ACTION"))
    assert wave.parts["attrition"] > 0
    assert fist.parts["attrition"] > 0
    for ctx in (guarded(paid=False), guarded(again=False)):
        assert "attrition" not in technique(Turn(ctx, 5), option("wave")).parts
    # Hit branch and miss branch disagree on whether the reaction is left.
    hit = follow_value(turn, wave, fist, branch=FOE, landed=True)
    miss = follow_value(turn, wave, fist, branch=FOE, landed=False)
    assert hit > miss


def test_guards_the_better_weapon_but_keeps_a_returning_or_decisive_throw():
    from combat.tactics.weapons import Weapons

    arts = {"axe": {**strike(21), "melee": True, "range": 5},
            "cast": {**strike(21), "throws": "axe", "ranged": True, "normal": 20},
            "kick": {**strike(7), "melee": True, "range": 5}}
    ctx = situation(arts, options=[option("cast")])
    turn = Turn(ctx, 5)
    held = Weapons(turn)
    blow = technique(turn, option("cast")).blows[0]
    price = held.sacrifice(arts["cast"], blow)
    assert price > 0
    assert not held.sacrifice(dict(arts["cast"], returning=True), blow)
    assert held.sacrifice(arts["cast"], replace(blow, amount=200, chance=1.)) < price * .1
    assert held.sacrifice(arts["cast"], replace(blow, amount=200, chance=.1)) > price * .8
    ctx.tactics["actions"]["kick"]["damage"] = 40
    assert not Weapons(Turn(ctx, 5)).sacrifice(arts["cast"], blow)


def test_spacing_forecast_uses_a_visible_ally_and_respects_the_weapon_in_hand():
    from combat.tactics.ground import Ground
    from combat.tactics.replies import shared_loss

    friend = fighter(FRIEND, "us", 3)
    test = situation({"bow": strike(25)}, friends=[friend])
    assert shared_loss(25, 10) > shared_loss(25, 35) > 0
    guarded = Ground(Turn(test, 4), 0)
    near = guarded.position(Position(x=4, y=6), 0)
    far = guarded.position(Position(x=10, y=6), 0)
    assert near[-1] > far[-1]
    alone = Ground(Turn(situation({"bow": strike(25)}), 4), 0)
    assert alone.origin[-1] == 0


def test_changes_a_repeatedly_interrupted_area_cast_until_the_ward_is_spent():
    arts = {"line": {**strike(21), "area": {"shape": "line", "size": 30}, "half": True},
            "kick": strike(11)}
    cast = option("line", None, hostile_damage_by_id={FOE: 21})
    answered = [{"event_type": "INTENT_ACCEPTED", "actor_id": OWNER, "source_definition_id": "line"},
                {"event_type": "REACTION_RESOLVED", "actor_id": FOE, "target_ids": [OWNER],
                 "payload": {"checkpoint": "TECHNIQUE_DECLARED"}}]
    reset = [{"event_type": "TURN_STARTED", "actor_id": FOE}]
    hit = [{"event_type": "DAMAGE_COMMITTED", "actor_id": OWNER, "source_definition_id": "line",
            "target_ids": [FOE], "payload": {"hp_damage": 19}}]

    def act(events):
        return chosen(situation(arts, options=[cast, option("kick")], events=events))

    assert act([]) == "line"
    assert act((answered + reset) * 4) == "kick"
    assert act((answered + reset) * 3 + answered) == "line"
    assert act((answered + reset) * 3 + answered + hit + reset) == "line"


def test_master_changes_delivery_after_two_interceptions_by_the_same_ward():
    arts = {"line": {**strike(24), "area": {"shape": "line", "size": 30}},
            "wave": {**strike(21), "area": {"shape": "sphere", "size": 20}}}
    cast = option("wave", None, hostile_damage_by_id={FOE: 21})
    answered = [{"event_type": "INTENT_ACCEPTED", "actor_id": OWNER, "source_definition_id": "line"},
                {"event_type": "REACTION_RESOLVED", "actor_id": FOE, "source_definition_id": "ward",
                 "target_ids": [OWNER], "payload": {"checkpoint": "TECHNIQUE_DECLARED"}}]
    start = [{"event_type": "TURN_STARTED", "actor_id": FOE}]

    def price(events, level=5):
        ctx = situation(arts, options=[cast], events=events)
        return technique(Turn(ctx, level), cast).parts.get("interruption", 0)

    assert price(answered + start) == 0
    assert price((answered + start) * 2) < 0
    assert price((answered + start) * 2, 3) == 0
    assert price((answered + start) * 2 + answered) == 0


def test_personal_sighting_is_used_even_if_the_team_roster_would_put_someone_elsewhere(monkeypatch):
    from combat import senses
    from combat.ai_observation import KnownCreature, OwnKnowledgeFrame
    from combat.ai_tactics import _remembered_guesses

    me = fighter(OWNER, "us", 4)
    remembered = KnownCreature(entity_id=FOE, name="Rival", position=(17, 6, 0), observed_sequence=2,
                               mode="LAST_OBSERVED", relation="ENEMY")
    friend = remembered.model_copy(update={"entity_id": FRIEND, "relation": "ALLY"})
    frame = OwnKnowledgeFrame(position=(4, 6, 0), creatures=(remembered, friend))
    monkeypatch.setattr(senses, "perceives_cell", lambda _, actor, p: p.x < 10)
    for team_report in (fighter(FOE, "them", 8), fighter(FOE, "them", 16)):
        assert _remembered_guesses(None, me, [me, team_report], frame) == [FOE]
    monkeypatch.setattr(senses, "perceives_cell", lambda *_: True)
    assert _remembered_guesses(None, me, [me], frame) == []


@pytest.mark.parametrize("level", range(1, 6))
def test_joint_planner_skips_only_discarded_work(monkeypatch, level):
    """Compare every selected and unselected receipt, including native safety decisions."""
    from combat.gate4_controller import LocalDeterministicController
    arts = {"surge": strike(26), "thrust": strike(12, slot="BONUS_ACTION")}
    place = {"destination": Position(x=6, y=6), "movement_cost_ft": 10}
    walk = option("move", None, "MOVE").model_copy(update=place)
    wrong = option("pacing", None, "MOVE", pacing_in_contact=True).model_copy(update=place)
    risky = option("flight", None, "MOVE", flight_tactics={
        "current": {"altitude_ft": 0}, "destination": {"evaluated": False}}).model_copy(update=place)
    other = [option("thrust", FOE, "BONUS_ACTION"), walk, wrong, risky]
    cases = [
        situation(arts, options=[option("surge"), *other]),
        situation(arts, options=[option("surge", ai_free_preparation=True), *other]),
        situation(arts, options=[option("surge", ai_repeated_setting=True), *other]),
        situation(arts, options=[option("surge", standing_cost_ft=15), *other]),
        situation(arts, options=[option("surge"), *other]).model_copy(update={"search_move_candidate_id": "move"}),
    ]
    native, joint = LocalDeterministicController(), TacticsController()
    for ctx in cases:
        before = ctx.model_dump_json()
        fast = joint.choose_primary_action(ctx, skill=level)
        with monkeypatch.context() as m:
            m.setattr(Turn, "supplies_values", False)
            assert joint.choose_primary_action(ctx, skill=level) == fast
        assert before == ctx.model_dump_json()
    ctx = cases[0]
    assert any(p.component == "immediate_effect" for p in native._score_candidate(
        ctx, ctx.legal_candidates[0], ()).components)


def test_joint_planner_matches_full_scoring_of_native_placements(tmp_path, monkeypatch):
    service, _, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART", "FIRE_TAL_FLAME_LASH"],
                                foe_at={"x": 10, "y": 5})
    ctx = service.ai_decision_context(session, progress_guard=True)
    player = TacticsController()
    for n in range(1, 6):
        quick = player.choose_primary_action(ctx, skill=n)
        with monkeypatch.context() as m:
            m.setattr(Turn, "supplies_values", False)
            assert quick == player.choose_primary_action(ctx, skill=n)


def test_a_fighter_keeps_its_player_and_its_effort_whatever_becomes_of_it():
    from story import arena

    for pid, player, level in (("left", "daoheart", 4), ("one", "daoheart", 2), ("right", "daoheart", 3),
                               ("four", "tactics", 1), ("hero", "tactics", 5), ("npc-1", "tactics", 3)):
        one = {"data": {"project": pid, "age": 18}, "kind": "person", "body": {"level": 1}}
        assert (assignment(arena.actor(one)), arena.skill(one)) == (player, level)
        one["data"].update(age=99)
        one["body"]["level"] = 12
        assert arena.skill(one) == max(level, 3)  # nobody comes so far and still fights like a beginner
        one["data"]["rules"] = True
        assert arena.skill(one) == 5
    drawn = [(assignment(str(i)), effort(str(i))) for i in range(1024)]
    assert len(set(drawn)) == 10 and 440 < sum(player == "tactics" for player, _ in drawn) < 584


def test_mixed_fight_dispatches_both_players_and_preserves_effort_on_rematch(tmp_path, monkeypatch):
    from tests.test_factory_live_match import _install
    from combat.daoheart import DaoheartController

    seen = set()
    def observe(player, name):
        choose = player.choose_primary_action

        def record(self, ctx, skill):
            seen.add((ctx.active_actor_id, name, skill))
            return choose(self, ctx, skill=skill)
        monkeypatch.setattr(player, "choose_primary_action", record)

    observe(TacticsController, "tactics")
    observe(DaoheartController, "daoheart")
    for pid in ("left", "four"):
        _install(tmp_path, pid, hit_points=100)
    l, r = "actor:factory.left", "actor:factory.four"
    service = CombatService(ROOT, tmp_path)
    opts = {l: "mixed", r: "mixed"}
    for a, b in [(l, r), (r, l)]:
        view = service.create_factory_match(project_ids=[a.removeprefix("actor:factory.")], opponent_actor_ids=[b],
                                            match_seed="ordered-" + a, computer_players=opts, maximum_rounds=2)
        match = view["match_id"]
        service = CombatService(ROOT, tmp_path)
        session = service._load_session(match)
        assert session.engine.computer_skill == {l: 4, r: 1}
        assert session.engine.computer_players == {l: "daoheart", r: "tactics"}
        view = service.presentation(match, session=session, include_candidates=False)
        assert {a["entity_id"]: (a["computer_player"], a["computer_skill"])
                for a in view["actors"]} == {l: ("daoheart", 4), r: ("tactics", 1)}
        seen.clear()
        for i in range(50):
            if session.engine.state.terminal_result:
                break
            service.local_step(match, session=session, include_match=False)
            if i == 0:
                service = CombatService(ROOT, tmp_path)
                session = service._load_session(match)
        assert session.engine.state.terminal_result
        assert seen == {(l, "daoheart", 4), (r, "tactics", 1)}
        assert replays(CombatService(ROOT, tmp_path)._load_session(match))
    manual = service.create_factory_match(project_ids=["left"], opponent_actor_ids=[r],
                                           computer_players={l: "tactics", r: "daoheart"}, computer_skill={r: 2})
    assert manual["metadata"]["computer_players"] == {l: "tactics", r: "daoheart"}
    assert manual["metadata"]["computer_skill"] == {l: 4, r: 2}


def test_passage_needs_enough_travel_to_reach_a_free_square_beyond_the_blocker():
    from tests.h1_support import duel, ME, FOE as blocker
    from tests.test_sol175_search import context

    engine = duel("ATHLETICS_BASE_ATHLETIC_TRAINING")
    engine.grid.blocked = frozenset((x, y) for x in range(engine.grid.width) for y in (5, 7))
    for feet, reachable in ((5, False), (15, True)):
        engine.state.actors[ME].movement_remaining_ft = feet
        ctx = context(engine)
        tumble = next(c for c in ctx.legal_candidates if c.display_name.endswith(": Tumble"))
        assert (blocker in ctx.tactics["actions"][tumble.source_definition_id]["crossings"]) == reachable
        assert (technique(Turn(ctx, 5), tumble).total > 0) == reachable


def test_the_computer_weighs_every_turn_it_can_take():
    """Catches: a fight that ends at the computer's first decision over a law beside an area without a name of its own, over a
    gift of more blows while a comrade has no blow to strike, or before a foe it has hurt that only
    its true sight still finds."""
    from tests.h1_support import duel, ALLY, FOE
    from tests.test_sol175_search import context

    talisman, noon = "tianxia.talent.talismans.", "tianxia.talent.yang.twice_before_noon"
    law = duel([talisman + "the_law_of_this_street", talisman + "talisman_spirits_bombs_permanent_jade#talisman_wall"], cl=17)
    gift = duel(noon, cl=17, ally_mids=[noon])
    gift.action_catalog = {key: action for key, action in gift.action_catalog.items() if action.owner_id != ALLY}
    gift.state.actors[ALLY].action_ids = ()
    unseen = duel([noon, "tianxia.talent.the_hidden_eye.sovereign_awareness_stalker_evolutions#true_sight"], cl=17)
    foe = unseen.state.actors[FOE]
    unseen._commit_damage(foe, 5, "POISON", "test", unseen.state.current_actor_id, None, reaction_depth=0)
    unseen._apply_condition(foe, "condition:typed.invisible", "test:concealment", FOE, expires_on=None)
    for engine, name in ((law, "Talisman Wall"), (gift, "Twice Before Noon"), (unseen, "Twice Before Noon")):
        assert any(name in engine.action_catalog[key].display_name for key in context(engine).tactics["actions"])
