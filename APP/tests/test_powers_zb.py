"""Placed objects, fields and carried charges: one table per shared rule, played in a real fight."""
import pytest

from tests.foundation_fight import *
from tests.h1_support import duel, give
from tests.test_powers_points_masks import choose, conditions
from tests.test_powers_ue_force import offered, press
from combat import carry, chosen_system, source_authority, typed_reactions, zones
from combat import typed_executor as T
from combat.gate2_runtime_models import Position

QI = "tianxia.subpath.qi."
RAY = "FIRE_TAL_SCORCHING_RAY_ART"
ARMAMENT = "tianxia.path.qi_cultivation.feature.domain_armament"
FOREVER = {"kind": "until_removed"}


def own(subpath, *names):
    return [f"{QI}{subpath}.feature.{name}" for name in names]


KIAI = own("kiai_master", "kiai", "commanding_voice")
CAVALRY = own("iron_rain_cavalry_saber_cultivator", "iron_rain_advance", "iron_cavalry_front")
MAUL = own("heaven_anvil_maul_cultivator", "heaven_anvil_impact", "earthshaking_blow", "hammer_the_core_out_of_rhythm",
           "hundred_hammer_meteor_foundry", "heaven_anvil_judgment")
KARMA = own("karma_thread_cultivator", "see_and_bind_the_thread", "return_the_deed", "ripen_cause_into_consequence")
SEVER = own("heaven_splitting_conceptual_severance", "first_concept_cutting_edge", "divide_heaven_and_earth")


def kit(weapon):
    return {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon." + weapon, "name": weapon.title(), "quantity": 1}]}}


def fight(mids, weapon="longsword"):
    return Fight(mids, cl=18, qi=30, kit=kit(weapon))


def against(mids, theirs, weapon="longsword", at=(4, 6)):
    """My abilities against an enemy who owns `theirs`, standing on `at`; the usual foe steps away."""
    f = Fight.__new__(Fight)
    f.loud, f.name = False, None
    f.e = duel(mids, ally_mids=theirs, cl=18, kit=kit(weapon))
    f.me, f.ally, f.foe = (f.e.state.actors[who] for who in (ME, ALLY, FOE))
    for who in (ME, ALLY):
        give(f.e, who, qi=30)
    f.ally.team_id = f.foe.team_id
    f.ally.position, f.foe.position = Position(x=at[0], y=at[1]), Position(x=12, y=12)
    f.mark = len(f.e.events)
    return f


def run(f, *effects, who=ME, target=FOE, cl=18):
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == who)
    actors = f.e.state.actors
    context = T.Context(f.e, actors[who], action, None, {"numbers": {"pb": 6, "save_dc": 15, "cl": cl, "key_mod": 4}}, [actors[target]], actors[target], {})
    T.run_effects(context, [dict(effect) for effect in effects])


def marked(f, name, count, target):
    run(f, {"type": "mark", "mark": name, "count": count, "stacking": "PB", "applies_to": "target", "duration": FOREVER}, target=target)


def begin(f, who):
    ready(f.e)
    f.e.state.current_actor_id = who
    f.e.state.round_number += 1
    typed_reactions.on_turn_start(f.e, f.e.state.actors[who])


def names(f, who=ME, target=None):
    ready(f.e)
    f.e.state.current_actor_id = who
    return {c.display_name for c in f.e.legal_candidates() if c.actor_id == who and target in (None, *c.target_ids)
            and not c.display_name.startswith("Augment ")}


def spot(actor):
    return actor.position.x, actor.position.y


# Why: a printed "X marks" that arrives as one mark makes every later price and gate wrong.
@pytest.mark.parametrize("count", [1, 3, 6])
def test_a_mark_arrives_as_often_as_it_says(count):
    f = fight(KARMA)
    marked(f, "Karmic Burden", count, FOE)
    assert [c.data["count"] for c in f.foe.conditions.values()] == [count]


# Why: "approach" and "flee" must move the foe itself on its own turn, not the speaker and not at once.
@pytest.mark.parametrize("word,start,closer", [("Approach", (12, 6), True), ("Flee", (5, 6), False)])
def test_a_commanded_creature_walks_by_itself_on_its_turn(word, start, closer):
    f = fight(KIAI)
    f.foe.position, mine = Position(x=start[0], y=start[1]), spot(f.me)
    press(f, "Commanding Voice: " + word, [2], target=FOE)
    assert spot(f.foe) == start
    f.me.reaction_available = False
    begin(f, FOE)
    assert spot(f.me) == mine
    assert (abs(f.foe.position.x - mine[0]) < abs(start[0] - mine[0])) == closer


