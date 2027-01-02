"""Weapon arts, seals, shields and stolen things: one test per shared rule, each with what must not happen."""
import pytest

from combat import needle, save_context, typed_executor, zones
from combat.gate2_runtime_models import Position, ReactionDecision
from combat.paid_relocation import Destination
from tests.athletics_sweep_support import BOW_KIT
from tests.foundation_fight import ALLY, FOE, ME, ActionIntent, Fight, mechanics, picking, ready, script, use

FOCUS = "resource:core.martial_focus"
SNIPE, SHOT = "TAL_SNIPER_SNIPER_TRAINING", "Gong Jian (Bow and Arrow) attack: Snipe Shot"
SHIELD = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.armor.shield", "name": "Shield", "quantity": 1}]}}
DAO = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao", "name": "Dao", "quantity": 1}]}}


def part(end):
    return next(key for key in mechanics() if key.endswith(end))


def rivals(*mine, theirs=(), kit=None):
    """Me against a second built fighter, 5 ft south of me; everybody has points and a lot of HP."""
    f = Fight([part(end) for end in mine], cl=20, primary="Qi", allies=[part(end) for end in theirs], **({"kit": kit} if kit else {}))
    f.ally.team_id, f.foe.position = f.foe.team_id, Position(x=12, y=12)
    for who in (f.me, f.ally, f.foe):
        who.maximum_hp = 2000
        who.current_hp = 900
    return f


def press(f, name, target=None, by=ME, dice=(), pick=(), at=None, answering=True):
    ready(f.e)
    f.me.reaction_available = answering
    who = f.e.state.actors[by]
    for pool in who.resources:
        who.resources[pool] = who.resource_maximums.get(pool, 1)
    f.e.state.current_actor_id, who.action_available, who.bonus_action_available = by, True, True
    c = next(c for c in f.e.legal_candidates() if c.actor_id == by and c.display_name.startswith(name) and (target is None or tuple(c.target_ids) == (target,))
             and (at is None or c.destination and (c.destination.x, c.destination.y) == at))
    script(f.e, [*dice, *[2] * 60])
    with picking(*pick):
        f.e.execute_intent(ActionIntent(intent_id=f"z{len(f.e.events)}", decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                        actor_id=by, target_ids=c.target_ids, destination=c.destination))


def run(f, who, *effects, by=ME):
    action, target = next(a for a in f.e.action_catalog.values() if a.owner_id == ME), f.e.state.actors[who]
    typed_executor.run_effects(typed_executor.Context(f.e, f.e.state.actors[by], action, f._intent(by, who), {"numbers": {"pb": 4, "save_dc": 15, "cl": 20}}, [target], target, {}), list(effects))


def end_turn(f):
    who = f.e.deciding_actor().entity_id
    use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.actor_id == who and c.display_name.startswith("End ")), actor_id=who)


def bears(who, word):
    return any(word in c.condition_id for c in who.conditions.values())


# Why: a shot that passes through walls is offered at a foe seen before the wall came between; the plain shot is not.
def test_a_shot_through_solid_things():
    f = rivals(SNIPE, "#phasic_shot", kit=BOW_KIT)
    f.ally.position = Position(x=9, y=6)
    ready(f.e)
    f.e.legal_candidates()  # I see where it stands
    wall = {(6, y) for y in range(14)}
    f.e.grid.blocked, f.e.grid.opaque = frozenset({*f.e.grid.blocked, *wall}), frozenset({*f.e.grid.opaque, *wall})
    ready(f.e)
    names = {c.display_name for c in f.e.legal_candidates() if ALLY in c.target_ids}
    assert SHOT not in names and SHOT + " + Phasic Shot" in names


# Why: a charge goes straight through the creatures in its line, strikes each once and stops past them.
def test_a_charge_through_a_line_of_foes():
    f = rivals("secret_saber_manuals_gm_approval", kit=DAO)
    f.foe.position, f.ally.position = Position(x=5, y=6), Position(x=6, y=8)
    press(f, "Red Gate Charge", at=(8, 6))
    assert (f.me.position.x, f.me.position.y) == (8, 6)
    assert f.foe.current_hp < 900 == f.ally.current_hp


