"""Items tab (owner 2026-09-24): make treasures from the rules and give them to characters."""

import json
import zipfile

import pytest

from app.core import FoundryError
from combat.factory_compiler import compile_character
from combat.gate5_service import FACTORY_ACTOR_PREFIX, CombatService
from factory_authoring import owner_items as O
from combat.gate2_runtime_models import ActionIntent, DiceSpec
from combat.tabletop import damage_text
from tests import h1_support as H
from tests.factory_character_support import SHEET
from tests.test_factory_live_match import ROOT, _install

DAGGER = "tianxia.mortal.weapon.bi_shou"
HARNESS = "tianxia.mortal.armor.beast_hide_harness"
SHIELD = "tianxia.mortal.armor.shield"
FROST = "tianxia.treasure.enchantment.frost_meridian_inscription"


def _frost_dagger(grade="Saint"):
    choices = O.weapon_choices(DAGGER, grade, None, [])
    return {"kind": "weapon", "chassis_id": DAGGER, "grade": grade, "material_id": choices["material_id"], "enchantment_ids": [FROST]}


def test_dagger_plus_two_frost_is_made_from_the_rules():
    item = O.make_item(_frost_dagger())
    record = item["record"]
    assert item["name"].endswith("+2")
    assert record["refinement_bonus"] == 2 and record["enchantment_capacity"] >= 3
    assert [row["enchantment_id"] for row in record["enchantments"]] == [FROST]


def test_the_grade_limits_how_many_enchantments_fit():
    spec = _frost_dagger("Spiritual")  # +1, one slot
    extra = next(row["enchantment_id"] for row in O.weapon_choices(DAGGER, "Spiritual", spec["material_id"], [])["enchantments"]
                 if row["enchantment_id"] not in spec["enchantment_ids"] and row["equivalent_bonus"] == 1)
    with pytest.raises(FoundryError):
        O.make_item({**spec, "enchantment_ids": [*spec["enchantment_ids"], extra]})
    assert O.weapon_choices(DAGGER, "Spiritual", spec["material_id"], spec["enchantment_ids"])["enchantments"] == []


def test_given_items_are_kept_per_character_and_one_armour_is_worn(tmp_path):
    store = O.OwnerItemStore(tmp_path / "owner_items")
    dagger = store.give("hero", _frost_dagger())
    choices = O.armour_choices(HARNESS, "Saint", None, [])
    first = store.give("hero", {"kind": "armour", "chassis_id": HARNESS, "grade": "Saint", "material_id": choices["material_id"]})
    second = store.give("hero", {"kind": "armour", "chassis_id": HARNESS, "grade": "Spiritual", "material_id": O.armour_choices(HARNESS, "Spiritual", None, [])["material_id"]})
    worn = [row["item_uid"] for row in store.items("hero") if row.get("equipped")]
    assert worn == [second["item_uid"]]
    store.equip("hero", first["item_uid"])
    assert [row["item_uid"] for row in store.items("hero") if row.get("equipped")] == [first["item_uid"]]
    store.remove("hero", dagger["item_uid"])
    assert all(row["kind"] == "armour" for row in store.items("hero"))
    assert store.items("someone-else") == []
    wondrous = O.catalog()["wondrous"][0]["name"]
    assert store.give("hero", {"kind": "wondrous", "item_name": wondrous})["name"] == wondrous


def test_given_weapons_and_armour_fight(tmp_path):
    weapon = O.make_item(_frost_dagger())
    items = [{"kind": "weapon", **weapon}]
    choices = O.armour_choices(HARNESS, "Saint", None, [])
    items.append({"kind": "armour", "equipped": True, **O.make_item({"kind": "armour", "chassis_id": HARNESS, "grade": "Saint", "material_id": choices["material_id"]})})
    plain = compile_character(SHEET, actor_id="actor:factory.t")
    armed = compile_character(SHEET, actor_id="actor:factory.t", owner_items=items)
    dagger = next(row for row in armed["action_catalog"] if row["display_name"] == weapon["name"] + " attack")
    on_hit = dagger["parameters"]["typed"]["effects"][0]["on_hit"]
    assert any(row.get("type") == "damage" and row.get("dice") == {"count": 1, "sides": 4} and row.get("damage_types") == ["cold"] for row in on_hit)
    assert any(row.get("type") == "speed" and row.get("flat") == -5 for row in on_hit)
    assert dagger["parameters"]["typed"]["weapon"]["damage"]["modifier"] >= 2
    assert armed["actor_template"]["armor_class"] != plain["actor_template"]["armor_class"] or armed["actor_template"]["armor_class"] >= 16

    # The sheet prints what a material or an enchantment adds, and does not call it a thing for outside fights.
    thunder = _given("weapon", DAGGER, "tianxia.treasure.enchantment.thunder_conducting_inscription", "enchantment_ids")
    held = compile_character(SHEET, actor_id="actor:factory.t", owner_items=[thunder])
    stab = next(row for row in held["action_catalog"] if row["display_name"] == thunder["name"] + " attack")
    assert damage_text(stab["parameters"]["typed"], 10).endswith("+ 1d4 lightning")
    assert not any("Thunder-Conducting" in str(names) for names in held["diagnostics"]["skipped"].values())

    worn = [row["key"] for row in armed["carrying"]["items"] if row["name"] == items[1]["name"]]
    assert worn == ["given.1"]  # listed and weighed once, under its own key
    # A test fight picks up what the owner gave.
    _install(tmp_path, "left")
    _install(tmp_path, "right")
    store = O.OwnerItemStore(tmp_path / "owner_items")
    given = store.give("left", _frost_dagger())
    view = CombatService(ROOT, tmp_path).create_factory_match(project_ids=["left"], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "right"], match_seed="ITEMS")
    bundles = json.loads((tmp_path / "Combat").rglob("Typed_Character_Bundles.json").__next__().read_text())
    left = next(row for row in bundles if row["actor_id"] == FACTORY_ACTOR_PREFIX + "left")
    assert any(row["display_name"] == given["name"] + " attack" for row in left["action_catalog"])
    assert view["match_id"]


