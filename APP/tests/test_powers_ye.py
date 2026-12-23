"""Cages, carried allies, short flight, tethers, recoil, areas that suppress magic: the shared rules under gravity, force, space, void, destruction, source and protection."""
import tests.foundation_fight as base
from combat import zones
from tests.foundation_fight import *

T = "tianxia.talent."
VOID, FORCE, GRAVITY = T + "void.", T + "force.", T + "gravity."


def fight(*ids, enemy=None, cl=16):
    """Me and a creature right beside me; `enemy` makes that creature a foe who knows those techniques."""
    plain = base.duel
    base.duel = lambda mids, **kw: plain(mids, **{**kw, "ally_mids": list(enemy or ())})
    try:
        f = Fight(list(ids), qi=20, cl=cl)
    finally:
        base.duel = plain
    f.ally.maximum_hp, f.ally.armor_class = 500, 5
    f.ally.current_hp = 500
    if enemy is not None:
        f.ally.team_id = "team:b"
        for pool in f.ally.resource_maximums:
            f.ally.resources[pool] = f.ally.resource_maximums[pool]
    put(f, 1)
    return f


def put(f, squares, side=0):
    f.ally.position = f.me.position.model_copy(update={"x": f.me.position.x + side, "y": f.me.position.y + squares})
    zones.sync_inside(f.e)


def turn(f, who=ME):
    ready(f.e)
    f.e.state.current_actor_id = who
    a = f.e.state.actors[who]
    a.action_available = a.bonus_action_available = f.me.reaction_available = True
    return [c for c in f.e.legal_candidates() if c.actor_id == who]


def pick(f, name, who=ME, near=None, dice=()):
    """Press the button whose name starts so: at `near`, or at the square closest to them; the shortest name first."""
    near = near or (ALLY if who == ME else ME)
    spot = f.e.state.actors[near].position
    c = min((c for c in turn(f, who) if c.display_name.startswith(name)), key=lambda c: (
        near not in (c.target_ids or ()), f.e.grid.distance_ft(c.destination, spot) if c.destination else 0, len(c.display_name)))
    script(f.e, list(dice))
    return go(f, c)


def go(f, c):
    n = len(f.e.events)
    f.e.execute_intent(ActionIntent(intent_id=f"t{n}", decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                    actor_id=c.actor_id, target_ids=c.target_ids, destination=c.destination))
    return f.e.events[n:]


def steps(f, who=ME, feet=60):
    turn(f, who)
    f.e.state.actors[who].movement_remaining_ft = feet
    return [c for c in f.e.legal_candidates() if c.actor_id == who and c.destination and c.movement_cost_ft and c.display_name.startswith(("Move", "Fly"))]


def held(actor):
    return {c.condition_id.split(".")[-1] for c in actor.conditions.values()}


def test_a_cage_keeps_its_captive_off_everyone_else():
    """Otherwise a banished foe keeps attacking from inside."""
    f = fight(VOID + "core_void_nullification#void_prison", enemy=["TAL_FORCE_IMPACT"])
    reaches = lambda: {c.display_name for c in turn(f, ALLY) if ME in (c.target_ids or ())}
    assert reaches()
    pick(f, "Void Prison", dice=[1] * 4)
    assert "void_prison" in held(f.ally) and not reaches()


def test_a_step_that_carries_an_ally_moves_both():
    """Otherwise the ally's feet go to the user and the ally stays behind."""
    for ability, button in [("force_mantle_anchored_passage_rising_step#rising_step", "Pressure Step"),
                            ("kinetic_reservoir_unbroken_brace_rebounding_passage#rebounding_passage", "Rebounding Passage")]:
        f = fight(FORCE + "barriers_counters_movement#pressure_step", FORCE + ability)
        at = f.ally.position
        pick(f, button)
        assert f.ally.position != at, button


