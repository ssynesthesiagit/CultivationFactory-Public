"""The Guardian's art: step in for an ally, hold harm back, challenge a foe, patrol an area.
Each row is what the printed text gives at its moment, and nothing at another."""
from combat import zones
from combat.gate2_runtime_models import Position
from tests.foundation_fight import *
from tests.h1_support import script, use

G = "tianxia.talent.guardian."
INTERPOSE, CHALLENGE, PATROL = ("GUARDIAN_BASE_" + name for name in ("INTERPOSE", "CHALLENGE_PRACTICE", "PATROL_PRACTICE"))
BLOW = G + "take_the_blow_guardian_s_reprisal_punishment_returned#"


def at(x, y):
    return Position(x=x, y=y)


def where(actor):
    return actor.position.x, actor.position.y


def held_harm(f):
    return sum((c.data or {}).get("amount") or 0 for c in f.me.conditions.values() if c.condition_id == "condition:typed.deferred_damage")


def foe_strikes(f, who, dice):
    """The foe's own Unarmed Strike on its turn (1 damage)."""
    f.e.state.current_actor_id = FOE
    f.foe.action_available = True
    script(f.e, dice)
    before = f.foe.current_hp
    events = use(f.e, "Unarmed Strike", who, actor_id=FOE)
    return next(e.payload["total"] for e in events if e.event_type == "ATTACK_ROLLED"), before - f.foe.current_hp


def walks(f, who, *squares):
    """``who`` starts a turn and walks to each square."""
    f.e.state.current_actor_id = who
    f.e.state.current_slot_index = f.e.state.initiative_order.index(who)
    f.e._system_start_turn()
    for x, y in squares:
        use(f.e, f"Move to {x},{y}", actor_id=who)


def patrol(*talents, cl=10, foe=(9, 6), shape=None):
    f = Fight([PATROL, *talents], cl=cl, focus=1)
    f.foe.position, f.foe.reaction_available = at(*foe), True
    if shape:
        f.me_uses("Shape Patrol Practice: " + shape)
    f.me_uses("Patrol Practice")
    return f


def test_step_in_for_an_ally():
    """Interpose and Take the Blow put the harm on the Guardian; Held Harm keeps 3 x CL of it until the end of the next turn."""
    f = Fight([INTERPOSE], cl=10)
    f.ally.current_hp = 20
    f.foe_hits(45, who=ALLY)
    assert (f.ally.current_hp, f.me.current_hp, held_harm(f), f.me.reaction_available) == (20, 45, 30, False)
    f = Fight([INTERPOSE, G + "deep_reservoir_up_to_2"], cl=10)
    f.ally.current_hp = 20
    f.foe_hits(45, who=ALLY)
    assert held_harm(f) == 40
    f = Fight(["TAL_GUARDIAN_BODYGUARD"], cl=10)  # and Resistance to the attack it takes
    f.ally.current_hp = 20
    f.foe_hits(30, who=ALLY)
    assert (f.ally.current_hp, held_harm(f)) == (20, 15)
    f = Fight([BLOW + "take_the_blow"], cl=10)  # too far to step in: half the damage instead
    f.ally.current_hp, f.foe.position, f.me.position = 30, at(3, 8), at(3, 2)
    f.foe_hits(20, who=ALLY)
    assert (f.ally.current_hp, held_harm(f), where(f.me)) == (20, 10, (3, 2))


def test_stepping_in_pays_back():
    f = Fight([INTERPOSE, BLOW + "guardian_s_reprisal", G + "guardian_s_focus_focus_1_round"], cl=10, focus=1)
    f.ally.current_hp = 20
    f.foe_hits(5, who=ALLY)
    assert 2000 - f.foe.current_hp > 3 and f.pool("focus") == 1  # 1 melee attack with +3d8; the Focus it cost comes back
    struck = f.foe.current_hp
    f.foe_hits(5, who=ALLY)
    assert f.foe.current_hp == struck  # once per turn


def test_challenge():
    f = Fight([CHALLENGE, G + "punishing_challenge_1_turn_per_foe", G + "steel_hide_challenge"], cl=10)
    f.foe.position = at(4, 7)
    assert foe_strikes(f, ALLY, [19, 18]) == (21, 0)  # no challenge, no penalty
    f.ally.current_hp = f.ally.maximum_hp  # an even match: no need to step in
    script(f.e, [1]); f.me_uses("Challenge Practice", FOE)
    assert foe_strikes(f, ALLY, [19, 15]) == (17, 10)  # Disadvantage, and CL damage for turning away
    assert foe_strikes(f, ME, [19]) == (21, 0)
    f.foe_hits(10, die=20)
    assert not any("challenged" in c.condition_id for c in f.foe.conditions.values())  # the critical hit was made a normal one
    for challenged, granted in ((True, 10), (False, 0)):
        f = Fight([CHALLENGE, G + "flush_of_victory_challenge"], cl=10)
        if challenged:
            script(f.e, [1]); f.me_uses("Challenge Practice", FOE)
        f.foe.current_hp = 1
        f.me_hits()
        assert f.me.temporary_hp == granted


def test_swift_guardian():
    f = Fight([CHALLENGE, PATROL, G + "swift_guardian_focus"], cl=10, focus=1)
    script(f.e, [1]); f.me_uses("Challenge Practice + Swift Guardian", FOE)
    assert (f.me.action_available, f.me.bonus_action_available, f.pool("focus")) == (True, True, 0)
    f.me.resources["resource:core.martial_focus"] = 1
    f.me_uses("Patrol Practice + Swift Guardian")
    assert (f.me.action_available, f.me.bonus_action_available, f.pool("focus")) == (True, False, 0)


