"""Conditions, marks and lasting effects do what their print says: one test per rule several abilities share."""

from combat.stealth import can_hide
from combat.typed_reactions import on_event
from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME, script, use

TALENT = "tianxia.talent."
STARS, DREAMS, POISON, YANG = (TALENT + aspect for aspect in ("stars.", "dreams.", "poison.", "yang."))
UNREACHABLE = STARS + "constellation_that_names_the_unreachable"
SKY = STARS + "sovereign_celestial_arts#world_beneath_the_constellations"
MOON = DREAMS + "court_of_the_half_waking_moon_dreams_domain"
SWALLOWS = DREAMS + "dream_that_swallows_the_waking_world"
KILLS = POISON + "poison_that_kills_the_dao"
SUN = YANG + "sovereign_completion_arts#no_seal_holds_the_sun"
DARKNESS = "DARK_BASE_SHADOW_BOLT"
DOSE = "POISON_BASE_DELIVER_THE_DOSE"
NOON = YANG + "core_noon_supremacy#noon_reveals_the_hidden_work"
MOTIONS = YANG + "sovereign_completion_arts#ten_thousand_motions_become_noon"
CANDLES = TALENT + "wax.court_of_ten_thousand_candles_wax_domain"
DAO_DISEASE = TALENT + "disease.disease_that_infects_the_dao_asymmetrical_dao_attrition_curse"
WORD = TALENT + "fate.words_action_30_ft_unique#open_close_word"
MELODY = TALENT + "music.captivating_melody_action_30_ft_conc_1_min_1_cp"
DRAG = TALENT + "sand.sand_drag_action_60_ft_0_cp"
DUNE = TALENT + "sand.core_dune_glass_arts#devouring_dune_mouth"
QI = "resource:core.qi"


def fight(*ids):
    f = Fight(list(ids), cl=18, qi=1)
    f.me.resource_maximums[QI] = 40
    f.me.resources[QI] = 40
    return f


def cast(f, name, *dice, target=FOE, at=None):
    """Press a button with these dice next; ``at``: an area, centred on the nearest offered square."""
    if at:
        squares = [c.display_name for c in f.e.legal_candidates() if c.display_name.startswith(name + " at ")]
        name, target = min(squares, key=lambda s: sum(abs(int(a) - b) for a, b in zip(s.rsplit(" at ", 1)[1].split(","), at))), None
    f.me.action_available = True
    script(f.e, list(dice))
    use(f.e, name, target)


def turn_of(f, who, *dice):
    """Turns end until this creature's begins; the dice are for what its start brings."""
    while f.e.state.current_actor_id != who:
        script(f.e, list(dice))
        use(f.e, "End turn", None, actor_id=f.e.state.current_actor_id)


def bears(creature, name):
    return next((c for c in creature.conditions.values() if c.condition_id.split("typed.")[-1].split(".actor:")[0] == name), None)


def give(f, creature, name, source=FOE):
    f.e._apply_condition(creature, "condition:typed." + name, "test", source, expires_on="END_OF_SCENE")


def last(f, kind):
    return next(e.payload for e in reversed(f.e.events) if e.event_type == kind)


def lost(f, name, *dice, **where):
    before = f.foe.current_hp
    cast(f, name, *dice, **where)
    return before - f.foe.current_hp


def test_a_named_creature_cannot_turn_invisible_or_hide():
    """"Cannot turn Invisible, cannot Hide": the held condition refuses both, and only for its bearer."""
    for named in (False, True):
        f = fight(UNREACHABLE)
        give(f, f.me, "blinded")
        give(f, f.ally, "blinded")
        assert can_hide(f.e, f.foe)
        if named:
            f.me.conditions.clear()
            cast(f, "Constellation That Names the Unreachable: Against a creature", 1)
            give(f, f.me, "blinded")
        f._give(FOE, {"type": "condition", "condition": "invisible", "applies_to": "target", "duration": "one_minute"})
        assert bool(bears(f.foe, "invisible")) is not named and can_hide(f.e, f.foe) is not named


