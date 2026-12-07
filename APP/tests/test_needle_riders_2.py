"""Needle riders round 2 (NEEDLE1F2): regressions for the Object branch die and the Arm Strike limb.

Each test fails without its fix:

  The One Opening Beneath Heaven, Object branch  \"If the bdkalu emob has no crvhkp glugvy die, dgiur its vdwruc
                                                  eltsya die as d1 oyii mrwbrwucfda wngk scfvlpwifcy's vgavromyng
                                                  ssrdge.\" (was d4)
  Arm Strike, limb scope                          the -2 lands only on attacks made with the limb Arm Strike recorded
                                                  when it landed; an attack with the target's other limb takes none.

Vacuum Slice (the shared-d20 attack seam) is not covered here: it is still a GM rider, see the review record.
"""

from types import SimpleNamespace

from combat.ext import needle as N
from combat.ext import needle_opening as O
from combat.gate2_runtime_models import DiceSpec


# ------------------------------------------------------------------------------------------------ Object branch die
class _Roller:
    def __init__(self):
        self.rolls = []

    def roll(self, dice, **_):
        self.rolls.append(dice)
        return SimpleNamespace(total=dice.count * dice.sides)


def test_object_branch_without_a_damage_die_has_no_die():
    assert O.object_damage_die({}) is None


def test_object_branch_keeps_the_attack_form_damage_die():
    dice = O.object_damage_die({"damage": {"count": 1, "sides": 8, "modifier": 2}})
    assert (dice.count, dice.sides, dice.modifier) == (1, 8, 2)
    assert isinstance(dice, DiceSpec)


def test_object_branch_extra_damage_without_a_die_is_eighteen_d1_rolls():
    # Printed: treat the normal damage die as d1 -> eighteen rolls of 1 = 18 (never 18d4, never a crash on DiceSpec(sides=1)).
    engine = SimpleNamespace(roller=_Roller(), _record_roll=lambda _r: None)
    assert O.object_extra_damage(engine, SimpleNamespace(entity_id="a"), None, "src") == 18
    assert engine.roller.rolls == []


def test_object_branch_extra_damage_rolls_the_attack_die_eighteen_times():
    engine = SimpleNamespace(roller=_Roller(), _record_roll=lambda _r: None)
    die = DiceSpec(count=1, sides=8, modifier=0)
    assert O.object_extra_damage(engine, SimpleNamespace(entity_id="a"), die, "src") == 18 * 8
    assert engine.roller.rolls[0].count == 18 and engine.roller.rolls[0].sides == 8


# ------------------------------------------------------------------------------------------------ Arm Strike limb
def _actor(limb=None, shadow=False):
    from tests.h1_support import mechanics
    conditions = {}
    if limb is not None:
        row = mechanics()["TAL_FENCING_ARM_STRIKE"]["effects"][0]["effects"][0]
        conditions["arm"] = SimpleNamespace(condition_id=N.PENALTY + "arm_strike",
                                             data={"limb": limb, "roll_penalties": row["roll_penalties"]})
    if shadow:
        row = mechanics()["TAL_FENCING_SHADOW_STRIKE"]["effects"][0]["on_fail"][0]["effects"][0]
        conditions["shadow"] = SimpleNamespace(condition_id=N.PENALTY + "shadow_strike",
                                                data={"roll_penalties": row["roll_penalties"]})
    return SimpleNamespace(conditions=conditions)


def _attack(weapon_limb=None, weapon=True):
    typed = {"weapon": {"damage": {"count": 1, "sides": 8, "modifier": 0}, **({"limb": weapon_limb} if weapon_limb else {})}} if weapon else {}
    return SimpleNamespace(typed=typed)


def test_arm_strike_penalises_an_attack_made_with_the_recorded_limb():
    assert N._attack_penalty(_attack(weapon_limb="primary"), _actor(limb="primary")) == -2


def test_arm_strike_penalises_an_attack_with_no_named_limb_when_the_primary_was_struck():
    assert N._attack_penalty(_attack(), _actor(limb="primary")) == -2


def test_arm_strike_spares_an_attack_made_with_the_other_limb():
    assert N._attack_penalty(_attack(weapon_limb="secondary"), _actor(limb="primary")) is None


def test_arm_strike_on_the_secondary_limb_penalises_only_that_limb():
    assert N._attack_penalty(_attack(weapon_limb="secondary"), _actor(limb="secondary")) == -2
    assert N._attack_penalty(_attack(), _actor(limb="secondary")) is None


def test_arm_strike_keeps_its_penalty_separate_from_shadow_strike():
    assert N._attack_penalty(_attack(weapon_limb="secondary"), _actor(limb="primary", shadow=True)) == -2