# Why: "drops what it holds and can't pick it up" was two dead words; both must bite, and only for the printed time.
def test_a_dropped_weapon_cannot_be_picked_up_while_the_command_lasts():
    f = fight(KIAI)
    held, hand = carry.possessions(f.e, f.me)[0], next(iter(carry.hand_parts(f.e, f.me)))
    f.e._apply_condition(f.me, "condition:typed.held_object", "test", ME, expires_on="UNTIL_REMOVED", unavoidable=True, data={
        "item_key": held["key"], "item_name": "Longsword", "owner": ME, "object_id": held["object"], "held_by": ME, "hand": hand, "object_location": "hand:" + hand})
    press(f, "Commanding Voice: Release", [2], target=ME)
    assert not carry.held_possessions(f.e, f.me)
    assert not any("ick up" in name for name in names(f))
    f.me.conditions = {key: c for key, c in f.me.conditions.items() if "hands_open" not in c.condition_id}
    f.e.state.state_version += 1
    assert any("ick up" in name for name in names(f))


# Why: a "proficiency bonus to these checks" row reached no roll at all, and must not reach the other checks.
@pytest.mark.parametrize("check,bonus", [("Persuasion", True), ("Athletics", False)])
def test_a_check_bonus_reaches_its_own_checks_only(check, bonus):
    f = fight(KIAI)
    roll = f.e.roll_check(modifier=0, actor_id=ME, reason="test", ability="CHA", skill=check)
    assert (roll.modifier > 0) == bonus


# Why: an area may stand on the user or on the placed armament, and must follow the one that was picked.
@pytest.mark.parametrize("answer,follows", [("Yourself", "me"), ("Domain Armament", "armament")])
def test_a_field_follows_the_center_that_was_picked(monkeypatch, answer, follows):
    choose(monkeypatch, answer)
    f = fight([*CAVALRY, ARMAMENT, *(key for key in mechanics() if key.startswith(ARMAMENT + "#"))], "dao")
    f.foe.position = Position(x=12, y=12)
    press(f, "Domain Armament", at=" 5,6")
    press(f, "Iron Cavalry Front")
    front = next(z for z in zones.typed_zones(f.e) if z.trigger_profile["name"] == "Iron Cavalry Front")
    assert (front.center.x, front.center.y) == (spot(f.me) if follows == "me" else (5, 6))


# Why: "one Opportunity Attack against all of you" fails if each rider still draws its own.
def test_creatures_in_the_front_draw_one_opportunity_attack_together():
    f = fight(CAVALRY, "dao")
    press(f, "Iron Cavalry Front")
    assert T.opportunity(f.e, f.foe, f.me) is not False
    f.e._append_event("REACTION_RESOLVED", "system:combat.opportunity_attack", actor_id=FOE, target_ids=(ALLY,))
    assert T.opportunity(f.e, f.foe, f.me) is False


# Why: a rule on one chosen system must price or forbid that system and nothing else of the foe's.
@pytest.mark.parametrize("blow,stacks,still_there", [("Core Hammering", 2, True), ("Judgment", 4, False)])
def test_a_rule_can_name_one_system_of_the_foe(monkeypatch, blow, stacks, still_there):
    choose(monkeypatch, "Core Hammering", "Factory character", "Fire")
    f = against(MAUL, [RAY], "da_chui")
    marked(f, "Anvil Fracture", stacks, ALLY)
    if still_there:
        press(f, "Chui", [15, 5, 5, 2, 5, 5], target=ALLY)
    else:
        press(f, "Judgment", [5] * 12 + [2], at=" 4,6")
    f.me.reaction_available = False
    assert any("Scorching Ray" in name for name in names(f, ALLY)) == still_there
    assert any("Unarmed" in name for name in names(f, ALLY))
    if still_there:
        before = f.ally.resources["resource:core.qi"]
        f.e.state.current_actor_id = ALLY
        script(f.e, [2] * 6)
        use(f.e, "Scorching Ray Art", ME, ALLY)
        assert before - f.ally.resources["resource:core.qi"] == 6


