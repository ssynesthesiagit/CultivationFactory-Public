"""Weapon arts, seals, shields and stolen things: one test per shared rule, each with what must not happen."""
import pytest

from combat import typed_executor
from combat.gate2_runtime_models import Position
from tests.athletics_sweep_support import BOW_KIT
from tests.foundation_fight import ALLY, FOE, ME, ActionIntent, Fight, mechanics, picking, ready, script, use

SNIPE, SHOT = "TAL_SNIPER_SNIPER_TRAINING", "Gong Jian (Bow and Arrow) attack: Snipe Shot"
SHIELD = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.armor.shield", "name": "Shield", "quantity": 1}]}}
DAO = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao", "name": "Dao", "quantity": 1}]}}


def part(end):
    return next(key for key in mechanics() if key.endswith(end))


def rivals(*mine, theirs=(), kit=None):
    """Me against a second built fighter, 5 ft south of me; everybody has points and a lot of HP."""
    f = Fight([part(end) for end in mine], cl=20, primary="Qi", allies=[part(end) for end in theirs], **({"kit": kit} if kit else {}))
    f.ally.team_id, f.foe.position = f.foe.team_id, Position(x=12, y=12)
    for who in (f.me, f.ally, f.foe):
        who.maximum_hp = 2000
        who.current_hp = 900
    return f


def press(f, name, target=None, by=ME, dice=(), pick=(), at=None, answering=True):
    ready(f.e)
    f.me.reaction_available = answering
    who = f.e.state.actors[by]
    for pool in who.resources:
        who.resources[pool] = who.resource_maximums.get(pool, 1)
    f.e.state.current_actor_id, who.action_available, who.bonus_action_available = by, True, True
    c = next(c for c in f.e.legal_candidates() if c.actor_id == by and c.display_name.startswith(name) and (target is None or tuple(c.target_ids) == (target,))
             and (at is None or c.destination and (c.destination.x, c.destination.y) == at))
    script(f.e, [*dice, *[2] * 60])
    with picking(*pick):
        f.e.execute_intent(ActionIntent(intent_id=f"z{len(f.e.events)}", decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                        actor_id=by, target_ids=c.target_ids, destination=c.destination))


def run(f, who, *effects, by=ME):
    action, target = next(a for a in f.e.action_catalog.values() if a.owner_id == ME), f.e.state.actors[who]
    typed_executor.run_effects(typed_executor.Context(f.e, f.e.state.actors[by], action, f._intent(by, who), {"numbers": {"pb": 4, "save_dc": 15, "cl": 20}}, [target], target, {}), list(effects))


def end_turn(f):
    who = f.e.deciding_actor().entity_id
    use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.actor_id == who and c.display_name.startswith("End ")), actor_id=who)


def bears(who, word):
    return any(word in c.condition_id for c in who.conditions.values())


# Why: a shot that passes through walls is offered at a foe seen before the wall came between; the plain shot is not.
def test_a_shot_through_solid_things():
    f = rivals(SNIPE, "#phasic_shot", kit=BOW_KIT)
    f.ally.position = Position(x=9, y=6)
    ready(f.e)
    f.e.legal_candidates()  # I see where it stands
    wall = {(6, y) for y in range(14)}
    f.e.grid.blocked, f.e.grid.opaque = frozenset({*f.e.grid.blocked, *wall}), frozenset({*f.e.grid.opaque, *wall})
    ready(f.e)
    names = {c.display_name for c in f.e.legal_candidates() if ALLY in c.target_ids}
    assert SHOT not in names and SHOT + " + Phasic Shot" in names


# Why: a charge goes straight through the creatures in its line, strikes each once and stops past them.
def test_a_charge_through_a_line_of_foes():
    f = rivals("secret_saber_manuals_gm_approval", kit=DAO)
    f.foe.position, f.ally.position = Position(x=5, y=6), Position(x=6, y=8)
    press(f, "Red Gate Charge", at=(8, 6))
    assert (f.me.position.x, f.me.position.y) == (8, 6)
    assert f.foe.current_hp < 900 == f.ally.current_hp


