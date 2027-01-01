"""The stored amount, linked ends, elevated platform and discarded die survive actual actions."""
import pytest

from combat.roof_movement import walkways
from combat.typed_executor import held_in
from tests.foundation_fight import ALLY, FOE, ME, Fight
from tests.h1_support import attack, ready, script, use


@pytest.mark.parametrize("release", ["Spit Iron", "Poison-Burning Liver"])
def test_only_the_prevented_amount_is_held(release):
    f = Fight("tiger_furnace_stomach", cl=1)
    f.e.roller._die = lambda sides: (3, f.e.roller.counter)
    f.foe_hits(13)
    assert held_in(f.e, f.me, "held_in_mouthful") == 13
    if release == "Spit Iron":
        f.me_hits()
        assert f.foe.maximum_hp - f.foe.current_hp == 3 + 13
    else:
        f.me.current_hp = 20
        f.me_uses(release)
        assert f.me.current_hp == 27
    assert f.pool() == 0


def test_either_end_can_pull_the_thread_tight():
    f = Fight("thousand_spider_silk_nerves", cl=1, held=1)
    f.me_uses("Stitch Sleeves", FOE)
    assert f.me.conditions and f.foe.conditions
    script(f.e, [1] * 4)
    ready(f.e)
    use(f.e, "Move to 3,4")
    assert not f.me.conditions
    assert [c.condition_id for c in f.foe.conditions.values()] == ["condition:typed.prone"]
    assert f.foe.current_hp < f.foe.maximum_hp


def test_trunk_grows_under_the_climber():
    f = Fight("kapok_sky_root_crown", cl=1)
    f.me_uses("Straight Up")
    assert walkways(f.e) == {(f.me.position.x, f.me.position.y): 10}


@pytest.mark.parametrize("dice", [(2, 18), (18, 2)])
def test_the_higher_of_the_same_two_dice_is_kept(dice):
    f = Fight("moon_tapir_dream_stomach", cl=1, primary="Chakra Points")
    f._give(ALLY, {"type": "disadvantage", "applies_to": "target",
                   "roll_target": {"kind": "attack", "next": True}, "duration": "until_start_of_your_next_turn"})
    f.e.state.current_actor_id = ALLY
    script(f.e, [*dice, 1])
    assert attack(f.e, ALLY, FOE, ac=14)
    roll = next(e.payload for e in f.e.events if e.event_type == "ATTACK_ROLLED")
    assert tuple(roll["dice"]) == dice and roll["natural_result"] == 18 and roll["discarded"] == [2]
    assert (f.me.resources["resource:core.chakra"], f.pool(), f.me.current_hp) == (29, 1, 56)


@pytest.mark.parametrize("cl, nearby", [(1, 0), (10, 2)])
def test_crown_cover_depends_on_height_and_range(cl, nearby):
    from combat.effect_cover import granted

    f = Fight("kapok_sky_root_crown", cl=cl, held=1)
    f.me_uses("Spread the Crown")
    f.ally.position = f.ally.position.model_copy(update={"x": 3, "y": 7})
    assert granted(f.e, FOE, f.ally, True) == nearby
    f.me.position = f.me.position.model_copy(update={"z": 2})
    assert granted(f.e, FOE, f.ally, True) == 5
    assert granted(f.e, FOE, f.ally, False) == 0


def test_a_fresh_wound_identifies_the_source_before_it_attacks():
    f = Fight("amber_mosquito_blood_needle", cl=1)
    f.me_hits()
    assert f.pool() == 1
    f.foe_hits(15, who=ALLY)
    assert f.pool() == 0 and f.ally.current_hp > f.ally.maximum_hp - 15


def test_landing_next_to_the_foe_can_spend_spring():
    f = Fight("white_crane_wind_tendons", cl=1, held=1)
    script(f.e, [1] * 4)
    f.me_uses("Jump to 3,5 at 5 ft.")
    assert f.pool() == 0 and f.foe.current_hp < f.foe.maximum_hp


@pytest.mark.parametrize("cl, radius", [(1, 10), (10, 15)])
def test_only_crossing_the_watch_spends_the_ring(cl, radius):
    from combat.typed_reactions import on_forced_movement
    from combat.zones import typed_zones

    f = Fight("ironwood_root_oath_bones", {1: "Awakened", 10: "Refined", 20: "Perfected"}[cl], cl=cl, held=1)
    assert next(iter(typed_zones(f.e))).trigger_profile["size_ft"] == radius
    for feet, remaining in [(5, 5), (25, 0)]:
        assert on_forced_movement(f.e, f.ally, f.foe, feet, pushed=True, heading=(1, 0)) == remaining
    assert f.pool() == 0 and f.me.reaction_available


