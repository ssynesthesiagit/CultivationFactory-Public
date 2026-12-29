"""Aspect buttons that used to spend the turn and do nothing now do their printed thing. One test per shape."""
from combat import armour, carry, needle, zones
from combat.attack_reach import maximum
from combat.factory_compiler import _groups
from tests.foundation_fight import *
from tests.h1_support import ready, script, use

T = "tianxia.talent."
QI = "resource:core.qi"
BOND = "TAL_QIWEAVING_QI_BOND"


def offered(f, *starts, who=ME):
    f.e.state.current_actor_id = who
    if who == ME:
        ready(f.e)
    else:
        f.e.state.actors[who].action_available = True
    return [c for c in f.e.legal_candidates() if c.display_name.startswith(starts)]


def press(f, name, target=None, *dice, who=ME):
    offered(f, name, who=who)
    script(f.e, dice)
    n = len(f.e.events)
    use(f.e, name, target, actor_id=who)
    return f.e.events[n:]


def hurt(events, who):
    return [e.payload["hp_damage"] for e in events if e.event_type == "DAMAGE_COMMITTED" and who in e.target_ids]


def modes(events):
    return [e.payload.get("mode") for e in events if e.event_type == "ATTACK_ROLLED"]


def place(actor, x, y):
    actor.position = actor.position.model_copy(update={"x": x, "y": y})


def test_current_moves_between_pools():
    """A bonded creature's points move by the printed amount, and a held point lasts as long as printed."""
    f = Fight([T + "qiweaving.feed_current_action_or_bonus_action", BOND], qi=12, cl=11)
    f.ally.resources[QI], f.ally.resource_maximums[QI] = 3, 20
    press(f, "Qi Bond", ALLY)
    before = f.me.resources[QI]
    press(f, "Feed Current: Feed", ALLY)
    assert (f.ally.resources[QI], before - f.me.resources[QI]) == (7, 4)


def test_printed_buffs():
    """A buff button leaves its printed benefit on the creature, not just a log line."""
    pills = T + "alchemy.antidote_pill_calming_heart_pill_common_bonus_action#"
    for ids, button, target in [([pills + "antidote_pill"], "Antidote", ME), ([pills + "calming_heart_pill"], "Calming", ME), (["LIFE_BASE_READ_THE_PULSE"], "Read the Pulse", ALLY)]:
        f = Fight(ids, qi=12, cl=10)
        name = next(c.display_name for c in offered(f, "") if button in c.display_name)
        worn = f.e.state.actors[target]
        had = len(worn.conditions) + len(worn.modifiers)
        press(f, name, target)
        assert len(worn.conditions) + len(worn.modifiers) > had, button


def test_swap_price_follows_level():
    """The bonus-action swap exists only from the printed level."""
    swap = T + "space.short_swap_action_30_ft_1_cp_bonus_action_for_2_cp_at_cl_10"
    for cl, bonus in [(9, False), (10, True)]:
        f = Fight([swap], qi=12, cl=cl)
        assert bool(offered(f, "Short Swap: Swap as a Bonus Action")) == bonus, cl


def test_save_techniques_hit_each_foe_once():
    """A volley rolls its save and damage once on each creature, the first one included."""
    f = Fight([T + "sand.glass_burial_mirage_arts#sand_needle_volley"], qi=12, cl=10)
    press(f, "Gather Sand: Action, conjured at 5,6")  # the volley rises from my sand
    name = next(c.display_name for c in offered(f, "Sand Needle"))
    events = press(f, name, FOE, 2, 3, 3, 3, 3, 3, 3)
    assert len(hurt(events, FOE)) == 1


def test_ending_needs_something_to_end():
    """An unweaving button is not offered when there is nothing to take apart."""
    f = Fight(["TAL_QIWEAVING_UNWEAVE_PATTERN"], qi=12, cl=10)
    assert not [c for c in offered(f, "Unweave Pattern") if FOE in c.target_ids]


def test_summons_arrive():
    """A summoning button puts its creatures on the field."""
    for ids, button, count in [([T + "ink.painted_beast_ink_doppelganger_scripture_wall#ink_doppelganger"], "Ink Doppelganger", 1),
                               ([T + "music.core_concertos_heart_sound_palace#choir_of_the_split_spirit"], "Choir", 2)]:
        f = Fight(ids, qi=12, cl=10)
        events = press(f, offered(f, button)[0].display_name)
        assert [e.event_type for e in events].count("SUMMON_APPEARED") == count, button