# Why: a technique held back resolves at the end of that turn, not never and not at once.
def test_a_technique_delayed_to_the_end_of_the_turn():
    f = rivals("#interrupting_point", "PRESSURE_POINTS_BASE_PRECISION_CONTACT", "PRESSURE_POINTS_BASE_TOUCH_THE_POINT", theirs=["#devouring_dune_mouth"])
    press(f, "Precision", ALLY, dice=[19], pick=["Touch"])
    press(f, "Devouring Dune", by=ALLY, pick=["Interrupting"])
    held = not any(z.active for z in f.e.state.zones.values())
    end_turn(f)
    assert held and any(x.event_type == "ZONE_CREATED" for x in f.e.events)


# Why: a charge held back still knows which square it was aimed at.
def test_a_charge_delayed_to_the_end_of_the_turn():
    f = rivals("#interrupting_point", "PRESSURE_POINTS_BASE_PRECISION_CONTACT", "PRESSURE_POINTS_BASE_TOUCH_THE_POINT", theirs=["secret_saber_manuals_gm_approval"], kit=DAO)
    press(f, "Precision", ALLY, dice=[19], pick=["Touch"])
    start = f.ally.position
    press(f, "Red Gate Charge", by=ALLY, at=(start.x, start.y + 2), pick=["Interrupting"])
    held = f.ally.position == start
    end_turn(f)
    assert held and (f.ally.position.x, f.ally.position.y) == (start.x, start.y + 2)


# Why: Concentration about to be lost can be kept by a Reaction; without it the same blow ends it.
@pytest.mark.parametrize("ids,kept", [(["SMOKE_BASE_SMOKE_VEIL"], False), (["SMOKE_BASE_SMOKE_VEIL", "#shield_soul_never_falls"], True)])
def test_concentration_about_to_be_lost_is_a_moment(ids, kept):
    f = rivals(*ids, kit=SHIELD)
    press(f, "Smoke Veil", at=(3, 9))
    f.me.reaction_available = True
    script(f.e, [1] * 40)
    with picking("Keep Concentration"):
        run(f, ME, {"type": "damage", "applies_to": "target", "flat": 80, "damage_types": ["force"]}, by=ALLY)
    assert bool(f.me.concentration) is kept


# Why: a Reaction to a marked creature's turn ending comes before the next turn begins, and only for the marked one.
@pytest.mark.parametrize("marked", [True, False])
def test_the_end_of_a_marked_creatures_turn_is_a_moment(marked):
    f = rivals("#ambush_from_below")
    if marked:
        run(f, ALLY, {"type": "mark", "mark": "Shadow Mark", "applies_to": "target", "duration": {"kind": "until_end_of_scene"}})
    f.e.state.current_actor_id, f.me.reaction_available = ALLY, True
    script(f.e, [2] * 40)
    with picking("Ambush"):
        end_turn(f)
    assert (f.ally.current_hp < 900) is marked


# Why: a stolen lasting technique leaves its owner whole and serves the thief; a failed try leaves it where it is.
@pytest.mark.parametrize("dice,stolen", [([20, 1, 1, 1], True), ([1, 20, 20, 20], False)])
def test_a_lasting_technique_changes_hands_whole(dice, stolen):
    f = rivals("#steal_ongoing_technique", "TAL_SCOUNDREL_STEAL", theirs=["#desert_skin_method"], kit=DAO)
    press(f, "Desert Skin", by=ALLY)
    press(f, "Steal Ongoing", ALLY, dice=dice)
    assert (bears(f.me, "desert_skin"), bears(f.ally, "desert_skin")) == (stolen, not stolen)


def test_readiness_spends_the_mark_to_keep_only_the_first_die():
    f = rivals("#diminish_readiness")
    run(f, ALLY, {"type": "mark", "mark": "Waning Mark", "applies_to": "target", "duration": "one_minute"},
        {"type": "next_d20_mode", "applies_to": "target", "duration": "one_minute"})
    press(f, "Unarmed Strike", ME, by=ALLY, dice=[2, 19], pick=["Readiness"])
    roll = next(e.payload for e in f.e.events if e.event_type == "ATTACK_ROLLED")
    assert roll["natural_result"] == 2 and not typed_executor.bears_mark(f.ally, ME, "Waning Mark")


