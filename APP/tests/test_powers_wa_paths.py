"""Finished Qi path powers: the general rules they share, each checked once through a real ability."""
import re

import pytest

from combat import mark_limits, summons, zones
from tests.foundation_fight import FOE, ME, Fight
from tests.h1_support import ALLY, force_save, ready, script, use

Q = "tianxia.subpath.qi."
THUNDER = Q + "heaven_thunder_storm_soul.feature."
STONES = Q + "go_stone_cultivator.feature."
SMOKE = Q + "incense_cultivator.feature."
KIAI = Q + "kiai_master.feature.kiai"


def fight(*ids, cl=18, **kw):
    return Fight(list(ids), cl=cl, qi=20, **kw)


def buttons(f):
    ready(f.e)
    return {re.sub(r" at \d+,\d+.*$", "", c.display_name) for c in f.e.legal_candidates()}


def press(f, name, *dice, at=None):
    """Use the button (a placed one: at that square), with these dice and then 1s."""
    ready(f.e)
    script(f.e, [*dice, *[1] * 60])
    named = [c for c in f.e.legal_candidates() if c.display_name == (f"{name} at {at}" if at else name)]
    use(f.e, named[0].display_name, FOE if any(FOE in (c.target_ids or ()) for c in named) else None)


def rule(f, who, name, **rules):
    f._give(who, {"type": "condition", "condition": name, "applies_to": "target", "duration": "until_removed", "condition_data": {"label": name, "rule": rules}})


def mark(f, name, times=1, **more):
    for _ in range(times):
        f._give(FOE, {"type": "mark", "mark": name, "applies_to": "target", "duration": {"kind": "until_removed"}, **more})


# A curse that makes techniques dearer or forbids them must change what the cursed fighter pays or is offered.
@pytest.mark.parametrize("rules, paid", [
    ({"cost_plus": {"amount": 2, "only": "next"}}, [2, 0]),
    ({"cost_plus": {"amount": 1, "only": "first_each_turn"}}, [1, 0]),
    ({"cost_plus": {"amount": 1}}, [1, 1]),
    ({"cp_cap": {"most": 0}}, None),
])
def test_a_curse_changes_what_techniques_cost(rules, paid):
    f = fight(KIAI)
    name = next(n for n in buttons(f) if n.startswith("Kiai"))
    spent = []
    for cursed in (False, True, True):
        if cursed and not spent[1:]:
            rule(f, ME, "test_curse", **rules)
        if name not in buttons(f):
            spent = None
            break
        held = f.pool("qi")
        press(f, name)
        spent.append(held - f.pool("qi"))
        if not cursed:
            f.me.turn_flags.clear()  # a new turn
    assert (spent and [n - spent[0] for n in spent[1:]]) == paid


# A form that lets a mark stack higher must raise the cap only while it stands.
def test_a_form_raises_how_high_a_mark_stacks():
    f = fight(THUNDER + "heaven_punishing_reprisal", THUNDER + "living_heavenly_tribulation")
    f.foe.saving_throws = {ability: -40 for ability in f.foe.saving_throws}
    held = []
    for form in (False, True):
        if form:
            press(f, "Living Heavenly Tribulation")
        for _ in range(9):  # the foe strikes, the Reprisal answers with a Seal each time
            f.me.current_hp, f.me.reaction_available, f.me.resources["resource:core.qi"] = f.me.maximum_hp, True, 20
            f.next_round()
            f.foe_hits(5)
        held.append(mark_limits.count(f.e, f.me, f.foe, "Thunder Seal"))
    assert held == [4, 7]


# Capture the Group may be aimed only at a creature with three of the player's stones around it.
def test_a_capture_needs_three_stones_around_the_target():
    f = fight(STONES + "place_stone", STONES + "capture_the_group")
    offered = []
    for square in ("5,6", "5,7", "4,8"):
        press(f, "Place Stone: White Stone", at=square)
        offered.append("Capture the Group" in buttons(f))
    assert offered == [False, False, True]


