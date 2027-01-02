"""Spirit Companions and Beastmastery: the extra bonded spirits, Spirit Body, Deep Hosting, Overrun."""
from combat import creature_passage, summons
from combat.factory_compiler import compile_character
from tests.foundation_fight import FOE, ME, Fight, ready, script
from tests.test_summons import OWNER, _engine, _sheet

SPIRIT = "tianxia.talent.spirit_companions."
COVENANT = SPIRIT + "covenant_spirit"
FORM = SPIRIT + "combat_manifestations_weapon_spirits_oaths#combat_manifestations"
DEEP = SPIRIT + "deep_hosting_spirit_domains_multiple_bonds#"
NINEFOLD = SPIRIT + "avatar_hosting_court_between_breaths#ninefold_spirit_court"


def test_bonded_spirit_rows():
    groups = ("bonded_spirit", "second_bonded_spirit", "third_bonded_spirit")
    # _engine builds a CL 10 sheet: a bonded spirit has 10 + 9 x CL HP; Spirit Body adds 2 x CL to the first one only
    for talents, expected in (([], [100]), ([DEEP + "spirit_body"], [120]),
                              ([DEEP + "second_major_bond", DEEP + "spirit_body"], [120, 100]),
                              ([DEEP + "second_major_bond", NINEFOLD], [100, 100, 100]),
                              ([NINEFOLD], [100])):
        engine = _engine([COVENANT, FORM, *talents])
        found = [c.maximum_hp for group in groups for c in summons.owned_by(engine, OWNER, group)]
        assert found == expected, talents


def test_a_bond_evolves_with_the_realm():
    """Armor Class, Hit Points, blows in one command, dice and bonus of a blow, and whether it waits for a command."""
    for cl, pb, expected in ((1, 2, (16, 19, 1, 1, 3, "bonus_action")), (5, 3, (19, 55, 1, 2, 4, "bonus_action")),
                             (10, 4, (20, 100, 2, 3, 5, "bonus_action")), (15, 5, (21, 160, 2, 4, 5, "free")),
                             (20, 6, (25, 290, 2, 4, 5, "free"))):
        bond = compile_character(_sheet([COVENANT, FORM], pb=pb, cl=cl), actor_id=OWNER)["summons"][0]
        blow = bond["action_catalog"][0]["parameters"]["typed"]
        damage = blow["weapon"]["damage"]
        assert (bond["actor_template"]["armor_class"], bond["actor_template"]["maximum_hp"], blow["effects"][0]["count"],
                damage["count"], damage["modifier"], bond["summon"]["command"]) == expected, cl


def test_a_bonded_spirit_defends_a_fallen_owner_by_itself():
    """Without a command it only moves and Dodges; while its owner is Incapacitated it fights on uncommanded."""
    from tests.test_powers_path_spirit import condition, save
    for down in (False, True):
        f = Fight([COVENANT, FORM], cl=10)
        spirit, = summons.owned_by(f.e, ME, "bonded_spirit")
        if down:
            save(f, ME, "str", 15, 1, on_fail=[condition("stunned")])
        summons.on_turn_start(f.e, spirit)
        assert spirit.summon["commanded"] is down


def test_deep_hosting_pick_lasts_and_is_one_pick():
    for label, ac, rider in (("+2 AC", 2, False), ("+2d6", 0, True)):
        f = Fight([DEEP + "deep_hosting"], cl=10)
        f.me_uses("Deep Hosting: House the Spirit: " + label)
        assert not any("House the Spirit" in c.display_name for c in f.e.legal_candidates()), label
        f.foe_hits()
        attack = [e for e in f.e.events if e.event_type == "ATTACK_ROLLED"][-1]
        assert attack.payload["target_ac"] == f.me.armor_class + ac, label
        dealt = []
        for _ in range(2):  # both hits on the same turn: the extra dice come once
            before = f.foe.current_hp
            f.me_hits()
            dealt.append(before - f.foe.current_hp)
        assert (dealt[0] - dealt[1] >= 2) is rider and (rider or dealt[0] == dealt[1]), (label, dealt)


def test_overrun_passes_only_the_beaten_creature():
    name = "Overrun (Bonus Action)"
    # (my width, its width, d20s in order, passes, d20s rolled): the larger side has Advantage, the smaller Disadvantage
    for mine, theirs, dice, passes, rolled in ((1, 1, (2, 19), True, 2), (1, 1, (19, 2), False, 2),
                                               (1, 2, (10, 10, 10), None, 3), (2, 1, (10, 10, 10), None, 3)):
        f = Fight(["BEASTMASTERY_BASE_OVERRUN"], cl=10)
        for who, width in ((ME, mine), (FOE, theirs)):
            f.e.actor_footprints[who] = f.e._footprint(who).model_copy(update={"width_cells": width})
        script(f.e, dice)
        used, roll = [], f.e.roller._die

        def die(sides, roll=roll, used=used):
            used.append(sides)
            return roll(sides)

        f.e.roller._die = die
        f.e.state.current_actor_id = ME
        ready(f.e)
        legal = {c.display_name: c for c in f.e.legal_candidates()}
        f.me_uses(name if name in legal else "Overrun (Bonus Action)", FOE)
        assert used.count(20) == rolled, (mine, theirs)
        assert not f.me.bonus_action_available and f.me.action_available
        if passes is not None:
            assert (creature_passage.through(f.e, f.me, f.foe) == "difficult") is passes, dice
