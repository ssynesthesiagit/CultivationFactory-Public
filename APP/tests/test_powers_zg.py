"""Barriers, servants of the dead, solid ground and heavy arms: one test per shared rule, each played in a small fight."""
import pytest

from combat import creature_passage, effect_cover, summons, zones
from tests.foundation_fight import ALLY, FOE, ME, Fight
from tests.h1_support import script
from tests.test_powers_points_masks import choose
from tests.test_powers_td_sight import act, bears
from tests.test_powers_td_sight import fight as rivals
from tests.test_powers_yf import at, fight

T = "tianxia.talent."
DEATH, AXES, PROTECTION = T + "death.", T + "axes.", T + "protection."
SERVANT, GENERAL = DEATH + "corpse_servant_corpse_command", DEATH + "grave_formation_bone_general_corpse_command"
UNQUIET = DEATH + "mortality_seal_soul_funeral_command_the_unquiet#command_the_unquiet"
TAX = DEATH + "harvest_the_fallen_grave_tax_ghostly_retinue#grave_tax"
ROAD, GATE = DEATH + "throne_of_borrowed_bones_black_procession_road_soul_treasury", DEATH + "the_grave_emperor_opens_the_ninth_gate"
BONES = DEATH + "bone_ward_last_breath_witness#bone_ward"
NIGHT, PASSAGE = "TAL_DARK_ONE_WITH_THE_NIGHT", T + "dark.darkness_augments_utility#obscure_passage"
WARD = ("PROTECTION_BASE_WARD", "PROTECTION_BASE_BARRIER_WARD")
CITADEL, BUTTRESS = PROTECTION + "sovereign_aegises_unbreakable_citadels#citadel_of_one_breath", PROTECTION + "buttress_action_300_ft_1_cp"
ARROW, CLOD = T + "air.arrow_turning_breath_guard", "EARTH_BASE_WEIGHT_SEEKING_CLOD"
PRESS = AXES + "axe_and_shield_press_bearded_hook_method#axe_and_shield_press"


def servants(e, owner=ME, group="corpse_servant"):
    return [a for a in e.state.actors.values() if a.active and a.summon and (a.summon["owner"], a.summon["group"]) == (owner, group)]


def rock(f, x):
    """A wall of solid rock across the map at this column."""
    grid, taken = f.e.grid, {(a.position.x, a.position.y) for a in f.e.state.actors.values()}
    column = [(x, y) for y in range(grid.height) if (x, y) not in taken]
    grid.blocked = frozenset({*grid.blocked, *column})
    for cell in column:
        grid.terrain_spans.setdefault("BLOCKED", {})[cell] = [(0, None)]
        grid.terrain_heights.setdefault("BLOCKED", {})[cell] = None
    f.e._bare_grid = None
    zones.sync_walls(f.e)


@pytest.mark.parametrize("mine,masters,taken", [(20, 1, True), (1, 20, False)])
def test_a_summoned_creature_changes_sides_only_if_its_master_loses_the_contest(mine, masters, taken):
    # A foe's servant does not roll for itself: whoever commands it answers.
    e = rivals(UNQUIET, [SERVANT])
    creature = servants(e, ALLY)[0]
    creature.team_id, start = "team:b", len(e.events)
    act(e, "Command the Unquiet", target=creature.entity_id, dice=(masters, mine))
    assert [event.target_ids for event in e.events[start:] if event.event_type == "CHECK_ROLLED"] == [(ALLY,)]
    assert (creature.team_id == e.state.actors[ME].team_id) is taken


def test_creatures_cut_off_from_their_master_hear_no_command():
    # The Orthodox Gate strips the enemy's dead of whoever commands them.
    e = rivals(GATE, [SERVANT])
    dead = servants(e, ALLY)
    for creature in dead:
        creature.team_id, creature.saving_throws = "team:b", {ability: -20 for ability in creature.saving_throws}
    assert len(summons.commandable(e, e.state.actors[ALLY], "death")) == len(dead) > 0
    act(e, "The Grave Emperor Opens the Ninth Gate: Orthodox")
    assert summons.commandable(e, e.state.actors[ALLY], "death") == []