@pytest.mark.parametrize("cl", [1, 10, 20])
def test_roll_carries_the_captive_without_releasing_it(cl):
    f = Fight("river_crocodile_death_roll_spine", {1: "Awakened", 10: "Refined", 20: "Perfected"}[cl], cl=cl, held=1)
    script(f.e, [1])
    f.me_uses("Grapple", FOE)
    start = f.me.position
    f.me_uses("Death Roll", FOE)
    assert f.me.position != start
    assert (f.foe.position.x - f.me.position.x, f.foe.position.y - f.me.position.y) == (1, 0)
    assert {c.condition_id for c in f.foe.conditions.values()} >= {"condition:typed.prone", "condition:typed.grappled"}


def test_fear_protection_belongs_to_the_causer():
    from combat.typed_executor import condition_immune

    f = Fight("moon_tapir_dream_stomach", cl=1, held=1)
    f.save(ALLY, "WIS", False, "frightened")
    assert f.pool() == 0
    assert condition_immune(f.e, f.ally, "frightened", source=f.foe)
    assert not condition_immune(f.e, f.ally, "frightened", source=f.me)


@pytest.mark.parametrize("cl, stage, owed", [(1, "Awakened", 2), (10, "Refined", 1)])
def test_the_reduced_price_is_available_with_only_that_much_chakra(cl, stage, owed):
    from tests.foundation_fight import foundation_fight_with

    f = foundation_fight_with("tianxia.talent.water.sovereign_oceanic_cataclysms#flood_the_battlefield",
                              "obsidian_toad_gall", stage, cl=cl, primary="Chakra Points", held=1)
    f.me.resources["resource:core.chakra"] = owed
    offer = next(c for c in f.e.legal_candidates() if "Bitter Draught" in c.display_name)
    use(f.e, offer.display_name, next(iter(offer.target_ids), None))
    assert f.pool() == f.me.resources["resource:core.chakra"] == 0


def test_a_free_move_cannot_spend_gall_on_a_later_hit():
    from non_aspect_authority.foundation_features import features_for_stage
    from tests import athletics_sweep_support as fight, h1_support as h

    path = "tianxia.path.chakra"
    gall = "obsidian_toad_gall"
    features = [row["id"] for row in features_for_stage(gall, "Perfected") if row["id"] in h.mechanics()]
    strike = "tianxia.talent.sound.resonant_shatter_true_silence_sonic_mobility#thunder_meridian_strike"
    sheet = h.sheet([*features, strike, path + ".feature.stoke_the_coals", path + ".feature.open_wheel_authority",
                     path + ".feature.first_breath"], cl=15, primary="Chakra Points",
                    foundation={"foundation_id": gall, "stage": "Perfected", "resource": {
                        "resource_id": "foundation.resource.black_gall", "name": "Black Gall",
                        "maximum": 1, "current": 1, "initial_current": 1}})
    sheet["identity"].update(path="Chakra", key_ability="WIS")
    sheet["path_and_subpath"].update(path_record_ids=[path], wheels={
        "open": ["furnace"], "primary": ["furnace"], "foundation": ["furnace"], "deepened": [], "center": []})
    engine = fight._engine(fight.compile_character(sheet, actor_id=fight.ME))
    h.finish_direct_setup(engine)
    fight._ready(engine)
    moves = [name for name in fight._legal(engine) if name.startswith("Stoke the Coals + Thunder-Meridian Strike")]
    assert moves and all("Bitter Draught" not in name for name in moves)


@pytest.mark.parametrize("size, modes", [(5, []), (60, ["ADVANTAGE"])])
def test_leap_before_the_save_can_avoid_it_entirely(size, modes):
    from combat import typed_executor

    f = Fight("white_crane_wind_tendons", cl=1, held=1)
    e = f.e
    e.state.current_actor_id = FOE
    e._active_intent = f._intent(FOE, ME)
    script(e, [1, 20])
    ctx = typed_executor.context(e, f.foe, "test:blast", [f.me], {"save_dc": 15, "pb": 3})
    ctx.typed["area"] = {"shape": "sphere", "size_ft": size}
    ctx.intent = e._active_intent
    start = f.me.position
    typed_executor.block_save(ctx, {"type": "save", "ability": "dex", "applies_to": "creatures_in_area",
        "on_fail": [{"type": "damage", "flat": 20, "damage_types": ["fire"], "applies_to": "target"}],
        "on_success": [{"type": "half_damage", "applies_to": "target"}]})
    assert e.grid.distance_ft(start, f.me.position) == 15
    assert [x.payload["mode"] for x in e.events if x.event_type == "SAVE_ROLLED"] == modes
    assert f.me.maximum_hp - f.me.current_hp == (10 if modes else 0)


