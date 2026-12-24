"""The shared rules the Qi path features lean on: one test per rule, one row per feature that shows it."""
from combat import mark_limits
from combat.motion import speed_adjustment
from combat.penalty_instances import armor_class
from tests.foundation_fight import *
from tests.h1_support import ready, script

P = "tianxia.subpath.qi."
VESSELS = P + "kiln_cultivator.feature.three_common_vessels"
MANTRAS = P + "mantra_cultivator.feature.three_foundation_mantras"
RELEASE = P + "tribulation_vessel.feature.tribulation_release"
PRACTICE = P + "shugenja.feature.elemental_prayer"
FORM = P + "shugenja.feature.elemental_form"
DANTIAN = P + "venomous_poison_cultivator.feature.living_venom_dantian"
EMBRYO = P + "living_quicksilver_immortal_embryo.feature.divide_the_immortal_embryo"


def buttons(f):
    f.e.state.current_actor_id = ME; ready(f.e)
    return {c.display_name for c in f.e.legal_candidates()}


def kinds(f):
    return {x.payload.get("damage_type") for x in f.e.events if x.event_type == "DAMAGE_COMMITTED"}


def test_a_picked_feature_offers_only_what_the_character_picked():
    """A choice made at character creation filters the feature's buttons and its reactions, not only its options."""
    f = Fight([VESSELS], cl=10, picks={VESSELS: "smoke+cup+cooling"})
    names = buttons(f)
    assert any(n.startswith("Mending Cup") for n in names) and not any(n.startswith("Shard Jar") for n in names)
    cups = [r["damage_types"] for r in f.e.typed_reaction_rows[ME] if r["feature_id"] == VESSELS and r["kind"] == "ally_damaged"]
    assert cups == [["FIRE"]]  # the Cooling Flask, not the Warming one


def test_what_a_state_grants_ends_with_the_state():
    """AC and Speed carried by a named state are there while it lasts; the next mantra ends the first."""
    f = Fight([MANTRAS, PRACTICE, FORM], cl=10, qi=20, picks={PRACTICE: "fire"})
    f.me_uses("Three Foundation Mantras: Mantra of Stability")
    assert armor_class(f.e, f.me) == 1
    f.me_uses("Three Foundation Mantras: Mantra of Flame")
    assert armor_class(f.e, f.me) == 0
    f.me_uses("Elemental Form: Fire")
    assert speed_adjustment(f.e, f.me) == 15
    f.e._remove_condition(f.me, "condition:typed.state.elemental_form", "test")
    assert speed_adjustment(f.e, f.me) == 0


def test_an_only_techniques_rider_skips_plain_weapon_hits():
    """"When you deal damage with a technique": a plain strike does not set it off, a technique does."""
    f = Fight([MANTRAS, RELEASE], cl=18, qi=20)
    f.me_uses("Three Foundation Mantras: Mantra of Flame"); f.me_hits()
    assert "FIRE" not in kinds(f)
    f.me.resources["resource:named.calamity_charge"] = 3
    script(f.e, [1]); f.me_uses("Tribulation Release: Dexterity save")
    assert "FIRE" in kinds(f)


def test_a_threshold_of_marks():
    """"Bearing two or more of your marks": one is not enough."""
    f = Fight([DANTIAN], cl=10)
    seen = []
    for held in (1, 2):
        mark_limits.add(f.e, f.me, f.foe, "Venom Stage", 1, "test")
        f._give(FOE, {"type": "if_marked", "mark": "Venom Stage", "least": 2, "applies_to": "target",
                      "effects": [{"type": "temp_hp", "flat": 5, "applies_to": "target"}]})
        seen.append(f.foe.temporary_hp)
    assert seen == [0, 5]


def test_a_summon_that_wears_its_owners_ac():
    """"Uses your AC": the summoned body is as hard to hit as its owner."""
    f = Fight([EMBRYO], cl=18)
    f.me_uses("Divide the Immortal Embryo")
    body = next(a for i, a in f.e.state.actors.items() if "quicksilver_body" in i)
    assert body.armor_class == f.me.armor_class != 10
