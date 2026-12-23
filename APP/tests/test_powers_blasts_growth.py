"""Destruction, Force and Verdant Growth powers: one table per shape, one row per ability, so a data change that stops a
rider firing, or makes it fire without its condition, is caught by a real fight."""
import pytest

from tests.foundation_fight import *
from tests.h1_support import attack
from tests.test_sysv2_objects import build, fight as object_fight, force_d20, lost, use as object_use
import tests.test_sysv2_objects as objects_support

D = "tianxia.talent.destruction.blast_types#"
R = "tianxia.talent.destruction.blast_type_refinements#"
V = "tianxia.talent.verdant_growth."
BLAST = "TAL_DESTRUCTION_DESTRUCTIVE_BLAST"
STRIKE = "TAL_VERDANT_GROWTH_SEED_THORN_STRIKE"
SOW = "TAL_VERDANT_GROWTH_SOW_LIVING_CLAIM"


def press(f, name, target=None, dice=(), who=ME):
    ready(f.e)
    f.e.state.current_actor_id = who
    f.e.state.actors[who].action_available = True
    script(f.e, list(dice))
    n = len(f.e.events)
    use(f.e, name, target, actor_id=who)
    return f.e.events[n:]


def blast(ids, kind, save):
    """One hit with the typed blast (adjacent foe: two attack dice), then the save die."""
    f = Fight(ids, qi=20)
    events = press(f, f"Destructive Blast + {kind}", FOE, dice=(15, 15, 3, 3, 3, save, save))
    kinds = [x.payload.get("damage_type") for x in events if x.event_type == "DAMAGE_COMMITTED"]
    held = {c.condition_id.split(".")[-1] for c in f.foe.conditions.values()}
    return f, events, kinds[0], held


def attack_mode(f):
    """The roll mode of the ally's next two attacks on the foe."""
    modes = []
    for _ in range(2):
        f.e.state.actors[ALLY].action_available = True
        n = len(f.e.events)
        attack(f.e, ALLY, FOE, bonus=5)
        modes += [x.payload["mode"] for x in f.e.events[n:] if x.event_type == "ATTACK_ROLLED"]
    return modes


@pytest.mark.parametrize("ability,kind,damage,fail,succeed", [
    # (moved feet, the ally's next two attack rolls, Reactions denied, healing blocked)
    ("crushing_break", "Crushing Break", "BLUDGEONING", (10, ["NORMAL", "NORMAL"], False, False), (0, ["NORMAL", "NORMAL"], False, False)),
    ("fracturing_break", "Fracturing Break", "FORCE", (0, ["ADVANTAGE", "NORMAL"], False, False), (0, ["NORMAL", "NORMAL"], False, False)),
    ("scouring_break", "Scouring Break", "SLASHING", (0, ["NORMAL", "NORMAL"], True, False), (0, ["NORMAL", "NORMAL"], False, False)),
    ("withering_break", "Withering Break", "NECROTIC", (0, ["NORMAL", "NORMAL"], False, True), (0, ["NORMAL", "NORMAL"], False, True)),
])
def test_blast_types(ability, kind, damage, fail, succeed):
    for die, expected in ((1, fail), (20, succeed)):
        f, events, dealt, held = blast([D + ability], kind, die)
        moved = 5 * max(abs(f.foe.position.x - 4), abs(f.foe.position.y - 6))
        denied = "reaction_denied" in held
        blocked = any(x.event_type in ("CONDITION_APPLIED", "MODIFIER_APPLIED") and "healing" in str(x.payload) for x in events)
        assert (dealt, moved, attack_mode(f), denied, blocked) == (damage, *expected)


@pytest.mark.parametrize("ability,base,kind,open_extra", [
    ("hammer_through_the_line", "crushing_break", "Crushing Break", 0),
])
def test_push_into_a_creature(ability, base, kind, open_extra):
    for blocked in (True, False):
        f = Fight([D + base, R + ability], qi=20)
        if blocked:
            f.ally.position = f.foe.position.model_copy(update={"x": 5})
        events = press(f, f"Destructive Blast + {kind}", FOE, dice=(15, 15, 3, 3, 3, 1, 5, 5, 1))
        extra = [x.payload.get("dice") for x in events if x.event_type == "DAMAGE_ROLLED"][1:]
        prone = [any("prone" in c.condition_id for c in who.conditions.values()) for who in (f.foe, f.ally)]
        assert (len(extra), prone) == ((1, [True, True]) if blocked else (open_extra, [False, False]))


@pytest.mark.parametrize("ability,base,kind,field,value", [
    ("break_the_guard", "fracturing_break", "Fracturing Break", "armor_class", "-2"),
    ("break_the_guard", "scouring_break", "Scouring Break", "armor_class", "-2"),
])
def test_on_a_failed_save_choice(ability, base, kind, field, value):
    for die, applied in ((1, True), (20, False)):
        _, events, _, _ = blast([D + base, R + ability], kind, die)
        rows = [(x.payload.get("target_field"), str(x.payload.get("value"))) for x in events if x.event_type == "MODIFIER_APPLIED"]
        assert ((field, value) in rows) is applied


