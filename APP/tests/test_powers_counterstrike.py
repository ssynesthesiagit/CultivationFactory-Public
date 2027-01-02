"""Retribution: an attack prepared now that strikes first when its trigger comes. One table per shared rule."""
import pytest

import tests.h1_support as h1
from combat.gate2_runtime_models import ActionIntent
from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME, force_save, script, use

P = "tianxia.talent.retribution."
B = "RETRIBUTION_BASE_COUNTERSTRIKE"
CT = P + "counter_talents_apply_1_to_a_prepared_counterstrike#"
SB = P + "spell_breaker_launching_uppercut_conditioning#"
CO, SO = P + "core_retribution_arts#", P + "sovereign_counter_timing#"
COURT = P + "court_of_the_awaiting_blade_domain"
GUARD = P + "tight_guard_guard"
SET_UP = "TAL_RETRIBUTION_SET_UP"
ANSWER = "TAL_RETRIBUTION_ANSWER_BEFORE_THE_QUESTION_IS_SPOKEN"
STAND = SO + "sovereign_counter_stance"
PRESSURE = P + "violent_pressure_bonus_action_when_preparing_counterstrike"
CROSS = P + "cross_counter_reaction_when_a_foe_makes_an_opportunity_attack_against_you_expend_focus"
HIT, LOW, HIGH = 15, 2, 19


def fight(*ids, focus=0, cl=5, prepare=True, **pools):
    f = Fight([B, *ids], focus=focus, cl=cl, **pools)
    if prepare:
        press(f, "Counterstrike")
    return f


def press(f, button, target=None, dice=()):
    f.e.state.current_actor_id = ME
    f.me.action_available = f.me.bonus_action_available = True
    script(f.e, dice)
    use(f.e, button, target)


def attack(f, *dice, button="Unarmed Strike", target=ME):
    """The foe takes its turn's act; the dice are those of what answers it first, then its own. Returns the HP it lost."""
    hp = f.foe.current_hp
    f.e.state.current_actor_id = FOE
    f.foe.action_available = f.foe.bonus_action_available = True
    script(f.e, dice)
    use(f.e, button, target, actor_id=FOE)
    return hp - f.foe.current_hp


def move(f, who, x, *dice):
    f.e.state.current_actor_id = who
    script(f.e, dice)
    c = next(c for c in f.e.legal_candidates() if c.destination is not None and c.display_name.startswith("Move") and (c.destination.x, c.destination.y) == (x, 6))
    f.e.execute_intent(ActionIntent(intent_id="move", decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                    actor_id=who, target_ids=(), destination=c.destination))


def on(actor):
    return {c.condition_id.removeprefix("condition:typed.") for c in actor.conditions.values()}


def preparation(f):
    return next((c.data["prepared"] for c in f.me.conditions.values() if "prepared" in (c.data or {})), None)


def armor(f):
    return sum(m.value for m in f.me.modifiers.values() if m.target_field == "armor_class")


def rolled(f, who):
    return [e.payload["total"] for e in f.e.events if e.event_type == "ATTACK_ROLLED" and e.actor_id == who]


@pytest.mark.parametrize("cl,ids,armor,ready,stays", [
    (5, [], 10, True, False),                                        # a hit gives the Reaction back and ends it
    (5, [], 40, False, False),                                       # a miss ends it and the Reaction is spent
    (7, [SB + "unbroken_preparation"], 40, True, True),              # Unbroken Preparation: a miss does not end it
    (6, [SB + "unbroken_preparation"], 40, False, False),            # only from CL 7
])
def test_the_strike_comes_first_and_a_hit_restores_the_reaction(cl, ids, armor, ready, stays):
    """The shared rule every other line of the chapter stands on."""
    f = fight(*ids, cl=cl)
    f.foe.armor_class = armor
    lost = attack(f, LOW if armor == 40 else HIT, 3, LOW, 3)
    assert [e.actor_id for e in f.e.events if e.event_type == "ATTACK_ROLLED"] == [ME, FOE]
    assert bool(lost) == (armor == 10)
    assert f.me.reaction_available is ready and (preparation(f) is not None) is stays


