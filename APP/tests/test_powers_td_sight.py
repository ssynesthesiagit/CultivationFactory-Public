"""Dispelling, revealing and cleansing powers, one table per shared rule. ALLY plays the rival caster unless a row says otherwise."""
import pytest

from combat import concentration, flight, life_state, zones
from combat.d20_rewrite import pool_id
from combat.effect_endings import found
from combat.gate2_runtime_models import ActionIntent
from combat.save_adjustments import _bonus
from combat.typed_executor import mark_condition_id
from tests.h1_support import ALLY, FOE, ME, duel, ready, script

T = "tianxia.talent."
R, DAWN, ILLUSION = T + "radiance.", T + "radiance.sovereign_dawn_arts#", T + "illusion."
WALL, INVISIBLE = ILLUSION + "false_obstruction_action_60_ft_10_ft_cube_conc_1_min_1_cp", ILLUSION + "high_tier_glamers_control#greater_invisibility"
DARKNESS, CURSE = "DARK_BASE_DARKNESS", T + "fate.words#jinxed_name"
COURT, FIRST, WORLD = R + "court_of_unshadowed_dawn_domain", R + "first_dawn_before_falsehood", DAWN + "world_of_revealed_morning"
BELL = T + "music.core_concertos_heart_sound_palace#bell_that_reveals_false_notes"
PURIFY = R + "dawnmark_scripture_purifying_radiance#purifying_radiance"


def fight(mine, theirs=(), rival=True, kit=None):
    e = duel([mine] if mine else [], ally_mids=list(theirs), cl=17, kit=kit)
    for who in (ME, ALLY):
        a = e.state.actors[who]
        a.resource_maximums[pool_id(a, "cp")] = a.resources[pool_id(a, "cp")] = 60
        a.maximum_hp = a.current_hp = 900
    if rival:
        e.state.actors[ALLY].team_id = "team:b"
    return e


def act(e, name, target=None, who=ME, at=None, dice=()):
    ready(e)
    a = e.state.actors[who]
    e.state.current_actor_id, e.state.current_slot_index = who, e.state.initiative_order.index(who)
    a.action_available = a.bonus_action_available = True
    script(e, list(dice))
    c = next(c for c in e.legal_candidates() if c.actor_id == who and c.display_name.startswith(name) and (target is None or target in c.target_ids)
             and (at is None or (c.destination and (c.destination.x, c.destination.y) == at)))
    cp = a.resources[pool_id(a, "cp")]
    e.execute_intent(ActionIntent(intent_id=f"i{len(e.events)}", decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                  actor_id=who, target_ids=(target,) if target else c.target_ids, destination=c.destination))
    return cp - a.resources[pool_id(a, "cp")]


def areas(e):
    return {z.source_definition_id.split("typed.")[-1].split(".", 1)[1] for z in zones.typed_zones(e) if z.active}


def bears(e, who, name):
    return any(c.condition_id == "condition:typed." + name for c in e.state.actors[who].conditions.values())


def masked(e, viewer, seen):
    a = e.state.actors
    return {a[seen].conditions[i].condition_id.rsplit(".", 1)[1] for i in (zones.visible_residue(e, a[viewer], a[seen]) or {}).get(seen, ())}


@pytest.mark.parametrize("light,button,at,dice,gone", [
    (COURT, "Court of Unshadowed Dawn", None, (), True), (WORLD, "World of Revealed Morning", (3, 6), (), True), (FIRST, "First Dawn", None, (), True),
    (BELL, "Bell", None, (20, 20, 20), True), (BELL, "Bell", None, (1, 1, 1), False)])
def test_light_dispels_illusion_areas(light, button, at, dice, gone):
    # One shared rule ends the area and its caster's Concentration; the Bell's printed check can fail.
    e = fight(light, [WALL])
    act(e, "False Obstruction", who=ALLY)
    act(e, button, at=at, dice=dice)
    caster = e.state.actors[ALLY]
    assert (WALL in areas(e), caster.concentration is not None or bool(concentration.held(caster))) == (not gone, not gone)