def _given(kind, chassis, part, column):
    grade = "Saint"
    choices = (O.weapon_choices if kind == "weapon" else O.armour_choices)(chassis, grade, None, [])
    spec = {"kind": kind, "chassis_id": chassis, "grade": grade, "material_id": choices["material_id"]}
    spec.update({column: part} if column == "material_id" else {column: [part]})
    return {"kind": kind, **O.make_item(spec)}


def _struck(engine, damage_type):
    """The foe beside me hits for 10: (what I lost, what it lost)."""
    me, foe = engine.state.actors[H.ME], engine.state.actors[H.FOE]
    before = me.current_hp, foe.current_hp
    engine.state.current_actor_id = H.FOE
    H.script(engine, [19, 4])
    spec = {"attack_bonus": 40, "damage": DiceSpec(count=1, sides=4, modifier=6), "damage_type": damage_type, "reach_ft": 5, "source_definition_id": "test:attack"}
    engine._active_intent = ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=engine.state.state_version, actor_id=H.FOE, target_ids=(H.ME,))
    engine._resolve_attack_spec(foe, me, spec, engine._active_intent, source_definition_id="test:attack", attack_index=1)
    engine._active_intent = None
    H.ready(engine)
    return before[0] - me.current_hp, before[1] - foe.current_hp


@pytest.mark.parametrize(("given", "put_down", "works", "held", "gone"), [
    pytest.param(("weapon", DAGGER, "tianxia.treasure.enchantment.thousand_needle_division", "enchantment_ids"), "Stow",
                 lambda e: any(c.display_name == "Thousand-Needle Division" for c in e.legal_candidates()), True, False, id="enchantment"),
    pytest.param(("armour", SHIELD, "tianxia.treasure.armor_enhancement.thorn_retaliation_plates", "enhancement_ids"), "Drop",
                 lambda e: _struck(e, "SLASHING")[1], 4, 0, id="enhancement"),
    pytest.param(("armour", SHIELD, "tianxia.treasure.armor_material.frost_jade_segments", "material_id"), "Drop",
                 lambda e: _struck(e, "FIRE")[0], 9, 10, id="material"),
])
def test_an_item_part_works_only_while_its_item_is_borne(given, put_down, works, held, gone):
    item = _given(*given)
    engine = H.duel([], owner_items=[item])
    assert works(engine) == held
    H.use(engine, next(c.display_name for c in engine.legal_candidates() if c.display_name.startswith(f"{put_down} {item['name']}")))
    assert works(engine) == gone


def test_bought_and_given_consumables_are_uses_of_one_button():
    talisman = O.pick_listed("consumable", "Firebolt Talisman")
    sheet = {**SHEET, "equipment": [{"starting_kit": {"items": [], "resolved_treasure_purchases": {"wondrous": [], "consumables": [talisman]}}}]}
    fighter = compile_character(sheet, actor_id="actor:factory.t", owner_items=[{"kind": "consumable", "name": talisman["name"], "record": talisman}])
    uses = next(row for row in fighter["actor_template"]["resources"] if row["resource_id"] == "resource:item.firebolt_talisman")
    assert uses["maximum"] == uses["initial"] == 2 * talisman["batch_quantity"]
    button = next(row for row in fighter["action_catalog"] if row["display_name"] == "Firebolt Talisman")
    assert [list(cost) for cost in button["costs"]] == [["resource:item.firebolt_talisman", 1]]