def test_controller_pays_four_for_the_formation():
    f = rivals("#thousand_sword_formation", "ten_thousand_sword_controller")
    press(f, "Thousand Sword Formation")
    assert f.pool("qi") == 26 and any(a.summon for a in f.e.state.actors.values())


def test_the_echo_gets_its_own_deflect():
    f = rivals("#shield_of_the_second_answer", "SHIELD_BASE_ACTIVE_DEFENSE", "smashing_counter_deflect_counter", kit=SHIELD)
    for first in (True, False):
        press(f, "Unarmed Strike", ME, by=ALLY, dice=[10, 10], pick=["Active", "Smashing", "Knock"], answering=first)
    assert sum(e.event_type == "REACTION_RESOLVED" and e.source_definition_id.endswith("smashing_counter_deflect_counter") for e in f.e.events) == 2
    assert not bears(f.me, "second_answer") and not f.me.reaction_available


def test_purification_removes_impurity_or_a_pill_side_effect():
    f = rivals("#purification_formula", theirs=["meridian_sealing_pill_recipe_volatile"])
    press(f, "Meridian-Sealing Pill", ME, by=ALLY)
    assert bears(f.me, "no_cp_regain")
    f.e.state.current_actor_id = ME
    use(f.e, "Purification Formula: End an alchemical side effect", ME)
    assert not bears(f.me, "no_cp_regain")
    f.me.resources["resource:named.pill_impurity"] = 4
    script(f.e, [3])
    f.me_uses("Purification Formula: Remove 1d4 Pill Impurities", ME)
    assert f.pool("pill_impurity") == 1


# Why: an echo set on an ally answers the next blow at that ally and is then used up.
def test_an_echo_on_an_ally_is_used_once():
    f = rivals("#shield_of_the_second_answer", "SHIELD_BASE_ACTIVE_DEFENSE", "TAL_SHIELD_COVER_ALLY", kit=SHIELD)
    f.foe.team_id, f.foe.position, f.ally.position = f.me.team_id, Position(x=4, y=7), Position(x=4, y=8)
    seen = []
    for die, answering in ((4, True), (5, False)):
        press(f, "Unarmed Strike", FOE, by=ALLY, dice=[die], pick=["Cover Ally", "Active", "Second"], answering=answering)
        seen.append(bears(f.foe, "second_answer"))
    assert seen == [True, False]


# Why: a foe too large to be thrown back is held at a distance: it may not come nearer than the shield says.
def test_a_huge_foe_is_held_at_a_distance():
    f = rivals("#world_shouldering_face", kit=SHIELD)
    f.ally.size_category = "Huge"
    press(f, "Unarmed Strike", ME, by=ALLY, dice=[19], pick=["Hold the blow", "World"])
    assert bears(f.ally, "held_at_distance")


def hold(f, monkeypatch, *words):
    """My turn: I press Ready and pick these; then it is the foe's turn."""
    f.e.typed_control_modes = {ME: "MANUAL"}
    with picking(*words):
        monkeypatch.setattr(save_context, "ask", needle.ask)
        press(f, "Ready", dice=[])
    ready(f.e)
    f.e.state.current_actor_id = FOE


# Why: Ready is paid for on my turn and played on another's; it must go off once, at the moment picked, with my Reaction, and be lost if the
# Concentration that holds it breaks. The computer is not offered it while it knows where an enemy is (its lists stay as short as they were).
def test_a_readied_ability_goes_off_when_its_moment_comes(monkeypatch):
    f = Fight(["FIRE_TAL_FIREBALL_ART"], cl=10, cp=9)
    ready(f.e)
    assert not any(c.display_name == "Ready" for c in f.e.legal_candidates())
    f.foe.position = Position(x=11, y=6)
    for broken in (False, True):
        qi = f.me.resource_maximums["resource:core.qi"]
        hold(f, monkeypatch, "fireball", "within 5 feet")
        assert f.me.resources["resource:core.qi"] < qi and f.me.concentration and bears(f.me, "readied")
        if broken:
            f.e._end_concentration(f.me, "FAILED_SAVE")
            assert not bears(f.me, "readied")
        hp, f.me.reaction_available = f.foe.current_hp, True
        f.foe.position, f.foe.movement_remaining_ft = Position(x=6, y=6), 30
        step = next(c for c in f.e.legal_candidates() if c.kind == "MOVE" and f.e.grid.distance_ft(c.destination, f.me.position) == 5)
        f.e.execute_intent(ActionIntent(intent_id=f"walk{broken}", decision_id=step.decision_id, candidate_id=step.candidate_id, actor_id=FOE,
                                        state_version=step.state_version, target_ids=step.target_ids, destination=step.destination))
        assert (f.foe.current_hp < hp, f.me.reaction_available) == ((False, True) if broken else (True, False))
        assert not bears(f.me, "readied") and f.me.concentration is None