def test_standing_light_ends_later_darkness():
    # The domain keeps dispelling after it is cast.
    e = fight(COURT, [DARKNESS], rival=False)
    act(e, "Court of Unshadowed Dawn")
    act(e, "Darkness", who=ALLY)
    assert areas(e) == {COURT}


@pytest.mark.parametrize("light,button,at,hidden", [(WORLD, "World of Revealed Morning", (3, 6), {"hidden", "invisible"}), (COURT, "Court of Unshadowed Dawn", None, {"invisible"})])
def test_inside_the_light_nobody_gains_from_concealment(light, button, at, hidden):
    # The mask holds for every viewer, not for the caster alone, and the Court prints invisibility only.
    e = fight(light, [INVISIBLE])
    act(e, button, at=at)
    act(e, "Greater Invisibility", ALLY, who=ALLY)
    e._apply_condition(e.state.actors[ALLY], "condition:typed.hidden", "test", ALLY, expires_on="UNTIL_REMOVED")
    assert masked(e, ME, ALLY) == masked(e, FOE, ALLY) == hidden


def test_area_lends_its_saving_throw_bonus_to_every_ally_inside():
    # "+2 saves" for allies inside reaches all of them and no foe.
    e = fight(WORLD, rival=False)
    act(e, "World of Revealed Morning", at=(3, 6))
    assert [_bonus(e, e.state.actors[who], "CON", None) for who in (ME, ALLY, FOE)] == [2, 2, 0]


@pytest.mark.parametrize("theirs,mine,shown", [(20, 1, False), (1, 20, True)])
def test_revealing_light_contests_magic_only(theirs, mine, shown):
    # Hiding is exposed outright; invisibility needs the opposed check.
    e = fight(R + "revealing_light_revelation_action_30_ft_emanation_1_cp", [INVISIBLE])
    act(e, "Greater Invisibility", ALLY, who=ALLY)
    act(e, "Revealing Light", dice=(theirs, mine))
    assert [bears(e, ALLY, f"exposed.{what}.anyone") for what in ("hidden", "invisible")] == [True, shown]


@pytest.mark.parametrize("power,button,target,dice", [
    (R + "core_solar_exorcism_arts#dawn_cleansing_wave", "Dawn-Cleansing Wave", None, ()), (PURIFY, "Purifying Radiance: Cleanse with", ME, (20,)),
    (DAWN + "sever_the_possessing_shadow", "Sever", ME, ()), (T + "yang.sovereign_completion_arts#no_seal_holds_the_sun", "No Seal", ME, (1,)),
    ("TAL_QIWEAVING_RETURN_THE_TEN_THOUSAND_CURRENTS_TO_ONE_BREATH", "Return the", None, (20, 20))])
def test_a_foes_curse_can_be_ended(power, button, target, dice):
    # The printed Curse tag of the technique decides, whatever condition it left behind.
    e = fight(power, [CURSE])
    act(e, "Jinxed Name", ME, who=ALLY, dice=(1, 1, 1, 1, 1, 1, 20))  # the last: it keeps Concentration through Yang's Overheat Force
    assert bears(e, ME, "jinxed_name")
    e._apply_condition(e.state.actors[ME], mark_condition_id("Kindled Mark", ME), "test", ME, expires_on="UNTIL_REMOVED", data={})  # No Seal's aim
    act(e, button, target, at=(3, 6) if button == "Return the" else None, dice=dice)
    assert not bears(e, ME, "jinxed_name")


def test_a_buff_is_no_curse():
    # An ally's help is never swept away with the curses.
    e = fight(PURIFY, [INVISIBLE], rival=False)
    act(e, "Greater Invisibility", ALLY, who=ALLY)
    row = {"select": "any", "kinds": ["curse", "prison"]}
    assert bears(e, ALLY, "invisible") and not found(e, e.state.actors[ALLY], row) and found(e, e.state.actors[ALLY], {**row, "kinds": ["illusion"]})


