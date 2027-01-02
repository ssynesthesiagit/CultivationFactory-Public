"""Keeper actions go through the ordinary table compiler, menu and payment paths."""
import json

from combat.canonical import canonical_bytes
from combat.factory_compiler import TYPED_AUTHORITY, compile_character
from combat.living_sources import AWAKE, DEAD, INDEX, PATH, POOL
from combat.table_advance import path_pools
from tests import h1_support as h
from tests.athletics_sweep_support import _sheet

from rule_files import rule_json

SHELF = rule_json(TYPED_AUTHORITY)["gun"]
HEART = "Anvil Beetle · Heel Stamp · Heart"


def insect(kind, rank=1, awake=True, heart=False, temper="Nosy"):
    return {"kind": "tianxia.gun." + kind, "rank": rank, "awake": awake, "heart": heart, "temper": temper}


def keeper(cl):
    sheet = _sheet(None, [], {}, cl=cl)
    pb = 2 + (cl - 1) // 4
    sheet["identity"].update(path="Gun", path_id=PATH, path_ids=[PATH], path_levels={PATH: cl},
                             display_name="Reed" if cl == 5 else "Clay", key_ability="WIS", proficiency_bonus=pb)
    sheet["ability_scores_and_statistics"]["primary_resource"] = {"name": "Nectar", "maximum": cl * 3}
    sheet["path_and_subpath"] = {"path_record_id": PATH, "path_record_ids": [PATH],
        "paths": [{"path_id": PATH, "key_ability": "WIS", "effective_cl": cl}],
        "path_feature_record_ids": [f["canonical_id"] for f in INDEX["features"] if f["minimum_cl"] <= cl]}
    sheet["gun"] = [insect("anvil_beetle.heel_stamp", 2, heart=True), insect("kiln_grub", 2, temper="Eager"),
                   insect("anvil_beetle", temper="Proud"), insect("anvil_beetle", 5, awake=False)]
    sheet["aspects_and_talents"]["learned_talent_record_ids"] = [row["kind"] for row in sheet["gun"]]
    return sheet


def plain_keeper():
    """Wakes every mortal rank, and Two Hearts (First Light, Somebody Else Pays, a second Crown) adds nothing to the printed calls."""
    sheet = keeper(17)
    sheet["path_and_subpath"]["path_feature_record_ids"] = [
        key for key in sheet["path_and_subpath"]["path_feature_record_ids"]
        if key.split(".")[-1] not in ("two_hearts", "perfected_heart_old_companions")]
    return sheet


def brood(kind):
    """A kind and its breeds, each at the rank it is found at."""
    return [insect(key.removeprefix("tianxia.gun."), row["rank"]) for key, row in SHELF.items()
            if key == "tianxia.gun." + kind or key.startswith(f"tianxia.gun.{kind}.")]


def bout(sheet):
    bundle = compile_character(sheet, actor_id=h.ME)
    canonical_bytes(bundle)  # a fight is saved with the sheet it began with
    engine = h.Gate4ControllerEngine(h.ROOT, match_seed="Jar", typed_bundles=(bundle, h.foe_bundle(cl=12)),
        roster_setup={"primary_actor_ids": [h.ME, h.FOE], "team_by_actor": {h.ME: "a", h.FOE: "b"},
                      "starting_positions": {h.ME: {"x": 3, "y": 6}, h.FOE: {"x": 5, "y": 6}}})
    h.finish_direct_setup(engine)
    foe = engine.state.actors[h.FOE]
    foe.maximum_hp = foe.current_hp = 200
    if engine.state.current_actor_id != h.ME:
        engine.state.current_slot_index = engine.state.initiative_order.index(h.ME)
        engine.state.current_actor_id = h.ME
        engine._system_start_turn()
    return engine, engine.state.actors[h.ME]


def names(engine):
    return {c.display_name for c in engine.legal_candidates()}


def use(engine, call, *args, **more):
    """Press the button of this call, whichever Gun it stands on."""
    return h.use(engine, next(n for n in names(engine) if call in (n, n.partition(" · ")[2])), *args, **more)