# Why: the computer, with no enemy to be found, readies its best blow by itself; it goes off at the enemy that comes into view, not at one it cannot aim at.
def test_the_computer_readies_its_blow_for_an_enemy_it_cannot_find():
    f = Fight([SNIPE, part("#phasic_shot")], cl=9, primary="Qi", kit=BOW_KIT)
    f.foe.position, f.foe.armor_class, f.ally.position = Position(x=11, y=1), 5, Position(x=1, y=12)
    wall = {(8, y) for y in range(8)}
    f.e.grid.blocked, f.e.grid.opaque = frozenset({*f.e.grid.blocked, *wall}), frozenset({*f.e.grid.opaque, *wall})
    ready(f.e)
    use(f.e, "Ready")
    assert bears(f.me, "readied")
    hp, f.e.state.current_actor_id, f.me.reaction_available = f.foe.current_hp, FOE, True
    for x, y, shot in ((11, 5, False), (11, 9, True)):
        f.foe.movement_remaining_ft = 60
        step = next(c for c in f.e.legal_candidates() if c.kind == "MOVE" and c.destination == Position(x=x, y=y))
        script(f.e, [15] * 40)
        f.e.execute_intent(ActionIntent(intent_id=f"walk{y}", decision_id=step.decision_id, candidate_id=step.candidate_id, actor_id=FOE,
                                        state_version=step.state_version, target_ids=step.target_ids, destination=step.destination))
        assert (f.foe.current_hp < hp, bears(f.me, "readied")) == (shot, not shot)


# Why: the two most wanted readied acts: get away once an enemy has attacked me (hit or miss), and not when it attacks a friend.
def test_a_readied_teleport_answers_only_an_attack_on_me(monkeypatch):
    f = Fight(["tianxia.talent.void.empty_step_bonus_action_20_ft_1_cp_stamina"], cl=10, cp=9)
    f.foe.position, f.ally.position = Position(x=4, y=6), Position(x=5, y=6)
    hold(f, monkeypatch, "empty step", "attacked you")
    monkeypatch.setattr("combat.paid_relocation.ask_destination", lambda ctx, reach, **how: Destination(Position(x=0, y=6), True))
    start = f.me.position
    for target in (ALLY, ME):
        f.e.state.current_actor_id, f.foe.action_available, f.me.reaction_available = FOE, True, True
        blow = next(c for c in f.e.legal_candidates() if c.display_name == "Unarmed Strike" and target in c.target_ids)
        script(f.e, [2] * 40)  # it misses
        f.e.execute_intent(ActionIntent(intent_id=f"blow{target}", decision_id=blow.decision_id, candidate_id=blow.candidate_id, actor_id=FOE,
                                        state_version=blow.state_version, target_ids=blow.target_ids, destination=blow.destination))
        assert bears(f.me, "readied") is (target == ALLY) and (f.me.position == start) is (target == ALLY)


# Why: "keep Focus if it does not happen": a readied weapon attack of this fighter is paid for only as it is made; and what works on my own hits
# rolls one die again once a fight, for the readied shot only.
def test_a_readied_shot_keeps_focus_and_may_roll_again_on_a_hit(monkeypatch):
    f = Fight([SNIPE, part("#phasic_shot"), "insight.patient-trigger"], cl=9, primary="Qi", kit=BOW_KIT)
    f.foe.position, f.foe.armor_class, f.ally.position = Position(x=10, y=6), 10, Position(x=11, y=6)
    hold(f, monkeypatch, "snipe shot", "phasic shot", "has attacked anyone")
    assert f.me.resources[FOCUS] == 1 and f.me.concentration is None and bears(f.me, "readied")
    blow = next(c for c in f.e.legal_candidates() if c.display_name == "Unarmed Strike" and ME not in c.target_ids)
    f.me.reaction_available = True
    script(f.e, [2, 15, 20, *[2] * 40])  # the foe misses; my shot hits, and rolls again: a 20
    f.e.execute_intent(ActionIntent(intent_id="blow", decision_id=blow.decision_id, candidate_id=blow.candidate_id, actor_id=FOE,
                                    state_version=blow.state_version, target_ids=blow.target_ids, destination=blow.destination))
    shots = [e.payload["total"] for e in f.e.events if e.event_type == "ATTACK_ROLLED" and e.actor_id == ME]
    assert shots and shots[0] >= 20 and not bears(f.me, "readied")


