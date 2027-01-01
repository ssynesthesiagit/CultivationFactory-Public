"""Shared rules for hiding, answers, armour against marked foes and theft. One table per rule."""
import pytest
from combat import stealth
from tests import h1_support
from tests.foundation_fight import *
from tests.test_powers_points_masks import CONTACT, choose

EYE, POINTS, WAR = "tianxia.talent.the_hidden_eye.", "tianxia.talent.pressure_points.", "tianxia.talent.warleader."
KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.bi_shou", "name": "Bi Shou", "quantity": 1}]}}
BLADE = "Bi Shou (Dagger) attack"
FOCUS, MARKS = "resource:core.martial_focus", "resource:named.momentum_mark"


def fight(*ids, cl=12):
    return Fight([*ids], cl=cl, qi=30, focus=1, kit=KIT)


def turn(f):
    f.e.state.current_actor_id = ME
    ready(f.e)


def buttons(f):
    turn(f)
    return {(c.display_name, t) for c in f.e.legal_candidates() for t in (c.target_ids or (None,))}


def press(f, name, target=None, dice=(3,) * 8):
    turn(f)
    script(f.e, list(dice))
    use(f.e, name, target)


def give(f, actor, condition, **data):
    f.e._apply_condition(actor, condition, "t", ME, expires_on="UNTIL_REMOVED", data=data)


def put(actor, x):
    actor.position = actor.position.model_copy(update={"x": x})


# Hide needs concealment, and a power that hides "while obscured" is offered only there.
def test_hiding_needs_concealment():
    f = fight("THE_HIDDEN_EYE_BASE_ANALYZE", EYE + "vanish_step_expend_focus", "DARK_BASE_DARKNESS")
    vanish = lambda: any(name.startswith("Vanish Step") for name, _ in buttons(f))
    assert not stealth.can_hide(f.e, f.me, "obscured") and not vanish()
    press(f, f"Darkness at {f.me.position.x},{f.me.position.y}")
    assert stealth.can_hide(f.e, f.me, "obscured") and vanish()


# Shadow at Your Heel hides as a Bonus Action while the Focus is held, keeps it, and is gone without it.
def test_hiding_while_holding_focus():
    f = fight("THE_HIDDEN_EYE_BASE_ANALYZE", EYE + "shadow_at_your_heel_stalker", "DARK_BASE_DARKNESS")
    heel = lambda: "Shadow at Your Heel" in {name for name, _ in buttons(f)}
    assert not heel()
    press(f, f"Darkness at {f.me.position.x},{f.me.position.y}")
    press(f, "Shadow at Your Heel", dice=(18,) * 8)
    assert stealth.hidden(f.me) and f.me.resources[FOCUS] == 1
    assert f.me.action_available and not f.me.bonus_action_available
    stealth.reveal(f.e, f.me, "t", "seen")
    assert heel()
    f.me.resources[FOCUS] = 0
    assert not heel()


# An attack reveals the attacker unless a power keeps the hide after a miss or a kill.
@pytest.mark.parametrize("power, roll, foe_hp, kept", [
    (None, 2, None, False),
    (EYE + "ambush_precision_evolutions#shadow_stalker", 2, None, True),
    ("TAL_THE_HIDDEN_EYE_ASSASSINATE", 15, 1, True),
    ("TAL_THE_HIDDEN_EYE_ASSASSINATE", 15, None, False)])
def test_hide_kept_after_an_attack(power, roll, foe_hp, kept):
    f = fight("THE_HIDDEN_EYE_BASE_ANALYZE", *([power] if power else []))
    give(f, f.me, stealth.HIDDEN, stealth_total=30)
    f.foe.current_hp = foe_hp or f.foe.current_hp
    press(f, BLADE, FOE, (roll, roll) + (3,) * 6)
    assert bool(stealth.hidden(f.me)) is kept


# A longer touch reach lasts only while the Focus that grants it is held.
def test_reach_while_holding_focus():
    f = fight(*CONTACT, POINTS + "meridian_flick")
    put(f.foe, f.me.position.x + 2)
    can = lambda: any(name.startswith("Precision") and target == FOE for name, target in buttons(f))
    assert can()
    f.me.resources[FOCUS] = 0
    assert not can()


# Disadvantage is taken off an ally's roll for one Mark, and only when that turns a failure.
@pytest.mark.parametrize("dice, total, marks", [((17, 3), 17, 1), ((3, 2), 2, 2), ((17, 16), 16, 2)])
def test_disadvantage_taken_off(dice, total, marks):
    f = fight(WAR + "battlefield_coordination_1_mark", "WARLEADER_BASE_MOMENTUM_MARKS#momentum_marks")
    f.me.resources[MARKS] = 2
    script(f.e, list(dice))
    about = {"kind": "check", "actor_id": ALLY, "target_id": ALLY, "source_id": "t", "reason": "CHECK:t", "ability": "WIS", "skill": "Perception", "dc": 12}
    with f.e.d20_scope(about):
        roll = f.e.roller.d20(modifier=0, actor_id=ALLY, reason="CHECK:t", mode="DISADVANTAGE")
    assert (roll.total, f.me.resources[MARKS]) == (total, marks)


# AC that holds only against marked attackers leaves the others' rolls alone.
@pytest.mark.parametrize("marked", [True, False])
def test_armour_against_marked_foes(marked, monkeypatch):
    armed = h1_support.bundle([], actor_id=FOE, cl=12, kit={"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.ji", "name": "Ji", "quantity": 1}]}})
    monkeypatch.setattr(h1_support, "foe_bundle", lambda cl: armed)
    f = fight("tianxia.talent.karma.karma_sovereign_incarnation_court_arbiter_apex", cl=16)
    press(f, next(name for name, _ in buttons(f) if name.startswith("Karma")))
    if marked:
        give(f, f.foe, "condition:typed.mark.debt_imprint.actor:factory.h1", count=1)
    ready(f.e); f.e.state.current_actor_id = FOE
    hp = f.me.current_hp
    script(f.e, [13] + [3] * 6)  # 15 against AC 14, 17 with the bonus
    use(f.e, "Ji (Halberd) attack", ME, actor_id=FOE)
    assert (f.me.current_hp == hp) is marked


# An answer to Initiative strikes before anyone's first turn.
@pytest.mark.parametrize("known", [True, False])
def test_answer_at_initiative(known, monkeypatch):
    choose(monkeypatch, "Charge")
    f = fight("TAL_LIGHTNING_LIGHTNING_LASH", *(["tianxia.talent.lightning.sovereign_thunder_techniques#thunder_that_answers_first"] if known else []), cl=16)
    seen = [e.event_type for e in f.e.events]
    assert ("DAMAGE_COMMITTED" in seen) is known


# The answers of one power draw on the same printed uses and price.
@pytest.mark.parametrize("dropped_first", [True, False])
def test_answers_share_uses(dropped_first, monkeypatch):
    choose(monkeypatch, "Shameless")
    f = fight("TAL_SCOUNDREL_DIRTY_TRICK", "tianxia.talent.scoundrel.sovereign_heists#the_dao_of_shameless_survival", cl=20)
    if dropped_first:
        f.me.current_hp = 5; f.foe_hits(60)
        assert (f.me.current_hp, f.me.resources[FOCUS]) == (1, 0)
        f.me.resources[FOCUS] = 1
    f.save(ME, "WIS", False)
    assert f.me.resources[FOCUS] == int(dropped_first)