def test_nectar_follows_the_keeper_level_and_key():
    for mod, maximum in [(-1, 5), (4, 20)]:
        pools = path_pools([PATH], None, {"cl": 12, "pb": 4, "path_levels": {PATH: 5},
            "path_key_abilities": {PATH: "WIS"}, "ability_modifiers": {"WIS": mod}})
        assert [(p["name"], p["max"]) for p in pools] == [("Nectar", maximum)]


def test_places_the_heart_and_the_second_call():
    sheet = keeper(5)
    sheet["gun"] += [insect("anvil_beetle") for _ in range(8)]
    engine, me = bout(sheet)
    assert len(h.held(me, AWAKE)) == 9  # eight Places at rank 2, and the Heart beside them
    h.use(engine, HEART, h.FOE)
    assert me.resources[POOL] == 15 and me.resources["resource:uses.free_heart_call@0"] == 0
    assert "Second Call · Anvil Beetle · Sit Down" in names(engine)
    assert "Second Call · Kiln Grub · Break the Brick" not in names(engine)  # one rank below the last, not the same


def test_one_gun_above_its_keeper_fills_two_places_and_asks_twice_the_price():
    sheet = keeper(5)
    sheet["gun"] = [insect("anvil_beetle.heel_stamp", 2, heart=True), insect("anvil_beetle.hang_the_bell", 3),
                   insect("kiln_grub.white_heart", 3), *(insect("anvil_beetle") for _ in range(8))]
    engine, me = bout(sheet)
    assert engine._has_condition(me, AWAKE + "1") and not engine._has_condition(me, AWAKE + "2")
    assert len(h.held(me, AWAKE)) == 8
    bell = next(a for a in engine.action_catalog.values() if a.display_name == "Anvil Beetle · Hang the Bell")
    assert (POOL, 12) in bell.costs


def test_each_rank_above_the_printed_one_adds_half_the_printed_dice():
    from combat.living_sources import grown_count
    assert [grown_count(5, ranks) for ranks in range(4)] == [5, 8, 10, 13]
    sheet = keeper(17)
    sheet["gun"] = [insect("anvil_beetle.heel_stamp", 2, heart=True), insect("kiln_grub.open_the_flue", 4)]
    engine, _ = bout(sheet)
    flue = next(a for a in engine.action_catalog.values() if a.display_name == "Kiln Grub · Open the Flue")
    assert "12d8" in flue.parameters["typed"]["text"] and '"count": 12' in json.dumps(flue.parameters["typed"]["effects"])


def test_three_different_calls_and_a_spent_source():
    engine, me = bout(keeper(12))
    h.use(engine, HEART, h.FOE)
    h.use(engine, "Second Call · Kiln Grub · Break the Brick", h.FOE)
    assert engine._has_condition(me, DEAD + "1")
    h.use(engine, "Third Call · Anvil Beetle · Sit Down", h.FOE)
    assert not any(name.startswith("Third Call") for name in names(engine))


def test_burn_is_free_and_only_lasts_one_fight():
    sheet = keeper(5)
    sheet["gun"][1] = insect("anvil_beetle.heel_stamp", 2, temper="Proud")
    engine, me = bout(sheet)
    h.script(engine, [1] + [1] * 10)
    before = engine.state.actors[h.FOE].current_hp
    switch = "Choose Anvil Beetle · Heel Stamp (rank 2, Proud): Burn Bright"
    h.use(engine, switch)
    h.use(engine, "Anvil Beetle · Heel Stamp · Burn Bright", h.FOE)
    assert engine._has_condition(me, DEAD + "1") and me.resources[POOL] == 15
    assert before - engine.state.actors[h.FOE].current_hp == 10  # twice 5d8
    from combat.effect_eligibility import picks
    from combat.living_sources import roster
    assert picks(engine, me, roster(engine, me)["1"]["menu"]) == ["Nectar"]
    fresh, _ = bout(sheet)
    assert switch in names(fresh) and "Anvil Beetle · Heel Stamp · Burn Bright" not in names(fresh)
    assert not any("Sit Down" in name and "Burn" in name for name in names(fresh))  # nothing to pay with


