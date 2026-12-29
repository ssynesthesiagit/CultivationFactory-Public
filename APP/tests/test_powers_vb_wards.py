"""Needles, threads, shields, guardians, puppets and plants: one test for each rule several powers share, played through real buttons and attacks."""
import tests.h1_support as h1
from combat import deferred_damage, mark_limits, summons, typed_reactions
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import ActionIntent, Position
from tests import test_powers_puppets as puppets
from tests.foundation_fight import *
from tests.test_powers_blasts_growth import SOW, STRIKE
from tests.test_powers_ta_damage import at, buttons, press

T = "tianxia.talent."
SHIELD, GUARD, PUPPET, THREAD, PLANT = T + "shield.", T + "guardian.", T + "puppetry.", T + "thread.", T + "verdant_growth."
DEFENSE = "SHIELD_BASE_ACTIVE_DEFENSE"
LINE, GUARDED = "THREAD_BASE_DRAW_THE_LINE", THREAD + "threaded_guard_reaction_when_you_or_a_tethered_ally_is_hit_1_cp_or_focus"
ROOT = "TAL_VERDANT_GROWTH_FEED_THE_ROOT"
GRAFT = PLANT + "rooted_lineage_overgrowth_medicinal_grafts#graft_the_wound_shut"
WORN = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.bi_shou", "name": "Dagger", "quantity": 2},
                                   {"item_id": "tianxia.mortal.armor.shield", "name": "Shield", "quantity": 1}]}}
SHOVED = [{"type": "forced_movement", "applies_to": "target", "distance_ft": 15, "direction": "away"}]


def fight(*mids, **kw):
    f = Fight(list(mids), **{"cl": 17, "qi": 30, "stamina": 20, "focus": 1, **kw})
    f.foe.armor_class = 10
    return f


def has(who, name):
    return any(name in c.condition_id for c in who.conditions.values())


def shoved(f, who):
    """How many feet a failed save against a 15-foot shove moves the creature."""
    start = f.e.state.actors[who].position
    f.save(who, "STR", success=False, on_fail=SHOVED)
    end = f.e.state.actors[who].position
    return 5 * max(abs(start.x - end.x), abs(start.y - end.y))


def turn_of(f, who):
    f.e.state.current_actor_id, f.e.state.current_slot_index = who, f.e.state.initiative_order.index(who)
    f.e._system_start_turn()


def test_a_reaction_with_two_prices_takes_the_one_it_can_pay():
    """"1 CP or Focus" was never offered to a cultivator with an empty Qi pool."""
    lost = []
    for pools in ({"qi": 0, "focus": 1}, {"qi": 5, "focus": 0}, {"qi": 0, "focus": 0}):
        f = fight(LINE, "THREAD_BASE_SPOOL_AND_STRAND", GUARDED, **pools)
        before = f.me.current_hp
        f.foe_hits(20, die=19)
        lost.append(before - f.me.current_hp)
    assert max(lost[:2]) < lost[2]


def test_lines_on_one_creature_are_counted():
    """A second Thread Line replaced the first, so a power that asks for two could never be used."""
    f, seen = fight(LINE, THREAD + "sovereign_thread_arts#borrowed_limb_scripture"), []
    for _ in range(2):
        press(f, "Draw the Line: Pull", dice=[19, 19, 4, 4])
        ready(f.e)
        seen.append((mark_limits.count(f.e, f.me, f.foe, "Thread Line"), bool(buttons(f, "Borrowed Limb"))))
    assert seen == [(1, False), (2, True)]


def test_a_blow_taken_for_an_ally_is_halved_and_leaves_one_hp():
    """The guardian who takes the whole blow has Resistance to it and cannot fall by it."""
    for hp, damage, taken in ((60, 60, 30), (40, 90, 39)):
        f = fight(GUARD + "one_body_before_heaven")
        f.e.typed_reaction_rows[ME] = [row for row in f.e.typed_reaction_rows[ME] if row.get("name") != "Interpose"]
        f.me.current_hp, f.ally.current_hp = hp, 30
        f.foe_hits(damage, who=ALLY)
        waiting = sum(c.data["amount"] for c in f.me.conditions.values() if c.condition_id == deferred_damage.CONDITION)  # Held Harm
        assert (f.ally.current_hp, hp - f.me.current_hp + waiting) == (30, taken)


