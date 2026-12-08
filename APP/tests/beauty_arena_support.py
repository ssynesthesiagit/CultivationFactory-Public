"""Beauty-sphere arena helpers copied verbatim from the moved test_riders_lane3 donor.

Used by test_l3r20_native_context. The donor loaded the APP harness
test_review_sw-athletics by file path; this copy imports it normally.
"""
import importlib

from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_engine import Gate4ControllerEngine

H = importlib.import_module("tests.test_review_sw-athletics")
ME = H.ME
BEAUTY = "tianxia.sphere.beauty"
ALLY = "actor:factory.ally"


def _beauty_arena(talents, *, dc=16, ally=False, foe_at=(4, 6), cl=10, foe_talents=(), ally_beauty=False, extra_spheres=()):
    sheet = H._sheet(BEAUTY, list(talents), H.AXE_KIT, cl=cl, dc=dc)
    sheet["spheres_and_talents"]["sphere_record_ids"].extend(extra_spheres)
    sheet["spheres_and_talents"]["automatic_sphere_component_record_ids"].extend(
        key for key, row in H._mechanics().items() if row.get("kind") == "base_ability" and row.get("sphere_id") in extra_spheres)
    bundles = [compile_character(sheet, actor_id=ME),
               compile_character(H._sheet(BEAUTY if foe_talents else None, list(foe_talents), H.AXE_KIT, dc=50), actor_id=H.FOE)]
    starts, teams = {ME: {"x": 3, "y": 6}, H.FOE: {"x": foe_at[0], "y": foe_at[1]}}, {ME: "team:a", H.FOE: "team:b"}
    if ally:
        bundles.append(compile_character(H._sheet(BEAUTY if ally_beauty else None, [], H.AXE_KIT, dc=dc), actor_id=ALLY))
        starts[ALLY], teams[ALLY] = {"x": 3, "y": 7}, "team:a"
    engine = Gate4ControllerEngine(H.ROOT, match_seed="a", typed_bundles=tuple(bundles), roster_setup={
        "primary_actor_ids": list(starts), "team_by_actor": teams, "starting_positions": starts})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    H._ready(engine)
    return engine


def _act(engine, actor_id, name, target=None, *, destination=None):
    engine.state.current_actor_id = actor_id
    actor = engine.state.actors[actor_id]
    actor.action_available, actor.bonus_action_available, actor.reaction_available = True, True, True
    candidate = next(c for c in engine.legal_candidates() if c.actor_id == actor_id and (c.display_name == name or c.display_name.startswith(name + " at ")) and (target is None or target in (c.target_ids or ()))
                     and (destination is None or c.destination == destination))
    before = len(engine.events)
    engine.execute_intent(ActionIntent(intent_id=f"i-{actor_id}-{name}-{len(engine.events)}", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                         state_version=candidate.state_version, actor_id=actor_id, target_ids=candidate.target_ids, destination=candidate.destination))
    return engine.events[before:]


def _beauty_cast(suffix, name, *, dc=50, ally=True):
    engine = _beauty_arena(["tianxia.talent.beauty." + suffix], dc=dc, ally=ally)
    _act(engine, ME, "Catch the Eye", H.FOE)
    engine._remove_condition(engine.state.actors[H.FOE], "condition:typed.captivated", "test:preparation")
    return engine, _act(engine, ME, name, H.FOE)
