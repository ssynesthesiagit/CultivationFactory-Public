"""Immortal Arts (Bible 07 "Immortal Arts and the Great Path"): what a design costs, and what it does once it is an ability of its owner."""
from combat import immortal
from tests.foundation_fight import FOE, ME, Fight
from tests.h1_support import mechanics, script

WHO = {"cl": 15, "pb": 5, "mod": 5, "pool": 60}
IGNITE = "FIRE_BASE_IGNITE@Push Target"  # one choice of a "Choose one" ability


def art(source, dao, factors, burdens=()):
    return {"name": "The Art", "idea": "One idea.", "job": "finish", "picture": "", "source": source, "dao": dao, "factors": list(factors), "burdens": list(burdens)}


def types(fight, start):
    return [event.event_type for event in fight.e.events[start:]]


def test_an_art_is_priced_as_printed():
    have, plain = mechanics(), IGNITE.partition("@")[0]
    source = immortal.source_of(IGNITE, have)
    longer = {plain: {**have[plain], "options": have[plain]["options"][::-1]}}  # its owner has learned another choice since: the Art stays with its own
    assert immortal.source_of(IGNITE, longer) == source == immortal.source_of(plain, have) != immortal.source_of(plain, longer)
    price = immortal.price(art(IGNITE, "DESTRUCTION", ["destructive_damage", "many_targets"]), source, WHO)
    # Destruction 2, Destructive Damage 2, Many Targets 3: complexity 7 against the threshold of 3 at level 15, two factors
    assert (price["complexity"], price["threshold"], price["pressure"], price["escalation"], price["dc"]) == (7, 3, 8, 3, 10 + 7 + 2 + 3 + 8)
    assert (price["days"], price["gold"]) == (5 * 7, 25 * 7 * 7)
    # a third piece asks for more than a natural 20 gives
    assert immortal.why_not(art(IGNITE, "BINDING", ["restrained", "speed_reduction"]), source, WHO)


def test_every_piece_offered_can_be_built():
    """A factor that says it does something has words the constructor knows, on a blow, a help or an answer to an attack."""
    have = mechanics()
    rich = {"cl": 20, "pb": 6, "mod": 40, "pool": 200}  # nothing is too dear for this one: only what fits what is asked

    def built(dao, part):
        under = (part["does"].get("after") or [])[:1] or ["aspect_installation"] * ("installed" in (part["does"].get("needs") or []))
        return any(immortal.mechanic_for(art(key, dao["id"], [*under, part["id"]]), have, rich, "art")
                   for key in (IGNITE, "tianxia.talent.water.living_current_water_pressure#water_whip", "tianxia.talent.blood.blood_mending"))

    lost = [(dao["id"], part["id"]) for dao in immortal.divinities().values() for part in dao["factors"].values() if part.get("does") and not built(dao, part)]
    assert lost == []

    def goes(dao, part, burden):
        under = [key for key in (part["does"].get("after") or [])[:1] if key != part["id"]]
        taken = [burden["id"], *["witness_required"] * ("on_broken" in burden["does"])]  # what a broken witness costs asks for the witness
        return any(immortal.mechanic_for(art(key, dao["id"], [*under, part["id"]], taken), have, rich, "art")
                   for key in (IGNITE, "tianxia.talent.water.living_current_water_pressure#water_whip", "tianxia.talent.blood.blood_mending"))

    lonely = [(dao["id"], burden["id"]) for dao in immortal.divinities().values() for burden in dao["burdens"].values() if burden.get("does")
              and not any(goes(dao, part, burden) for part in dao["factors"].values() if part.get("does"))]
    assert lonely == []  # every drawback that says it does something goes with one of its Divinity's own pieces
    wall = immortal.mechanic_for(art("tianxia.talent.blood.blood_mending", "CREATION", ["barrier_creation"]), have, rich, "art")
    assert not any(row.get("applies_to") == "target" for row in wall["effects"])  # its healing goes to a friend, not to whoever stands where the wall rises


def test_an_art_is_an_ability_of_its_own_in_a_fight():
    fight = Fight([IGNITE.partition("@")[0]], cl=15, score=20, qi=30, arts=[art(IGNITE, "BINDING", ["restrained"], ["visible_chains"])])
    start = len(fight.e.events)
    script(fight.e, [19, 19, *[1] * 12])
    fight.me_uses("The Art", FOE)
    happened = types(fight, start)
    assert happened.count("ATTACK_ROLLED") == 1  # the choice it was built on, and nothing else the ability offers
    assert any(event.payload.get("condition_id") == "condition:typed.restrained" for event in fight.e.events[start:])
    button = next(action for action in fight.e.action_catalog.values() if action.display_name == "The Art")
    assert "One idea." in button.parameters["typed"]["text"]
    seen = Fight([IGNITE.partition("@")[0]], cl=20, score=30, qi=30, arts=[art(IGNITE, "REVELATION", ["exposure_mark"])])
    script(seen.e, [19, 19, *[1] * 12])
    seen.me_uses("The Art", FOE)
    mark = next(c for c in seen.foe.conditions.values() if c.data.get("label") == "Exposure Mark")
    assert (mark.data["roll"], mark.data["amount"], mark.data["scope"]["by"]) == ("attacked", "-1d6", "ally")