@pytest.mark.parametrize("kinds,hurt", [(["undead"], True), ([], False)])
def test_burning_purification_burns_the_unclean_beside_the_cleansed(kinds, hurt):
    # The paid option costs 3 CP, bursts around the cleansed creature and spares ordinary foes; it is offered with nothing to cleanse.
    e = fight(PURIFY, rival=False)
    e.state.actors[FOE].creature_types = kinds
    assert act(e, "Purifying Radiance: Cleanse with", ME) == 3
    assert (e.state.actors[FOE].current_hp < 2000) == hurt


def test_morning_breath_raises_the_dead_and_heals_the_living():
    # Slain five rounds ago: back with 50 Hit Points plus the pulse, which also heals the user.
    e = fight(DAWN + "resurrection_of_the_morning_breath", rival=False)
    ally, me = e.state.actors[ALLY], e.state.actors[ME]
    ally.current_hp, me.current_hp = 0, 800
    life_state.die(e, ally, "test", "test")
    e.state.round_number += 5
    act(e, "Resurrection", ALLY)
    assert not life_state.is_dead(ally) and 54 <= ally.current_hp <= 82 and 804 <= me.current_hp <= 832


def carrying(kind, treasure, theirs=()):
    row = {"wondrous": {"treasure_id": treasure, "name": treasure, "attunement_slots": 0, "item_type": "Wondrous Item", "text": ""},
           "consumables": {"consumable_id": treasure, "name": treasure, "batch_quantity": 1}}[kind]
    return fight(None, theirs, rival=bool(theirs), kit={"starting_kit": {"items": [], "resolved_treasure_purchases": {kind: [row]}}})


@pytest.mark.parametrize("roll,burning", [(3, 13), (20, 0)])
def test_a_ward_against_a_field_asks_its_maker_once(roll, burning):
    # Firebreak Jade Sand: the maker of a Fire area rolls against DC 13; a failure quiets the covered squares, a success keeps them all.
    fire = "tianxia.talent.fire.court_of_the_living_flame_fire_domain"
    e = carrying("consumables", "tianxia.treasure.consumable.064.firebreak_array_tiles", [fire])
    act(e, "Court of the Living Flame", who=ALLY)
    act(e, "Firebreak", at=(3, 8), dice=(roll,))
    field = next(z for z in zones.typed_zones(e) if z.source_definition_id.endswith("fire_domain"))
    assert len(field.trigger_profile.get("suppressed") or []) == bool(burning)
    assert sum(event.event_type == "CHECK_ROLLED" for event in e.events) == 1


def test_nobody_climbs_above_a_flight_ceiling():
    # The gravity anchor lets a flyer rise 5 feet; one that is already higher only comes down.
    e = carrying("wondrous", "tianxia.treasure.wondrous.215.earth_sealing_belt")
    act(e, "Earth-Sealing Belt", dice=(20,) * 4)
    foe = e.state.actors[FOE]
    foe.fly_speed_ft, e.state.current_actor_id = 120, FOE
    for start, highest in ((0, 1), (8, 8)):
        foe.position = foe.position.model_copy(update={"z": start})
        ready(e)
        assert max(cell.z for cell in flight.reachable(e, foe, mode="fly")) == highest


@pytest.mark.parametrize("kind,offered", [("beast", True), ("humanoid", False)])
def test_an_area_around_its_user_is_offered_for_whom_it_catches(kind, offered):
    # The Command Bell does nothing to its bearer: a beast in the fight is what makes it worth ringing.
    e = carrying("wondrous", "tianxia.treasure.wondrous.146.ten_thousand_beast_command_bell")
    e.state.actors[ALLY].creature_types = [kind]
    ready(e)
    assert any(c.display_name.startswith("Ten-Thousand Beast") for c in e.legal_candidates()) == offered