def test_depth_amber_and_pour_it_out_leave_the_record_intact():
    from combat.living_sources import depth
    assert [depth(n) for n in (7, 8, 15, 20)] == ["Shallow", "Middling", "Deep", "Bottomless"]
    sheet = keeper(5)
    paths = sheet["path_and_subpath"]
    paths["depth"] = depth(20)
    old = "tianxia.path.body_refining"
    sheet["identity"]["path_levels"][old] = 5
    paths["paths"].append({"path_id": old, "key_ability": "STR", "status": "ASLEEP"})
    sheet["ability_scores_and_statistics"]["primary_resource"]["definitions"] = [
        {"name": "Nectar", "max": 15}, {"name": "Stamina", "max": 15}]
    engine, me = bout(sheet)
    assert me.resources[POOL] == 21 and "resource:core.stamina" not in me.resources
    assert len(paths["paths"]) == 2
    me.resources[POOL] = 10
    h.use(engine, "Amber")
    assert me.resources[POOL] == 13
    h.ready(engine)
    assert "Amber" not in names(engine)


def test_joined_move_pays_for_the_part_without_spending_the_supporter():
    sheet = keeper(12)
    sheet["path_and_subpath"]["joined_moves"] = [
        {"name": "Fire on the Anvil", "lead": 0, "supporters": [1]}]
    engine, me = bout(sheet)
    h.use(engine, "Fire on the Anvil", h.FOE)
    assert any(z.active and len(z.affected_cells) == 1 for z in engine.state.zones.values())
    assert me.resources[POOL] == 33 and engine._has_condition(me, AWAKE + "1")  # four paid, one regained from Hunger
    assert "Second Call · Kiln Grub · Break the Brick" not in names(engine)
    assert "Second Call · Anvil Beetle · Sit Down" in names(engine)


def test_jar_exchanges_the_worn_but_never_the_heart_or_grown_in():
    sheet = keeper(5)
    sheet["gun"] = [insect("anvil_beetle", heart=True), insect("wall_louse"),
                   insect("marrow_worm", 2, awake=False), insect("gate_snail", awake=False)]
    engine, me = bout(sheet)
    assert len(h.held(me, AWAKE)) == 3 and not any("Close the Gap" in n for n in names(engine))
    h.use(engine, "Quick Jar")
    h.use(engine, "Gate Snail · Close the Gap at 4,6")
    assert me.resources[POOL] == 12
    assert not engine._has_condition(me, AWAKE + "1")
    assert engine._has_condition(me, AWAKE + "0") and engine._has_condition(me, AWAKE + "2")


def test_nested_wolf_keeps_its_body_and_calls_by_instinct_without_nectar():
    from combat.creatures import sheet
    build = {"animal": "wolf", "core": "base", "template": "dire", "seed": 2}
    plain, nested = sheet(build), sheet({**build, "gun": "nested", "mountain": "Vein"})
    body = plain["creature"]["body"]
    assert nested["creature"]["body"]["hp"] == body["hp"] + 4 * int(body["hit_dice"].split("d")[0])
    assert len(nested["gun"]) == 3 and plain["own_abilities"].keys() <= nested["own_abilities"].keys()
    nested["gun"][0] = insect("anvil_beetle")
    engine, wolf = bout(nested)
    assert POOL not in wolf.resources
    h.use(engine, "Anvil Beetle · Sit Down · Instinct", h.FOE)
    assert wolf.action_available and not any("· Instinct" in n for n in names(engine))


def subpath(sheet, name):
    key = "tianxia.subpath.gun." + name
    sheet["path_and_subpath"].update(subpaths=[{"subpath_id": key, "owning_path_id": PATH}], subpath_record_ids=[key])
    return sheet


def test_last_heart_halves_capacity_and_a_surviving_heart_preserves_it():
    for cl, hearts in [(5, 1), (15, 2)]:
        sheet = keeper(cl)
        sheet["gun"] = [insect("kiln_grub", 2, heart=True), *[insect("anvil_beetle", heart=True) for _ in range(hearts - 1)]]
        engine, me = bout(sheet)
        h.use(engine, "Kiln Grub · Break the Brick", h.FOE)
        assert engine._has_condition(me, DEAD + "0")
        assert me.resources[POOL] == me.resource_maximums[POOL] == (7 if hearts == 1 else 45)


