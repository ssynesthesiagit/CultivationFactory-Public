"""Immortal Arts (Bible 07 "Immortal Arts and the Great Path"): what a design costs, and what it does once it is an ability of its owner."""
from combat import condition_text, immortal
from combat.typed_executor import condition_rules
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
    assert "It can't Hide" in [line for rule in condition_rules(seen.foe) for line in condition_text.mechanics(rule)]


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