def test_patrol_responses():
    """One response with the Reaction and 1 / 2 / 3 free ones a round at CL 5 / 10 / 15, one for each turn of the foe."""
    for cl, responses in ((1, 1), (5, 2), (10, 3), (15, 4)):
        f = patrol(cl=cl)
        made = 0
        for turn in range(5):
            squares = [(5, 6), (6, 6)] if turn == 0 else [(5, 6) if f.foe.position.x != 5 else (6, 6)]
            mark = len(f.e.events)
            walks(f, FOE, *squares)
            now = sum(e.event_type == "REACTION_RESOLVED" and e.source_definition_id == PATROL for e in f.e.events[mark:])
            assert now <= 1
            made += now
        assert made == responses, cl
        assert where(f.me) == (5, 5)  # it walked to reach the foe


def test_patrol_zone_talents():
    f = patrol("TAL_GUARDIAN_STAND_STILL", shape="Stand Still")
    walks(f, FOE, (5, 6))
    assert where(f.foe) == (6, 6)  # hit on the way: Speed 0
    for cl, bonus in ((10, 1), (15, 2)):
        f = patrol(G + "assist_the_line_zone", cl=cl, shape="Assist the Line")
        assert [m.value for m in f.ally.modifiers.values() if m.target_field == "armor_class"] == [bonus]
        assert not f.me.modifiers
    f = patrol(G + "steel_hedge_zone", shape="Steel Hedge")
    inside = next(iter(zones.typed_zones(f.e)))
    f.foe.position = f.ally.position = at(5, 7)
    assert zones.zone_is_difficult(f.e, inside, f.foe) and not zones.zone_is_difficult(f.e, inside, f.ally)
    f = patrol(G + "singularity_patrol_cl_7", foe=(5, 8), shape="Singularity Patrol")
    script(f.e, [1]); walks(f, FOE)
    assert where(f.foe) == (4, 7)
    f = patrol(G + "assist_the_line_zone", G + "steel_hedge_zone", G + "complex_patrol_focus", shape="Assist the Line + Steel Hedge")
    assert f.pool("focus") == 0 and set(next(iter(zones.typed_zones(f.e))).trigger_profile["talents"]) == {"Assist the Line", "Steel Hedge"}


def test_clear_path_and_rebuke():
    for shape, attacks in (("Clear Path", 0), (None, 1)):
        f = patrol(G + "clear_path_zone", foe=(4, 7), shape=shape)
        mark = len(f.e.events)
        walks(f, ALLY, (3, 9))
        assert sum(e.event_type == "ATTACK_ROLLED" and e.actor_id == FOE for e in f.e.events[mark:]) == attacks
    for shape, answered in (("Punishing Rebuke", 3), (None, 0)):
        f = patrol(G + "punishing_rebuke_1_turn_per_foe", foe=(4, 8), shape=shape)
        assert foe_strikes(f, ALLY, [19, 19, 19])[1] == answered


def test_enemies_that_come_close():
    """Court of the Unbroken Gate, and the Reach weapon talent, answer a foe that comes within reach."""
    pole = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.chang_qiang", "name": "Chang Qiang", "quantity": 1}]}}
    sword = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jian", "name": "Jian", "quantity": 1}]}}
    measure = "tianxia.talent.weapons.long_weapon_measure"
    for ids, kit, opening, square, answered in (
            (G + "court_of_the_unbroken_gate_martial_domain", None, "Court of the Unbroken Gate", (4, 6), True),
            (G + "court_of_the_unbroken_gate_martial_domain", None, None, (4, 6), False),
            (measure, pole, None, (5, 6), True), (measure, sword, None, (4, 6), False)):
        f = Fight([ids], cl=10, focus=1, kit=kit)
        f.foe.position = at(8, 6)
        if opening:
            f.me_uses(opening)
            assert [m.value for m in f.ally.modifiers.values() if m.target_field == "armor_class"] == [1]
        walks(f, FOE, square)
        assert f.me.reaction_available != answered, (ids, square)


def test_free_interpose():
    """The Court and the Incarnation each give one Interpose a round that spends no Reaction."""
    for power, button in ((G + "court_of_the_unbroken_gate_martial_domain", "Court of the Unbroken Gate"),
                          (G + "adamant_guardian_incarnation_sovereign_form", "Adamant Guardian Incarnation")):
        f = Fight([power, INTERPOSE], cl=15, focus=1)
        f.me_uses(button)
        f.ally.current_hp = 20
        for left in (True, False):
            f.foe_hits(1, who=ALLY)
            assert (f.ally.current_hp, f.me.reaction_available) == (20, left), button


def test_a_paid_choice_changes_something():
    """An augment that adds nothing to an ability is no button; one menu's options never combine."""
    f = Fight(["tianxia.talent.life.shared_infirmary_hand_1_cp"], cl=10, qi=9)
    assert not [a.display_name for a in f.e.action_catalog.values() if "Shared Infirmary Hand" in a.display_name]
    formula = "tianxia.talent.alchemy.pill_spirit_creation_advanced_pill_forging_core_recipes_realm_evolution#formula_intensification"
    f = Fight([formula, "ALCHEMY_BASE_FIELD_FORMULA"], cl=15, qi=9)
    names = [a.display_name for a in f.e.action_catalog.values()]
    assert any("Longer Range" in n for n in names) and not any("Longer Range" in n and "Larger Area" in n for n in names)