@pytest.mark.parametrize("cl, stage", [(1, "Awakened"), (10, "Refined")])
def test_only_the_marked_item_breaks_the_seal(cl, stage):
    kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jian", "name": "weapon.jian", "quantity": 1}]}}
    f = Fight("living_stone_imbuer_palm", stage, cl=cl, kit=kit)
    f.me_uses("Press the Seal", ME)
    f.me_hits()
    assert f.pool() == 1
    origin = f.foe.position
    f.me_hits("Jian (Straight Sword) attack")
    assert f.pool() == 0 and f.e.grid.distance_ft(origin, f.foe.position) == 10


@pytest.mark.parametrize("cl, stage", [(1, "Awakened"), (10, "Refined")])
def test_the_passenger_lands_next_to_the_carrier(cl, stage):
    f = Fight("rainforest_colossus_shoulders", stage, cl=cl, held=1)
    before = f.ally.position
    f.me_uses("Over My Shoulder", ALLY)
    assert f.ally.position != before and f.e._distance_actor_to_actor(f.me, f.ally) == 5
    assert sum(m.target_field == "damage_resistance" for m in f.ally.modifiers.values()) == (3 if cl >= 10 else 0)


def test_the_ally_counterpushes_and_follows_into_the_empty_cell():
    from combat.typed_reactions import on_forced_movement

    f = Fight("jade_ant_legion_nerves", "Refined", cl=10, held=1)
    start = f.foe.position
    assert on_forced_movement(f.e, f.ally, f.foe, 15, pushed=True, heading=(-1, 0)) == 0
    assert f.ally.position == start and f.e.grid.distance_ft(f.foe.position, start) == 10


@pytest.mark.parametrize("cl, stage, second", [(1, "Awakened", 10), (10, "Refined", 5)])
def test_bracing_a_section_resists_only_subsequent_blows(cl, stage, second):
    from combat import effect_cover as cover, zones

    f = Fight("silver_termite_hollow_palace", stage, cl=cl, held=1)
    f.me_hits()
    zone = next(z for z in zones.typed_zones(f.e) if cover.stats(z))
    cell = next(iter(cover.sections_of(zone)))
    f.me.position = cell.model_copy(update={"x": cell.x + 1})
    f.me_uses("Dodge")
    f.fill(1)
    f.e.state.current_actor_id = FOE
    f.e._active_intent = f._intent(FOE, ME)
    script(f.e, [2] * 8)
    assert cover.withstands(f.e, zone, cell, 16, "test:hit", "COLD") == 6
    assert f.pool() == 0
    assert cover.withstands(f.e, zone, cell, 10, "test:hit", "COLD") == second


@pytest.mark.parametrize("cl, stage, barred", [(1, "Awakened", False), (10, "Refined", True)])
def test_the_pushed_enemy_cannot_walk_back_into_the_refined_watch(cl, stage, barred):
    from combat.zones import edges_refused

    f = Fight("ironwood_root_oath_bones", stage, cl=cl, held=1)
    f.me_hits()
    edge = edges_refused(f.e, f.foe)
    assert f.foe.position.x == 7
    assert bool(edge and edge(f.foe.position, f.me.position)) == barred


@pytest.mark.parametrize("cl, stage, protected", [(1, "Awakened", False), (10, "Refined", True)])
def test_the_ford_protects_someone_walking_its_length(cl, stage, protected):
    from combat import typed_executor, zones

    f = Fight("mangrove_tide_walker_knees", stage, cl=cl, held=1)
    f.me_uses("Raise the Ford at 3,0")
    ford = next(iter(zones.typed_zones(f.e)))
    f.me_uses("Move to 3,5")
    assert zones.actor_inside_zone(f.e, f.me, ford)
    for condition in ("prone", "forced_movement"):
        assert typed_executor.condition_immune(f.e, f.me, condition) == protected


