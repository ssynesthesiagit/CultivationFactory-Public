"""Printed "weapon damage die" (fix/cost-alternatives, from the sw-athletics report): an ability that rolls "the normal weapon
damage die of each weapon in your Qualifying Pair" (Cyclone Cut), "one Bow weapon damage die" (Sun-Chasing Line), "two Draw
Weapon damage dice" (One Breath, Three Horizons) or "one weapon damage die" (Crescent Reaping Circle) carried its damage as
a parser stub or without the weapon's die, so it rolled nothing (or an untyped 1d4).  The authority now types each printed die
``dice.weapon`` with the printed count and a ``dice.weapon_group`` naming whose die it is; combat/factory_compiler._weapon_dice
fills in that weapon's die size.

The compiler step is run directly on a row made from each ability's typed effects.  Cyclone Cut's exact live roll (one die
of each readied pair weapon, rolled separately) was the stripped zz_dual_wielding add-on's behaviour (STRIPALL accepted
debt); the generic engine instead rolls the pair count of the smaller die, as the generic-pair test below pins.
"""

import copy
import json
from functools import lru_cache
from pathlib import Path

import combat.factory_compiler as factory_compiler
from combat.factory_compiler import _walk, _weapon_dice
from combat.gate2_runtime_models import ActionDefinition, EconomyKind

ME = "actor:factory.dice"
CYCLONE = "TAL_DUAL_WIELDING_CYCLONE_CUT"
SUN_CHASING = "tianxia.subpath.body.sun_piercing_bow_body.feature.sun_chasing_line"
ONE_BREATH = "tianxia.subpath.body.still_water_draw_body.feature.one_breath_three_horizons"
CRESCENT = "tianxia.subpath.body.white_heron_crescent_body.feature.crescent_reaping_circle"


# ------------------------------------------------------------------------------------------------------- harness


@lru_cache(maxsize=2)
def _load_mechanics(path):
    return json.loads(Path(path).read_bytes())["mechanics"]


def _mechanics():
    return _load_mechanics(str(factory_compiler.TYPED_AUTHORITY))


def _weapon_dice_of(key):
    """[(count, group, formula)] of the weapon-die damage effects of a mechanic, wherever they nest."""
    return [(effect["dice"]["count"], effect["dice"].get("weapon_group"), effect.get("formula"))
            for effect in _walk(_mechanics()[key]["effects"]) if isinstance(effect.get("dice"), dict) and effect["dice"].get("weapon")]


def _weapon(item, sides, *, count=1, damage_type="SLASHING", melee=True, ranged=False, thrown=False, pairable=False):
    """A carried weapon: its ``weapon_kinds`` entry and its attack row, as the compiler builds them."""
    action_id = f"action:typed.dice.weapon.{item}"
    kind = {"action_id": action_id, "name": item, "item_id": f"tianxia.mortal.weapon.{item}", "melee": melee, "ranged": ranged,
            "thrown": thrown, "proficient": True, "pairable": pairable}
    row = ActionDefinition(source_definition_id=action_id, display_name=f"{item} attack", owner_id=ME, economy=EconomyKind.ACTION,
                           resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=5,
                           parameters={"typed": {"effects": [], "weapon": {"damage": {"count": count, "sides": sides, "modifier": 3},
                                                                           "damage_type": damage_type, "damage_types": [damage_type]}}})
    return kind, row


def _compiled(key, *weapons):
    """The ability of ``key`` after _weapon_dice, for a character carrying these weapons: (its weapon dice as (count, sides), the row)."""
    feature = ActionDefinition(source_definition_id="action:typed.dice.feature", display_name=key.rsplit(".", 1)[-1], owner_id=ME,
                               economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=5,
                               parameters={"typed": {"effects": copy.deepcopy(_mechanics()[key]["effects"]), "numbers": {"cl": 14, "pb": 4, "key_mod": 3},
                                                     "duration": {"kind": "instant"}, "riders": []}, "expected_damage": 0})
    kinds = [kind for kind, _ in weapons]
    row = _weapon_dice([feature, *(weapon for _, weapon in weapons)], kinds, _mechanics())[0]
    dice = [(effect["dice"]["count"], effect["dice"]["sides"]) for effect in _walk(row.parameters["typed"]["effects"])
            if isinstance(effect.get("dice"), dict) and effect["dice"].get("weapon")]
    return dice, row