@pytest.mark.parametrize("choice,cp,mended", [("Regain", 0, 0), ("servant", -4, 8)])
def test_healing_cut_to_nothing_pays_whoever_cut_it(choice, cp, mended, monkeypatch):
    # 4 CP to use it; PB (4) CP back, or a servant regains all that was drained.
    choose(monkeypatch, "Grave Tax", choice)
    f = fight(TAX, SERVANT)
    servant = min(servants(f.e), key=lambda a: a.entity_id)
    for other in servants(f.e):
        other.active = other is servant
    servant.current_hp, before = 20, f.pool("qi")
    f.heal(FOE, 8)
    assert (f.pool("qi") - before, servant.current_hp - 20) == (cp, mended)


def test_a_ward_is_stronger_beside_a_corpse(monkeypatch):
    # The printed bonus (PB, 4) reads the fallen near the protected creature.
    choose(monkeypatch, "Bone Ward")
    lost = []
    for corpse in (False, True):
        f = fight(BONES)
        if corpse:
            f.ally.position = f.me.position.model_copy(update={"y": f.me.position.y + 1})
            f.ally.current_hp, f.ally.active = 0, False
        script(f.e, [3] * 9)
        f.foe_hits(60, "SLASHING")
        lost.append(900 - f.me.current_hp)
    assert lost[0] < 60 and lost[0] - lost[1] == 4


def test_a_death_road_stands_only_beside_remains():
    # A mouth opens only next to the dead or a servant.
    f = fight(ROAD, SERVANT)
    near, far, *rest = servants(f.e)
    near.position, far.position = (f.me.position.model_copy(update={"x": f.me.position.x + d}) for d in (3, 12))
    for other in rest:
        other.active = False
    spots = [c.area.center for c in f.e.legal_candidates() if "Black Procession Road" in c.display_name.split(":")[-1]]
    assert spots and all(min(max(abs(s.x - g.position.x), abs(s.y - g.position.y)) for g in (near, far)) == 1 for s in spots)


@pytest.mark.parametrize("pick,reads", [
    ("+2 AC", lambda f, s: any(m.target_field == "armor_class" and m.value == 2 for m in s.modifiers.values())),
    ("Hit Points", lambda f, s: s.maximum_hp == 87 + 3 * 17), ("Large", lambda f, s: f.e._footprint(s).width_cells == 2)])
def test_a_generals_gift_reaches_every_servant(pick, reads, monkeypatch):
    # One choice at the start of the fight improves each of them.
    choose(monkeypatch, pick)
    f = fight(SERVANT, GENERAL)
    assert servants(f.e) and all(reads(f, s) for s in servants(f.e))


def test_a_body_inside_solid_rock_is_hurt_and_put_out_when_the_art_ends():
    # Walls are open to the night-walker; a turn that ends in one hurts it.
    f = fight(NIGHT, "DARK_BASE_DARKNESS")
    x, y = at(f.me, 2)
    rock(f, x)
    act(f.e, "One With The Night")
    act(f.e, f"Fly to {x},{y}")
    assert creature_passage.in_solid(f.e, f.me)
    before = f.me.current_hp
    f.my_turn_ends()
    assert 1 <= before - f.me.current_hp <= 10
    for instance in [k for k, c in f.me.conditions.items() if "one_with_the_night" in c.condition_id]:
        f.e._remove_condition_instance(f.me, instance, "test")
    assert not creature_passage.in_solid(f.e, f.me)


