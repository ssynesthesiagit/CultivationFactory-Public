"""Axes' Bite mark and Spear's weapon delivery (worker martial, 2026-09-28, "automate every aspect before
another playtest"), driven through typed_mechanics/abilities. The Deep Bite,
Headsman's Calm and Dual Wielding Pair tests that lived here were cut with their STRIPALL-stripped add-ons
(combat/ext/martial_axes.py, combat/ext/martial_dual_wielding.py, now in reference/addons/): no live code
on main delivers their effects, so they are recorded as STRIPALL accepted debt, not kept red."""

from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from combat.typed_executor import bears_mark
from tests.generic_reactions_support import FOE, foe_bundle

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.martial_test"
AXE_KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}]}}
SPEAR_KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.qiang", "name": "Qiang (Spear)", "quantity": 1}]}}
DAGGER_PAIR_KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.bi_shou", "name": "Bi Shou (Dagger)", "quantity": 2}]}}

BASE_SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Body Refining", "key_ability": "STR"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 16, "modifier": 3} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Stamina", "maximum": 30}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 16, "technique_attack_bonus": 8,
    },
}


def _bundle(aspect, talents, kit, extra_aspects=()):
    sheet = {**BASE_SHEET, "equipment": [kit],
             "aspects_and_talents": {"aspect_record_ids": [aspect, *extra_aspects], "learned_talent_record_ids": talents}}
    return compile_character(sheet, actor_id=ME)