# Why: a dividing wall that lets the divided thing through, or stops everything, is a worthless wall.
@pytest.mark.parametrize("divided,stopped", [("Qi", True), ("Healing", False)])
def test_a_division_stops_what_it_divides(monkeypatch, divided, stopped):
    real = source_authority.effective_level
    monkeypatch.setattr(source_authority, "effective_level", lambda engine, actor: 10 if actor.entity_id == ALLY else real(engine, actor))
    f = against(SEVER, [RAY], "ji", at=(9, 6))
    f.me.reaction_available = False
    assert any("Scorching Ray" in name for name in names(f, ALLY, ME))
    press(f, "Division of " + divided, at=" 6,6")
    assert any("Scorching Ray" in name for name in names(f, ALLY, ME)) != stopped


# Why: a field's edge must stop what is shot in from outside by a weaker enemy only, and a cut through a field must open
# that strip of it and leave the rest standing.
def test_the_edge_of_a_field_and_a_cut_through_it(monkeypatch):
    real, level = source_authority.effective_level, {}
    monkeypatch.setattr(source_authority, "effective_level", lambda engine, actor: level.get(actor.entity_id) or real(engine, actor))
    greatblade = own("mountain_cleaving_greatblade_cultivator", "divide_mountain_and_river")
    f = against([*greatblade, RAY], own("orbiting_shield_warden", "nine_shields_seal_heaven"), at=(8, 12))
    f.me.position = Position(x=0, y=0)
    f.e.state.current_actor_id, f.ally.action_available = ALLY, True
    use(f.e, "Nine Shields Seal Heaven: Formation of the Sheltered Heaven at 9,9", actor_id=ALLY)
    field = next(iter(f.e.state.zones.values()))
    for mine, offered_now in ((10, False), (18, True), (20, True)):
        level[ME] = mine
        assert any("Scorching Ray" in name for name in names(f, ME, ALLY)) == offered_now
    ready(f.e)
    whole = len(field.affected_cells)
    script(f.e, [20] + [1] * 40)  # an equal who fails the check still opens the strip for a turn
    press(f, "Divide Mountain and River", at=" 9,9")
    assert field.active and 0 < len(field.affected_cells) < whole


# Why: helping somebody against what holds it hurts that object; one good check must not remove 108 Hit Points of it, and the
# button for it must be there for a helper even when the held one's own techniques are sealed.
def test_a_check_that_damages_the_object_leaves_it_standing():
    f = fight(own("cultivator_of_seals", "heaven_sealing_edict"))
    press(f, "Heaven-Sealing Edict", [1], target=FOE)
    pillars = lambda: [one for one in f.e.state.objects.values() if "Pillar" in str((one.component or {}).get("name"))]
    assert len({(one.position.x, one.position.y) for one in pillars()}) == 3
    f.e.state.current_actor_id, f.foe.action_available = FOE, True
    script(f.e, [20])
    use(f.e, "Break free", actor_id=FOE)
    assert sorted(one.current_hp for one in pillars()) == [98, 108, 108]


# Why: harm answered with harm must hurt the one who did it, once, and never the creature it was done to.
def test_a_ripened_deed_returns_to_the_one_who_did_it():
    f = fight(KARMA)
    marked(f, "Karmic Burden", 4, FOE)
    f.me.reaction_available = False
    press(f, "Fruit of Violence", [2], target=FOE)
    foe, ally = f.foe.current_hp, f.ally.current_hp
    script(f.e, [5] * 12)
    f.e.state.current_actor_id = FOE
    f.e._commit_damage(f.ally, 20, "FIRE", "test", FOE, None, reaction_depth=0)
    assert f.ally.current_hp == ally - 20
    assert f.foe.current_hp < foe


# Why: a push was announced twice, so everything that answers a push answered it twice.
def test_a_push_is_announced_once():
    f = fight(KARMA)
    told, real = [], typed_reactions.on_event

    def listen(engine, event, *args, **kwargs):
        told.append(event["kind"])
        return real(engine, event, *args, **kwargs)
    typed_reactions.on_event = listen
    try:
        run(f, {"type": "forced_movement", "direction": "away", "distance_ft": 10, "applies_to": "target"})
    finally:
        typed_reactions.on_event = real
    assert told.count("forced_moved") == 1