def test_read_the_sign_adds_damage_to_that_kind(monkeypatch):
    """The read pays out on later hits against the printed creature kinds only."""
    monkeypatch.setattr(needle, "ask", lambda *a, **k: ["done"] if "done" in a[5] else ["1"])
    for kinds, extra in [(("beast",), True), ((), False)]:
        f = Fight(["HARVESTING_GATHERING_BASE_READ_THE_SIGN"], qi=8, cl=3)
        f.foe.creature_types = kinds
        press(f, offered(f, "Read the Sign")[-1].display_name, FOE, 19)
        events = press(f, "Unarmed Strike", FOE, 19, 3, 3, 3)
        assert (len(hurt(events, FOE)) == 2) == extra, kinds


def test_ghost_ward_binds_only_spirits():
    """The talisman gives Disadvantage and burns the attacker only when the attacker is the warded-against kind."""
    ward = T + "talismans.advanced_crafting_battle_stroke_uncommon_formulae#ghost_warding_talisman"
    for kinds, mode, burns in [(("undead",), "DISADVANTAGE", True), (("humanoid",), "NORMAL", False)]:
        f = Fight([ward], qi=8, cl=6)
        f.foe.creature_types = kinds
        press(f, offered(f, "Ghost")[0].display_name, ALLY)
        place(f.ally, f.foe.position.x + 1, f.foe.position.y)
        hp = f.foe.current_hp
        events = press(f, "Unarmed Strike", ALLY, 19, 19, 3, 3, 3, 3, who=FOE)
        assert modes(events) == [mode] and (f.foe.current_hp < hp) == burns, kinds


def test_reach_grows_only_as_printed():
    """Longer reach applies to the printed attacks: spear Opportunity Attacks, or melee for the rest of the turn."""
    f = Fight([T + "spear.rooted_spear_stance_bonus_action"], qi=8, cl=6)
    press(f, "Rooted Spear Stance")
    spear = next(a for a in f.e.action_catalog.values() if a.display_name == "Unarmed Strike")
    held = spear.model_copy(update={"parameters": {"typed": {"source": next(iter(_groups()["spear"])), "weapon": {"properties": []}, "proficient": True}}})
    assert maximum(f.e, f.me, held, base=10, opportunity=True) == 15
    assert maximum(f.e, f.me, held, base=10) == maximum(f.e, f.me, spear, base=10, opportunity=True) == 10
    for cl, gap in [(3, 3), (11, 4)]:
        f = Fight([T + "space.folded_reach_bonus_action_1_cp"], qi=8, cl=cl)
        place(f.foe, f.me.position.x + gap, f.me.position.y)
        assert not [c for c in offered(f, "Unarmed Strike") if FOE in c.target_ids]
        press(f, "Folded Reach")
        f.me.action_available = True
        assert [c for c in f.e.legal_candidates() if FOE in c.target_ids and c.display_name.startswith("Unarmed Strike")], cl
        use(f.e, next(c.display_name for c in offered(f, "Unarmed Strike") if FOE in c.target_ids), FOE)
        f.me.action_available = True
        assert [c for c in offered(f, "Unarmed Strike") if FOE in c.target_ids]  # through this turn


def test_shield_and_shot_distances():
    """A floating Shield frees both hands and throws from farther out; a mile shot reaches with Disadvantage."""
    kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.armor.shield", "name": "Shield", "quantity": 1}]}}
    f = Fight([T + "shield.core_shield_mastery#orbiting_shield_disc",
               T + "shield.projected_shield_face_returning_shield_disc#returning_shield_disc"], qi=8, cl=10, kit=kit)
    f.me.resources["resource:core.martial_focus"] = 1
    disc = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and a.display_name == "Returning Shield Disc")
    assert len(carry.free_hands(f.e, f.me)) == 1 and maximum(f.e, f.me, disc, base=90) == 90
    press(f, "Orbiting Shield Disc")
    assert len(carry.free_hands(f.e, f.me)) == 2 and maximum(f.e, f.me, disc, base=90) == 100
    assert armour.wielding_a_shield(f.e, f.me)
    f = Fight([T + "sniper.core_precision_arts#star_scraper_line"], qi=8, cl=12)
    place(f.me, 1, 7)
    place(f.foe, f.e.grid.width - 1, 7)
    press(f, "Grab an improvised weapon")
    assert not offered(f, "Improvised weapon thrown")
    press(f, "Star-Scraper Line")
    assert modes(press(f, "Improvised weapon thrown", FOE, 15, 3)) == ["DISADVANTAGE"]