def test_flight_for_one_turn_lands_when_it_ends():
    """Flight that lasts until the end of the turn once failed to start at all."""
    f = fight(FORCE + "barriers_counters_movement#pressure_step")
    pick(f, "Pressure Step")
    f.me.movement_remaining_ft = 15
    go(f, max((c for c in f.e.legal_candidates() if c.actor_id == ME and c.destination), key=lambda c: c.destination.z))
    assert f.me.position.z > 0
    go(f, next(c for c in f.e.legal_candidates() if c.display_name == "End turn"))
    assert f.me.position.z == 0


def test_a_tethered_creature_may_come_closer_never_go_farther():
    """Two ways to hold a creature near: the distance it has now, not a printed number of feet."""
    f = fight("TAL_DESTRUCTION_DESTRUCTIVE_BLAST", T + "destruction.persistent_blast_shapes#ruin_binding_tether", enemy=[])
    put(f, 3)
    far = lambda: max(f.e.grid.distance_ft(c.destination, f.me.position) for c in steps(f, ALLY, 30))
    assert far() > 15
    pick(f, "Ruin-Binding Tether", dice=[19, 19, *[1] * 16])
    assert far() <= 15


def test_recoil_answers_a_technique_and_not_a_fist():
    """`without` tells a Cultivation attack from a plain blow; the recoil comes once a turn."""
    f = fight(VOID + "nullifying_strikes_barrier_erasure_spell_consumption#void_shell", enemy=["TAL_FORCE_IMPACT"])
    pick(f, "Void Shell")
    f.me.armor_class = 1
    for button, hurt in [("Unarmed Strike", False), ("Impact: Melee", True), ("Impact: Melee", False)]:
        f.ally.current_hp = 500
        put(f, 1)
        pick(f, button, ALLY, dice=[15, 15, *[1] * 12])
        assert (f.ally.current_hp < 500) == hurt, button


def test_a_blow_after_walking_ten_feet():
    """`walked_ft`: the charge counts the feet walked this turn; a blow from where one stood is a plain blow."""
    f = fight("TAL_GRAVITY_WEIGHT_SHIFT_BASE", GRAVITY + "weight_arts_counters#mountain_crushing_step", enemy=[])
    pick(f, "Weight Shift: Body Heavying", near=ME)
    for squares, falls in [(1, False), (4, True)]:
        put(f, squares)
        if falls:
            goal = f.ally.position.model_copy(update={"y": f.ally.position.y - 1})
            go(f, next(c for c in steps(f) if (c.destination.x, c.destination.y) == (goal.x, goal.y)))
        pick(f, "Unarmed Strike", dice=[15, *[1] * 8])
        assert ("prone" in held(f.ally)) == falls, squares


def test_no_magic_inside_the_sanctuary():
    """An area that suppresses techniques takes them away inside it and gives them back outside."""
    f = fight(T + "protection.absolute_adaptation_anti_magic_sanctuary#anti_magic_aura", enemy=["TAL_FORCE_IMPACT"])
    technique = lambda: any(c.display_name.startswith("Set Anchor") for c in turn(f, ALLY))
    assert technique()
    pick(f, "Anti-Magic Aura", near=ME)
    assert not technique()
    put(f, 1, side=10)
    assert technique()


def test_improvements_join_and_all_their_dice_are_rolled():
    """A Blast Type and Deepen on one blast: once they excluded each other, and the queued dice were never rolled."""
    f = fight("TAL_DESTRUCTION_DESTRUCTIVE_BLAST", T + "destruction.blast_types#crushing_break", enemy=[])
    dice = lambda: [x.payload["expression"] for x in pick(f, "Destructive Blast", dice=[15, 15, *[1] * 12]) if x.event_type == "DAMAGE_ROLLED"]
    assert dice() == ["4d8+2"]
    for extra in ("Crushing Break", "Deepen the Calamity: +2"):
        pick(f, "Augment Destructive Blast: " + extra, near=ME)
    assert {c.display_name for c in turn(f) if c.display_name.startswith("Destructive Blast")} == {
        "Destructive Blast + Deepen the Calamity: +2 Destruction Dice (1 CP) + Crushing Break"}
    assert dice() == ["4d8+2", "2d8+0"]