@pytest.mark.parametrize("kind, name, buttons, pieces", [
    ("consumable", "Cloud on a String", ["Cloud on a String"], 1),
    ("wondrous", "Bell That Calls You Back", ["Bell That Calls You Back"], 0),
    ("wondrous", "Gourd With a Thirst for Fire", ["Drink the Flames", "Pour Out the Flames"], 0),  # one record, two abilities
])
def test_an_owned_treasure_is_its_printed_buttons(kind, name, buttons, pieces):
    record = O.pick_listed(kind, name)
    fighter = compile_character(SHEET, actor_id="actor:factory.t", owner_items=[{"kind": kind, "name": record["name"], "record": record}])
    rows = [row for row in fighter["action_catalog"] if row["display_name"] in buttons]
    assert sorted(row["display_name"] for row in rows) == sorted(buttons)
    assert all(len(row["costs"]) == pieces for row in rows)


def test_custom_items_can_be_made_or_imported_and_given(tmp_path):
    """Owner 2026-09-24: an open library of wondrous items an AI GM can write and the owner imports."""
    library = O.CustomItemLibrary(tmp_path / "custom_items")
    ai_reply = O.CUSTOM_EXAMPLE  # the exact shape the "Copy AI instructions" prompt asks for
    added = library.add(O.parse_import(ai_reply), source="import")
    assert [row["name"] for row in added] == ["Cloud-Step Anklet"] and added[0]["source"] == "import"
    # One loose item object (as an AI might answer) is accepted too.
    library.add(O.parse_import({"name": "Ember Pill", "kind": "consumable", "grade": "Mortal", "text": "Regain 1d4 HP."}))
    assert len(library.items()) == 2
    for bad in ({"name": "X", "text": "t", "grade": "Divine"}, {"name": "", "text": "t"}, {"name": "X", "text": "t", "attunement_slots": 9},
                {"name": "X", "text": "t", "kind": "weapon"}):
        with pytest.raises(FoundryError):
            library.add([bad])
    store = O.OwnerItemStore(tmp_path / "owner_items")
    given = store.give("hero", {"kind": "wondrous", "custom_id": added[0]["custom_id"]}, library)
    assert given["name"] == "Cloud-Step Anklet" and given["record"]["text"].startswith("Once per short rest")
    library.remove(added[0]["custom_id"])
    assert store.items("hero")[0]["name"] == "Cloud-Step Anklet"  # a given copy stays with the character


def test_a_treasure_has_no_button_where_it_would_do_nothing():
    """Salt binds the dead only, the cabinet ends what somebody bears, and nobody changes places with themselves."""
    from tests.foundation_fight import ALLY, FOE, Fight
    from tests.h1_support import ready

    owned = {"consumables": [O.pick_listed("consumable", name) for name in ("Salt That Must Be Counted", "Talisman of Exchanged Places")],
             "wondrous": [O.pick_listed("wondrous", "Imperial Medicine King's Cabinet")]}
    f = Fight([], cl=15, allies=[], kit={"starting_kit": {"items": [], "resolved_treasure_purchases": owned}})

    def aimed(name):
        ready(f.e)
        return {who for row in f.e.legal_candidates() if row.display_name == name for who in row.target_ids}

    charmed = "Imperial Medicine King's Cabinet: End Charmed"
    assert (aimed("Salt That Must Be Counted"), aimed(charmed), aimed("Talisman of Exchanged Places")) == (set(), set(), {ALLY, FOE})
    f.foe.creature_types = ("Undead",)
    f.e._apply_condition(f.ally, "condition:typed.charmed", "test", FOE, expires_on="FIGHT_END")
    assert (aimed("Salt That Must Be Counted"), aimed(charmed)) == ({FOE}, {ALLY})


def test_a_hovering_weapon_lends_its_place_to_its_own_attacks_only():
    """Flying Sword Command: the attack can originate from the weapon's space, and the weapon moves to what it strikes."""
    material = next(m["material_id"] for m in O.weapon_choices(DAGGER, "Imperial", "", [])["materials"])
    item = O.make_item({"kind": "weapon", "chassis_id": DAGGER, "grade": "Imperial", "material_id": material,
                        "enchantment_ids": ["tianxia.treasure.enchantment.flying_sword_command"]})
    engine = H.duel([], cl=17, owner_items=[item])
    foe = engine.state.actors[H.FOE]
    foe.position = foe.position.model_copy(update={"x": 9, "y": 6})
    H.use(engine, "Flying Sword Command at 4,6")
    H.ready(engine)
    lent = [c.display_name for c in engine.legal_candidates() if " from Flying Sword" in c.display_name]
    assert lent and all("attack from" in name or "thrown from" in name for name in lent)
    H.use(engine, next(name for name in lent if "attack from" in name), H.FOE)
    assert next(z.center.x for z in engine.state.zones.values() if z.active) == 8
