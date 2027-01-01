"""Treasure weapons built by Treasury and Armory and carried in the starting-kit record."""

import pytest

from app.core import FoundryError
from factory_authoring.treasure_weapons import enchantment_options, material_options, resolve_treasure_weapon, weapon_grade

ORPHAN = "tianxia.background.abandoned_orphan"
HEIR = "tianxia.background.clan_heir"
JIAN = "tianxia.mortal.weapon.jian"


def _full_weapon(background_id: str, target_cl: int) -> dict:
    grade = weapon_grade(target_cl, background_id)["grade"]
    material = material_options(grade)[0]["material_id"]
    chosen: list[str] = []
    while options := enchantment_options(JIAN, material, grade, chosen):
        chosen.append(options[0]["enchantment_id"])
    return {"chassis_id": JIAN, "material_id": material, "enchantment_ids": chosen}


def test_weapon_and_armour_are_of_the_level_and_wealth_decides_the_rest():
    """The book's table of treasure budgets, column by column."""
    from factory_authoring.treasure_armor import armor_grade
    from factory_authoring.treasure_catalog import treasure_plan

    for level, weapon, armour in ((2, "Spiritual", "Spiritual"), (3, "Spiritual", "Spiritual"), (5, "Saint", "Spiritual"), (8, "Saint", "Saint"), (10, "Saint", "Saint"),
                                  (13, "Sovereign", "Saint"), (15, "Sovereign", "Saint"), (18, "Imperial", "Sovereign"), (20, "Imperial", "Sovereign")):
        for background in (ORPHAN, HEIR):
            assert weapon_grade(level, background)["grade"] == weapon
            assert armor_grade(level, background)["grade"] == armour
        assert 0 <= treasure_plan(level, ORPHAN, BODY, armor_taken=level > 2)["purse_gt"] < treasure_plan(level, HEIR, BODY)["purse_gt"]


def test_enchantments_fill_but_never_exceed_capacity():
    weapon = _full_weapon(HEIR, 18)
    resolved = resolve_treasure_weapon(target_cl=18, background_id=HEIR, **weapon)
    assert resolved["grade"] == "Imperial"
    assert resolved["total_enchantment_value"] <= resolved["enchantment_capacity"]
    with pytest.raises(FoundryError):
        resolve_treasure_weapon(target_cl=15, background_id=HEIR, **weapon)


BODY = "tianxia.path.body_refining"
SPIRIT = "tianxia.path.spirit_awakening"


def test_armor_follows_the_path_kit():
    from factory_authoring.treasure_armor import chassis_options

    assert chassis_options(SPIRIT) == []
    assert {row["armor_category"] for row in chassis_options(BODY)} == {"light", "medium", "shield"}


def test_only_the_purse_and_the_grade_of_the_realm_limit_what_is_bought():
    from factory_authoring.treasure_catalog import consumable_options, resolve_treasure_catalog, treasure_plan, why_not, wondrous_options

    plan = treasure_plan(18, HEIR, BODY)
    dearest = max(row["value_gt"] for row in wondrous_options(plan, []))
    wondrous: list[str] = []
    while options := wondrous_options(plan, wondrous):
        wondrous.append(max(options, key=lambda row: row["value_gt"])["treasure_id"])  # the dearest that still fits
    consumables: list[str] = []
    while options := consumable_options(plan, consumables, wondrous):
        consumables.append(max(options, key=lambda row: row["batch_price_gt"])["consumable_id"])
    resolved = resolve_treasure_catalog(target_cl=18, background_id=HEIR, path_id=BODY, wondrous_ids=wondrous, consumable_ids=consumables)
    assert [row["grade"] for row in resolved["wondrous"]].count("Imperial") > 0
    low = treasure_plan(13, HEIR, BODY)
    assert why_not(low, "wondrous", wondrous[0], low["purse_gt"]) == f"{dearest:,.0f} gold taels. Imperial: from level 15 on."
    assert resolved["wondrous_value_gt"] + resolved["consumable_value_gt"] <= plan["purse_gt"]
    with pytest.raises(FoundryError):
        resolve_treasure_catalog(target_cl=18, background_id=ORPHAN, path_id=BODY, wondrous_ids=wondrous, consumable_ids=[])