def test_needle_strikes_every_foe_passed():
    """The rush hits each foe it goes by with Advantage, once per long rest."""
    f = Fight([T + "the_piercing_needle.sovereign_duelist_techniques#needle_through_ten_thousand_guards"], qi=8, cl=15,
              kit={"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.bi_shou"}]}})
    f.me.resources["resource:core.martial_focus"] = 1
    f.ally.team_id = f.foe.team_id
    place(f.me, 1, 7)
    place(f.ally, 4, 8)
    place(f.foe, 6, 6)
    events = press(f, "Needle Through Ten Thousand Guards", FOE, *[15] * 40)
    assert modes(events) == ["ADVANTAGE", "ADVANTAGE"]
    assert not offered(f, "Needle Through")


def test_areas_change_only_when_they_exist():
    """Sand haze and a shifted weather sign need an area of the right kind to work on."""
    f = Fight(["SAND_BASE_GATHER_SAND", T + "sand.dust_veil_bonus_action_0_cp"], qi=8, cl=10)
    assert not offered(f, "Dust Veil")
    press(f, offered(f, "Gather Sand")[0].display_name)
    press(f, "Dust Veil")
    assert [z.trigger_profile["obscured"] for z in zones.typed_zones(f.e)].count("light") == 1
    f = Fight(["WEATHER_BASE_GATHER_WEATHER", T + "weather.foundation_atmospheric_control#sudden_shift"], qi=12, cl=10)
    assert not offered(f, "Sudden Shift")
    press(f, offered(f, "Gather Weather: Rain")[0].display_name)
    assert not offered(f, "Sudden Shift: Rain")
    press(f, "Sudden Shift: Thunder")
    assert [z.trigger_profile["name"] for z in zones.owned(f.e, f.me, "gather weather")] == ["Thunder Weather"]


def test_prices_are_paid_only_as_printed():
    """Unbound Trace hurts its user for doubled dice; a failed Cut the Snare keeps its one use."""
    for cl, owed in [(5, 1), (10, 2)]:
        f = Fight(["TAL_UNMAKING_UNBOUND_TRACE"], qi=8, cl=cl)
        pb = next(a.parameters["typed"]["numbers"]["pb"] for a in f.e.action_catalog.values() if a.display_name == "Unbound Trace")
        events = press(f, "Unbound Trace", FOE, 18, 5, 5, 5, 5, 5, 5)
        assert hurt(events, ME) == [owed * pb], cl
    f = Fight(["insight.cut-the-snare"], qi=8, cl=5)
    f.e._apply_condition(f.me, "condition:typed.restrained", "x", FOE, expires_on="UNTIL_REMOVED", data={"dc": 10})
    press(f, "Cut the Snare: Strength Check", None, 1)
    press(f, "Cut the Snare: Strength Check", None, 20)
    assert not [c for c in f.me.conditions.values() if c.condition_id == "condition:typed.restrained"]
    f.e._apply_condition(f.me, "condition:typed.restrained", "y", FOE, expires_on="UNTIL_REMOVED", data={"dc": 10})
    assert not offered(f, "Cut the Snare: Dexterity Check")


def test_reach_from_two_expressions():
    from combat.attack_reach import _rows

    rule = {"type": "path_passive", "kind": "reach_bonus", "feet": 20}
    ids = ["first::stretch", "second::stretch", "first::stretch+quick"]
    assert _rows({key: {"effects": [rule]} for key in ids}, ids) == [("stretch", rule)]


def test_drag_after_quarry_escapes():
    from combat.granted_movement import reposition
    from combat.typed_executor import Context

    f = Fight([])
    place(f.foe, f.ally.position.x + 4, f.ally.position.y)
    ctx = Context(f.e, f.me, next(iter(f.e.action_catalog.values())), None, {}, [f.ally], target=f.ally)
    ctx.damage_cache["_first_target"] = FOE
    reposition(ctx, {"type": "movement", "applies_to": "target", "distance_ft": 60, "carry_first": True})
    assert not ctx.hop_completed