def test_heart_hatched_from_an_aspect_uses_the_keeper_level_and_pool():
    sheet = keeper(5)
    sheet["gun"] = [{"kind": "tianxia.aspect.fire", "aspect": "tianxia.aspect.fire", "rank": 1, "awake": True, "base": "FIRE_BASE_IGNITE", "heart": True,
                    "temper": "Proud", "talents": ["FIRE_TAL_FLAME_LASH", "FIRE_TAL_FIREBALL_ART", "FIRE_TAL_INCINERATING_LANCE"]}]
    engine, me = bout(sheet)
    actions = [engine.action_catalog[k] for k in me.action_ids if "stock" in engine.action_catalog[k].parameters]
    assert {a.parameters["typed"]["source"].split("@")[0] for a in actions} == {
        "FIRE_BASE_IGNITE", "FIRE_TAL_FLAME_LASH", "FIRE_TAL_FIREBALL_ART"}
    assert all(a.parameters["typed"]["numbers"]["attack_bonus"] == 6 for a in actions)
    assert any((POOL, 5) in a.costs for a in actions)
    h.use(engine, "Ignite: Push Target", h.FOE)
    assert me.resources[POOL] == 15

    for level in (10, 12):
        older = keeper(level)
        older["gun"] = [{**sheet["gun"][0], "talents": ["FIRE_TAL_CROWN_OF_INFERNO"]}]
        engine, me = bout(older)
        calls = [engine.action_catalog[k].parameters for k in me.action_ids]
        assert any("stock" in p and p["typed"]["source"].startswith("FIRE_TAL_CROWN_OF_INFERNO") for p in calls) == (level == 12)


def test_same_temper_counts_once_and_sleeping_gun_does_not_grant_it():
    sheet = keeper(5)
    sheet["gun"] = [insect("anvil_beetle", heart=True, temper="Lame"), insect("anvil_beetle", temper="Lame"),
                   insect("gate_snail", awake=False, temper="Eager")]
    engine, me = bout(sheet)
    assert engine._effective_speed(me) == 25
    h.use(engine, "Quick Jar")
    assert engine._effective_speed(me) == 30


def test_red_ledger_pays_in_health_and_refunds_half_on_damage():
    sheet = keeper(10)
    sheet["identity"]["primary_method_id"] = "METHOD-145"
    sheet["gun"] = [insect("anvil_beetle", heart=True), insect("anvil_beetle.heel_stamp", 2)]
    engine, me = bout(sheet)
    before = me.current_hp
    h.use(engine, "Choose Anvil Beetle · Heel Stamp (rank 2, Nosy): Blood")
    me.current_hp = 9
    assert "Anvil Beetle · Heel Stamp · 9 HP" not in names(engine)
    me.current_hp = before
    h.use(engine, "Anvil Beetle · Heel Stamp · 9 HP", h.FOE)
    assert me.current_hp == before - 9 + 4


def test_cloud_adds_origins_without_moving_the_keeper():
    from combat.action_geometry import origins
    engine, me = bout(subpath(keeper(15), "swarm_keeper"))
    start = me.position
    action = next(engine.action_catalog[k] for k in me.action_ids if engine.action_catalog[k].display_name == "Anvil Beetle · Sit Down")
    assert not origins(engine, me, action)
    h.use(engine, "The Cloud")
    places = origins(engine, me, action)
    assert len(places) > 10 and me.position == start
    assert any(p["position"]["x"] == start.x + 4 for p in places)


