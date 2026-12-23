"""Darkness, death, sleep and illusion powers: one test per shared rule, each played in a small fight."""
import pytest

from combat import typed_reactions
from combat.d20_rewrite import pool_id
from combat.lighting import LIGHT, sources
from tests.foundation_fight import ALLY, FOE, ME, Fight
from tests.test_powers_td_sight import act, areas, bears
from tests.test_powers_td_sight import fight as rivals

T = "tianxia.talent."
DARK, DEATH, ILLUSION, DREAMS = "DARK_BASE_DARKNESS", T + "death.", T + "illusion.", T + "dreams."
NIGHT, OUTLIVES = "TAL_DARK_NIGHT_THAT_SWALLOWS_THE_LANTERN", "TAL_SHADOW_SHADOW_THAT_OUTLIVES_THE_BODY"
ECLIPSE, SLOW = T + "dark.eclipse_of_the_black_sun_midnight", T + "dark.creeping_lethargy_disorienting_darkness_darkness"
PASSAGE, FORMATION = DEATH + "bone_bastion_ghost_lantern_deathly_passage_soul_hook", DEATH + "grave_formation_bone_general_corpse_command"
SOLAR = T + "radiance.core_solar_exorcism_arts#solar_radiance_form"


def fight(*ids):
    f = Fight(list(ids), cl=17)
    for a in (f.me, f.ally):
        if pool_id(a, "cp"):
            a.resource_maximums[pool_id(a, "cp")] = a.resources[pool_id(a, "cp")] = 60
        a.maximum_hp = a.current_hp = 900
    f.foe.saving_throws = {ability: -20 for ability in f.foe.saving_throws}
    return f


def at(who, dx=0):
    return who.position.x + dx, who.position.y


def turn(f, who):
    """Start that fighter's turn."""
    e = f.e
    e.state.current_actor_id, e.state.current_slot_index = who, e.state.initiative_order.index(who)
    e.state.round_number += 1
    with e._transaction("test", f"turn{e.state.round_number}", who):
        typed_reactions.on_turn_start(e, e.state.actors[who])


@pytest.mark.parametrize("ids,dark,hp", [
    ((NIGHT, ECLIPSE), True, 85), ((NIGHT,), False, 0), ((OUTLIVES, ECLIPSE), True, 50), ((OUTLIVES,), False, 50)])
def test_a_refused_death_keeps_its_printed_hit_points(ids, dark, hp):
    # A Reaction that must land in darkness needs no sight of it; one that only blasts and vanishes works in the light too.
    f = fight(DARK, *ids)
    if dark:
        act(f.e, "Eclipse of the Black Sun", at=at(f.me, 1))
    f.me.current_hp = 10
    f.foe_hits(40)
    assert max(0, f.me.current_hp) == hp and bears(f.e, ME, "invisible") is (hp > 0)


def test_darkness_puts_out_the_lights_inside_it():
    # Lights end in the area they are named for.
    f = fight(DARK, ECLIPSE, T + "dark.darkness_augments_utility#extinguish")
    f.e._apply_condition(f.foe, LIGHT, "test:torch", FOE, expires_on="UNTIL_REMOVED",
                         data={"name": "Torch", "source_id": "torch", "bright_ft": 20, "dim_ft": 20})
    assert sources(f.e)
    act(f.e, "Darkness", at=at(f.foe))
    assert not sources(f.e)


def test_sleep_ends_when_the_sleeper_is_hurt():
    # Two failed saves in the sleepy Darkness put a creature to sleep; damage wakes it.
    f = fight(DARK, SLOW)
    act(f.e, "Shape Darkness: Creeping Lethargy")
    act(f.e, "Darkness", at=at(f.foe))
    turn(f, FOE)
    turn(f, FOE)
    assert bears(f.e, FOE, "dream_sleep")
    f._give(FOE, {"type": "damage", "flat": 5, "damage_types": ["cold"], "applies_to": "target"})
    assert not bears(f.e, FOE, "dream_sleep")