def test_a_tunnel_closes_with_its_concentration():
    # The rock is open only while the art is held.
    f = fight(PASSAGE, "DARK_BASE_DARKNESS")
    column = at(f.me, 1)[0]
    f.foe.position = f.foe.position.model_copy(update={"x": column + 4})
    f.ally.position = f.ally.position.model_copy(update={"x": 0, "y": 0})
    rock(f, column)
    whole = f.e.grid.blocked
    act(f.e, "Obscure Passage")
    assert len(whole - f.e.grid.blocked) == 1
    f.e._end_concentration(f.me, "test")
    assert f.e.grid.blocked == whole


@pytest.mark.parametrize("art,answer,left", [(CITADEL, "Citadel", 1), (BUTTRESS, "Buttress", 85), (None, "", 0)])
def test_a_barrier_is_saved_as_it_would_break(art, answer, left, monkeypatch):
    # The Reaction comes before the wall falls: held at 1, or mended by 5 x CL first.
    choose(monkeypatch, *[answer] if answer else [])
    f = fight(*WARD, *[art] if art else [])
    act(f.e, "Ward: Barrier Ward")
    wall = next(z for z in f.e.state.zones.values() if z.trigger_profile.get("wall"))
    zone, section = effect_cover.section_at(f.e, wall.affected_cells[0])
    f.e.state.current_actor_id, f.me.reaction_available = FOE, True
    effect_cover.damage_section(f.e, zone, wall.affected_cells[0], effect_cover.hit_points_left(zone, section), FOE, "BLUDGEONING")
    assert effect_cover.hit_points_left(zone, section) == left


@pytest.mark.parametrize("shield", [False, True])
def test_a_press_needs_a_shield_in_hand(shield):
    # An option printed for one way of being armed is offered only then.
    items = [("weapon.fu", "Fu"), *[("armor.shield", "Shield")] * shield]
    f = Fight(["TAL_AXES_HEWING_STRIKE", PRESS], cl=12,
              kit={"starting_kit": {"items": [{"item_id": "tianxia.mortal." + i, "name": n, "quantity": 1} for i, n in items]}})
    f.foe.position = f.me.position.model_copy(update={"x": f.me.position.x + 1})
    f.e._append_event("LOOK", "t", actor_id=ME, payload={})
    offered = {c.display_name for c in f.e.legal_candidates() if "Hewing Strike" in c.display_name}
    assert offered and any("Axe-and-Shield Press" in name for name in offered) is shield


@pytest.mark.parametrize("theirs,mine,lost", [(1, 19, 0), (10, 10, 16), (19, 1, 6)])
def test_a_check_against_the_shot_turns_it_weakens_it_or_fails(theirs, mine, lost):
    # Won by 5 the shot misses; won by less it loses 4d10 + 2 (four 1s: 22 - 6); lost it lands whole (four 1s: 6).
    e = rivals(ARROW, [CLOD])
    me, archer = e.state.actors[ME], e.state.actors[ALLY]
    archer.position = me.position.model_copy(update={"x": me.position.x + 6})
    me.reaction_available, before = True, me.current_hp
    act(e, "Weight-Seeking Clod", target=ME, who=ALLY, dice=(15, theirs, mine, 1, 1, 1, 1, 5, 5, 5, 5))
    assert before - me.current_hp == lost


def test_a_leap_after_a_run_strengthens_the_shove():
    # "Moved 10 feet and jumped" reads how the move was made.
    f = fight("TAL_BRUTE_DROPKICK", "BRUTE_BASE_BRUTAL_SHOVE")
    x, y = f.me.position.x, f.me.position.y
    f.foe.position, f.ally.position = f.me.position.model_copy(update={"x": x + 4}), f.ally.position.model_copy(update={"x": 0, "y": 0})
    act(f.e, "Jump to", at=(x + 3, y))
    assert bears(f.e, ME, "check_mode")


def test_a_frightened_creature_with_an_aura_still_knows_what_it_sees():
    f = fight("tianxia.talent.earth.mountain_root_body_province_road_tremor_court_buried_foundation#mountain_root_body")
    f.save(ME, "WIS", False, "frightened")
    assert f.e.legal_candidates() and [zone.owner_id for zone in zones.typed_zones(f.e)] == [ME]