def test_house_call_gives_an_ally_one_free_call():
    sheet = subpath(keeper(10), "jar_physician")
    sheet["gun"] = [insect("anvil_beetle.heel_stamp", 2, heart=True)]
    engine = h.Gate4ControllerEngine(h.ROOT, match_seed="Loan",
        typed_bundles=(compile_character(sheet, actor_id=h.ME), h.bundle([], actor_id=h.ALLY), h.foe_bundle(cl=10)),
        roster_setup={"primary_actor_ids": [h.ME, h.ALLY, h.FOE], "team_by_actor": {h.ME: "a", h.ALLY: "a", h.FOE: "b"},
                      "starting_positions": {h.ME: {"x": 3, "y": 6}, h.ALLY: {"x": 3, "y": 7}, h.FOE: {"x": 5, "y": 6}}})
    h.finish_direct_setup(engine)
    h.ready(engine)
    assert all(c.target_ids == (h.ALLY,) for c in engine.legal_candidates() if c.display_name == "House Call")
    h.use(engine, "House Call", h.ALLY)
    assert engine.state.actors[h.ME].resources[POOL] == 28
    engine.state.current_slot_index = engine.state.initiative_order.index(h.ALLY)
    engine.state.current_actor_id = h.ALLY
    engine._system_start_turn()
    h.use(engine, "Anvil Beetle · Heel Stamp (House Call)", h.FOE, actor_id=h.ALLY)
    assert not engine.state.actors[h.ALLY].action_available
    assert engine.state.actors[h.ME].resources[POOL] == 29  # Hunger refunds the damaging loan.
    assert not any("House Call" in n for n in names(engine))


def landholder(*immortal, level=40):
    sheet = keeper(level)
    sheet["path_and_subpath"]["depth"] = "Middling"
    sheet["gun"] += [insect(kind, 6) for kind in immortal]
    sheet["land"] = {"fields": [{"use": "Meadow", "bare": False}, {"use": "Village", "bare": False}],
                     "grain": {"Earth": 8 + 2 * (level - 21)}, "damage": {"Earth": "bludgeoning"},
                     "laws": ["Dry Season", "Good Year"], "open": "Inner Land"}
    return sheet


def test_initial_gun_are_awake_without_an_announcement_or_a_dao_body():
    from combat.mythic import _body_of
    engine, me = bout(landholder())
    assert engine._has_condition(me, AWAKE + "0")
    assert not any(e.event_type == "CONDITION_APPLIED" and e.payload["condition_id"].startswith(AWAKE) for e in engine.events)
    assert not _body_of(engine, me)


def test_the_stripped_meadow_pays_honey_and_lowers_capacity():
    from combat.inner_land import HONEY
    engine, me = bout(landholder())
    cap = me.resource_maximums[HONEY]
    me.resources[HONEY] = 0
    h.use(engine, "Strip a Field")
    assert me.resources[HONEY] == me.proficiency_bonus
    assert me.resource_maximums[HONEY] == cap - 2
    assert "Strip a Field" not in names(engine)


def test_an_immortal_call_outside_your_grain_costs_extra_and_drains_only_once():
    from combat.inner_land import HONEY
    engine, me = bout(landholder("mother_of_small_debts"))
    me.current_hp -= 30
    start = me.resources[HONEY]
    h.use(engine, "Mother of Small Debts", h.FOE)
    assert me.resources[HONEY] == start - 4
    assert me.current_hp == me.maximum_hp
    assert "Mother of Small Debts" not in names(engine)


def test_the_knot_needs_two_enemies_before_it_takes_your_honey():
    engine, _ = bout(landholder("the_knot_nobody_tied"))
    assert not any("The Knot Nobody Tied" in label for label in names(engine))


def test_the_family_judges_and_a_failed_winter_strips_the_meadow():
    from combat.inner_land import calamity, judge
    sheet = landholder()
    assert judge(sheet) == "tianxia.aspect.earth"
    land = sheet["land"]
    calamity(land, 1, -1, 1)
    assert [f["bare"] for f in land["fields"]] == [True, False]
    calamity(land, 2, 10, 1)
    assert land["remnants"] == 1