# Why: protection "from lower Cultivation Levels" stopped the whole fight the first time it was asked.
@pytest.mark.parametrize("who,level,frightened", [(FOE, 5, False), (ME, 18, True)])
def test_protection_by_level_looks_at_who_does_it(who, level, frightened):
    f = fight(own("emotion_cultivator", "emotional_pulse", "weather_of_the_heart"))
    press(f, "Weather of Fear", [2] * 4)
    run(f, {"type": "condition", "condition": "frightened", "applies_to": "target", "duration": "one_minute"}, who=who, target=ALLY, cl=level)
    assert ("frightened" in conditions(f.ally)) == frightened


# Why: an ally that falls gets its printed second chance after the blow, and only once.
def test_a_fallen_guest_is_kept_once():
    f = fight(own("hearthfire_cultivator", "kindled_hearth", "flame_that_welcomes_all"))
    press(f, "Flame That Welcomes All")
    kept = []
    for _ in range(2):
        f.ally.current_hp, f.ally.temporary_hp = 5, 0
        f.e.state.current_actor_id = FOE
        f.e._commit_damage(f.ally, 50, "FORCE", "test", FOE, None, reaction_depth=0)
        kept.append(f.ally.temporary_hp > 0)
    assert kept == [True, False]


# Why: a pick inside a pick was filled in by the outer one, so "one technique" shut the whole system.
@pytest.mark.parametrize("roll,shut", [(20, "tianxia.aspect.fire"), (1, RAY)])
def test_a_pick_inside_a_pick_keeps_its_own_answer(monkeypatch, roll, shut):
    choose(monkeypatch, "Factory character", "Fire", "Scorching Ray")
    real = source_authority.effective_level
    monkeypatch.setattr(source_authority, "effective_level", lambda engine, actor: 20 if actor.entity_id == ALLY else real(engine, actor))
    f = against(MAUL, [RAY], "da_chui")
    f.ally.maximum_hp = f.ally.current_hp = 900
    marked(f, "Anvil Fracture", 4, ALLY)
    f.me.reaction_available = False
    press(f, "Judgment", [5] * 11 + [2] + [roll] * 9, at=" 4,6")
    assert chosen_system.barred(f.ally) == {shut}


# Why: "a hostile Qi-powered effect" was read as any fire at all; a plain blow must not feed the cauldron.
@pytest.mark.parametrize("blow,at,fed", [("Scorching Ray Art", (9, 6), 1), ("Unarmed Strike", (4, 6), 0)])
def test_only_a_powered_effect_is_swallowed(blow, at, fed):
    f = against(own("heaven_devouring_black_cauldron", "swallow_the_residue"), [RAY], at=at)
    names(f, ALLY)
    script(f.e, [15] + [4] * 30)
    use(f.e, blow, ME, ALLY)
    assert f.me.resources.get("resource:named.essence", 0) == fed


SWEEP = own("mountain_cleaving_greatblade_cultivator", "broadside_mountain_sweep")
RIVER = ["tianxia.tradition.spirit.black_current_walker.feature.river_cut_passage"]
EMBRYO = own("living_quicksilver_immortal_embryo", "divide_the_immortal_embryo")


def test_an_area_swing_reaches_its_whole_area_and_is_no_ranged_shot():
    f = fight(SWEEP, weapon="zhan_ma_dao")
    f.ally.team_id, f.ally.position = f.foe.team_id, Position(x=f.me.position.x, y=f.me.position.y + 1)
    f.foe.position = Position(x=6, y=6)
    f.me_uses("Broadside Mountain Sweep at 6,6")
    rolled = next(row.payload for row in f.e.events if row.event_type == "ATTACK_ROLLED" and FOE in row.target_ids)
    assert "DISADVANTAGE" not in str(rolled)


def test_nobody_asked_a_walk_through_creatures_leads_through_a_foe():
    f = Fight(RIVER, primary="Resonance", cl=18, resonance=20)
    hp = f.foe.current_hp
    f.me_uses("River-Cut Passage")
    assert f.foe.current_hp < hp


def test_nobody_takes_a_blow_for_a_summoned_body():
    f = Fight(EMBRYO, cl=18)
    f.me_uses("Divide the Immortal Embryo")
    body = next(who for who in f.e.state.actors if "quicksilver_body" in who)
    hp = f.me.current_hp
    f.foe_hits(20, who=body, reach=60)
    assert f.me.current_hp == hp