def test_immunity_counts_as_resistance():
    """"Treats Immunity as Resistance" halves what Immunity would stop; Resistance itself is ignored; other damage still finds Immunity."""
    for defense, dealt in ((None, 30), ("resistance", 30), ("immunity", 15)):
        f = fight(KILLS, DOSE)
        give(f, f.foe, "mark.dose_mark." + ME, ME)
        if defense:
            f._give(FOE, {"type": defense, "damage_types": ["poison", "necrotic"], "applies_to": "target", "duration": "one_minute"})
        assert lost(f, "Poison That Kills the Dao", 1, *[2] * 15) == dealt, defense
    f = fight(DOSE)
    f._give(FOE, {"type": "immunity", "damage_types": ["poison", "acid"], "applies_to": "target", "duration": "one_minute"})
    assert lost(f, "Deliver the Dose", 15, 15, 2, 2, 2, 2, 20) == 0


def test_no_advantage_against_whoever_caused_it():
    """"Cannot benefit from Advantage on attacks against you": against the caster only."""
    for victim, mode in ((ME, "NORMAL"), (ALLY, "ADVANTAGE")):
        f = fight(MOON)
        cast(f, "Court of the Half-Waking Moon", target=None)
        turn_of(f, FOE, 1)
        give(f, f.e.state.actors[victim], "prone")
        script(f.e, [15, 15])
        f.foe.action_available = True
        use(f.e, "Unarmed Strike", victim, actor_id=FOE)
        assert last(f, "ATTACK_ROLLED")["mode"] == mode, victim


def test_noon_marks_whoever_hides_or_darkens_and_its_yang_saves_are_worse():
    """Turning Invisible or casting darkness in the light is an event about its doer; the Disadvantage is only against the source's Yang."""
    f = fight(NOON, WORD, SUN, DARKNESS)
    dark = next(a.source_definition_id for a in f.e.action_catalog.values() if DARKNESS in a.source_definition_id)
    dims = {"kind": "technique_free", "actor": f.foe, "subject": f.me, "source_id": dark}
    on_event(f.e, dims)
    assert not bears(f.foe, "noon_revealed"), "no light yet"
    cast(f, "Noon Reveals the Hidden Work", target=None)
    on_event(f.e, {**dims, "source_id": "test"})
    assert not bears(f.foe, "noon_revealed"), "an ordinary technique"
    on_event(f.e, dims)
    assert bears(f.foe, "noon_revealed") and bears(f.foe, "mark.overkindled_mark") and not bears(f.me, "noon_revealed")
    for name, mode in (("No Seal Holds the Sun", "DISADVANTAGE"), ("Open-Close Word: Shut its eyes", "NORMAL")):
        cast(f, name, 15, 15, 15, 15)
        assert last(f, "SAVE_ROLLED")["mode"] == mode, name
    f = fight(NOON)
    cast(f, "Noon Reveals the Hidden Work", target=None)
    give(f, f.foe, "invisible")
    assert bears(f.foe, "noon_revealed")


def test_damage_forces_the_repeat_save_with_disadvantage():
    """"Damage forces a repeat Wisdom save with Disadvantage"; the save at the end of the turn is an ordinary one."""
    f = fight(SWALLOWS)
    cast(f, "Dream That Swallows the Waking World", 1)
    script(f.e, [1, 1, 2, 2])
    f._give(FOE, {"type": "damage", "flat": 5, "damage_types": ["fire"], "applies_to": "target"})
    assert last(f, "SAVE_ROLLED")["mode"] == "DISADVANTAGE" and bears(f.foe, "waking_world_dream")


def test_half_damage_has_its_printed_minimum():
    """"Half damage (minimum 4d10)": the larger of the two."""
    for full, least, dealt in ((1, 5, 20), (4, 5, 30)):
        f = fight(SWALLOWS)
        assert lost(f, "Dream That Swallows the Waking World", 20, *[full] * 15, *[least] * 4) == dealt


def test_a_rider_by_how_far_the_save_failed():
    """Poisoned comes free on a failure by 5 or more, for 1 CP on a smaller one, and never on a success."""
    for die, poisoned, spent in ((1, True, 0), (14, True, 1), (20, False, 0)):
        f = fight(DOSE)
        cast(f, "Deliver the Dose", 15, 15, 2, 2, 2, 2, die)
        assert (bool(bears(f.foe, "poisoned")), 40 - f.me.resources[QI]) == (poisoned, spent), die


def test_spending_brings_the_backlash_to_the_poisoned_only():
    """2d10 whenever the poisoned creature spends CP or Stamina, not when it spends something else or somebody else spends."""
    f = fight(KILLS, DOSE)
    give(f, f.foe, "mark.dose_mark." + ME, ME)
    cast(f, "Poison That Kills the Dao", 1)
    for who, spent, dealt in ((f.foe, "resource:core.stamina", 6), (f.foe, QI, 6), (f.foe, "resource:core.martial_focus", 0), (f.ally, QI, 0)):
        before = who.current_hp
        script(f.e, [3, 3])
        on_event(f.e, {"kind": "paid", "actor": who, "subject": who, "source_id": "test", "spent": (spent,), "amounts": {spent: 1}})
        assert before - who.current_hp == dealt, spent


