"""Armour, real weapons and worked areas: one test per shared rule built for them, each with what must not happen."""
from combat import object_interaction
from combat.attack_reach import farther
from tests.foundation_fight import *
from tests.test_powers_path_spirit import buttons, press

SPECIALIST = "tianxia.talent.weapons.path_weapon_methods_casting_hand_conduit#profile_specialist"
HARNESS = "tianxia.talent.equipment.instant_harness_underplate_channels#instant_harness"
ARMAMENT = "tianxia.path.qi_cultivation.feature.domain_armament"
COCOON = "tianxia.talent.thread.sovereign_thread_arts#dao_spinning_cocoon"
PREPARED = "tianxia.talent.formations.gate_pulse_prepared_mastery#"
JIAN, DAO, CHA, DARTS = "Jian (Straight Sword)", "Dao (Saber / Broadsword)", "Duan Cha (Short Trident)", "Fei Biao (Flying Dart)"


def kit(*items):
    return {"starting_kit": {"items": [{"item_id": f"tianxia.mortal.{item}", "quantity": 1} for item in items]}}


def armed(ids, *items, **kw):
    """A fighter who is proficient with every weapon it carries."""
    f = Fight(ids, kit=kit(*items), cl=9, qi=20, **kw)
    for action in f.e.action_catalog.values():
        typed = (action.parameters or {}).get("typed") or {}
        if action.owner_id == ME and typed.get("weapon"):
            typed["proficient"] = True
    return f


def named(f, start, end=""):
    ready(f.e); f.e.state.current_actor_id = ME
    return next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith(start) and c.display_name.endswith(end))


def test_body_armour_comes_off_and_goes_on_again():
    """Catches: armour taken off that still protects, or put on again that no longer does."""
    f = Fight([HARNESS], cl=10, kit=kit("armor.imperial_plate_battle_dress"))
    ac = lambda: f.me.armor_class + f.e._ac_modifier(f.me)
    worn = ac()
    for way, protects in (("Take off", False), ("Put on", True)):
        f.next_round()
        with picking(way): press(f, "Instant Harness")
        assert (ac() == worn) is protects, way


def test_a_released_sword_strikes_as_itself():
    """Catches: the real weapon still in hand while it floats, or its blow made with the Armament's own damage type."""
    f = armed([ARMAMENT], "weapon.jian")
    with picking("Jian"): press(f, named(f, "Domain Armament: release", " at 3,6"))
    assert f"{JIAN} attack" not in buttons(f)
    f.next_round(); press(f, named(f, "Domain Armament: Assault"), FOE, [15] + [3] * 9)
    assert next(e for e in f.e.events if e.event_type == "DAMAGE_COMMITTED").payload["damage_type"] in ("PIERCING", "SLASHING")
    f.next_round(); press(f, "Call the Armament to your hand")
    assert f"{JIAN} attack" in buttons(f)


def test_a_profile_specialty_belongs_to_the_chosen_weapon():
    """Catches: a specialty that works with every sword, with none, or not only for the weapon the player chose."""
    for chosen, aided in (("jian", True), ("dao", False)):
        f = armed([SPECIALIST], "weapon.jian", picks={SPECIALIST: chosen})
        press(f, f"{JIAN} attack", FOE, [15] + [3] * 9)
        assert any(c.condition_id == "condition:typed.roll_modifier" for c in f.me.conditions.values()) is aided, chosen
    for chosen, feet in (("fei_biao", 30), ("jian", 20)):
        f = armed([SPECIALIST], "weapon.fei_biao", picks={SPECIALIST: chosen})
        darts = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and a.display_name == f"{DARTS} thrown")
        assert farther(f.e, f.me, 20, darts.parameters["typed"]) == feet, chosen


def test_a_pinned_foe_grapples_badly_and_does_the_rest_as_before():
    """Catches: "Disadvantage on its next Grapple or Shove" that helps against everything the foe does."""
    modes = {}
    for name in ("Grapple", "Shove: Push 5 ft", "a spell"):
        f = armed([SPECIALIST], "weapon.duan_cha", picks={SPECIALIST: "duan_cha"})
        press(f, f"{CHA} attack", FOE, [15] + [20] * 9)
        f.me.reaction_available = False
        ready(f.e); f.e.state.current_actor_id = FOE; script(f.e, [2] * 9)
        if name == "a spell":
            f.save(ME, "STR", success=True)
        else:
            use(f.e, name, ME, actor_id=FOE)
        modes[name] = [e.payload["mode"] for e in f.e.events if e.event_type == "SAVE_ROLLED"][-1]
    assert modes == {"Grapple": "ADVANTAGE", "Shove: Push 5 ft": "ADVANTAGE", "a spell": "NORMAL"}


def test_total_cover_stops_every_attack():
    """Catches: a shell of Total Cover that an ordinary hit goes through."""
    f = Fight([COCOON], cl=13, qi=20)
    f.foe_hits(5); hurt = f.me.maximum_hp - f.me.current_hp
    press(f, "Dao-Spinning Cocoon", ME)
    before = f.me.current_hp
    f.foe_hits(24)
    assert hurt and f.me.current_hp == before


def test_the_dodge_action_is_a_state_others_can_read():
    """Catches: an answer to a foe's Dodge that never comes up, or comes up without one."""
    f = Fight(["insight.shield-breaking-eye"], cl=9, qi=20)
    assert "Shield-Breaking Eye" not in buttons(f)
    ready(f.e); f.e.state.current_actor_id = FOE; use(f.e, "Dodge", None, actor_id=FOE)
    assert "Shield-Breaking Eye" in buttons(f)


def test_uses_counted_by_proficiency_bonus():
    """Catches: "a number of times equal to your Proficiency Bonus" given once, or without end."""
    f, used = Fight(["insight.legacy-meridian-sight"], cl=9, qi=20), 0
    while "Meridian Sight" in buttons(f) and used < 9:
        press(f, "Meridian Sight", dice=[10] * 6); f.next_round(); used += 1
    assert used == 4


def test_the_array_eye_an_engineer_raised():
    """Catches: the sturdier Eye without its Hit Points or threshold, and the save of the Eye free or without a limit."""
    eyes = {}
    for ids in (["FORMATIONS_BASE_SET_ARRAY"], ["FORMATIONS_BASE_SET_ARRAY", "insight.formation-engineer"]):
        f = Fight(ids, cl=9, qi=20)
        press(f, named(f, "Set Array"))
        eyes[len(ids)] = next(o for o in f.e.state.objects.values() if "Eye" in str(o.component))
    assert (eyes[2].current_hp - eyes[1].current_hp, eyes[2].damage_threshold) == (9, 4)
    held = []
    for _ in range(2):
        f.me.reaction_available, qi = True, amount(f.e, ME, "qi")
        f.e.state.current_actor_id = FOE
        held.append((object_interaction.withstands(f.e, eyes[2], 50), qi - amount(f.e, ME, "qi")))
    assert held == [(eyes[2].current_hp - 1, 2), (50, 0)], held


def test_the_plain_way_is_offered_once_beside_the_improved_ones():
    """Catches: an improvement that hides the plain act, or two of them that offer it twice."""
    f = Fight(["FORMATIONS_BASE_PREPARED_ARRAY", "FORMATIONS_BASE_KILLING_LINE", PREPARED + "self_sustaining_circuit", PREPARED + "vein_tapping_anchors"], cl=9, qi=20)
    names = [a.display_name for a in f.e.action_catalog.values() if a.owner_id == ME and "Prepared Array" in a.display_name]
    assert sum("Usual" in name for name in names) == 1 and len(names) == 4, names
