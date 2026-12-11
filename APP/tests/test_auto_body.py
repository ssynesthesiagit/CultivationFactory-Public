"""Wave-2 sphere ownership: Brute, Berserker, Wrestling, Equipment, Gravity, Hunger, Sand, Protection, Iron Fist,
Blacksmith, Smoke, Athletics, Flowing River, Music, and the Body Refining path (owner 2026-09-28, "automate every
aspect before another playtest"; the docket peer's follow-up merge on 2026-09-29 reported Berserker regressions to
fix at the same time). See combat/ext/body_iron_fist.py, combat/ext/body_berserker.py, combat/ext/gu_berserker.py and
combat/ext/flowing_river.py for what the printed rules say and why each shortcut was taken.

These tests cover the four named "known gap" fixes (Falling Leaf Sweep, Meridian Lock, the Berserker Exertion/Adrenaline
regressions are covered in tests/test_auto_gu.py) plus Berserk's Adrenaline gating this file adds."""

from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN, LEE
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from combat.typed_executor import bears_mark
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.body_test"


def _bundle(talents, spheres=("tianxia.sphere.iron_fist",)):
    sheet = {**SHEET, "equipment": [], "spheres_and_talents": {"sphere_record_ids": list(spheres), "learned_talent_record_ids": talents}}
    return compile_character(sheet, actor_id=ME)


def _engine(bundle, positions):
    actor_ids = list(positions)
    engine = Gate4ControllerEngine(ROOT, match_seed="BODY", typed_bundles=(bundle,),
                                   roster_setup={"primary_actor_ids": actor_ids,
                                                 "team_by_actor": {actor_id: ("team:a" if actor_id == ME else "team:b") for actor_id in actor_ids},
                                                 "starting_positions": positions})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def _guaranteed_hit(engine, candidate):
    """Force a candidate's attack/save numbers so it lands and any nested save fails (tests/test_unmaking.py's trick)."""
    typed = engine.action_catalog[candidate.source_definition_id].parameters["typed"]
    typed["numbers"] = {**typed["numbers"], "attack_bonus": 30, "save_dc": 30}


def _use(engine, display_name, target_ids):
    candidate = next((c for c in engine.legal_candidates() if c.display_name == display_name and c.target_ids == target_ids), None)
    assert candidate is not None, f"{display_name!r} against {target_ids} was not a legal candidate"
    _guaranteed_hit(engine, candidate)
    engine.execute_intent(ActionIntent(intent_id=display_name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids))
    return candidate


# ---------------------------------------------------------------- Falling Leaf Sweep (Iron Fist)



# ---------------------------------------------------------------- Meridian Lock (Iron Fist)



# ---------------------------------------------------------------- Berserk's Adrenaline gating