# Claimed ground lies between the stones, not around where its owner stood.
def test_claimed_ground_lies_between_the_stones():
    from combat import zones

    f = fight(STONES + "place_stone", STONES + "living_board")
    for square in ("5,6", "5,7", "4,8", "3,7"):
        press(f, "Place Stone: White Stone", at=square)
    press(f, "Claim Territory")
    claimed, = zones.owned(f.e, f.me, "claimed territory")
    inside = lambda x, y: zones._inside(f.e, f.foe, claimed, f.foe.position.model_copy(update={"x": x, "y": y}))
    assert claimed.affected_cells and all(inside(cell.x, cell.y) for cell in claimed.affected_cells)
    assert not inside(f.me.position.x + 1, f.me.position.y)


# Smoke that changes its scent must change what those standing in it feel, at once.
def test_a_standing_area_follows_the_state_it_depends_on(monkeypatch):
    from tests.test_powers_points_masks import choose

    choose(monkeypatch, "Bitter Smoke")
    f = fight(SMOKE + "foundational_incenses", SMOKE + "layered_fragrance", SMOKE + "mobile_censer")
    press(f, "Foundational Incenses: Around yourself")
    before = {c.condition_id for c in f.ally.conditions.values()}
    choose(monkeypatch, "Calming Sandalwood")
    f.me.turn_flags.clear()
    press(f, "Layered Fragrance")
    assert {c.condition_id for c in f.ally.conditions.values()} - before


# Momentum is earned once each turn, so a Reaction strike in someone else's turn earns another.
def test_a_pool_earned_each_turn_fills_in_another_turn_too():
    from combat import pressure

    f = fight(Q + "iron_rain_cavalry_saber_cultivator.feature.iron_rain_advance")
    row = next(r for r in f.e.typed_passive_rows[ME] if r.get("block") == "generate")
    pool, got = row["resource_id"], []
    for turn in (ME, ME, FOE):
        f.e.state.current_actor_id = turn
        pressure.generate(f.e, f.me, {**row, "on": [{"event": "hit"}]}, {"kind": "hit", "actor": f.me, "subject": f.foe})
        got.append(f.me.resources[pool])
    assert got == [1, 1, 2]


# A blow cut to half or less feeds the vessel; a scratch taken off a huge one does not.
def test_only_a_blow_cut_to_half_feeds_the_vessel():
    f = fight(Q + "calamity_devouring_tribulation_vessel.feature.devour_the_blow")
    f.player_uses("devour_the_blow")
    f.me.maximum_hp = f.me.current_hp = 900
    held = []
    for damage in (400, 8):
        f.foe_hits(damage, "FIRE")
        held.append(f.me.resources["resource:named.devoured_calamity"])
        f.next_round()
    assert held == [0, 1]


# Paying for certainty: the attack declared next hits, whatever the die would have said.
def test_certainty_turns_a_miss_into_a_hit():
    f = fight(Q + "divination_cultivator.feature.inevitable_strike", KIAI)
    f.next_round()
    f.me_uses("Inevitable Strike: your next attack hits")
    f.me_misses()
    assert f.foe.current_hp < 2000 and f.pool("qi") == 15


# A creature called by a Reaction stands beside whoever it answers and leaves with the caller's Concentration.
def test_a_reaction_calls_its_creature_beside_the_attacker():
    f = fight(Q + "mirror_cultivator.feature.true_reflection", cl=20)
    f.foe.position = f.foe.position.model_copy(update={"x": 9, "y": 9})
    f.foe_hits(1, reach=60)
    double, = summons.owned_by(f.e, ME)
    assert double.active and f.e._distance_actor_to_actor(double, f.foe) <= 10
    f.e._end_concentration(f.me, "DROPPED")
    assert not double.active


