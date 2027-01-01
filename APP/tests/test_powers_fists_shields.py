"""Shield, Iron Fist, Wrestling, Brute and Athletics powers fire on their printed condition with the printed number. One table per shape."""
import pytest

from tests.foundation_fight import *
from tests.test_powers_points_masks import choose

SH, IF = "tianxia.talent.shield.", "tianxia.talent.iron_fist."
WR, BR, AT = "tianxia.talent.wrestling.", "tianxia.talent.brute.", "tianxia.talent.athletics."
FORM = IF + "form_talents_apply_1_form_per_unarmed_strike#"
FOUND, SOV = SH + "foundation_deflections_rescue_arts#", SH + "sovereign_bastion_techniques#"
AD, OG, SHOVE = "SHIELD_BASE_ACTIVE_DEFENSE", "IRON_FIST_BASE_OPEN_THE_GATE", "BRUTE_BASE_BRUTAL_SHOVE"
FOCUS = "resource:core.martial_focus"
KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.armor.shield", "name": "Shield", "quantity": 1},
                                  {"item_id": "tianxia.mortal.weapon.bi_shou", "name": "Bi Shou (Dagger)", "quantity": 1}]}}


def buttons(f):
    f.e.state.current_actor_id = ME
    ready(f.e)
    return {c.display_name for c in f.e.legal_candidates() if not c.display_name.startswith(("Move", "Jump"))}


def press(f, name, dice=(15, 4, 4, 4, 4, 4, 4), target=FOE):
    before = f.foe.current_hp
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, list(dice))
    use(f.e, name, target)
    return before - f.foe.current_hp


def swing(f, who, die):
    """A real attack of the foe's; returns the damage ``who`` took."""
    a = f.e.state.actors[who]
    a.current_hp = a.maximum_hp
    f.me.reaction_available, f.foe.action_available, f.e.state.current_actor_id = True, True, FOE
    script(f.e, (die, 4, 4, 4, 4, 4))
    use(f.e, "Unarmed Strike", who, actor_id=FOE)
    return a.maximum_hp - a.current_hp


def has(who, name):
    return any(c.condition_id.split(".")[-1] == name or f".{name}." in c.condition_id for c in who.conditions.values())


def fist(f):
    """The foe's Unarmed Strike, as a source for foe_hits."""
    return next(a.source_definition_id for a in f.e.action_catalog.values() if a.owner_id == FOE and a.display_name == "Unarmed Strike")


def square(f, dx):
    f.foe.position = f.me.position.model_copy(update={"x": f.me.position.x + dx})


@pytest.mark.parametrize("ability", ["centerline", "clinch_reversal", "smashing_counter", "heaven_rebuke"])
def test_answers_to_a_miss(ability):
    ids = {"centerline": [IF + "centerline_counter_reaction"],
           "clinch_reversal": [WR + "suplexes_joint_locks_soul_clinching#clinch_reversal"],
           "smashing_counter": [AD, SH + "smashing_counter_deflect_counter"],
           "heaven_rebuke": [AD, SH + "smashing_counter_deflect_counter", SH + "core_shield_mastery#heaven_rebuke_bash"]}[ability]
    f = Fight(ids, focus=1, **({"kit": KIT} if AD in ids else {}))
    before = f.foe.current_hp
    swing(f, ME, f.me.armor_class - 2 if AD in ids else 2)  # just hits, until the Shield is angled
    lost = before - f.foe.current_hp
    if ability == "centerline":
        assert lost > 0 and has(f.foe, "opened") and f.me.resources[FOCUS] == 1
    elif ability == "clinch_reversal":
        assert has(f.foe, "grappled") and f.me.resources[FOCUS] == 0
        g = Fight(ids, focus=1)
        swing(g, ME, 19)
        assert not has(g.foe, "grappled") and g.me.resources[FOCUS] == 1
    elif ability == "smashing_counter":
        assert has(f.foe, "prone") and lost == 0
    else:
        assert has(f.foe, "prone") and lost == 4 + 4 + 2  # 2d8 + key modifier