# Why: one Reaction a round: an automatic defence must not take it from the act its player paid an Action to ready; the player says which.
def test_an_automatic_defence_asks_before_it_takes_the_reaction_of_a_readied_act(monkeypatch):
    f, asked = Fight([SNIPE, part("#phasic_shot"), "tianxia.talent.fire.fire_ward"], cl=9, primary="Qi", kit=BOW_KIT), []

    def answer(_intent, checkpoint, reactor, source, **_more):
        asked.append(source)
        return ReactionDecision(checkpoint=checkpoint, reactor_id=reactor, reaction_source_id=source, selection="USE" if source.endswith("combat.ready") else "DECLINE")
    for held in (False, True):
        if held:
            hold(f, monkeypatch, "snipe shot", "phasic shot", "has attacked anyone")
        monkeypatch.setattr(f.e, "_reaction_decision", answer)
        f.e.typed_ask_reactors = {ME}
        f.e.state.current_actor_id, f.foe.action_available, f.me.reaction_available = FOE, True, True
        blow = next(c for c in f.e.legal_candidates() if c.display_name == "Unarmed Strike" and ME in c.target_ids)
        script(f.e, [19, 3, 15, *[2] * 40])
        f.e.execute_intent(ActionIntent(intent_id=f"blow{held}", decision_id=blow.decision_id, candidate_id=blow.candidate_id, actor_id=FOE,
                                        state_version=blow.state_version, target_ids=blow.target_ids, destination=blow.destination))
        assert any("fire_ward" in one for one in asked) is held and not f.me.reaction_available
        assert any(e.event_type == "ATTACK_ROLLED" and e.actor_id == ME for e in f.e.events) is held
    assert not bears(f.me, "readied")


# Why: targeting an ally can drop the user before the Bonus Action is paid.
def test_a_fighter_downed_by_declaring_a_bonus_action_cannot_finish_it():
    f = Fight(["tianxia.talent.ice.frost_sheathed_guard_bonus_action_30_ft_1_min_1_cp"], qi=5)
    run(f, ME, {"type": "condition", "condition": "captivated", "duration": "until_removed"}, by=FOE)
    f.me.current_hp = 1
    press(f, "Frost-Sheathed Guard", ALLY, dice=(4, 4, 4))
    assert f.me.current_hp == 0 and not f.ally.temporary_hp


def turn_of(f, who, *dice):
    """Everybody ends their turn until it is this fighter's; the dice are the next ones rolled."""
    script(f.e, [*dice, *[2] * 60])
    for _ in range(4):
        end_turn(f)
        if f.e.deciding_actor().entity_id == who:
            return


def arena(*mine, stone=True, **places):
    f = rivals(*mine)
    f.e.battlefield_document = {"base_ground": "stone" if stone else "wood", "grounds": []}
    for who, (x, y) in places.items():
        getattr(f, who).position = Position(x=x, y=y)
    return f


# Why: the dice of a blow grow with the marks it spends.
def test_marks_spent_scale_the_dice():
    f = arena("now_it_has_reached_the_heart")
    dose = {"type": "mark", "mark": "Dose Mark", "applies_to": "target", "stacking": "PB", "duration": {"kind": "until_end_of_scene"}}
    run(f, ALLY, *[dose] * 4)
    press(f, "Now It Has Reached the Heart", ALLY, dice=[1, *[8] * 14])
    assert f.ally.current_hp == 900 - (6 + 4 * 2) * 8 and bears(f.ally, "paralyzed")
    run(f, ALLY, dose)
    press(f, "Now It Has Reached the Heart", ALLY, dice=[1, *[8] * 8])
    assert f.ally.current_hp == 900 - 112 - (6 + 2) * 8


