"""Buttons of Qi subpaths and spirit traditions that once spent the action and did nothing: one test per shape."""
from combat import effect_cover, life_state, zones
from tests.foundation_fight import ALLY, FOE, ME, Fight, force_save, ready, script, use

Q = "tianxia.subpath.qi."


def fight(*abilities, **kw):
    f = Fight([Q + a for a in abilities], qi=20, cl=18, **kw)
    f.e.state.current_actor_id = ME
    ready(f.e)
    return f


def buttons(f, label):
    return [c for c in f.e.legal_candidates() if c.display_name.split(" at ")[0].startswith(label)]


def press(f, label, at="", target=None, dice=(2,) * 40):
    ready(f.e)
    offered = [c for c in buttons(f, label) if c.display_name.endswith(at) and (target is None or target in c.target_ids)]
    assert offered, f"{label}{at} is not offered"
    script(f.e, list(dice))
    use(f.e, offered[0].display_name, target)


def actor(f, who):
    return f.e.state.actors[who]


def hurt(f, who=FOE):
    return actor(f, who).maximum_hp - actor(f, who).current_hp


def has(f, who, condition):
    return any(c.condition_id.endswith(condition) for c in actor(f, who).conditions.values())


def save_mode(f, condition):
    f.e.state.current_actor_id = FOE
    script(f.e, [5, 15])
    force_save(f.e, ALLY, "WIS", dc=10, typed=True, condition=condition, forcer=FOE)
    return next(e.payload["mode"] for e in reversed(f.e.events) if e.event_type == "SAVE_ROLLED")


def test_standing_zone_helps_allies_inside():
    """A current that only draws a circle is worth nothing."""
    f = fight("riverway_cultivator.feature.flowing_passage")
    press(f, "Flowing Passage", " at 3,7")
    assert f.e._effective_speed(actor(f, ALLY)) == 35 and f.e._effective_speed(actor(f, FOE)) == 30


def test_option_reads_only_its_own_printed_section():
    """A sibling option's terrain clause once laid stray difficult ground under every option."""
    f = fight("calligraphy_cultivator.feature.heaven_s_script")
    press(f, "Heaven’s Script: Heaven’s Seal")
    assert not zones.typed_zones(f.e) and has(f, FOE, "heavens_seal")


def test_wall_stands_and_ignores_damage_under_its_threshold():
    """A wall nobody can hit, or one that chips below its threshold, is wrong in a normal fight."""
    f = fight("calligraphy_cultivator.feature.great_character")
    press(f, "Great Character: Great Character of Mountain")
    wall = zones.typed_zones(f.e)[0]
    section, hp = wall.affected_cells[0], effect_cover.stats(wall)["hp"]
    effect_cover.damage_section(f.e, wall, section, 3, "test", "FORCE")
    assert effect_cover.hit_points_left(wall, section) == hp
    effect_cover.damage_section(f.e, wall, section, 4, "test", "FORCE")
    assert effect_cover.hit_points_left(wall, section) == hp - 4


def test_line_push_moves_the_target():
    """The push and pull readings share one line and differ only in movement."""
    f = fight("calligraphy_cultivator.feature.great_character")
    press(f, "Great Character: Great Character of River (push)", " at 4,6")
    assert hurt(f) == 8 and actor(f, FOE).position.x == 7


def test_summon_arrives_with_its_printed_bodies():
    """A summon button with no source row spends Qi and puts nothing on the map."""
    f = fight("soul_bound_artifact_cultivator.feature.split_soul_treasury")
    press(f, "Split Soul Treasury")
    called = [a for i, a in f.e.state.actors.items() if "soul_satellite" in i and a.active]
    assert len(called) == 3 and {a.maximum_hp for a in called} == {36}


def test_revival_is_offered_only_for_the_dead():
    """Raising the living, or not raising the dead, both show at the table."""
    f = fight("meridian_physician.feature.heaven_returning_nine_needles")
    label = "Heaven-Returning Nine Needles: Call Back the Recently Dead"
    assert not buttons(f, label)
    full = actor(f, ALLY).maximum_hp
    actor(f, ALLY).current_hp = 0
    life_state.die(f.e, actor(f, ALLY), "test", FOE)
    press(f, label, target=ALLY)
    assert actor(f, ALLY).current_hp == full // 4 and actor(f, ALLY).maximum_hp < full