def test_a_wounded_soul_saves_worse():
    fight = Fight([IGNITE.partition("@")[0]], cl=20, score=40, qi=30, arts=[art(IGNITE, "SOUL", ["soul_strike", "soul_wound"], ["shared_wound", "soul_backlash"])])
    script(fight.e, [19, 19, *[1] * 12, 10])
    fight.me_uses("The Art", FOE)
    before = len(fight.e.events)
    fight._give(FOE, {"type": "save", "ability": "wis", "dc": 15, "applies_to": "target", "on_fail": [], "on_success": []})
    saved = next(event for event in fight.e.events[before:] if event.event_type == "SAVE_ROLLED")
    assert saved.payload["dc"] == 15 + 4  # its bonus counts against the DC: less by the Proficiency Bonus of this fighter


def test_an_art_that_answers_is_a_reaction():
    fight = Fight([IGNITE.partition("@")[0]], cl=15, score=20, qi=30, arts=[art(IGNITE, "REFLECTION", ["mirror_defense"], ["shattering_medium"])])
    assert [row["name"] for row in fight.e.typed_reaction_rows[ME]] == ["The Art", "Opportunity Attack"]


def test_an_art_goes_with_the_ability_it_is_built_on():
    who, mine = {**WHO}, art(IGNITE, "BINDING", ["restrained"], ["visible_chains"])
    have = mechanics()
    assert immortal.arts({"immortal_arts": [mine]}, have, who, ["FIRE_BASE_IGNITE"])
    assert not immortal.arts({"immortal_arts": [mine]}, have, who, [])


def test_two_common_daos_keep_their_own_dice_in_one_blow():
    design = {**art(IGNITE, "DESTRUCTION", ["destructive_damage", "durable_form"]), "second_dao": "TRANSFORMATION"}
    source = immortal.source_of(IGNITE, mechanics())
    assert immortal.why_not(design, source, {**WHO, "cl": 20})
    assert immortal.why_not({**design, "second_dao": "TIME"}, source, {**WHO, "cl": 40})
    fight = Fight(["FIRE_BASE_IGNITE"], cl=21, score=26, qi=30, arts=[design])
    start = len(fight.e.events)
    script(fight.e, [19, 19, *[1] * 50])
    fight.me_uses("The Art", FOE)
    assert types(fight, start).count("ATTACK_ROLLED") == 1
    assert fight.pool("qi") == 22 and fight.me.temporary_hp == 4
    assert [e.payload["hp_damage"] for e in fight.e.events[start:] if e.event_type == "DAMAGE_COMMITTED"] == [34, 4]
    text = next(a.parameters["typed"]["text"] for a in fight.e.action_catalog.values() if a.display_name == "The Art")
    assert "4d8" in text and "4d10" in text  # Destruction's own die, and the d10 of Ignite that Transformation borrows


def test_two_daos_and_two_abilities_pay_the_printed_sums():
    have = mechanics()
    design = {**art(IGNITE, "DESTRUCTION", ["destructive_damage", "durable_form"]), "second_dao": "TRANSFORMATION"}
    price = immortal.price(design, immortal.source_for(design, have), {**WHO, "cl": 21})
    assert (price["complexity"], price["cp"], price["dc"]) == (2 + 2 - 1 + 4, 2 + 2 + 4, 10 + 7 + 1 + 2 + 3)
    design = {**art(IGNITE, "RESTORATION", ["hp_restoration"]), "second_source": "tianxia.talent.water.living_current_water_pressure#water_whip"}
    price = immortal.price(design, immortal.source_for(design, have), WHO)
    assert (price["complexity"], price["cp"], price["bridges"], price["dc"]) == (2 + 2 + 1, 1 + 2 + 2, 0, 10 + 5 + 2 + 1 + 1 + 4)
    assert immortal.source_for({**design, "second_source": "FIRE_BASE_IGNITE@Bonus vs Kindled"}, have) is None
    paired = {**design, "source": design["second_source"], "second_source": "TAL_BRUTE_MOUNTAIN_MOVING_PALM"}
    cp, focus = immortal.mechanic_for(paired, have, WHO, "art")["cost"][0]
    assert cp["amount"] == 5 and (focus["resource"], focus["amount"]) == ("martial_focus", 1)
    guarded = immortal.source_for({**design, "second_source": "tianxia.talent.retribution.stand_in_my_guard"}, have)["effects"]
    assert [row["type"] for row in guarded] == ["attack", "remove_condition", "extra_targets"]  # what is for friends is not done to the foe
    # what the second ability asks, the Art asks: Concentration, a rest, a state
    made = lambda key: immortal.mechanic_for({**art(IGNITE, "DESTRUCTION", ["destructive_damage"]), "second_source": key}, have, {**WHO, "cl": 21}, "art")
    assert made("tianxia.subpath.qi.cultivator_of_seals.feature.chains_of_qi")["duration"]["concentration"]
    assert made("TAL_BRUTE_MOUNTAIN_MOVING_PALM")["use_limit"] == "once_per_long_rest"
    assert made("FORMATIONS_BASE_KILLING_LINE")["activation"]["requires_state"] == "killing_line"