@pytest.mark.parametrize("ability,bonus", [("shield_flight_rescue", 2), ("ten_thousand_reflections", 3)])
def test_ally_ac_answers(ability, bonus):
    ident = (FOUND if ability == "shield_flight_rescue" else SOV) + ability
    ac = {}
    for extra in ([], [ident]):
        f = Fight([AD] + extra, focus=1, kit=KIT)
        f.player_uses(ability)
        mark = len(f.e.events)
        swing(f, ALLY, 19)
        ac[len(extra)] = next(x.payload["target_ac"] for x in f.e.events[mark:] if x.event_type == "ATTACK_ROLLED")
    assert ac[1] - ac[0] == bonus


def test_iron_skin_guard_reduces_a_weapon_hit():
    ident = IF + "iron_skin_guard_reaction_expend_focus_or_1_stamina"
    taken = {}
    for ids in ([OG], [OG, ident]):
        f = Fight(ids, focus=1)
        f.me.maximum_hp = 200
        f.me.current_hp = 200
        f.foe_hits(damage=40, source=fist(f))
        taken[len(ids)] = 200 - f.me.current_hp
    assert taken[1] - taken[2] == 15 and f.me.resources[FOCUS] == 0


def test_interposing_shield_takes_pb_off_the_triggering_attack():
    taken = {}
    for extra in ([], ["TAL_SHIELD_INTERPOSING_SHIELD"]):
        f = Fight([AD] + extra, kit=KIT)
        f.me.reaction_available, f.foe.action_available, f.e.state.current_actor_id = True, True, FOE
        from combat.gate2_runtime_models import DiceSpec
        roll = f.e.roller.roll
        f.e.roller.roll = lambda spec, *a, **k: roll(DiceSpec(count=spec.count, sides=spec.sides, modifier=spec.modifier + 20), *a, **k) \
            if str(k.get("reason", "")).startswith("DAMAGE") else roll(spec, *a, **k)
        taken[len(extra)] = swing(f, ME, 19)
    assert taken[0] - taken[1] == 4

    f = Fight([AD, "TAL_SHIELD_INTERPOSING_SHIELD"], kit=KIT)
    f.e._add_modifier(f.me, AD, "damage_resistance", "set", "SLASHING", "damage_types", expires_on="UNTIL_REMOVED")
    before = f.me.current_hp
    f.foe_hits(30)
    assert before - f.me.current_hp == (30 - 4) // 2

    f = Fight([AD, "TAL_SHIELD_INTERPOSING_SHIELD"], kit=KIT)
    f.me.armor_class = f.ally.armor_class = 5
    strike = next(a for a in f.e.action_catalog.values() if a.owner_id == FOE and a.display_name == "Unarmed Strike")
    f.e.state.current_actor_id, f.me.reaction_available = FOE, True
    script(f.e, (19, 4))
    f.e._active_intent = f._intent(FOE, ALLY)
    ctx = typed_executor.Context(f.e, f.foe, strike, f.e._active_intent, {"numbers": {"attack_bonus": 8}}, [f.ally], f.ally)
    typed_executor.run_effects(ctx, [{"type": "cleave"}])
    assert f.me.reaction_available is False and not has(f.me, "held_defense")  # only Cleave's own blow was lessened


def test_shield_without_distance_reaches_far():
    ids = [AD, "TAL_SHIELD_COVER_ALLY", FOUND + "shield_flight_rescue"]
    ranges = lambda f: sorted(r["range_ft"] for r in f.e.typed_reaction_rows[ME] if r.get("kind") == "ally_attacked")
    assert ranges(Fight(ids, kit=KIT)) == [5, 30]
    assert ranges(Fight(ids + [SOV + "shield_without_distance"], kit=KIT)) == [120, 300]


@pytest.mark.parametrize("ability", ["centered_breath", "hammer_and_anvil", "palm_feint", "iron_elbow", "empty_palm",
                                     "eight_gate", "heaven_seizing"])