def test_what_makes_forced_movement_shorter():
    """The guard in the court is moved twenty feet less, an ally in it ten feet less."""
    f = fight(GUARD + "court_of_the_unbroken_gate_martial_domain")
    assert shoved(f, ALLY) == 15
    f.me_uses("Court of the Unbroken Gate")
    assert (shoved(f, ALLY), shoved(f, ME)) == (5, 0)


def test_a_missed_shot_flies_back_at_the_thrower():
    """A redirected miss could only be sent at a third creature, never at the one who threw it."""
    f = fight(DEFENSE, SHIELD + "foundation_deflections_rescue_arts#rain_on_the_lotus_deflection", kit=WORN)
    f.e.state.current_actor_id, f.foe.action_available = FOE, True
    use(f.e, "Grab an improvised weapon", None, FOE)
    at(f, FOE, f.me.position.x + 3, f.me.position.y)
    f.foe.action_available, before = True, f.foe.current_hp
    script(f.e, [f.me.armor_class, 18, 4, 4])
    use(f.e, "Improvised weapon thrown", ME, FOE)
    assert f.foe.current_hp < before


def test_a_caught_blade_is_twisted_away():
    """The lost contest dropped the defender's own weapon instead of the attacker's."""
    old = h1.foe_bundle
    h1.foe_bundle = lambda *a, **k: h1.bundle([], actor_id=FOE, primary="Stamina", cl=10, kit=WORN)
    try:
        f = fight(DEFENSE, SHIELD + "catch_blade_deflect_counter", kit=WORN)
    finally:
        h1.foe_bundle = old
    f.e.state.current_actor_id, f.foe.action_available = FOE, True
    script(f.e, [f.me.armor_class - 2, 1, 20, 1, 20])
    use(f.e, "Bi Shou (Dagger) attack", ME, FOE)
    assert has(f.foe, "disarmed") and not has(f.me, "disarmed")


def test_a_marked_creature_lets_the_vessel_go():
    """The marked foe may not strike at the body that dances out of its reach."""
    e, owner, foe, _ = puppets._fight(PUPPET + "self_marionette_method_vessel_body_refining", foe=(4, 6))
    owner.position, motion = Position(x=4, y=5), typed_reactions.motion
    assert motion.allows_opportunity_attack(e, foe, owner)
    mark_limits.add(e, owner, foe, "Tension Mark", 1, "test:mark")
    assert not motion.allows_opportunity_attack(e, foe, owner)


def test_a_tension_mark_buys_one_response_a_turn():
    """The core responses had no buttons; the first spends the mark and the second waits for the next turn."""
    e, owner, foe, _ = puppets._fight(puppet=(4, 4), foe=(3, 3))
    assert not puppets._buttons(e, "Tug the Joint")
    mark_limits.add(e, owner, foe, "Tension Mark", 1, "test:mark")
    here = foe.position
    script(e, [1])
    puppets._use(e, "Tug the Joint")
    assert foe.position != here and not has(foe, "tension_mark")
    mark_limits.add(e, owner, foe, "Tension Mark", 1, "test:mark")
    assert not puppets._buttons(e, "Tug the Joint")


def test_a_command_seat_holds_one_more_vessel_farther_away():
    """A talent may add to the printed most of a summon and to its command range."""
    seat = puppets.SWAPS + "red_thread_command_seat"
    seen = []
    for mids in ((), (seat,)):
        e, owner, _, vessel = puppets._fight(*mids)
        for _ in range(5):
            summons.summon(e, owner, "puppet_vessel", puppets.RAISE)
        seen.append((sum(c.active for c in summons.owned_by(e, owner.entity_id)), vessel.summon["command_range_ft"]))
    assert seen[1][0] == seen[0][0] + 1 and seen[1][1] == seen[0][1] + 120


def test_a_vessel_dies_in_its_owners_place():
    """The spare body is spent by the blow that would have killed, and its owner stands where it stood."""
    e, owner, foe, vessel = puppets._fight(PUPPET + "sovereign_marionette_arts#heaven_s_spare_body")
    there, owner.current_hp = vessel.position, 1
    foe.position = Position(x=owner.position.x - 1, y=owner.position.y - 1)
    puppets._turn_of(e, FOE)
    script(e, [19, 3, 3, 3])
    use(e, "Unarmed Strike", owner.entity_id, FOE)
    assert owner.active and owner.current_hp == 1 and owner.position == there and not vessel.active