def _engine(bundle, foe_at=(4, 6)):
    engine = Gate4ControllerEngine(ROOT, match_seed="MARTIAL", typed_bundles=(bundle, foe_bundle(cl=bundle["cl"])),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def _use(engine, name, *, target=None):
    candidate = next(c for c in engine.legal_candidates() if c.display_name == name)
    engine.execute_intent(ActionIntent(intent_id=f"i{name}", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME,
                                       target_ids=candidate.target_ids or ((target,) if target else ())))
    return candidate


def _ready(engine):
    me = engine.state.actors[ME]
    engine.state.current_actor_id = ME
    me.action_available, me.bonus_action_available = True, True


# ------------------------------------------------------------------------------------------------- Axes / Bite


BITE = "Fu (Short Axe) attack: Hewing Strike: Bite"
SPLIT_GUARD = "Fu (Short Axe) attack: Hewing Strike: Split Guard"


def test_hewing_strike_bite_option_marks_the_target():
    bundle = _bundle("tianxia.aspect.axes", ["TAL_AXES_HEWING_STRIKE"], AXE_KIT)
    names = {row["display_name"] for row in bundle["action_catalog"]}
    assert BITE in names and SPLIT_GUARD in names  # both missing options now present
    engine = _engine(bundle)
    foe = engine.state.actors[FOE]
    for _attempt in range(10):
        _ready(engine)
        _use(engine, BITE)
        if bears_mark(foe, ME, "Bite"):
            break
    assert bears_mark(foe, ME, "Bite")


def test_hewing_strike_bite_deals_the_axe_s_own_damage():
    bundle = _bundle("tianxia.aspect.axes", ["TAL_AXES_HEWING_STRIKE"], AXE_KIT)
    row = next(row for row in bundle["action_catalog"] if row["display_name"] == BITE)
    on_hit = row["parameters"]["typed"]["effects"][0]["on_hit"]
    damage = next(e for e in on_hit if e["type"] == "damage" and e.get("weapon_damage"))
    assert damage["weapon_damage"] is True  # the axe's real dice, not a bare rider


def test_close_haft_strike_does_not_double_the_axe_s_weapon_damage():
    """The talent's own flat 1d6+mod bludgeoning replaces normal weapon damage; the shared _deliver_with_weapons
    fix must drop the axe's own weapon_damage hit rather than stacking both (the free-power bug this fixed)."""
    bundle = _bundle("tianxia.aspect.axes", ["TAL_AXES_HEWING_STRIKE", "tianxia.talent.axes.two_handed_commitment_close_haft_strike_hew"], AXE_KIT)
    row = next(row for row in bundle["action_catalog"] if row["display_name"] == "Close Haft Strike: Push 10 feet")
    on_hit = row["parameters"]["typed"]["effects"][0]["on_hit"]
    damage_hits = [e for e in on_hit if e["type"] == "damage"]
    assert len(damage_hits) == 1  # not the axe's weapon_damage hit AND the talent's own 1d6 both landing
    assert damage_hits[0].get("dice", {}).get("sides") == 6 and not damage_hits[0].get("weapon_damage")


# ------------------------------------------------------------------------------------------------ Spear weapon delivery


def test_spear_thrust_deals_the_qiang_s_own_damage_not_nothing():
    """Spear Thrust, Dragon-Spear Charge, Flowers in the Storm and Intercepting Thrust all read 'make an attack
    with an approved Spear weapon': the record's typed weapon_delivery hands the attack to the held spear."""
    bundle = _bundle("tianxia.aspect.spear", ["SPEAR_BASE_SPEAR_THRUST"], SPEAR_KIT)
    row = next(row for row in bundle["action_catalog"] if row["display_name"] == "Spear Thrust: Push Target")
    typed = row["parameters"]["typed"]
    assert typed["weapon"]["implement_id"] == "tianxia.mortal.weapon.qiang"
    on_hit = typed["effects"][0]["on_hit"]
    damage = next(e for e in on_hit if e["type"] == "damage")
    assert damage.get("weapon_damage") is True


def test_spear_thrust_hit_marks_the_target_with_every_choice():
    bundle = _bundle("tianxia.aspect.spear", ["SPEAR_BASE_SPEAR_THRUST"], SPEAR_KIT)
    engine = _engine(bundle)
    foe = engine.state.actors[FOE]
    for _attempt in range(10):
        _ready(engine)
        _use(engine, "Spear Thrust: Push Target")
        if bears_mark(foe, ME, "Spear Intent"):
            break
    assert bears_mark(foe, ME, "Spear Intent")


def test_intercepting_thrust_now_costs_a_resource():
    """'1 Spear Resource' never resolved to a real cost (the whole reaction was free); confirms it now spends
    the character's own primary pool."""
    bundle = _bundle("tianxia.aspect.spear", ["tianxia.talent.spear.intercepting_thrust_reaction_when_a_foe_enters_your_spear_line_or_moves_10_ft_toward_you_adjacent_ally_1_resource_or_focus"], SPEAR_KIT)
    reaction = next(r for r in bundle["typed_reactions"] if r.get("name") == "Intercepting Thrust")
    assert reaction["costs"][0] == {"resource_id": "resource:core.stamina", "amount": 1}  # it used to be []


# ------------------------------------------------------------------------------------------------ Bible outcomes (OLDDATAODRC21F1)


def _spear_bundle(talents, *, cl=10, dc=50):
    """A Spear bundle whose save DC is forced (50: the foe fails; -50: the foe succeeds) and fought
    against a stock foe whose AC it cannot miss, so one use decides the save branch."""
    sheet = {**BASE_SHEET,
             "identity": {**BASE_SHEET["identity"], "cultivation_level": cl},
             "ability_scores_and_statistics": {**BASE_SHEET["ability_scores_and_statistics"],
                                               "technique_save_dc": dc},
             "equipment": [SPEAR_KIT],
             "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.spear"],
                                     "learned_talent_record_ids": talents}}
    return compile_character(sheet, actor_id=ME)


def _stock_foe(engine):
    foe = engine.state.actors[FOE]
    foe.maximum_hp = foe.current_hp = 2000
    foe.armor_class = 1
    return foe


def _prone(actor):
    return any("prone" in condition.condition_id for condition in actor.conditions.values())


def test_dragon_spear_charge_failed_save_knocks_prone_pushes_10ft_and_scales_at_cl11():
    """Bible 68_spear.md Dragon-Spear Charge: a failed Strength save is knocked Prone AND pushed 10 ft
    (both, not a choice), and the strike's extra damage has grown at CL 11."""
    engine = _engine(_spear_bundle(["tianxia.talent.spear.charges_nets_spear_light#dragon_spear_charge"], cl=11, dc=50))
    foe = _stock_foe(engine)
    start = (foe.position.x, foe.position.y)
    _use(engine, "Dragon-Spear Charge")
    assert _prone(foe)
    assert (foe.position.x, foe.position.y) == (start[0] + 2, start[1])  # pushed 10 ft away
    assert any(roll.expression.startswith("4d8") for roll in engine.rolls)