def test_attack_with_dice_and_its_rider():
    """The attack, its dice and what the save imposes are one printed package."""
    f = fight("star_piercing_greatbow_cultivator.feature.star_piercing_catastrophe")
    press(f, "Star-Piercing Catastrophe: Kill the Star", target=FOE)
    assert hurt(f) == 26 and has(f, FOE, "star_bound") and has(f, FOE, "reaction_denied")


def test_ending_an_effect_pays_its_pool_only_on_success():
    """The charge is the reward for ending something, never for merely trying."""
    for first, charges in ((20, 1), (1, 0)):
        f = fight("cremation_cinder_heart.feature.burn_the_scripture")
        f._give(FOE, {"type": "ac_bonus", "bonus": 2, "applies_to": "target", "duration": "one_minute"})
        buffs = actor(f, FOE).modifiers
        for key, buff in list(buffs.items()):  # the foe's own buff, not one I put there
            buffs[key] = buff.model_copy(update={"source_actor_id": FOE, "value": 2})
        press(f, "Burn the Scripture", target=FOE, dice=(1, first, 1, 1, 1))
        assert actor(f, ME).resources.get("resource:named.ash_charge", 0) == charges


def test_chosen_stances_replace_each_other():
    """The first picked mantle is worn from the start; the others are offered, and two never stack."""
    ability = Q + "samsara_wheel_cultivator.feature.echoes_of_former_lives"
    f = fight("samsara_wheel_cultivator.feature.echoes_of_former_lives", picks={ability: "warrior+saint+wanderer"})
    offered = sorted({c.display_name for c in buttons(f, "Echoes of Former Lives: ")})
    assert len(offered) == 2
    for name in offered:
        actor(f, ME).bonus_action_available = actor(f, ME).action_available = True
        press(f, name)
    assert len([c for c in actor(f, ME).conditions.values() if ".mantle_" in c.condition_id]) == 1


def test_pool_buttons_start_full_and_heal():
    """Field Pills are spent from a pool the character must actually have."""
    ability = Q + "alchemical_cultivator.feature.pill_master"
    f = fight("alchemical_cultivator.feature.pill_master", picks={ability: "mending+iron+clear"})
    pool = actor(f, ME).resources["resource:named.field_pill"]
    actor(f, ALLY).current_hp = 5
    press(f, "Pill Master: Mending", target=ALLY)
    assert pool == 4 and actor(f, ALLY).current_hp > 5 and actor(f, ME).resources["resource:named.field_pill"] == 3


def test_passage_lands_only_beside_its_second_anchor():
    """With the anchor rule unread, a passage teleported anywhere on the map."""
    f = fight("lantern_keeper.feature.lantern_passage", "lantern_keeper.feature.light_the_way")
    press(f, "Light the Way", " at 3,7")
    assert not buttons(f, "Lantern Passage")
    actor(f, ME).action_available = True
    press(f, "Light the Way", " at 8,3")
    ends = {(c.destination.x, c.destination.y) for c in buttons(f, "Lantern Passage")}
    assert ends == {(x, y) for x in (7, 8, 9) for y in (2, 3, 4)}


# Why: "within 30 feet of a lantern" was read as "of a marked partner", so the reaction was never offered.
def test_a_soul_is_held_only_beside_a_lantern():
    held = []
    for square in (" at 3,7", " at 8,3"):
        f = fight("lantern_keeper.feature.hold_the_departing_soul", "lantern_keeper.feature.light_the_way")
        actor(f, ALLY).position = actor(f, ALLY).position.model_copy(update={"x": 13, "y": 3})
        press(f, "Light the Way", square)
        actor(f, ALLY).current_hp = 5
        f.foe_hits(damage=24, who=ALLY, reach=80)
        held.append(has(f, ALLY, "soul_anchored"))
    assert held == [False, True]