# Why: a lasting art asks its question at the start of each of its maker's turns, not only when it is cast.
def test_a_lasting_art_asks_at_each_turn_start():
    f = arena("the_pulse_you_keep_for_later")
    f.foe.team_id, f.foe.position = f.me.team_id, Position(x=3, y=5)
    run(f, FOE, {"type": "mark", "mark": "Pulse Seal", "applies_to": "target", "duration": {"kind": "until_end_of_scene"}})
    press(f, "The Pulse You Keep for Later", dice=[8] * 7, pick=["Keep"])
    assert f.foe.current_hp == 900
    with picking("Give"):
        turn_of(f, ME, *[1] * 7)
    given = f.foe.current_hp - 900
    with picking("Keep"):
        turn_of(f, ME, *[1] * 7)
    assert given > 7 * 9 and f.foe.current_hp == 900 + given


# Why: whoever is inside a creature is out of everybody's reach, still hurts it, and comes out when it coughs.
def test_inside_a_creature_until_it_saves():
    f = arena("live_in_its_lungs")
    run(f, ALLY, {"type": "mark", "mark": "Smoke Trace", "applies_to": "target", "duration": {"kind": "until_end_of_scene"}})
    press(f, "Live in Its Lungs", ALLY, dice=[1])
    ready(f.e)
    assert not any({ALLY, FOE} & set(c.target_ids) for c in f.e.legal_candidates() if "Hard Way" not in c.display_name)
    turn_of(f, ALLY, *[8] * 10)
    assert f.ally.current_hp == 900 - 80 and f.me.concentration
    script(f.e, [20] * 5)
    end_turn(f)
    assert not f.me.concentration and not bears(f.ally, "silenced")


# Why: a burning Domain is clear air until its maker's next turn and then smoke again, without being cast anew.
def test_an_area_can_be_put_out_for_a_round():
    f = arena("give_it_a_spark", "court_of_hidden_witnesses_domain", ally=(8, 6))
    press(f, "Smoke Domain", at=(8, 6))
    smoke = lambda: [len(z.affected_cells) for z in zones.typed_zones(f.e)]  # noqa: E731
    before = smoke()
    press(f, "Give It a Spark", dice=[1, 1, *[8] * 14])
    assert f.ally.current_hp == 900 - 14 * 8 and sum(smoke()) == 0 and f.me.concentration
    turn_of(f, ME)
    assert smoke() == before


# Why: a line of light catches who crosses it between two squares and who it is dragged over; the lines need stone.
@pytest.mark.parametrize("stone", [True, False])
def test_a_line_between_two_seals(stone):
    f = arena("light_between_the_seals", stone=stone, ally=(8, 8))
    press(f, "Light Between the Seals", pick=["at 5,5", "at 11,11"])
    turn_of(f, ALLY, 1, *[8] * 7)
    assert f.ally.current_hp == 900 - (56 if stone else 0)  # it starts its turn on the line
    f.ally.position = Position(x=8, y=7)
    turn_of(f, ME)
    turn_of(f, ALLY, 1, *[8] * 7)
    step = next(c for c in f.e.legal_candidates() if c.kind == "MOVE" and c.destination == Position(x=7, y=8))
    f.e.execute_intent(ActionIntent(intent_id="step", decision_id=step.decision_id, candidate_id=step.candidate_id, state_version=step.state_version,
                                    actor_id=ALLY, destination=step.destination))
    assert f.ally.current_hp == 900 - (112 if stone else 0)  # from one side to the other, between two lit squares


# Why: an area laid now goes off at the start of its maker's next turn, and the ground beside a Seal holds still.
def test_the_ground_turns_over_except_beside_a_seal():
    f = arena("the_dragon_turns_over", me=(1, 6), ally=(3, 6), foe=(13, 8))
    f.foe.maximum_hp = f.foe.current_hp = 900
    press(f, "Source Seal", at=(2, 6))
    press(f, "The Dragon Turns Over", at=(9, 6))
    end_turn(f)
    assert f.foe.current_hp == 900
    turn_of(f, ME, *[1] * 60)
    assert f.me.current_hp == f.ally.current_hp == 900 and f.foe.current_hp == 900 - 18 and bears(f.foe, "prone")