@pytest.mark.parametrize("cl, stage, mode", [(1, "Awakened", "DISADVANTAGE"), (10, "Refined", "NORMAL")])
def test_revealing_the_striker_removes_only_its_invisibility_penalty(cl, stage, mode):
    f = Fight("thousand_spider_silk_nerves", stage, cl=cl, held=1)
    f._give(FOE, {"type": "condition", "condition": "invisible", "applies_to": "target", "duration": "one_minute"})
    f.foe_hits()
    f.me_hits()
    assert [x.payload["mode"] for x in f.e.events if x.event_type == "ATTACK_ROLLED"][-1] == mode


def test_survival_uses_the_last_point_before_a_lethal_hit():
    f = Fight("scarlet_salamander_regrowth_tail", "Perfected", cl=15, held=1)
    f.me_uses("Perfected: The Scarlet Spring")
    f.me.current_hp = 4
    f.foe_hits(44)
    assert f.me.current_hp == 1 and f.pool() == 0 and f.me.reaction_available


def test_an_unarmed_pursuer_can_finish_a_chase_after_disengage():
    f = Fight("black_jaguar_shadow_pelt", "Perfected", cl=15, held=1)
    f.me_uses("Perfected: Hunt at Dusk")
    f.me.position = f.me.position.model_copy(update={"x": 1})
    f.ally.position = f.ally.position.model_copy(update={"y": 6})
    f.foe.current_hp = 1500
    f.e.state.current_actor_id = FOE
    script(f.e, [16] * 9)
    use(f.e, "Disengage", actor_id=FOE)
    use(f.e, "Move to 6,6", actor_id=FOE)
    assert f.foe.current_hp < 1500 and f.e._distance_actor_to_actor(f.me, f.foe) == 5


def test_bonus_hide_can_be_taken_after_moving_beside_an_ally():
    f = Fight("glass_frog_transparent_veins", "Perfected", primary="Chakra Points")
    f.me_uses("Perfected: Rain on the Leaf")
    f.e.state.current_actor_id = ALLY
    f.ally.position = f.ally.position.model_copy(update={"y": 11})
    f.e._system_start_turn()
    assert not any(c.display_name == "Hide (Bonus Action)" for c in f.e.legal_candidates())
    use(f.e, "Move to 3,7", actor_id=ALLY)
    f.ally.current_hp -= 10
    script(f.e, [20, 4, 4, 4, 4, 4])
    use(f.e, "Hide (Bonus Action)", actor_id=ALLY)
    assert f.ally.action_available and not f.ally.bonus_action_available
    assert f.ally.current_hp == f.ally.maximum_hp


def test_the_snake_drinks_its_own_bite_back():
    f = Fight("serpent_moon_venom_veins", cl=1, held=1)
    script(f.e, [15] + [3] * 4 + [1])
    f.me_hits()
    held = f.pool()
    assert [c.condition_id for c in f.foe.conditions.values()] == ["condition:typed.poisoned"]
    f.me_uses("Draw Venom: Drink back Silver Fang", FOE)
    assert not f.foe.conditions and f.me.temporary_hp and f.pool() == held


def test_a_flipped_plate_covers_only_the_next_attack():
    f = Fight("emerald_scarab_shell", cl=1, held=1)
    f.foe_hits(1)
    f.foe_hits(7, who=ALLY)
    f.foe_hits(7, who=ALLY)
    assert [x.payload["cover_bonus"] for x in f.e.events if x.event_type == "ATTACK_ROLLED"] == [0, 2, 0]


def test_a_passenger_moves_with_the_carrier_and_fills_the_sling():
    from combat.carry import occupancy

    f = Fight("jade_ant_legion_nerves", cl=1)
    hands = occupancy(f.e, f.me)
    f.me_uses("Porter’s Jaw")
    f.me_uses("Move to 3,5")
    assert f.ally.position == f.me.position and occupancy(f.e, f.me) == hands
    assert not any(c.display_name == "Porter’s Jaw" for c in f.e.legal_candidates())


def test_a_cure_spends_the_full_price_even_with_strong_medicine():
    from tests.foundation_fight import foundation_fight_with

    f = foundation_fight_with("tianxia.talent.water.sovereign_oceanic_cataclysms#flood_the_battlefield",
                              "obsidian_toad_gall", "Refined", cl=10, primary="Chakra Points", held=1)
    f._give(ME, {"type": "condition", "applies_to": "target", "condition": "poisoned", "duration": "one_minute"})
    offer = next(c for c in f.e.legal_candidates() if "Bitter Draught — end Poisoned" in c.display_name)
    use(f.e, offer.display_name)
    assert not any(c.condition_id.endswith(".poisoned") for c in f.me.conditions.values())
    assert (f.pool(), f.me.resources["resource:core.chakra"]) == (0, 27)