def test_any_of_several_marks_admits_the_target():
    """"Carrying your Dose Mark, Toxin Burden ...": either will do, and none will not."""
    for mark in (None, "dose_mark", "toxin_burden"):
        f = fight(KILLS)
        if mark:
            give(f, f.foe, f"mark.{mark}." + ME, ME)
        offered = any(c.display_name == "Poison That Kills the Dao" for c in f.e.legal_candidates())
        assert offered is bool(mark), mark


def test_a_mark_placed_at_its_maximum():
    """"Gains max Contagion Tokens": the count stops at the Proficiency Bonus."""
    f = fight(DAO_DISEASE)
    cast(f, "Disease That Infects the Dao", 1)
    assert bears(f.foe, "mark.contagion_token").data["count"] == 4


def test_a_mark_stops_at_a_printed_number():
    """Critical Cracks: Marks for every critical hit, and never more than two."""
    f = fight(TALENT + "glass.living_pane_sutra_spell_line_crack#critical_cracks")
    for _ in range(4):
        f.foe_hits(die=20)
    assert bears(f.foe, "mark.faultline_mark").data["count"] == 2


def test_a_domain_marks_whoever_is_inside_from_the_cast_on():
    """Enemies inside bear the mark at once and keep it; what they take waits for the start of their turn, and allies get their own line."""
    for power, name, at, mark, dice, dealt in ((MOON, "Court of the Half-Waking Moon", None, "dream_seed", 9, 18), (SKY, "World Beneath the Constellations", (4, 6), "stellar_mark", 10, 20),
                                               (CANDLES, "Court of Ten Thousand Candles", (4, 6), "impressed", 7, 14)):
        f = fight(power)
        assert lost(f, name, at=at, target=None) == 0 and bears(f.foe, "mark." + mark) and not bears(f.ally, "mark." + mark)
        before = f.foe.current_hp
        turn_of(f, FOE, 1, *[2] * dice)
        assert before - f.foe.current_hp == dealt and bears(f.foe, "mark." + mark), name
    assert f.ally.temporary_hp == 8 and bears(f.foe, "mark.wax_seal")
    assert [(m.value, m.expires_on) for m in f.foe.modifiers.values() if m.target_field == "speed_ft"] == [(-15, f"START_OF_TURN_AT:{FOE}:2")]


def test_an_areas_light_tells_the_hidden_from_the_seen():
    """Allies are Kindled at the start of their turn; an enemy is burned at the start of its own only while it is Hidden, Invisible or obscured."""
    for state, dealt in ((None, 0), ("invisible", 20), ("hidden", 20)):
        f = fight(MOTIONS)
        if state:
            give(f, f.foe, state)
        cast(f, "Ten-Thousand Motions Become Noon", at=(4, 6))
        before = f.foe.current_hp
        turn_of(f, FOE, *[2] * 10)
        assert before - f.foe.current_hp == dealt and bool(bears(f.foe, "mark.overkindled_mark")) is bool(state), state
        assert bears(f.ally, "mark.kindled_mark") and not bears(f.foe, "mark.kindled_mark")


def test_only_the_named_terrain_buries():
    """"Buried if ending in Deep Sand": not on other ground."""
    for deep in (False, True):
        f = fight(DRAG, DUNE, "SAND_BASE_GATHER_SAND")
        if deep:
            cast(f, "Devouring Dune Mouth", 20, 20, at=(5, 6))
        else:
            cast(f, "Gather Sand: Action, conjured", at=(4, 6))
        cast(f, "Sand Drag", 1, 1)
        assert bool(bears(f.foe, "buried")) is deep


def test_a_lasting_effect_ends_when_its_bearer_is_harmed():
    """"Ends if harmed" holds for a plain lasting effect as it does for Charmed."""
    for choice, held in (("Charm", "charmed"), ("Distract", "music_distracted")):
        f = fight(MELODY)
        cast(f, "Captivating Melody: " + choice, 1)
        assert bears(f.foe, held)
        f._give(FOE, {"type": "damage", "flat": 5, "damage_types": ["fire"], "applies_to": "target"})
        assert not bears(f.foe, held), choice