# ----------------------------------------------------------------------------------------- what the authority types


def test_the_printed_weapon_dice_are_typed_with_their_count_and_whose_die_they_are():
    """Each mechanic rolls the printed number of the named weapon's die, the Constitution modifier once, beside its own dice."""
    assert _weapon_dice_of(CYCLONE) == [(2, "pair", "none")]  # each weapon of the pair once, added together
    assert _weapon_dice_of(SUN_CHASING) == [(1, "bow", "none")]  # the 4d8 effect carries the Constitution modifier
    assert _weapon_dice_of(ONE_BREATH) == [(2, "melee", "none")]  # two Draw Weapon dice
    assert _weapon_dice_of(CRESCENT) == [(1, "polearm", "key_ability_modifier")]  # this effect carries the Constitution modifier
    for key in (CYCLONE, SUN_CHASING, ONE_BREATH, CRESCENT):
        assert _mechanics()[key]["typing_status"] == "reviewed_final", key


def test_every_weapon_group_the_authority_names_is_one_the_compiler_knows():
    """A misspelt ``weapon_group`` would silently leave the authority's placeholder d4 in place."""
    known = set(factory_compiler._weapon_rules()["proficiency"]["groups"]) | {"melee", "pair"}
    named = {effect["dice"]["weapon_group"] for mechanic in _mechanics().values() for effect in _walk(mechanic.get("effects") or [])
             if isinstance(effect.get("dice"), dict) and effect["dice"].get("weapon_group")}
    assert {"pair", "bow", "melee", "polearm"} <= named <= known


# ------------------------------------------------------------------------------------- the compiler step, per feature


def test_sun_chasing_line_rolls_the_bows_die_not_the_biggest_thrown_die():
    """"one Bow weapon damage die": the Gong Jian's d8, though a thrown javelin carried beside it is a d12."""
    dice, row = _compiled(SUN_CHASING, _weapon("gong_jian", 8, damage_type="PIERCING", melee=False, ranged=True),
                          _weapon("javelin", 12, damage_type="PIERCING", melee=True, ranged=True, thrown=True))
    assert dice == [(1, 8)]
    assert row.parameters["expected_damage"] > 0  # the combat AI sees the bigger die (the placeholder d4 was counted before)


def test_crescent_reaping_circle_rolls_the_polearms_die():
    """"one weapon damage die" of "the integrated Polearm": the Guandao's d10 though a Jian carried beside it is a d12."""
    dice, _ = _compiled(CRESCENT, _weapon("jian", 12), _weapon("guandao_yanyuedao", 10))
    assert dice == [(1, 10)]


def test_one_breath_rolls_two_dice_of_the_biggest_melee_weapon():
    """"two Draw Weapon damage dice": the sheet does not record which weapon is drawn, so the biggest melee weapon carried."""
    dice, _ = _compiled(ONE_BREATH, _weapon("jian", 6), _weapon("guandao_yanyuedao", 10), _weapon("gong_jian", 12, melee=False, ranged=True))
    assert dice == [(2, 10)]  # the bow, a ranged-only weapon, is not a Draw Weapon


def test_generic_pair_roll_uses_the_smaller_die_for_both_dice():
    """The generic pair roll uses the smaller die for both dice (conservative when they differ); rolling each
    readied pair weapon's own die at execution was the stripped zz_dual_wielding add-on's (accepted debt)."""
    dice, _ = _compiled(CYCLONE, _weapon("jian", 8, pairable=True), _weapon("duan_jian", 6, pairable=True), _weapon("bi_shou", 4, pairable=True),
                        _weapon("da_dao", 12))
    assert dice == [(2, 6)]
    equal, _ = _compiled(CYCLONE, _weapon("jian", 6, pairable=True), _weapon("duan_jian", 6, pairable=True))
    assert equal == [(2, 6)]


def test_no_weapon_of_the_named_group_leaves_the_authoritys_die_and_the_scoring_alone():
    dice, row = _compiled(SUN_CHASING, _weapon("jian", 8))  # no bow
    assert dice == [(1, 4)] and row.parameters["expected_damage"] == 0
    dice, _ = _compiled(CRESCENT)  # no weapon at all
    assert dice == [(1, 4)]