def test_restricted_mandate_falls_only_for_a_leading_or_major_source_from_26():
    from creation.immortal import Workshop
    from tests.h1_support import sheet
    from tests.test_mythic_realms import _talents

    design = art(IGNITE, "HEAVEN", ["sanction"])

    def mandate(cl, fire):
        workshop = Workshop(sheet([*_talents("water", 6), "FIRE_BASE_IGNITE", *_talents("fire", 6)[:fire - 1]], cl=cl))
        return immortal.price(design, workshop.source(design), workshop.who)["complexity"]

    assert (mandate(25, 2), mandate(26, 1), mandate(26, 2), mandate(26, 7)) == (9, 9, 8, 8)


def test_an_art_older_than_its_abilitys_choices_opens_on_that_ability():
    """Otherwise a look at it on the bench raised another ability instead."""
    from creation.immortal import Workshop
    from tests.h1_support import sheet
    from tests.test_mythic_realms import _talents

    workshop = Workshop(sheet([*_talents("water", 6), "FIRE_BASE_IGNITE"], cl=20))
    old = art("FIRE_BASE_IGNITE", "BINDING", ["restrained"])
    kept = workshop.fitted(old)
    assert kept["factors"] == ["restrained"] and workshop.source(kept)["name"] == workshop.source(old)["name"]


def test_a_group_counts_the_first_target_and_keeps_the_source_roll():
    design = art(IGNITE, "BINDING", ["group_binding", "one_more_target"], ["touch_required"])
    made = immortal.mechanic_for(design, mechanics(), {**WHO, "cl": 21}, "art")
    attack, others = made["effects"]
    assert others["count"] == WHO["pb"] and others["range_ft"] == 5
    assert others["exclude_first"] and others["effects"] == [attack]
    design = art(IGNITE, "BINDING", ["restrained", "speed_reduction"])
    hit = immortal.mechanic_for(design, mechanics(), {**WHO, "cl": 21, "mod": 20}, "art")["effects"][0]["on_hit"]
    assert [row["ability"] for row in hit if row["type"] == "save"] == ["str_or_dex"]


def test_joined_art_uses_the_slower_action_and_counts_distinct_aspects():
    for first, second, aspects in [('BLACKSMITH_BASE_EXPOSE_THE_FLAW', IGNITE, 2), (IGNITE, 'FIRE_TAL_BURN_THROUGH', 1)]:
        design = {**art(first, 'DESTRUCTION', ['destructive_damage']), 'second_source': second}
        f = Fight([first.partition('@')[0], second.partition('@')[0]], cl=30, score=34, qi=30, arts=[design])
        button = next(a for a in f.e.action_catalog.values() if a.display_name == 'The Art')
        assert button.economy.value == 'ACTION'
        source = immortal.source_for(design, mechanics())
        price = immortal.price(design, source, dict(cl=30, pb=8, mod=12))
        assert price['complexity'] == immortal.mandate(immortal.pieces(design)[0], source, dict(cl=30)) + 2 + price['bridges'] + aspects - 1


def test_concentration_of_a_second_ability_does_not_extend_ignites_burn():
    second = 'ASH_TAL_ASHEN_BURIAL'
    art_design = {**art(IGNITE, 'DESTRUCTION', ['destructive_damage']), 'second_source': second}
    forged = {'technique_id': 'forged:ash', 'name': 'Ash Strike', 'base_form': {'form_id': 'strike'},
              'primary_aspect_effect': {'talent_id': 'FIRE_BASE_IGNITE', 'talent_name': 'Ignite'},
              'secondary_aspect_effects': [{'talent_id': second, 'talent_name': 'Ashen Burial'}],
              'augments': [], 'drawbacks': [], 'action_type': 'action'}
    for name, options in [('The Art', {'arts': [art_design]}), ('Ash Strike', {'forged': [forged]})]:
        f = Fight(['FIRE_BASE_IGNITE', second], cl=30, score=34, qi=30, **options)
        script(f.e, [19, 19, *[1] * 90])
        f.me_uses(name, FOE)
        lasts = {c.condition_id: c.expires_on for c in f.foe.conditions.values()}
        assert lasts['condition:typed.burning'] not in (None, 'CONCENTRATION_END')
        assert lasts['condition:typed.restrained'] == 'CONCENTRATION_END'
