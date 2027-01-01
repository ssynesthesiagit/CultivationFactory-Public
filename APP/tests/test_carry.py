"""Items in a fight and a load that follows them.
combat/carry.py, combat/factory_compiler.py _carrying / _leave_behind, the Drop / Pick up actions."""

from pathlib import Path

from combat import carry
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from tests.generic_reactions_support import FOE, foe_bundle
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.porter"
KIT = {"items": [{"item_id": "tianxia.mortal.armor.lacquered_lamellar", "name": "Lacquered Lamellar", "quantity": 1},
                 {"item_id": "tianxia.mortal.gear.explorer_s_pack", "name": "Explorer's Pack", "quantity": 1},
                 {"item_id": "tianxia.mortal.weapon.bi_shou", "name": "Bi Shou (Dagger)", "quantity": 1}]}


def _sheet() -> dict:
    stats = dict(SHEET["ability_scores_and_statistics"])
    stats["abilities"] = [{**row, "score": 6, "modifier": -2} if row["ability"] == "STR" else row for row in stats["abilities"]]
    return {**SHEET, "ability_scores_and_statistics": stats, "equipment": [{"starting_kit": KIT}]}


def _fight(bundle) -> Gate4ControllerEngine:
    engine = Gate4ControllerEngine(ROOT, match_seed="CARRY", typed_bundles=(bundle, foe_bundle()),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 14, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def _do(engine, name):
    candidate = next(c for c in engine.legal_candidates() if c.display_name == name)
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids))


def test_dropping_lightens_the_load_and_speed_follows_it():
    bundle = compile_character(_sheet(), actor_id=ME)
    assert bundle["carrying"]["over"] and bundle["carrying"]["template_speed_ft"] == 5 and bundle["carrying"]["speed_ft"] == 30
    said = {item["name"]: item.get("text", "") for item in bundle["carrying"]["items"]}
    assert said["Bi Shou (Dagger)"].startswith("Damage ") and said["Lacquered Lamellar"].startswith("Armour Class ")  # the item's card
    engine = _fight(bundle)
    me = engine.state.actors[ME]
    assert engine._effective_speed(me) == 5
    assert "Drop Lacquered Lamellar" not in [c.display_name for c in engine.legal_candidates()]  # worn armour stays on
    _do(engine, "Drop Explorer's Pack")  # 101 lb -> 46 lb, capacity 90
    assert not carry.status(engine, me)["over"] and engine._effective_speed(me) == 30
    names = [c.display_name for c in engine.legal_candidates()]
    assert "Pick up Explorer's Pack" in names and "Drop Explorer's Pack" not in names
    _do(engine, "Pick up Explorer's Pack")
    assert carry.status(engine, me)["over"] and engine._effective_speed(me) == 5


def test_a_dropped_weapon_cannot_attack_until_it_is_picked_up():
    engine = _fight(compile_character(_sheet(), actor_id=ME))
    _do(engine, "Drop Bi Shou (Dagger)")
    names = [c.display_name for c in engine.legal_candidates()]
    assert not any(name.startswith("Bi Shou (Dagger) attack") for name in names) and "Pick up Bi Shou (Dagger)" in names


def test_leaving_things_behind_starts_the_fight_lighter_and_without_their_attacks():
    bundle = compile_character(_sheet(), actor_id=ME, left_behind=["tianxia.mortal.gear.explorer_s_pack", "tianxia.mortal.weapon.bi_shou"])
    assert not bundle["carrying"]["over"] and bundle["carrying"]["template_speed_ft"] == 30
    rows = bundle["action_catalog"].values() if isinstance(bundle["action_catalog"], dict) else bundle["action_catalog"]
    assert not any(".weapon.bi_shou" in (row if isinstance(row, dict) else row.model_dump())["source_definition_id"] for row in rows)


def test_magic_armour_left_at_home_takes_the_armour_it_was_made_from_along():
    lamellar = {"name": "Lamellar +1", "chassis": {"item_id": "tianxia.mortal.armor.lacquered_lamellar", "armor_category": "heavy", "armor_class": "16", "weight": "45 lb."}}
    sheet = {**_sheet(), "equipment": [{"starting_kit": {**KIT, "resolved_treasure_armor": lamellar}}]}
    assert compile_character(sheet, actor_id=ME)["carrying"]["over"]
    light = compile_character(sheet, actor_id=ME, left_behind=["treasure_armor"])["carrying"]
    assert not light["over"] and not any("lamellar" in row["item_id"] for row in light["items"])


def test_a_thrown_weapon_lands_at_the_target_space():
    # ENGPUSH272 (Bible tianxia.talent.weapons.weapon_thrower_s_sleeve): "When you miss
    # with a thrown weapon, you may mark where it lands." The landing itself is general
    # table behaviour (combat/loadout.py release_on_roll fires on the attack roll,
    # hit or miss): the weapon is dropped at the target's space and the landing is
    # logged, so the owner can walk there and pick it up. Drawing the next thrown
    # weapon is the table's free Draw grip (combat/carry.py grip_actions).
    from tests import athletics_sweep_support as helpers
    from tests.equipment_readiness import ready_weapon

    kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fei_biao", "name": "Fei Biao", "quantity": 1}]}}
    bundle = helpers._bundle("tianxia.aspect.weapons",
                             ["tianxia.talent.weapons.weapon_thrower_s_sleeve"], kit)
    # The printed clause is on a miss, so the foe's AC makes the roll miss
    # (a natural 20 would still land the weapon the same way).
    engine = helpers._engine(bundle, foe_at=(7, 6), sure_hit=False)
    helpers._foe(engine).armor_class = 99
    # The kit item has no combat_name, so the compiled weapon takes the catalog
    # name "Fei Biao (Flying Dart)" (factory_compiler _weapon_rows); select the
    # thrown variant by source id, not by the kit's short name.
    thrown = next(row.display_name for row in engine.action_catalog.values()
                  if row.owner_id == helpers.ME
                  and row.source_definition_id.endswith(".weapon.fei_biao#thrown"))
    ready_weapon(engine, thrown, helpers.ME)
    legal = sorted(name for name in helpers._legal(engine) if name.startswith(thrown))
    assert legal, sorted(helpers._legal(engine))
    events = helpers._use(engine, legal[0])
    owner = helpers._me(engine)
    landed = [c.data["dropped_at"] for c in owner.conditions.values() if (c.data or {}).get("dropped_at")]
    assert landed and all(spot.get("x") == 7 and spot.get("y") == 6 for spot in landed), landed
    assert any("lands at" in str((event.payload or {}).get("rider") or "")
               for event in events if event.event_type == "GM_RIDER")