# Sacrifice a Stone: whoever stands in it is helped, a friend or its user, whichever half of the choice answers, and the Stone is gone.
@pytest.mark.parametrize("danger", ["a blow", "a save", "a save of my own"])
def test_a_stone_given_up_helps_who_stands_in_it(danger):
    f = fight(STONES + "place_stone", STONES + "shape_the_board")
    f.e.turn = None
    press(f, "Place Stone: White Stone", at=f"{f.ally.position.x + 1},{f.ally.position.y}")
    assert [z for z in f.e.state.zones.values() if z.active]
    if danger == "a blow":
        f.foe_hits(24, who=ALLY)
        assert f.ally.current_hp == f.ally.maximum_hp - 20 and f.me.current_hp == f.me.maximum_hp
    else:
        f.me.reaction_available = True
        f.foe.position = f.foe.position.model_copy(update={"x": f.me.position.x + 7})
        who = f.ally if danger == "a save" else f.me
        f.e.state.current_actor_id, f.e._active_intent = FOE, f._intent(FOE, who.entity_id)
        script(f.e, [13 - who.saving_throws.get("DEX", 0)] * 2)  # two short of the DC
        force_save(f.e, who.entity_id, "DEX", dc=15, typed=True, condition="prone", forcer=FOE)
        assert not who.conditions
    assert not [z for z in f.e.state.zones.values() if z.active]


# A Water Clone takes one hit for its maker, from near or far, and is a Basin after that.
def test_a_water_clone_takes_one_hit():
    f = fight("tianxia.talent.water.core_oceanic_arts#water_clone")
    press(f, "Water Clone")
    clone, = summons.owned_by(f.e, ME)
    f.foe_hits(24, reach=60)
    assert f.me.current_hp == f.me.maximum_hp and not clone.active and f.me.concentration is None
    basin, = [z for z in f.e.state.zones.values() if z.active]
    assert (basin.center.x, basin.center.y) == (clone.position.x, clone.position.y)
    f.foe_hits(24)
    assert f.me.current_hp < f.me.maximum_hp


# Whoever stands in a corner of the map beside the edge of an area is at a threshold; there is nothing beyond the map to ask.
def test_a_threshold_in_the_corner_of_the_map():
    f = fight(STONES + "place_stone")
    f.e.turn = None
    f.me.position = f.me.position.model_copy(update={"x": 1, "y": 1})
    press(f, "Place Stone: White Stone", at="0,0")
    f.me.position = f.me.position.model_copy(update={"x": 0, "y": 0})
    assert zones.at_threshold(f.e, f.me)


def test_rising_saber_only_evades_the_struck_enemy():
    from tests.foundation_fight import picking
    from tests.test_powers_zi import DAO
    f = fight(Q + 'twin_tide_paired_saber_cultivator.feature.rising_tide_falling_tide', kit=DAO)
    f.ally.team_id = f.foe.team_id
    with picking('Walk to 3,5'):
        press(f, 'Dao (Saber / Broadsword) attack', 15)
    assert f.me.position.y == 5
    assert f.foe.reaction_available and not f.ally.reaction_available


@pytest.mark.parametrize('feature, button, x, cl', [
    ('poison_cultivator.feature.toxic_cloud', 'Toxic Cloud: Corrosive Vapour: Poison', 5, 10),
    ('painting_cultivator.feature.masterpiece_scroll', 'Masterpiece Scroll: Painted Landscape: Mountain Pass', 9, 18),
])
def test_zone_on_entry_and_again_on_the_next_turn_same_round(feature, button, x, cl):
    f = fight(Q + feature, cl=cl)
    f.foe.position = f.foe.position.model_copy(update={'x': 2})
    press(f, button, at='9,6')
    before = f.foe.current_hp
    start = f.foe.position
    f.foe.position = start.model_copy(update={'x': x})
    zones.on_step(f.e, f.foe, start, f.foe.position, forced=True)
    assert before - f.foe.current_hp == 4
    f.e.state.current_slot_index += 1
    f.e.state.current_actor_id = FOE
    zones.on_turn_start(f.e, f.foe)
    assert before - f.foe.current_hp == 8