def test_it_waits_only_for_what_was_picked_and_lands_once_a_round():
    """Triggers picked by CL, and the printed limit of one a round until Two Answers."""
    assert [len(preparation(fight(cl=cl))["waits_for"]) for cl in (4, 5, 11, 17, 40)] == [1, 2, 3, 4, 4]
    f = fight(cl=4)  # it waits for an attack roll
    move(f, FOE, 5, LOW, LOW)  # leaving reach draws an ordinary Opportunity Attack, not the Counterstrike
    assert preparation(f)
    f.foe.position, f.me.reaction_available = f.foe.position.model_copy(update={"x": 4}), True
    assert attack(f, HIT, 3, LOW)
    press(f, "Counterstrike")
    assert not attack(f, LOW, 3)


@pytest.mark.parametrize("waits,button,target,strikes", [
    ("ally", "Unarmed Strike", ALLY, True), ("ally", "Unarmed Strike", ME, False),   # an ally of yours, not you
    ("check", "Disarm", ME, True), ("leave", "Disarm", ME, False),                   # an opposed check
    ("act", "Break free", None, True), ("act", "Dodge", None, False),                # a Bonus Action, not an Action
    ("technique", "Break free", None, False),                                        # which is no technique
])
def test_each_trigger_answers_its_own_act(foe_knows, waits, button, target, strikes):
    """What the Counterstrike waits for is the only thing it answers."""
    foe_knows("BRUTE_BASE_DISARM")
    f = fight(SET_UP, prepare=False)
    press(f, "Counterstrike", dice=[HIT])
    preparation(f)["waits_for"][:] = [waits]
    attack(f, 1, 1, 1, 1, 1, 1, button=button, target=target)
    assert (preparation(f) is None) is strikes


def test_two_answers_in_the_court_land_twice_a_round_but_once_a_turn():
    f = fight(COURT, SO + "two_answers_within_one_breath", focus=1, cl=17, prepare=False)
    press(f, "Court of the Awaiting Blade")
    press(f, "Counterstrike")
    assert len(preparation(f)["waits_for"]) == 5  # one more in the Court
    assert attack(f, HIT, 3, 1, 1, 1, LOW) >= 7   # +3d8 at CL 15
    assert preparation(f) and not attack(f, LOW, 3)


COUNTER = [
    (CT + "clinch", 5, 0, [HIT, 3, LOW, LOW], lambda f: "grappled" in on(f.foe) and not f.me.reaction_available),
    (CT + "haymaker", 5, 0, [HIT, 3, LOW, LOW], lambda f: "speech_damaged" in on(f.foe)),
    (CT + "terrifying_hook", 5, 0, [HIT, 3, LOW, LOW], lambda f: "frightened" in on(f.foe)),
    (CT + "liver_shot", 5, 0, [HIT, 3, LOW], lambda f: f.e._effective_speed(f.foe) == 5),
    (SB + "launching_uppercut", 5, 1, [HIT, 3, 3, LOW, LOW], lambda f: "prone" in on(f.foe) and f.foe.current_hp <= 1991),
    (SB + "intense_conditioning", 5, 1, [HIT, 3, LOW, LOW], lambda f: "state.conditioned_attack" in on(f.foe)),
]


@pytest.mark.parametrize("talent,cl,focus,dice,holds", COUNTER)
def test_a_counter_talent_rides_only_a_hit(talent, cl, focus, dice, holds):
    """The one talent picked at the preparation does its printed thing on a hit and nothing on a miss."""
    f = fight(talent, cl=cl, focus=focus)
    assert f.pool("focus") == 0
    attack(f, *dice)
    assert holds(f)
    f = fight(talent, cl=cl, focus=focus)
    f.foe.armor_class = 40
    attack(f, LOW, LOW, 3)
    assert f.foe.current_hp == 2000 and not holds(f)


def test_dug_in_halves_one_hit_of_that_creature():
    f = fight(CT + "dug_in_blow")
    attack(f, HIT, 3, LOW)
    f.foe_hits(20)
    f.foe_hits(20)
    assert f.me.current_hp == 60 - 10 - 20


def test_powerful_counter_adds_a_die_for_each_attack_given_up():
    f = fight(CT + "powerful_counter", cl=11, prepare=False)
    f.e.typed_passive_rows[ME].append({"block": "extra_attack", "attacks": 3, "feature_id": "test"})
    press(f, "Counterstrike")
    first = preparation(f)["rows"]
    assert not f.me.turn_flags.get("special_attack_rest") and attack(f, HIT, 10, 10, LOW) >= 23
    f.me.turn_flags.clear()
    f.me.reaction_available = True
    press(f, "Counterstrike")
    assert preparation(f)["rows"] == first  # preparing again starts from the printed dice
    f = fight(prepare=False)
    f.e.typed_passive_rows[ME].append({"block": "extra_attack", "attacks": 3, "feature_id": "test"})
    press(f, "Counterstrike")
    assert f.me.turn_flags["special_attack_rest"] == 2  # it took one attack of the Attack action