def test_iron_fist_parts(ability):
    strike = "Unarmed Strike (Iron Fist)"
    if ability == "centered_breath":
        f = Fight([OG, "TAL_IRON_FIST_CENTERED_BREATH"], focus=0, cl=5)
        press(f, "Dodge", target=None)
        assert f.me.resources[FOCUS] == 1
        mark = len(f.e.events)
        press(f, strike)
        assert any(x.event_type == "REACTION_RESOLVED" for x in f.e.events[mark:])
    elif ability == "hammer_and_anvil":
        f = Fight([OG, "TAL_IRON_FIST_HAMMER_AND_ANVIL_RHYTHM"], focus=0, cl=5)
        press(f, strike)
        assert f.me.resources[FOCUS] == 0
        press(f, strike)
        assert f.me.resources[FOCUS] == 1
    elif ability == "palm_feint":
        f = Fight([OG, FORM + "palm_feint"], cl=5)
        start = f.me.position
        press(f, strike + " + Palm Feint")
        assert f.me.position == start  # the foe was not Opened yet
        mark = len(f.e.events)
        press(f, strike + " + Palm Feint")
        assert any(x.event_type == "MODIFIER_APPLIED" for x in f.e.events[mark:])
    elif ability == "iron_elbow":
        f = Fight([OG, FORM + "iron_elbow_clinch"], cl=5)
        press(f, strike + " + Iron Elbow Clinch", (15, 4, 1, 4, 4))
        assert not has(f.foe, "grappled")  # not Opened yet when the first hit landed
        press(f, strike + " + Iron Elbow Clinch", (15, 4, 1, 1, 4))
        assert has(f.foe, "grappled")
    elif ability == "empty_palm":
        f = Fight([OG, IF + "iron_forearm_guard_reaction_0_cp", IF + ability + "_stops_the_blade_guard_prereq_iron_forearm_guard_expend_focus"], focus=1)
        f.me.maximum_hp = 200
        f.me.current_hp = 200
        f.foe_hits(damage=24, source=fist(f))
        assert f.me.current_hp > 200 - 24 and f.me.resources[FOCUS] == 0  # it rides the guard's Reaction
        assert has(f.foe, "roll_modifier")  # nothing in its hand to take: its next hit is weaker
    elif ability == "eight_gate":
        for dice, opened in (((20, 4), True), ((1, 4), False)):
            f = Fight([OG, IF + "eight_gate_diagnosis_meridian_prereq_medicine_of_the_closed_gate_action_30_ft"])
            press(f, next(n for n in buttons(f) if "Eight" in n), dice)
            assert has(f.foe, "opened") is opened
    else:
        for grappled, extra in ((False, False), (True, True)):
            f = Fight([OG, IF + "sovereign_empty_hand_techniques#heaven_seizing_clinch"], cl=15)
            if grappled:
                f.e._apply_condition(f.foe, "condition:typed.grappled", "test", ME, expires_on=None)
            lost = press(f, next(n for n in buttons(f) if "Extra" in n))
            assert (lost >= 10 + 8) is extra


@pytest.mark.parametrize("ability", ["returning_disc", "overrun", "alternative_maneuvers", "twin_tie_up", "soul_seizing",
                                     "mighty_hurl"])