# Why: a technique held back resolves at the end of that turn, not never and not at once.
def test_a_technique_delayed_to_the_end_of_the_turn():
    f = rivals("#interrupting_point", "PRESSURE_POINTS_BASE_PRECISION_CONTACT", "PRESSURE_POINTS_BASE_TOUCH_THE_POINT", theirs=["#devouring_dune_mouth"])
    press(f, "Precision", ALLY, dice=[19], pick=["Touch"])
    press(f, "Devouring Dune", by=ALLY, pick=["Interrupting"])
    held = not any(z.active for z in f.e.state.zones.values())
    end_turn(f)
    assert held and any(x.event_type == "ZONE_CREATED" for x in f.e.events)


# Why: Concentration about to be lost can be kept by a Reaction; without it the same blow ends it.
@pytest.mark.parametrize("ids,kept", [(["SMOKE_BASE_SMOKE_VEIL"], False), (["SMOKE_BASE_SMOKE_VEIL", "#shield_soul_never_falls"], True)])
def test_concentration_about_to_be_lost_is_a_moment(ids, kept):
    f = rivals(*ids, kit=SHIELD)
    press(f, "Smoke Veil", at=(3, 9))
    f.me.reaction_available = True
    script(f.e, [1] * 40)
    with picking("Keep Concentration"):
        run(f, ME, {"type": "damage", "applies_to": "target", "flat": 80, "damage_types": ["force"]}, by=ALLY)
    assert bool(f.me.concentration) is kept


# Why: a Reaction to a marked creature's turn ending comes before the next turn begins, and only for the marked one.
@pytest.mark.parametrize("marked", [True, False])
def test_the_end_of_a_marked_creatures_turn_is_a_moment(marked):
    f = rivals("#ambush_from_below")
    if marked:
        run(f, ALLY, {"type": "mark", "mark": "Shadow Mark", "applies_to": "target", "duration": {"kind": "until_end_of_scene"}})
    f.e.state.current_actor_id, f.me.reaction_available = ALLY, True
    script(f.e, [2] * 40)
    with picking("Ambush"):
        end_turn(f)
    assert (f.ally.current_hp < 900) is marked


# Why: a stolen lasting technique leaves its owner whole and serves the thief; a failed try leaves it where it is.
@pytest.mark.parametrize("dice,stolen", [([20, 1, 1, 1], True), ([1, 20, 20, 20], False)])
def test_a_lasting_technique_changes_hands_whole(dice, stolen):
    f = rivals("#steal_ongoing_technique", "TAL_SCOUNDREL_STEAL", theirs=["#desert_skin_method"], kit=DAO)
    press(f, "Desert Skin", by=ALLY)
    press(f, "Steal Ongoing", ALLY, dice=dice)
    assert (bears(f.me, "desert_skin"), bears(f.ally, "desert_skin")) == (stolen, not stolen)


# Why: an echo set on an ally answers the next blow at that ally and is then used up.
def test_an_echo_on_an_ally_is_used_once():
    f = rivals("#shield_of_the_second_answer", "SHIELD_BASE_ACTIVE_DEFENSE", "TAL_SHIELD_COVER_ALLY", kit=SHIELD)
    f.foe.team_id, f.foe.position, f.ally.position = f.me.team_id, Position(x=4, y=7), Position(x=4, y=8)
    seen = []
    for die, answering in ((3, True), (7, False)):
        press(f, "Unarmed Strike", FOE, by=ALLY, dice=[die], pick=["Cover Ally", "Active", "Second"], answering=answering)
        seen.append(bears(f.foe, "second_answer"))
    assert seen == [True, False]


# Why: a foe too large to be thrown back is held at a distance: it may not come nearer than the shield says.
def test_a_huge_foe_is_held_at_a_distance():
    f = rivals("#world_shouldering_face", kit=SHIELD)
    f.ally.size_category = "Huge"
    press(f, "Unarmed Strike", ME, by=ALLY, dice=[19], pick=["Hold the blow", "World"])
    assert bears(f.ally, "held_at_distance")