@pytest.fixture
def foe_knows(monkeypatch):
    return lambda *ids: monkeypatch.setattr(h1, "foe_bundle", lambda cl: h1.bundle(list(ids), actor_id=FOE, cl=5))


@pytest.mark.parametrize("save,broken", [(LOW, True), (HIGH, False)])
def test_what_the_strike_breaks_is_lost(foe_knows, save, broken):
    """A failed act costs its Action and never happens (Spell Breaker, a conditioned act, a damaged voice)."""
    foe_knows("TAL_ILLUSION_PHANTOM_STING")
    f = fight(SB + "spell_breaker")
    attack(f, HIT, save, 3, 3, 3, button="Phantom Sting")
    assert (not rolled(f, FOE)) is broken and not f.foe.action_available
    f = fight(SB + "intense_conditioning", focus=1)
    attack(f, HIT, 3, LOW, LOW)
    before = len(rolled(f, FOE))
    attack(f, save, LOW, 3)
    assert (len(rolled(f, FOE)) == before) is broken
    foe_knows("WARLEADER_BASE_FIERCE_SHOUT")
    f = fight(CT + "haymaker")
    attack(f, HIT, 3, LOW, LOW)
    attack(f, save, 3, 3, 3, button="Fierce Shout", target=None)
    hurt, = [c.expires_on for c in f.foe.conditions.values() if c.condition_id.endswith("speech_damaged")]
    assert hurt == "UNTIL_REMOVED" if broken else hurt.startswith("START_OF_SLOT_AT")


@pytest.mark.parametrize("healed,cured", [(FOE, True), (ALLY, False)])
def test_healing_mends_a_damaged_voice(healed, cured):
    """What lasts until healed ends when that creature is healed, not when another is."""
    f = fight(CT + "haymaker")
    attack(f, HIT, LOW, LOW)
    assert "speech_damaged" in on(f.foe)
    f.heal(healed, 5)
    assert ("speech_damaged" not in on(f.foe)) is cured


def test_spell_breaker_asks_nothing_of_a_plain_attack():
    f = fight(SB + "spell_breaker")
    attack(f, HIT, 3, LOW)
    assert not [e for e in f.e.events if e.event_type == "SAVE_ROLLED"]


@pytest.mark.parametrize("ids,reaches,height", [([], False, 0), ([CT + "raging_bull"], True, 0), ([CT + "raging_bull"], True, 3)])
def test_raging_bull_brings_the_strike_to_a_creature_out_of_reach(ids, reaches, height):
    """Catches: a charge from the air that stays up there and strikes nobody."""
    f = fight(*ids, cl=11)
    f.me.fly_speed_ft, f.me.hover = 60, bool(height)
    f.me.position = f.me.position.model_copy(update={"z": height})
    f.foe.position = f.foe.position.model_copy(update={"x": 7})
    move(f, FOE, 8, HIT, 3, LOW, LOW)
    assert (f.me.position.x > 3) is reaches and bool(rolled(f, ME)) is reaches


@pytest.mark.parametrize("ids,focus,total", [([P + "headfake_guard"], 0, 20), ([P + "headfake_guard"], 1, 4), ([CROSS], 0, 20)])
def test_opportunity_attacks_against_you_have_disadvantage(ids, focus, total):
    """Headfake holds only while Focus is held; Cross Counter needs Focus to pay."""
    f = fight(*ids, focus=focus, prepare=False)
    move(f, ME, 1, 18, 2, 2, 2)
    assert rolled(f, FOE) == [total]


def test_cross_counter_strikes_first_and_spoils_the_opportunity_attack():
    f = fight(CROSS, focus=1, prepare=False)
    move(f, ME, 1, HIT, 18, 4)
    assert f.foe.current_hp < 2000 and rolled(f, FOE) == [6] and f.pool("focus") == 0


@pytest.mark.parametrize("prepare,focus,stopped", [(True, 0, True), (False, 1, True), (False, 0, False)])
def test_intercepting_strike_stops_an_attack_it_equals(prepare, focus, stopped):
    f = fight(P + "intercepting_strike_guard", focus=focus, cl=4, prepare=prepare)
    attack(f, *([10, 15, 1] if stopped else [15, 1]))
    assert (f.me.current_hp == 60) is stopped and preparation(f) is None