@pytest.mark.parametrize("ability,base,kind,condition", [
    ("ashen_denial", "withering_break", "Withering Break", "no_temp_hp"),
])
def test_blocks_new_temporary_hp(ability, base, kind, condition):
    for extra, expected in (([R + ability], True), ([], False)):
        _, _, _, held = blast([D + base, *extra], kind, 1)
        assert (condition in held) is expected


@pytest.mark.parametrize("ability,kind", [("fracturing_break", "Fracturing Break")])
def test_crack_left_on_an_object(ability, kind):
    e = object_fight(build("tianxia.aspect.destruction", [D + ability], cl=10, base=(BLAST,)),
                     objects=[{"id": 1, "kind": "door", "x": 6, "y": 6, "hp": 999}], foe=(12, 10))
    e.state.actors[objects_support.ME].resources["resource:core.qi"] = 20
    force_d20(e, 18, 19)
    bonus = []
    for name in (f"Destructive Blast + {kind} (at an object)", "Destructive Blast (at an object)", "Destructive Blast (at an object)"):
        n = len(e.rolls)
        object_use(e, name, "object:map.1")
        bonus.append(any("object_mark" in r.reason for r in e.rolls[n:]))
    assert bonus == [False, True, False]  # one die on the next hit, once


@pytest.mark.parametrize("ability,base,feet", [
    ("tianxia.talent.force.force_mantle_anchored_passage_rising_step#anchored_passage", "TAL_FORCE_SET_ANCHOR", 60),
])
def test_longer_range(ability, base, feet):
    for ids, expected in (([base, ability], feet), ([base], 30)):
        f = Fight(ids, qi=5)
        action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and a.display_name.startswith("Set Anchor"))
        assert action.range_ft == expected


def walk(f, to="8,8"):
    return press(f, f"Move to {to}", who=FOE)


def marked_foe(f):
    press(f, "Seed-Thorn Strike", FOE, dice=(15, 15, 3, 3, 3))


def claims(f):
    return [(p.x, p.y) for z in f.e.state.zones.values() for p in z.affected_cells]


@pytest.mark.parametrize("ability,die,marked,square,speed", [
    ("root_snare_step_root", 1, True, (6, 7), 30),    # stops after 10 feet
    ("root_snare_step_root", 20, True, (8, 8), 20),
    ("root_snare_step_root", 1, False, (8, 8), 30),
])
def test_answer_to_a_marked_foe_moving(ability, die, marked, square, speed):
    f = Fight([STRIKE, V + ability], qi=10)
    if marked:
        marked_foe(f)
    script(f.e, [2, 2, die, die])  # the two Opportunity Attacks miss first
    walk(f)
    assert ((f.foe.position.x, f.foe.position.y), f.e._effective_speed(f.foe)) == (square, speed)


@pytest.mark.parametrize("ability,marked,sprouts", [
    ("core_botanical_mastery#forest_remembers_the_path", True, [(4, 6)]),
    ("core_botanical_mastery#forest_remembers_the_path", False, []),
])
def test_claim_where_a_marked_foe_leaves(ability, marked, sprouts):
    f = Fight([STRIKE, SOW, V + ability], qi=10)
    if marked:
        marked_foe(f)
    script(f.e, [2, 2])
    walk(f)
    assert claims(f) == sprouts


@pytest.mark.parametrize("ability,marked,speed", [
    ("rooted_lineage_overgrowth_medicinal_grafts#rooted_lineage_scripture", True, 25),
    ("rooted_lineage_overgrowth_medicinal_grafts#rooted_lineage_scripture", False, 30),
])
def test_marked_foe_starting_in_a_claim(ability, marked, speed):
    f = Fight([STRIKE, SOW, V + ability], qi=10)
    if marked:
        marked_foe(f)
    press(f, f"Sow Living Claim at {f.foe.position.x},{f.foe.position.y}")
    while f.e.state.current_actor_id != FOE:
        use(f.e, "End turn", None, actor_id=f.e.state.current_actor_id)
    assert f.e._effective_speed(f.foe) == speed


@pytest.mark.parametrize("ability,button,temp", [
    ("bark_back_guard_canopy_graft_1_round", "Bark-Back Guard", 4),
])
def test_claim_on_yourself(ability, button, temp):
    f = Fight([SOW, V + ability], qi=10)
    press(f, button)
    assert (f.me.temporary_hp, claims(f)) == (temp, [(f.me.position.x, f.me.position.y)])


@pytest.mark.parametrize("ability", ["seed_pouch_method_graft"])
def test_sow_in_your_own_space(ability):
    f = Fight([SOW, V + ability], qi=10)
    press(f, f"Sow Living Claim at {f.me.position.x},{f.me.position.y}")
    assert claims(f) == [(f.me.position.x, f.me.position.y)]
