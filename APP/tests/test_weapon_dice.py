"""Printed "weapon damage die" (fix/cost-alternatives, from the sw-athletics report): an ability that rolls "the normal weapon
damage die of each weapon in your Qualifying Pair" (Cyclone Cut), "one Bow weapon damage die" (Sun-Chasing Line), "two Draw
Weapon damage dice" (One Breath, Three Horizons) or "one weapon damage die" (Crescent Reaping Circle) carried its damage as
a parser stub or without the weapon's die, so it rolled nothing (or an untyped 1d4).  The authority now types each printed die
``dice.weapon`` with the printed count and a ``dice.weapon_group`` naming whose die it is; combat/factory_compiler._weapon_dice
fills in that weapon's die size.

Cyclone Cut's roll and its half damage on a successful save are run through the engine (the technique DC forces the save:
50 fails it, -40 passes it).  Its exact live roll (one die of each readied pair weapon, rolled separately) was the stripped
zz_dual_wielding add-on's behaviour (STRIPALL accepted debt); the generic engine instead rolls the pair count of the
smaller die as one combined roll, as the tests below pin.  The other features are typed "passive" and compile to no
action yet, so the compiler step is run directly on a row made from their typed effects.
"""

import copy
import json
from functools import lru_cache
from pathlib import Path

import pytest

import combat.factory_compiler as factory_compiler
from combat.factory_compiler import _walk, _weapon_dice, compile_character
from combat.gate2_runtime_models import ActionDefinition, ActionIntent, EconomyKind
from combat.gate4_engine import Gate4ControllerEngine
from tests.generic_reactions_support import FOE, foe_bundle
from tests.tabletop_support import LEFT, table_fight

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.dice"
DUAL = "tianxia.aspect.dual_wielding"
CYCLONE = "tianxia.talent.dual_wielding.cyclone_cut_realm_evolution"
FAIL, PASS = 50, -40  # technique save DC that makes the foe fail / succeed every save
SUN_CHASING = "tianxia.subpath.body.sun_piercing_bow_body.feature.sun_chasing_line"
ONE_BREATH = "tianxia.subpath.body.still_water_draw_body.feature.one_breath_three_horizons"
CRESCENT = "tianxia.subpath.body.white_heron_crescent_body.feature.crescent_reaping_circle"


# ------------------------------------------------------------------------------------------------------- harness


@lru_cache(maxsize=2)
def _load_mechanics(path):
    return json.loads(Path(path).read_bytes())["mechanics"]


def _mechanics():
    return _load_mechanics(str(factory_compiler.TYPED_AUTHORITY))


def _weapon_dice_of(key):
    """[(count, group, formula)] of the weapon-die damage effects of a mechanic, wherever they nest."""
    return [(effect["dice"]["count"], effect["dice"].get("weapon_group"), effect.get("formula"))
            for effect in _walk(_mechanics()[key]["effects"]) if isinstance(effect.get("dice"), dict) and effect["dice"].get("weapon")]


def _kit(*item_ids):
    return {"starting_kit": {"items": [{"item_id": f"tianxia.mortal.weapon.{item}", "name": item, "quantity": 1} for item in item_ids]}}


def _bundle(items, *, dc):
    bases = [key for key, mech in _mechanics().items() if mech.get("aspect_id") == DUAL and mech.get("kind") == "base_ability"]
    sheet = {
        "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Body Refining", "key_ability": "STR"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 16, "modifier": 3} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Stamina", "maximum": 60}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 80},
            "speed": {"walking_ft": 30}, "technique_save_dc": dc, "technique_attack_bonus": 8,
        },
        "path_and_subpath": {"path_record_ids": ["tianxia.path.body_refining"]},
        "equipment": [_kit(*items)],
        "aspects_and_talents": {"aspect_record_ids": [DUAL], "learned_talent_record_ids": [CYCLONE], "automatic_aspect_component_record_ids": bases},
    }
    return compile_character(sheet, actor_id=ME)