def test_dragon_spear_charge_successful_save_is_not_prone_or_pushed():
    engine = _engine(_spear_bundle(["tianxia.talent.spear.charges_nets_spear_light#dragon_spear_charge"], cl=11, dc=-50))
    foe = _stock_foe(engine)
    start = (foe.position.x, foe.position.y)
    _use(engine, "Dragon-Spear Charge")
    assert not _prone(foe)
    assert (foe.position.x, foe.position.y) == start


PINNING_INTENT = "Spear Thrust: Push Target + Pinning Strike: Apply Spear Intent"
PINNING_TALENTS = ["SPEAR_BASE_SPEAR_THRUST", "tianxia.talent.spear.pinning_strike_1_turn_on_spear_hit_1_resource_or_focus"]


def test_pinning_strike_successful_save_leaves_only_the_thrusts_own_spear_intent():
    """Bible 68_spear.md: the Spear Thrust hit itself marks until the start of your next turn; a successful Dexterity
    save against Pinning Strike does not extend it."""
    engine = _engine(_spear_bundle(PINNING_TALENTS, dc=-50))
    foe = _stock_foe(engine)
    _use(engine, PINNING_INTENT)
    assert bears_mark(foe, ME, "Spear Intent")
    assert [c.expires_on for c in foe.conditions.values()] == ["START_OF_MARKER_NEXT_TURN"]


def test_pinning_strike_failed_save_applies_intent_through_end_of_next_turn():
    """Bible 68_spear.md Pinning Strike, fourth choice: a failed save extends Spear Intent through the
    end of next turn (the compiled duration kind, not the base Intent's start-of-next-turn)."""
    bundle = _spear_bundle(PINNING_TALENTS, dc=50)
    row = next(r for r in bundle["action_catalog"] if r["display_name"] == PINNING_INTENT)
    stack, mark = [row["parameters"]["typed"]], None
    while stack and mark is None:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get("type") == "mark" and node.get("mark") == "Spear Intent":
                mark = node
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    assert mark is not None and mark["duration"] == {"kind": "until_end_of_next_turn"}
    engine = _engine(bundle)
    foe = _stock_foe(engine)
    _use(engine, PINNING_INTENT)
    assert bears_mark(foe, ME, "Spear Intent")


# ------------------------------------------------------------------------------------------------- Dual Wielding


def test_following_strike_goes_at_a_different_enemy_once_a_lead_attack_has_hit():
    """21_dual_wielding.md: Following Strike, Ambidexterity's ability modifier and Balanced Defense's +2 AC at CL 10."""
    aspect = "tianxia.aspect.dual_wielding"
    bundle = _bundle(aspect, ["TAL_DUAL_WIELDING_AMBIDEXTERITY", "TAL_DUAL_WIELDING_TWIN_WEAPON_TRAINING",
                              "tianxia.talent.dual_wielding.pair_talents_modify_or_replace_paired_strike#following_strike"], DAGGER_PAIR_KIT)
    assert bundle["actor_template"]["armor_class"] == _bundle(aspect, [], DAGGER_PAIR_KIT)["actor_template"]["armor_class"] + 2
    bonus = {row["display_name"]: row["parameters"]["typed"]["weapon"]["damage"]["modifier"] for row in bundle["action_catalog"]
             if "Paired Strike" in row["display_name"]}
    assert (bonus["Bi Shou (Dagger) Paired Strike"], bonus["Bi Shou (Dagger) Paired Strike (Ambidexterity)"]) == (0, 3)

    second = "actor:factory.second_foe"
    engine = Gate4ControllerEngine(ROOT, match_seed="MARTIAL", typed_bundles=(bundle, foe_bundle(cl=bundle["cl"]), foe_bundle(second, cl=bundle["cl"])),
                                   roster_setup={"primary_actor_ids": [ME, FOE, second], "team_by_actor": {ME: "team:a", FOE: "team:b", second: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}, second: {"x": 2, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    for foe in (FOE, second):
        engine.state.actors[foe].armor_class = 1

    def at(name, foe):
        return [c for c in engine.legal_candidates() if c.display_name == name and foe in c.target_ids]

    following = "Bi Shou (Dagger) (copy 2) Following Strike"
    for name in ("Bi Shou (Dagger) attack", "Bi Shou (Dagger) (copy 2) Paired Strike"):
        assert not at(following, second)
        candidate = at(name, FOE)[0]
        engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                           state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids))
    assert at(following, second) and not at(following, FOE)
