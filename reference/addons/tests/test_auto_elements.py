"""Wave 2 sphere ownership (owner 2026-09-28, "automate every aspect before another playtest"): Lightning,
Air, Earth, Water, Ice, Magma, Ash, Glass, Wax, Yang, Yin, Stars. Covers the systemic Air "Vector
replacement" merge bug, Earth's Burden Mark grant and Burden the Blade response, the Faultline/Waning
mark caps, Water's Soaked mark, and the stripped bogus wall-object "immunity" effects (Glacier Wall,
Blackglass Rampart)."""

from pathlib import Path

import pytest

from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from combat.typed_executor import bears_mark
from tests.test_carry import KIT
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.elements"
FOE = "actor:factory.elements_foe"


def _bundle(sphere, talents):
    return compile_character({**SHEET, "equipment": [], "spheres_and_talents": {"sphere_record_ids": [sphere], "learned_talent_record_ids": talents}},
                             actor_id=ME)


def _engine(bundle, foe_at=(4, 6)):
    engine = Gate4ControllerEngine(ROOT, match_seed="ELEMENTS", typed_bundles=(bundle,),
                                   roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def _do(engine, name):
    # Cell-targeted abilities (walls, including Blackglass Rampart) read "<name> at x,y". A name that matches
    # more than one legal candidate is refused: taking the first silently picked an arbitrary square.
    matches = [c for c in engine.legal_candidates() if c.display_name.split(" at ")[0] == name]
    assert len(matches) == 1, f"ambiguous: {len(matches)} legal candidates are named {name!r}"
    candidate = matches[0]
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids,
                                       destination=candidate.destination))
    return candidate


def _hit_reliably(engine, name):
    """Force the attack to land (a fixture-strength dagger is unreliable against foes with real ACs)."""
    candidate = next(c for c in engine.legal_candidates() if c.display_name == name)
    typed = engine.action_catalog[candidate.source_definition_id].parameters["typed"]
    typed["numbers"] = {**typed["numbers"], "attack_bonus": 30}
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids,
                                       destination=candidate.destination))












def test_water_lash_soaks_the_target_and_only_moves_it_if_already_soaked():
    bundle = _bundle("tianxia.sphere.water", ["WATER_BASE_WATER_INITIATION", "WATER_BASE_WATER_LASH"])
    engine = _engine(bundle, foe_at=(3, 8))  # 2 squares (10 ft) away so the forced move is visible
    foe = engine.state.actors[AN]
    start_y = foe.position.y
    _hit_reliably(engine, "Water Lash")
    assert bears_mark(foe, ME, "Soaked")
    assert foe.position.y == start_y, "not Soaked before this hit, so no forced move yet"
    engine._system_start_turn()
    _hit_reliably(engine, "Water Lash")
    assert foe.position.y != start_y, "already Soaked, so this hit should move it 5 feet"




def test_burden_the_blade_spends_the_mark_and_disadvantages_the_marked_attacker():
    me_sheet = {**SHEET, "equipment": [{"starting_kit": KIT}],
                "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.earth"],
                                        "learned_talent_record_ids": ["EARTH_BASE_WEIGHT_SEEKING_CLOD", "TAL_EARTH_BURDEN_THE_BLADE"]}}
    foe_sheet = {**SHEET, "equipment": [{"starting_kit": KIT}]}
    mine, theirs = compile_character(me_sheet, actor_id=ME), compile_character(foe_sheet, actor_id=FOE)
    engine = Gate4ControllerEngine(ROOT, match_seed="BLADE", typed_bundles=(mine, theirs),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    foe = engine.state.actors[FOE]
    _hit_reliably(engine, "Weight-Seeking Clod")  # marks the foe with a Burden Mark
    assert bears_mark(foe, ME, "Burden Mark")
    # The foe (now marked) hits ME with its own weapon attack; Burden the Blade should fire off the
    # attack_resolved hook, spending the mark and adding Disadvantage to the foe's next attack.
    engine.state.current_slot_index = engine.state.initiative_order.index(FOE)
    engine.state.current_actor_id = FOE
    engine._system_start_turn()
    attack = next(c for c in engine.legal_candidates() if c.actor_id == FOE and ".weapon." in c.source_definition_id
                  and (engine.action_catalog[c.source_definition_id].range_ft or 5) <= 5 and ME in (c.target_ids or ()))
    typed = engine.action_catalog[attack.source_definition_id].parameters["typed"]
    typed["numbers"] = {**typed["numbers"], "attack_bonus": 30}
    engine.execute_intent(ActionIntent(intent_id="foe-attack", decision_id=attack.decision_id, candidate_id=attack.candidate_id,
                                       state_version=attack.state_version, actor_id=FOE, target_ids=attack.target_ids))
    assert not bears_mark(foe, ME, "Burden Mark"), "the mark should be spent"
    assert any(c.condition_id == "condition:typed.earth_blade_heavy" and c.data.get("weapon") for c in foe.conditions.values()), "Same-weapon disadvantage should be queued for the attacker's next attack"