def _cyclone_cut(items, *, dc):
    """Use Cyclone Cut on an adjacent foe: (the damage rolls, the damage types committed, hit points the foe lost, what the actor spent)."""
    bundle = _bundle(items, dc=dc)
    engine = Gate4ControllerEngine(ROOT, match_seed="DICE", typed_bundles=(bundle, foe_bundle()),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    me.action_available, me.bonus_action_available, me.reaction_available = True, True, True
    matches = [c for c in engine.legal_candidates() if c.display_name == "Cyclone Cut"]
    assert matches, f"Cyclone Cut is not a legal action; legal: {sorted(c.display_name for c in engine.legal_candidates())}"
    candidate, hp, before, mark = matches[0], foe.current_hp, dict(me.resources), len(engine.events)
    engine.execute_intent(ActionIntent(intent_id="i-cyclone", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids or (FOE,),
                                       destination=candidate.destination))
    events = engine.events[mark:]
    rolled = [e.payload for e in events if e.event_type == "DAMAGE_ROLLED"]
    committed = [e.payload["damage_type"] for e in events if e.event_type == "DAMAGE_COMMITTED"]
    spent = {key.split(".")[-1]: before[key] - value for key, value in me.resources.items() if before[key] != value}
    return rolled, committed, hp - foe.current_hp, spent


def _weapon(item, sides, *, count=1, damage_type="SLASHING", melee=True, ranged=False, thrown=False, pairable=False):
    """A carried weapon: its ``weapon_kinds`` entry and its attack row, as the compiler builds them."""
    action_id = f"action:typed.dice.weapon.{item}"
    kind = {"action_id": action_id, "name": item, "item_id": f"tianxia.mortal.weapon.{item}", "melee": melee, "ranged": ranged,
            "thrown": thrown, "proficient": True, "pairable": pairable}
    row = ActionDefinition(source_definition_id=action_id, display_name=f"{item} attack", owner_id=ME, economy=EconomyKind.ACTION,
                           resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=5,
                           parameters={"typed": {"effects": [], "weapon": {"damage": {"count": count, "sides": sides, "modifier": 3},
                                                                           "damage_type": damage_type, "damage_types": [damage_type]}}})
    return kind, row


def _compiled(key, *weapons):
    """The ability of ``key`` after _weapon_dice, for a character carrying these weapons: (its weapon dice as (count, sides), the row)."""
    feature = ActionDefinition(source_definition_id="action:typed.dice.feature", display_name=key.rsplit(".", 1)[-1], owner_id=ME,
                               economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=5,
                               parameters={"typed": {"effects": copy.deepcopy(_mechanics()[key]["effects"]), "numbers": {"cl": 14, "pb": 4, "key_mod": 3},
                                                     "duration": {"kind": "instant"}, "riders": []}, "expected_damage": 0})
    kinds = [kind for kind, _ in weapons]
    row = _weapon_dice([feature, *(weapon for _, weapon in weapons)], kinds, _mechanics())[0]
    dice = [(effect["dice"]["count"], effect["dice"]["sides"]) for effect in _walk(row.parameters["typed"]["effects"])
            if isinstance(effect.get("dice"), dict) and effect["dice"].get("weapon")]
    return dice, row


# ----------------------------------------------------------------------------------------- what the authority types


def test_the_printed_weapon_dice_are_typed_with_their_count_and_whose_die_they_are():
    """Each mechanic rolls the printed number of the named weapon's die, the Constitution modifier once, beside its own dice."""
    assert _weapon_dice_of(CYCLONE) == [(2, "pair", "none")]  # each weapon of the pair once, added together
    assert _weapon_dice_of(SUN_CHASING) == [(1, "bow", "none")]  # the 4d8 effect carries the Constitution modifier
    assert _weapon_dice_of(ONE_BREATH) == [(2, "melee", "none")]  # two Draw Weapon dice
    assert _weapon_dice_of(CRESCENT) == [(1, "polearm", "key_ability_modifier")]  # this effect carries the Constitution modifier
    for key in (CYCLONE, SUN_CHASING, ONE_BREATH, CRESCENT):
        assert _mechanics()[key]["typing_status"] == "reviewed_final", key


def test_every_weapon_group_the_authority_names_is_one_the_compiler_knows():
    """A misspelt ``weapon_group`` would silently leave the authority's placeholder d4 in place."""
    known = set(factory_compiler._weapon_rules()["proficiency"]["groups"]) | {"melee", "pair"}
    named = {effect["dice"]["weapon_group"] for mechanic in _mechanics().values() for effect in _walk(mechanic.get("effects") or [])
             if isinstance(effect.get("dice"), dict) and effect["dice"].get("weapon_group")}
    assert {"pair", "bow", "melee", "polearm"} <= named <= known


# ---------------------------------------------------------------------------------------------------------- Cyclone Cut


@pytest.mark.parametrize("items,expression", [
    (("duan_jian", "fu"), "2d6+0"),  # two d6 weapons
    (("duan_jian", "bi_shou"), "2d4+0"),  # d6 and d4: the smaller die for both
    (("hu_die_dao",), "2d6+0"),  # one Paired weapon is its own twin
    (("emei_ci",), "2d4+0"),
], ids=["jian+fu", "jian+bi-shou", "hu-die-dao", "emei-ci"])
def test_cyclone_cut_rolls_two_dice_of_the_pairs_smaller_die(items, expression):
    """"Roll the normal weapon damage die of each weapon in your Qualifying Pair once and add the results together. Failed Save:
    The creature takes Bludgeoning damage equal to the total."  The typed core on main rolls the pair's smaller die twice
    (factory_compiler._weapon_dice), so the roll is never more than printed; the exact readied-pair rolls were the stripped
    zz_dual_wielding add-on.  It used to roll an untyped 1d4 (the placeholder die of a parser stub)."""
    rolled, committed, lost, spent = _cyclone_cut(items, dc=FAIL)
    assert [roll["expression"] for roll in rolled] == [expression]
    assert rolled[0]["modifier"] == 0  # "Cyclone Cut does not add your ability modifier"
    assert committed == ["BLUDGEONING"] and spent == {"martial_focus": 1}
    assert lost == rolled[0]["total"]


def test_cyclone_cut_deals_half_on_a_successful_save():
    """"Successful Save: The creature takes half as much damage."  The generic engine rolls the pair as one combined
    roll (2d6+0 for duan_jian+fu); rolling each weapon's own die separately was the stripped add-on's behaviour."""
    rolled, committed, lost, spent = _cyclone_cut(("duan_jian", "fu"), dc=PASS)
    assert [roll["expression"] for roll in rolled] == ["2d6+0"] and committed == ["BLUDGEONING"]
    assert spent == {"martial_focus": 1}
    assert lost == sum(roll["total"] for roll in rolled) // 2


# ------------------------------------------------------------------------------------- the compiler step, per feature


def test_sun_chasing_line_rolls_the_bows_die_not_the_biggest_thrown_die():
    """"one Bow weapon damage die": the Gong Jian's d8, though a thrown javelin carried beside it is a d12."""
    dice, row = _compiled(SUN_CHASING, _weapon("gong_jian", 8, damage_type="PIERCING", melee=False, ranged=True),
                          _weapon("javelin", 12, damage_type="PIERCING", melee=True, ranged=True, thrown=True))
    assert dice == [(1, 8)]
    assert row.parameters["expected_damage"] > 0  # the combat AI sees the bigger die (the placeholder d4 was counted before)


def test_crescent_reaping_circle_rolls_the_polearms_die():
    """"one weapon damage die" of "the integrated Polearm": the Guandao's d10 though a Jian carried beside it is a d12."""
    dice, _ = _compiled(CRESCENT, _weapon("jian", 12), _weapon("guandao_yanyuedao", 10))
    assert dice == [(1, 10)]


def test_one_breath_rolls_two_dice_of_the_biggest_melee_weapon():
    """"two Draw Weapon damage dice": the sheet does not record which weapon is drawn, so the biggest melee weapon carried."""
    dice, _ = _compiled(ONE_BREATH, _weapon("jian", 6), _weapon("guandao_yanyuedao", 10), _weapon("gong_jian", 12, melee=False, ranged=True))
    assert dice == [(2, 10)]  # the bow, a ranged-only weapon, is not a Draw Weapon


def test_generic_pair_roll_uses_the_smaller_die_for_both_dice():
    """The generic pair roll uses the smaller die for both dice (conservative when they differ); rolling each
    readied pair weapon's own die at execution was the stripped zz_dual_wielding add-on's (accepted debt)."""
    dice, _ = _compiled(CYCLONE, _weapon("jian", 8, pairable=True), _weapon("duan_jian", 6, pairable=True), _weapon("bi_shou", 4, pairable=True),
                        _weapon("da_dao", 12))
    assert dice == [(2, 6)]
    equal, _ = _compiled(CYCLONE, _weapon("jian", 6, pairable=True), _weapon("duan_jian", 6, pairable=True))
    assert equal == [(2, 6)]


def test_no_weapon_of_the_named_group_leaves_the_authoritys_die_and_the_scoring_alone():
    dice, row = _compiled(SUN_CHASING, _weapon("jian", 8))  # no bow
    assert dice == [(1, 4)] and row.parameters["expected_damage"] == 0
    dice, _ = _compiled(CRESCENT)  # no weapon at all
    assert dice == [(1, 4)]


# --------------------------------------------------------------- borrowed weapon riders, until held

DAGGER = {"starting_kit": {"items": [
    {"item_id": "tianxia.mortal.weapon.bi_shou", "name": "Bi Shou (Dagger)", "quantity": 1}]}}


def test_borrowed_weapon_riders_are_not_offered_until_held(tmp_path):
    combat, table, mid = table_fight(tmp_path, ["tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#nullifying_strike"], cl=5,
                                      primary="Stamina", kit=DAGGER)
    engine = combat._load_session(mid).engine
    borrowed = [a for a in engine.action_catalog.values() if a.owner_id == LEFT
                and a.parameters.get("requires_held_weapon")
                and (a.parameters.get("typed") or {}).get("attack_modifier_loadout")]
    assert borrowed
    settings = [a for a in engine.action_catalog.values() if a.owner_id == LEFT
                and (a.parameters.get("attack_modifier_setting") or {}).get("family")
                in {a.source_definition_id for a in borrowed}]
    assert settings
    assert all(a.parameters.get("requires_held_weapon") for a in settings)
    state = table.state(mid)
    sources = {g["source_definition_id"] for g in state["menu"]["actions"]}
    assert not sources.intersection(a.source_definition_id for a in settings)
    assert not {a.source_definition_id for a in borrowed} & {
        e["base"] for e in state["shapes"].get(LEFT, [])}
    own = [a for a in engine.action_catalog.values() if a.owner_id == LEFT
           and ".weapon.bi_shou" in a.source_definition_id
           and not a.parameters.get("requires_held_weapon")]
    assert any(a.source_definition_id in sources for a in own if a.source_definition_id.endswith(".weapon.bi_shou"))
    assert any(a.source_definition_id in sources for a in own if a.source_definition_id.endswith(".weapon.bi_shou#thrown"))
    assert any((a.parameters.get("attack_modifier_setting") or {}).get("family") in
               {b.source_definition_id for b in own} and a.source_definition_id in sources
               for a in engine.action_catalog.values())
    # The settings re-render path (no live menu) must make the same possession decision.
    from combat.critical_attacks import presentation
    rendered = {}
    presentation(None, engine, rendered)
    families = {row["base"] for row in rendered.get(LEFT, [])}
    assert not {a.source_definition_id for a in borrowed} & families
    assert {a.source_definition_id for a in own} & families
