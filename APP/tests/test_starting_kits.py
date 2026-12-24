"""Starting kits: printed Background kits bound to catalog items, plus Path kits."""

from __future__ import annotations


import pytest

from app.core import FoundryError
from factory_authoring import starting_kits
from factory_authoring.starting_kits import resolve_starting_kit

QI = "tianxia.path.qi_cultivation"


def test_explicit_weapon_pick_for_abandoned_orphan_qi_cultivator() -> None:
    kit = starting_kits.resolve_starting_kit("tianxia.background.abandoned_orphan", QI, picks={"path:1": 0})
    names = [(item["name"], item["quantity"], item["source"]) for item in kit["items"]]
    assert ("Thieves’ Tools", 1, "background") in names and ("Rations", 3, "background") in names
    assert ("Gun (Staff)", 1, "path") in names and ("Lacquered Leather", 1, "path") in names
    assert [t["text"] for t in kit["trinkets"]] == ["1 keepsake"]
    assert kit["coin_cc"] == 50 and not any(choice["fallback_used"] for choice in kit["choices"])


def test_picks_select_from_closed_menus_and_weapon_picks_never_fall_back() -> None:
    menus = starting_kits.choice_menus("tianxia.background.military_brat", QI)
    weapon_menu = next(menu for menu in menus if menu["choice_id"] == "background:1")
    pick = weapon_menu["options"].index("Gu Duo (Mace)")
    for invalid_pick in (None, 99, -1, True):
        picks = {"background:1": pick}
        if invalid_pick is not None:
            picks["path:1"] = invalid_pick
        with pytest.raises(FoundryError, match="Choose a weapon"):
            starting_kits.resolve_starting_kit("tianxia.background.military_brat", QI, picks=picks)
    kit = starting_kits.resolve_starting_kit("tianxia.background.military_brat", QI, picks={"background:1": pick, "path:1": 1})
    assert any(item["name"] == "Gu Duo (Mace)" and item["printed"] == "a simple weapon" for item in kit["items"])
    assert not any(c["fallback_used"] for c in kit["choices"])


def test_option_b_is_coin_only_and_printed_coin_is_a_seeded_1d20_gold_roll() -> None:
    kit = starting_kits.resolve_starting_kit("tianxia.background.exiled_noble", QI, path_option="option_b", picks={"background:2": 0}, seed="s1")
    again = starting_kits.resolve_starting_kit("tianxia.background.exiled_noble", QI, path_option="option_b", picks={"background:2": 0}, seed="s1")
    (roll,) = kit["printed_coin_rolls"]
    assert kit == again and roll["dice"] == "1d20" and 1 <= roll["rolls"][0] <= 20
    assert roll["amount_cc"] == roll["rolls"][0] * 100 and kit["coin_cc"] == 550 + roll["amount_cc"]
    assert not [item for item in kit["items"] if item["source"] == "path"]
    with pytest.raises(FoundryError):
        starting_kits.resolve_starting_kit("tianxia.background.merchant_clan_scion", QI)


def test_printed_kit_that_cannot_fit_the_build_records_the_missing_weapon() -> None:
    from character_creation.constructed_arts.records import construct_starting_kit, starting_kit_record_text

    need = {"name": "Bow technique", "delivery": {"kind": "ranged", "family": "bow"}}
    kit = construct_starting_kit(
        background_id="tianxia.background.abandoned_orphan", path_id=QI, path_option="option_a",
        picks={"path:1": 1}, seed="no-printed-bow", weapon_requirements=[need],
    )
    assert "Bow technique" in starting_kit_record_text(kit)
    assert "cannot supply a usable weapon" in starting_kit_record_text(kit)
    menus = starting_kits.choice_menus("tianxia.background.military_brat", QI)
    bow_index = next(menu for menu in menus if menu["choice_id"] == "background:1")["options"].index("Dan Gong (Pellet Bow / Sling Bow)")
    supplied = construct_starting_kit(
        background_id="tianxia.background.military_brat", path_id=QI, path_option="option_a",
        picks={"background:1": bow_index, "path:1": 1}, seed="background-bow", weapon_requirements=[need],
    )
    # The Background covers the build, but the Path's printed choice still
    # cannot meet that particular need and must say so.
    text = starting_kit_record_text(supplied)
    assert "Path weapon choice" in text and "none of its printed options" in text
    assert "cannot supply a usable weapon" not in text


def test_performer_may_choose_any_instrument() -> None:
    menu = next(m for m in starting_kits.choice_menus("tianxia.background.traveling_performer", QI) if m["choice_id"] == "background:2")
    assert "Pipa (Lute)" in menu["options"] and "Guqin (Seven-String Zither)" in menu["options"] and menu["options"][-1] == "performer’s kit"
    # Non-weapon menus retain their printed default and disclose using it.
    for pick in (None, 99, -1, True):
        picks = {"path:1": 1}
        if pick is not None:
            picks["background:2"] = pick
        kit = starting_kits.resolve_starting_kit("tianxia.background.traveling_performer", QI, picks=picks)
        instrument = next(choice for choice in kit["choices"] if choice["choice_id"] == "background:2")
        assert instrument["fallback_used"] is True
        assert instrument["selected_index"] == 0
        assert instrument["selected"] == menu["options"][0]


def test_wealth_varies_widely_by_background_and_fortune() -> None:
    orphan = [starting_kits.wealth_multiplier("tianxia.background.abandoned_orphan", f"s{i}")["multiplier"] for i in range(200)]
    heir = [starting_kits.wealth_multiplier("tianxia.background.clan_heir", f"s{i}")["multiplier"] for i in range(200)]
    assert max(orphan) <= 0.75 and min(heir) >= 0.4 and max(heir) == 12.0
    assert sum(heir) / len(heir) > 10 * sum(orphan) / len(orphan)


def test_purchases_require_option_b_and_affordable_catalog_items() -> None:
    with pytest.raises(FoundryError):
        resolve_starting_kit("tianxia.background.forest_hermit", "tianxia.path.body_refining", path_option="option_a", picks={"background:1": 0, "path:1": 0, "path:2": 0}, seed="s", purchases=["tianxia.mortal.weapon.jian"])
    with pytest.raises(FoundryError):
        resolve_starting_kit("tianxia.background.forest_hermit", "tianxia.path.body_refining", path_option="option_b", picks={"background:1": 0}, seed="s", purchases=["not.an.item"])