def test_what_is_done_when_preparing_and_when_it_was_not_needed():
    """Set Up, Tight Guard, Violent Pressure and Patient Breath hang on the preparation itself."""
    f = Fight([B, SET_UP, GUARD, PRESSURE, P + "counter_focus_focus", SB + "patient_breath"], focus=0, cl=11)
    buttons = lambda: {c.display_name for c in f.e.legal_candidates()}
    assert "Violent Pressure" not in buttons()
    press(f, "Counterstrike", dice=[HIT])
    assert "held_at_distance" in on(f.foe) and f.foe.current_hp == 2000 and f.pool("focus") == 0  # a feint is no Counterstrike
    assert armor(f) == 2
    press(f, "Violent Pressure", FOE, [LOW])
    f.me.bonus_action_available = True
    assert "frightened" in on(f.foe) and "Violent Pressure" not in buttons()
    f.e.state.current_actor_id, f.foe.bonus_action_available = FOE, True
    feet = lambda square: f.e.grid.distance_ft(square, f.me.position)
    walks = [c.canonical_path for c in f.e.legal_candidates() if c.kind.value == "MOVE"]
    assert walks and all(feet(b) <= feet(a) for path in walks for a, b in zip(path, path[1:]))  # no square it would be stopped short of
    script(f.e, [20, 20, 1])  # it is Frightened
    use(f.e, "Break free", actor_id=FOE)
    assert "held_at_distance" not in on(f.foe)
    while f.e.state.current_actor_id != ME:
        use(f.e, "End turn", actor_id=f.e.state.current_actor_id)
    assert preparation(f) is None and f.pool("focus") == 1


@pytest.mark.parametrize("condition,mode", [("confused", "ADVANTAGE"), ("frightened", "NORMAL")])
def test_thousand_tell_awareness_always_holds(condition, mode):
    """An always-on Advantage reaches the saves it names and no other."""
    f = Fight([B, CO + "thousand_tell_awareness"], cl=12)
    assert force_save(f.e, ME, "WIS", typed=True, condition=condition).payload["mode"] == mode


def test_counter_focus_and_sucker_punch():
    f = fight(P + "counter_focus_focus")
    attack(f, HIT, 3, LOW)
    assert f.pool("focus") == 1 and not f.me.reaction_available
    f = fight(P + "counter_focus_focus", focus=1)
    attack(f, HIT, 3, LOW)
    assert f.me.reaction_available  # nothing to regain: not asked
    f = fight(CT + "liver_shot", P + "sucker_punch_focus", focus=1, prepare=False)
    move(f, FOE, 8, HIT, 3, LOW, LOW)
    assert f.foe.position.x == 5 and f.pool("focus") == 0 and f.me.reaction_available


def test_chasing_assault_strikes_again_and_doubles_the_fall():
    f = fight(SB + "launching_uppercut", CO + "chasing_assault", focus=1, cl=10)
    assert attack(f, HIT, HIT, 3, 3, 3, 3, LOW, LOW) == 12 + 2 * 3
    assert "prone" in on(f.foe)


def test_the_counter_stance_prepares_itself_with_two_talents():
    f = fight(CT + "liver_shot", CT + "terrifying_hook", STAND, focus=0, cl=15, qi=11, prepare=False)
    speed = f.e._effective_speed(f.me)
    press(f, "Sovereign Counter-Stance")
    assert (armor(f), f.e._effective_speed(f.me), preparation(f)) == (3, speed + 20, None)
    use(f.e, "End turn")
    assert len(preparation(f)["rows"]) == 2
    assert attack(f, HIT, 5, 5, 5, LOW, LOW, LOW) == 3 + 15


@pytest.mark.parametrize("save,stunned", [(LOW, True), (20, False)])
def test_answer_before_crosses_sixty_feet_to_stop_an_act(save, stunned):
    f = Fight([ANSWER], cl=17)
    f.player_uses(ANSWER)
    f.foe.position = f.foe.position.model_copy(update={"x": 10})
    move(f, FOE, 12, HIT, 3, *[5] * 14, save, save)
    assert 2000 - f.foe.current_hp >= 70 and f.me.position.x > 3
    assert ("stunned" in on(f.foe)) is stunned and (f.foe.position.x == 10) is stunned