def test_a_joined_move_spends_both_immortal_gun_and_is_free_at_forty():
    from combat.inner_land import HONEY
    for level, cost in ((26, 5), (40, 0)):
        sheet = landholder("mother_of_small_debts", "grandfather_doorstep", level=level)
        sheet["path_and_subpath"]["joined_moves"] = [
            {"lead": 4, "supporters": [5], "name": "A Copper on the Step"}]
        engine, me = bout(sheet)
        start = me.resources[HONEY]
        h.use(engine, "A Copper on the Step", h.FOE)
        assert me.resources[HONEY] == start - cost
        assert not any(engine._has_condition(me, AWAKE + slot) for slot in ("4", "5"))


def test_automatic_keeper_buys_grain_for_a_mortal_strike():
    from combat.inner_land import HONEY
    from combat.living_sources import offer
    sheet = landholder(level=26)
    sheet["gun"][2] = insect("anvil_beetle.heel_stamp", 2)
    engine, me = bout(sheet)
    strike = next(a for a in engine.action_catalog.values() if a.display_name == "Anvil Beetle · Heel Stamp" and a.parameters.get("stock") == "2")
    assert HONEY not in dict(offer(engine, me, strike).costs)
    engine.typed_control_modes = {h.ME: "LOCAL_AUTO"}
    paid = offer(engine, me, strike)
    assert dict(paid.costs)[HONEY] == 1
    assert paid.parameters["expected_damage"] == 29 * 11 // 2
    start = me.resources[HONEY]
    h.use(engine, paid.display_name, h.FOE)
    assert me.resources[HONEY] == start - 1


def test_perfected_hearts_throw_more_dice_wherever_the_call_lands():
    for level, dice in ((16, "10d8"), (17, "19d8")):  # 5, half again for each rank more; the perfected Heart half again
        engine, _ = bout(keeper(level))
        h.script(engine, [1] * 40)
        h.use(engine, HEART, h.FOE)
        assert h.last(engine, "DAMAGE_ROLLED").payload["expression"].startswith(dice)


def test_first_light_sets_out_a_lasting_gun_before_the_first_call():
    sheet = keeper(15)
    sheet["gun"].append(insect("hem_moth.baste", 2, temper="Shy"))
    engine, me = bout(sheet)
    h.use(engine, "First Light · Hem Moth · Baste", h.ME)
    assert me.action_available and me.bonus_action_available and me.resources[POOL] == 42
    assert not any(n.startswith("First Light") for n in names(engine))


def test_somebody_else_pays_for_a_failed_save():
    for level, saves in ((15, [True, False]), (20, [True, True])):
        engine, me = bout(keeper(level))
        for saved in saves:
            h.script(engine, [1, 1, 1, 1])
            h.force_save(engine, h.ME, "STR", typed=True, condition="prone")
            assert engine._has_condition(me, "condition:typed.prone") != saved
        assert sum(engine._has_condition(me, AWAKE + slot) for slot in "0123") == 3 - sum(saves)
        assert engine._has_condition(me, AWAKE + "0")


def test_a_brimming_keeper_overflows_once_a_turn_and_holds_back_the_tide():
    sheet = keeper(15)
    sheet["gun"][3] = insect("anvil_beetle.heel_stamp", 4)
    sheet["being"] = {"spiritual_body": "quarry_heart", "mastered": False}
    seen = {}
    for choice, name in (("Nectar", "Anvil Beetle · Heel Stamp"), ("Overflow", "Anvil Beetle · Heel Stamp · Overflow")):
        engine, me = bout(sheet)
        h.use(engine, next(n for n in names(engine) if n.startswith("Choose Anvil Beetle · Heel Stamp (rank 4, Nosy)") and n.endswith(choice)))
        h.script(engine, [18, *[1] * 20])
        nectar, hp = me.resources[POOL], me.current_hp
        h.use(engine, name, h.FOE)
        paid, dice = nectar - me.resources[POOL], h.last(engine, "DAMAGE_ROLLED").payload["expression"].split("d")[0]
        assert not any(n.endswith("· Overflow") for n in names(engine))
        me.resources[POOL] = me.resource_maximums[POOL]
        engine.end_turn()
        seen[choice] = paid, dice, hp - me.current_hp
    assert seen == {"Nectar": (3 - 1, "13", 8), "Overflow": (6 - 1, "19", 0)}  # the Crown of Hunger gives 1 back