@pytest.mark.parametrize("beside,healed", [(True, 4), (False, 0)])
def test_a_servant_mends_beside_a_corpse(beside, healed):
    # "While within 10 feet of a corpse" reads the fallen, and the mending stops at half its maximum.
    f = fight(FORMATION)
    bones = next(a for a in f.e.state.actors.values() if (a.summon or {}).get("group") == "grave_formation")
    f.ally.position = bones.position.model_copy(update={"x": bones.position.x + (1 if beside else 6), "y": bones.position.y + 2})
    f.ally.current_hp, f.ally.active = 0, False
    bones.current_hp = 10
    turn_of = lambda: typed_reactions.on_turn_start(f.e, bones)
    turn_of()
    grown = bones.current_hp - 10
    bones.current_hp = bones.maximum_hp // 2 - 1
    turn_of()
    assert (grown > 0) is bool(healed) and bones.current_hp == bones.maximum_hp // 2 - (0 if beside else 1)


def test_deathly_passage_lands_only_beside_remains():
    # The menu offers the squares the print names and no others.
    f = fight(PASSAGE + "#deathly_passage")
    for bones in [a for a in f.e.state.actors.values() if a.summon]:
        f.e.state.actors.pop(bones.entity_id)
    offered = lambda: [c.destination for c in f.e.legal_candidates() if c.actor_id == ME and c.display_name.startswith("Deathly Passage")]
    assert not offered()
    f.ally.current_hp = 0
    f.ally.active = False
    assert offered() and all(f.e._distance_actor_to_cell(f.ally, cell) <= 5 for cell in offered())


@pytest.mark.parametrize("button,name", [("Obscuring Glamer: Invisible", "invisible"), ("Obscuring Glamer: Blurred", "obscuring_glamer")])
def test_a_glamer_ends_after_its_bearer_attacks(button, name):
    # "Until it attacks or casts" waits for the roll, so an unseen attacker still strikes with Advantage.
    f = fight(ILLUSION + "obscuring_glamer_action_60_ft_conc_1_min")
    act(f.e, button, target=ME)
    assert bears(f.e, ME, name)
    f.me_hits()
    rolled = next(x for x in reversed(f.e.events) if x.event_type == "ATTACK_ROLLED")
    assert (rolled.payload["mode"] == "ADVANTAGE") is (name == "invisible") and not bears(f.e, ME, name)


def test_bone_bastion_raises_a_wall():
    # A printed barricade stands on the map with its own Armor Class and hit points.
    f = fight(PASSAGE)
    act(f.e, "Bone Bastion")
    wall = next(z for z in f.e.state.zones.values() if z.active)
    assert wall.trigger_profile["wall"]["cover"] == "three_quarters"


def test_a_form_s_second_strike_reaches_a_creature_near_the_first():
    f = fight("RADIANCE_BASE_STRIKE", SOLAR)
    act(f.e, "Solar Radiance Form")
    f.ally.team_id = f.foe.team_id
    f.ally.position = f.foe.position.model_copy(update={"y": f.foe.position.y - 1})
    start = len(f.e.events)
    act(f.e, "Radiance Strike", target=FOE, dice=(12,) * 20)
    assert [v.target_ids for v in f.e.events[start:] if v.event_type == "ATTACK_ROLLED"] == [(FOE,), (ALLY,)]


@pytest.mark.parametrize("dice,gone", [((1, 20), False), ((20, 1), True)])
def test_a_radiant_area_made_in_your_darkness_must_beat_it(dice, gone):
    e = rivals("TAL_DARK_CONTESTING_LIGHT", [T + "radiance.foundation_exorcism_dawn_arts#consecrated_boundary"])
    act(e, "Darkness", at=(4, 6))
    act(e, "Consecrated Boundary", who=ALLY, dice=dice)
    assert any(name.startswith(DARK) for name in areas(e)) is not gone


def test_a_save_against_an_illusion_is_named_one():
    # Insistent Premise presses only saves against its owner's illusions.
    f = fight("TAL_ILLUSION_PHANTOM_STING", ILLUSION + "insistent_premise_1_cp_selective_premise_0_cp")
    f.foe.saving_throws = {ability: 2 for ability in f.foe.saving_throws}
    start = len(f.e.events)
    act(f.e, "Phantom Sting", target=FOE, dice=(16,) * 8)
    assert any(v.event_type == "D20_REWRITTEN" for v in f.e.events[start:])