def test_whoever_goes_without_keeps_the_money_and_the_poor_buy_treasures_too():
    from character_creation.constructed_arts.records import construct_starting_kit
    from factory_authoring.treasure_catalog import consumable_options, treasure_plan, wondrous_options

    poor = "tianxia.background.criminal_runner"
    both, bare = (treasure_plan(15, poor, BODY, weapon_taken=taken, armor_taken=taken) for taken in (True, False))
    assert (both["budget_gt"], both["purse_gt"], bare["purse_gt"]) == (12100, 1100, 12100)
    wonder = min(wondrous_options(both, []), key=lambda row: row["value_gt"])
    pill = consumable_options(both, [], [wonder["treasure_id"]])[0]

    def coin(**shopping):
        return construct_starting_kit(background_id=poor, path_id=BODY, path_option="option_b", picks={}, seed="purse", **shopping)["resolved"]["coin_cc"]

    spent = wonder["value_gt"] + pill["batch_price_gt"]
    bought = {"target_cl": 15, "wondrous_ids": [wonder["treasure_id"]], "consumable_ids": [pill["consumable_id"]]}
    assert coin(treasure_purchases=bought) - coin() == round((12100 - spent) * 100)


def test_a_lower_grade_leaves_the_difference_and_a_kit_without_a_choice_keeps_its_id():
    from character_creation.constructed_arts.records import construct_starting_kit

    def kit(**grade):
        weapon = {"target_cl": 15, "chassis_id": JIAN, "material_id": material_options("Sovereign")[0]["material_id"], "enchantment_ids": [], **grade}
        return construct_starting_kit(background_id=HEIR, path_id=BODY, path_option="option_b", picks={}, seed="purse", treasure_weapon=weapon,
                                      treasure_purchases={"target_cl": 15, "wondrous_ids": [], "consumable_ids": []})

    best, lower = kit(), kit(grade="Saint")
    assert "grade" not in best["treasure_weapon"]
    assert lower["resolved"]["treasure_weapon"]["grade"] == "Saint"
    assert lower["resolved"]["coin_cc"] - best["resolved"]["coin_cc"] == (20000 - 2000) * 100


def test_heaven_mark_holds_one_more():
    heaven_mark = "tianxia.treasure.material.heaven_mark_violet_gold"
    grade = weapon_grade(18, HEIR)["grade"]
    chosen: list[str] = []
    while options := enchantment_options(JIAN, heaven_mark, grade, chosen):
        chosen.append(max(options, key=lambda row: row["equivalent_bonus"])["enchantment_id"])
    new = resolve_treasure_weapon(target_cl=18, background_id=HEIR, chassis_id=JIAN, material_id=heaven_mark,
                                  enchantment_ids=chosen)
    assert new["enchantment_capacity"] == 11


def test_treasure_weapon_menu_follows_the_weapon_aspects():
    from factory_authoring.treasure_weapons import aspect_fit_chassis

    names = lambda known: [row["item_id"].rsplit(".", 1)[1] for row in aspect_fit_chassis(known)]
    # Owner 2026-09-24: a Sabers + Dual Wielding character was given a dagger.
    assert names({"tianxia.aspect.sabers", "tianxia.aspect.dual_wielding"}) == ["duan_dao", "hu_die_dao", "dao"]
    assert "bi_shou" not in names({"tianxia.aspect.sabers"})
    assert all(name != "qiang" for name in names({"tianxia.aspect.dual_wielding"}))
    assert len(names({"tianxia.aspect.air"})) == 32


def test_without_a_weapon_aspect_the_path_s_trained_weapons_come_first():
    """Owner 2026-09-26: 13 finished characters got a treasure weapon they could not use."""
    from factory_authoring.starting_kits import _authorities
    from factory_authoring.treasure_weapons import aspect_fit_chassis

    catalog = _authorities()[1]
    qi = aspect_fit_chassis(set(), path_id="tianxia.path.qi_cultivation")
    assert qi and {catalog[row["item_id"]]["proficiency"] for row in qi} == {"simple"}
    body = aspect_fit_chassis(set(), path_id="tianxia.path.body_refining")
    assert {catalog[row["item_id"]]["proficiency"] for row in body} == {"simple", "martial"}
    assert [row["item_id"] for row in aspect_fit_chassis({"tianxia.aspect.sabers"}, path_id="tianxia.path.qi_cultivation")] == \
        [row["item_id"] for row in aspect_fit_chassis({"tianxia.aspect.sabers"})]  # a weapon Aspect still decides


def test_heavy_weapons_come_last_for_a_character_without_strength_13():
    """Owner 2026-09-26: the picker ignored Heavy -- 2024 Heavy attacks have Disadvantage below Strength (Dexterity) 13."""
    from factory_authoring.treasure_weapons import _properties, aspect_fit_chassis

    weak = aspect_fit_chassis([], scores={"STR": 10, "DEX": 14})
    strong = aspect_fit_chassis([], scores={"Strength": 16, "Dexterity": 14})
    heavy = [row["item_id"] for row in weak if "Heavy" in _properties(row) and "Ammunition" not in _properties(row)]
    assert heavy and all(row["item_id"] in heavy for row in weak[-len(heavy):])  # at the end of the weak character's list
    assert [row["item_id"] for row in strong] == [row["item_id"] for row in aspect_fit_chassis([])]  # 16 Strength: unchanged