def test_small_soldiers_mark_who_starts_inside_them():
    """A swarm threatens adjacent enemies but marks only its four occupied squares."""
    for foe_at, marked in (((5, 7), True), ((3, 5), False), ((12, 12), False)):
        e, _, foe, _ = puppets._fight(PUPPET + "control_grapple_swarms#paper_soldier_battalion", foe=foe_at)
        puppets._turn_of(e, FOE)
        assert has(foe, "tension_mark") is marked


def test_a_claim_in_the_domain():
    """The domain offers one free claim a turn, and whoever starts its turn on it is hurt and marked."""
    f = fight(ROOT, SOW, STRIKE, PLANT + "grove_domain_court_of_root_and_branch_domain")
    press(f, "Grove Domain: Court of Root and Branch", None)
    press(f, f"Grove Domain's free Living Claim at {f.foe.position.x},{f.foe.position.y}", None)
    assert not buttons(f, "Free Living Claim")
    before = f.foe.current_hp
    turn_of(f, FOE)
    assert f.foe.current_hp < before and has(f.foe, "growth_mark")


def test_a_held_protection_may_be_rolled():
    """A standing protection of "2d8 + your modifier" against one kind of damage held only its flat part."""
    f, name = fight(STRIKE, SOW, GRAFT, PLANT + "core_botanical_mastery#orchard_of_bitter_medicine"), "Graft the Wound Shut"
    at(f, ALLY, f.me.position.x - 1, f.me.position.y)
    f.ally.current_hp = 5
    press(f, name + " + Orchard of Bitter Medicine: Reduce Poison Damage", ALLY, dice=[4] * 6)
    lost = []
    for kind in ("POISON", "FIRE"):
        f.ally.current_hp = f.ally.maximum_hp
        f.foe_hits(20, kind, ALLY)
        lost.append(f.ally.maximum_hp - f.ally.current_hp)
    assert lost[0] <= 20 - 8 and lost[1] == 20


def test_an_opening_passes_half_cover(monkeypatch):
    """Cover is weighed before the die is rolled, so a power that passes it only against a marked foe asks no attack that is not there yet."""
    monkeypatch.setattr(Gate2Engine, "_raw_cover_bonus_actor_to_actor", lambda *_: 2)
    seen = []
    for marked in (0, 1):
        f = fight(T + "the_piercing_needle.seam_finding_eye", kit=WORN)
        at(f, FOE, f.me.position.x + 3, f.me.position.y)
        mark_limits.add(f.e, f.me, f.foe, "Feinted", marked, "test:mark")
        before = len(f.e.events)
        press(f, "Bi Shou (Dagger) thrown", dice=[10, 10])
        seen.append(next(x.payload["target_ac"] for x in f.e.events[before:] if x.event_type == "ATTACK_ROLLED"))
    assert seen == [12, 10]


def test_a_caught_ally_does_not_fall():
    """The catch took Prone away before it had landed, so the ally lay on the ground after all."""
    f = fight(THREAD + "qi_thread_scripture_meridian_snares_silk_webs#stitch_the_falling_body")
    f.e._active_intent = ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=f.e.state.state_version, actor_id=FOE, target_ids=(ALLY,))
    here = f.ally.position
    f.save(ALLY, "STR", success=False, condition="prone")
    assert not has(f.ally, "prone") and f.ally.position != here


def test_fearless_catches_a_reduced_blade_but_not_a_full_hit(monkeypatch):
    monkeypatch.setattr(h1, "foe_bundle", lambda *a, **k: h1.bundle([], actor_id=FOE, primary="Stamina", cl=10, kit=WORN))
    for defense, roll, caught in ((None, 2, True), (None, 18, False), ("resistance", 18, True), ("immunity", 18, True)):
        f = fight(DEFENSE, "version.shield.fearless", SHIELD + "catch_blade_deflect_counter", kit=WORN)
        if defense:
            f._give(ME, {"type": defense, "damage_types": ["piercing", "slashing", "bludgeoning"],
                         "applies_to": "target", "duration": "one_minute"})
        f.e.state.current_actor_id, f.foe.action_available = FOE, True
        script(f.e, [roll, 4, 1, 20, 1, 20] if roll == 18 else [roll, 4, 20, 1])
        use(f.e, "Bi Shou (Dagger) attack", ME, FOE)
        assert has(f.foe, "disarmed") == caught
