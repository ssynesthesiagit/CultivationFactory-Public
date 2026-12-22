"""Weapon, stance and save passives: one table per shape, so a row that stops compiling or firing is caught."""
import pytest

from tests.foundation_fight import ALLY, FOE, ME, Fight, force_save, ready, script, use

KENSEI = "tianxia.subpath.body.kensei.feature.severing_palm"
JOINT_LOCK = "tianxia.subpath.body.mantis_style.feature.joint_lock"
VOID_SHELL = "tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#void_shell"
PUSH = [{"type": "forced_movement", "distance_ft": 15, "applies_to": "target"}]


def press(f, name, dice=(1,) * 6):
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, list(dice))
    use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith(name)), FOE)


def held(who):
    return {c.condition_id.removeprefix("condition:typed.") for c in who.conditions.values()}


def foe_save(f, ability, condition=None, on_fail=None):
    """The foe forces a save and I roll 2 then 11 (Advantage keeps the 11)."""
    f.e.state.current_actor_id = FOE
    script(f.e, [2, 11])
    return force_save(f.e, ME, ability, dc=15, typed=True, condition=condition, forcer=FOE, on_fail=on_fail).payload


@pytest.mark.parametrize("ability,condition,on_fail", [
    ("insight.careful-grip-disciple", "disarmed", None),
    ("insight.mountain-core-stability", "prone", None),
    ("insight.mountain-core-stability", None, PUSH),
])
def test_save_advantage(ability, condition, on_fail):
    assert foe_save(Fight([ability]), "STR", condition, on_fail)["mode"] == "ADVANTAGE"
    assert foe_save(Fight([ability]), "STR", "frightened")["mode"] == "NORMAL"


def test_mountain_core_is_pushed_10_feet_less():
    f = Fight(["insight.mountain-core-stability"])
    start = f.me.position
    f.e.state.current_actor_id = FOE
    script(f.e, [1, 1])
    force_save(f.e, ME, "STR", dc=15, typed=True, forcer=FOE, on_fail=PUSH)
    assert start.x - f.me.position.x == 1  # one 5-foot square, not three


def test_breath_braced_body_takes_pb_off_the_save_once_a_round():
    f = Fight(["tianxia.talent.air.breath_braced_body_sleeve_fan_method_breath_current"])
    assert foe_save(f, "STR", "prone")["dc"] == 11
    assert foe_save(f, "DEX", "prone")["dc"] == 15


def test_far_shot_removes_long_range_disadvantage():
    f = Fight(["TAL_SNIPER_FAR_SHOT"])
    assert any(row.get("block") == "attack_mode_removal" and "DISADVANTAGE:long_range" in row["remove"]
               for row in f.e.typed_passive_rows[ME])


def test_severing_palm_rides_an_unarmed_hit():
    f = Fight([KENSEI], stamina=10, primary="Stamina")
    f.me_hits()
    assert f.pool("stamina") == 6 and "reaction_denied" in held(f.foe)


def test_meridian_pincer_on_a_failed_joint_lock():
    f = Fight([JOINT_LOCK, "insight.meridian-pincer-method"], stamina=10, primary="Stamina")
    press(f, "Grapple")
    press(f, "Joint Lock")
    assert [m.value for m in f.foe.modifiers.values() if m.target_field == "speed_ft"] == [-30]
    assert "concentration_mode" in held(f.foe)


def test_no_purchase_body_hinders_opportunity_attacks_from_void_shell():
    f = Fight([VOID_SHELL, "tianxia.talent.void.core_void_nullification#no_purchase_body"], qi=5)
    f.me_uses("Void Shell")
    assert "opportunity_attack_mode" in held(f.me)


def test_soft_weapon_pull_back_after_a_flexible_weapon_miss():
    staff = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jie_bian", "name": "Jie Bian", "quantity": 1}]}}
    f = Fight(["tianxia.talent.weapons.soft_weapon_discipline"], kit=staff)
    f.foe.armor_class = 40
    press(f, "Jie Bian", (2, 2))
    assert "opportunity_attack_mode" in held(f.me)
