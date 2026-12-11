"""Lingfeng Ironclad's typed-data automation (owner 2026-09-28): Iron Fist Flurry's bonus-action strike,
Iron Forearm Guard's Opened-on-zero, Fists Ring Like Bells' Disadvantage-if-Opened save, and Blind the Line's
compiled Smoke Responses reaction.

The Crane-Step/Hammer-and-Anvil cross-hit tests, the Place Smoke Trace / Follow the Soot / Slip the Chimney
Path tests, and the Set Edge / Fit Armor tests were removed (MAINREDMUSE8): they tested behaviour that lived
only in the stripped add-ons reference/addons/combat/ext/ironclad_iron_fist.py, ironclad_smoke.py and
ironclad_blacksmith.py (STRIPALL, accepted debt)."""

from pathlib import Path

from combat import typed_reactions
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from combat.typed_executor import bears_mark
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.ironclad_test"

IRON_FIST_TALENTS = ["TAL_IRON_FIST_IRON_FIST_TRAINING", "TAL_IRON_FIST_IRON_FIST_FLURRY", "TAL_IRON_FIST_IRON_FOREARM_GUARD",
                     "TAL_IRON_FIST_EMPTY_PALM_STOPS_THE_BLADE", "TAL_IRON_FIST_FISTS_RING_LIKE_BELLS",
                     "TAL_IRON_FIST_CRANE_STEP_COMBINATION", "TAL_IRON_FIST_HAMMER_AND_ANVIL_RHYTHM"]
SMOKE_TALENTS = ["SMOKE_BASE_SMOKE_VEIL", "SMOKE_BASE_SMOKE_TRACE", "SMOKE_BASE_SMOKE_RESPONSES"]


def _bundle(talents, spheres=("tianxia.sphere.iron_fist",)):
    sheet = {**SHEET, "equipment": [], "identity": {**SHEET["identity"], "cultivation_level": 10},
             "spheres_and_talents": {"sphere_record_ids": list(spheres), "learned_talent_record_ids": talents}}
    return compile_character(sheet, actor_id=ME)


def _engine(bundle, foe_at=(4, 6)):
    engine = Gate4ControllerEngine(ROOT, match_seed="IRONCLAD", typed_bundles=(bundle,),
                                   roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def test_iron_fist_flurry_is_a_bonus_action_variant_costing_martial_focus():
    bundle = _bundle(IRON_FIST_TALENTS)
    flurry = next(row for row in bundle["action_catalog"] if row["display_name"] == "Unarmed Strike (Iron Fist) + Iron Fist Flurry")
    assert flurry["economy"] == "BONUS_ACTION"
    assert dict(flurry["costs"] or [])["resource:core.martial_focus"] == 1
    modifier = next(row for row in bundle["modifiers"] if row["name"] == "Iron Fist Flurry")
    assert modifier["status"] == "applied"


def _hit_then_damage(engine, attacker, target, pending):
    """The real two-checkpoint sequence a melee hit runs through (combat/typed_reactions.py): on_attack_hit first
    (where a "hit"-kind reaction like Iron Forearm Guard parks its flat reduction, since no damage is rolled
    yet), then on_damage (where the parked reduction is actually subtracted from the rolled amount). Iron Forearm
    Guard is kind "hit", not "damaged", so on_damage alone never offers it."""
    target.reaction_available = True
    typed_reactions.on_attack_hit(engine, attacker, target, {"range_ft": None}, total=50, natural=10, effective_ac=10)
    target.reaction_available = True
    return typed_reactions.on_damage(engine, target, pending, reaction_depth=0, source_definition_id="test:attack", source_actor_id=attacker.entity_id)


def test_iron_forearm_guard_opens_the_attacker_only_when_it_zeroes_the_damage():
    """Drives the real on_attack_hit/on_damage checkpoint pair (rather than the full AI attack pipeline, whose
    dice make a reliable zero-damage hit hard to arrange) to isolate the only_if_zero mechanism this task added
    to typed_reactions.py for Iron Forearm Guard's "becomes Opened" clause -- and its reclassification from kind
    ally_hit (which could never fire for Lingfeng's own defense) to kind hit."""
    engine = _engine(_bundle(IRON_FIST_TALENTS))
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    reduced = _hit_then_damage(engine, foe, me, pending=1)
    assert reduced == 0, "Iron Forearm Guard's PB + Iron Fist ability modifier reduction should zero a 1-point hit"
    assert bears_mark(foe, ME, "Opened"), "reducing the damage to 0 should Open the attacker"

    # A hit NOT reduced to 0 must not Open the attacker as a side effect.
    engine2 = _engine(_bundle(IRON_FIST_TALENTS))
    me2, foe2 = engine2.state.actors[ME], engine2.state.actors[AN]
    remaining = _hit_then_damage(engine2, foe2, me2, pending=200)
    assert remaining > 0
    assert not bears_mark(foe2, ME, "Opened")


def test_fists_ring_like_bells_carries_disadvantage_if_marked_opened():
    bundle = _bundle(IRON_FIST_TALENTS)
    bells = next(row for row in bundle["action_catalog"] if row["display_name"] == "Fists Ring Like Bells")
    save = next(e for e in bells["parameters"]["typed"]["effects"] if e.get("type") == "save")
    assert save.get("disadvantage_if_marked") == "Opened"


def test_blind_the_line_compiles_as_a_reaction_off_smoke_responses():
    bundle = _bundle(SMOKE_TALENTS, spheres=("tianxia.sphere.smoke",))
    reaction = next((row for row in bundle["typed_reactions"] if row.get("feature_id") == "SMOKE_BASE_SMOKE_RESPONSES"), None)
    assert reaction is not None and reaction.get("kind") == "attacked"


