"""Hazard-context helpers copied verbatim from the moved test_combat_ai_slices donor.

Used by test_combat_ai_slices_round2. The donor's add-on reviews stay retired.
"""
from pathlib import Path

from combat.gate4_context import build_decision_context
from combat.gate4_policy import PolicyLibrary
from tests.test_zones import AN, OWNER, SHEET

ROOT = Path(__file__).resolve().parents[1]


def context(engine, actor_id=AN):
    engine.state.current_actor_id = actor_id
    engine.state.current_slot_index = engine.state.initiative_order.index(actor_id)
    policy, _ = PolicyLibrary(ROOT).for_actor(actor_id)
    return build_decision_context(engine, policy, for_ai=True)


def hazard_engine(*, battlefield=None, positions=None, seed='AI-SLICES', rounds=2):
    from combat.factory_compiler import compile_character
    from combat.gate4_engine import Gate4ControllerEngine
    sheet = {**SHEET, 'spheres_and_talents': {'sphere_record_ids': ['tianxia.sphere.fire'],
             'learned_talent_record_ids': ['FIRE_BASE_CONFLAGRATION']}}
    return Gate4ControllerEngine(ROOT, match_seed=seed, maximum_rounds=rounds,
        typed_bundles=(compile_character(sheet, actor_id=OWNER),), battlefield=battlefield,
        roster_setup={'primary_actor_ids': [OWNER, AN],
            'team_by_actor': {OWNER: 'team:a', AN: 'team:b'},
            'starting_positions': positions or {OWNER: {'x': 3, 'y': 6}, AN: {'x': 13, 'y': 6}}})