def test_buttons(ability):
    if ability == "returning_disc":
        disc = SH + "projected_shield_face_returning_shield_disc"
        for cl, dice in ((5, 1), (11, 2), (17, 3)):
            f = Fight([disc, disc + "#returning_shield_disc"], cl=cl, kit=KIT)
            f.me.position = f.me.position.model_copy(update={"x": 0})
            square(f, 18)
            assert press(f, "Returning Shield Disc") == 4 * dice + 2
        square(f, 19)
        assert "Returning Shield Disc" not in buttons(f)
    elif ability in ("overrun", "alternative_maneuvers"):
        ids = ["BRUTE_BASE_OVERRUN"] + ([BR + ability] if ability != "overrun" else [])
        for dice, won in (((1, 20, 4, 4), True), ((20, 1, 4, 4), False)):
            f = Fight(ids, cl=5)
            lost = press(f, "Overrun", dice)
            assert has(f.me, "creature_passage") is won and (lost > 0) is (won and ability != "overrun")
    elif ability == "twin_tie_up":
        f = Fight([WR + "twin_tie_up_action_expend_focus"], focus=1, cl=5)
        other = f.ally
        other.team_id = f.foe.team_id
        other.position = f.me.position.model_copy(update={"y": f.me.position.y + 1})
        square(f, 1)
        press(f, "Twin Tie-Up", (1, 1, 1, 4))
        assert has(f.foe, "grappled") and has(other, "grappled") and f.me.resources[FOCUS] == 0
    elif ability == "soul_seizing":
        ident = WR + "sovereign_throws_soul_seizing#soul_seizing_embrace"
        f = Fight([ident], focus=1, cl=15)
        assert "Soul-Seizing Embrace: Soul-crush" not in buttons(f)
        f.e._apply_condition(f.foe, "condition:typed.grappled", "test", ME, expires_on=None)
        assert press(f, "Soul-Seizing Embrace: Soul-crush", (1,) + (9,) * 8) == 72 and "Soul-Seizing Embrace: Soul-crush" not in buttons(f)
    else:
        hurl = BR + "crushing_collision_mighty_hurl_battlefield_bowling_rooted_stance#mighty_hurl"
        for extra, squares in (([], 3), ([hurl], 5)):
            f = Fight([SHOVE, BR + "throw_focus"] + extra, focus=1)
            x = f.foe.position.x
            press(f, "Brutal Shove + Throw", (1, 20) + (1,) * 8)
            assert f.foe.position.x - x == squares and has(f.foe, "prone")


@pytest.mark.parametrize("ability", ["world_pinning", "body_lock", "flowing_pursuit"])
def test_movement_and_size(ability, monkeypatch):
    if ability == "world_pinning":
        ident = WR + "sovereign_throws_soul_seizing#world_pinning_clinch"
        for ids, grabbed in (([], False), ([ident], True)):
            f = Fight(ids + ["WRESTLING_BASE_WRESTLING_TRAINING"], cl=15)
            f.e.actor_footprints[FOE] = f.e._footprint(FOE).model_copy(update={"width_cells": 4})
            assert ("Grapple" in buttons(f)) is grabbed
        press(f, "Grapple", (1, 1, 4, 4))
        assert has(f.foe, "grappled")
    elif ability == "body_lock":
        ident = WR + "suplexes_joint_locks_soul_clinching#body_lock"
        for ids, size, cost in (([], "Small", 2), ([ident], "Small", 1), ([ident], "Medium", 2)):
            f = Fight(ids + ["WRESTLING_BASE_WRESTLING_TRAINING"], cl=15, focus=0)
            press(f, "Grapple", (1, 1, 4, 4))
            f.e.state.actors[FOE].transformed_size_category = size
            assert f.e._drag_price(f.me) == cost
    else:
        choose(monkeypatch, "+2d6 on the first hit")
        for walk, extra in ((4, 6), (0, 0)):
            f = Fight([AT + "flowing_pursuit_motion", "BRUTE_BASE_OVERRUN"], cl=8)
            square(f, walk + 1)
            if walk:
                press(f, next(n for n in (f"Move to {f.me.position.x + walk},{f.me.position.y}",)), target=None)
            plain = Fight(["BRUTE_BASE_OVERRUN"], cl=8)
            base = press(plain, "Unarmed Strike", (19, 3, 3, 3))
            assert press(f, "Unarmed Strike", (19, 3, 3, 3)) - base == extra
            assert press(f, "Unarmed Strike", (19, 3, 3, 3)) == base


@pytest.mark.parametrize('extra', [None, IF + 'focusing_breath_focus', FORM + 'palm_feint'])
def test_iron_fist_step_only_evades_the_struck_enemy(extra):
    palm = extra == FORM + 'palm_feint'
    ids = [OG] if palm else [OG, 'TAL_IRON_FIST_CENTERED_BREATH']
    f = Fight(ids + ([extra] if extra else []), focus=1, cl=5)
    f.ally.team_id = f.foe.team_id
    strike = 'Unarmed Strike (Iron Fist)'
    if palm:
        strike += ' + Palm Feint'
        press(f, strike)  # Open the target first.
    with picking('Centered Breath', 'Palm Feint', 'Walk to 3,5'):
        press(f, strike)
    assert f.me.position.y == 5
    assert f.foe.reaction_available and not f.ally.reaction_available
