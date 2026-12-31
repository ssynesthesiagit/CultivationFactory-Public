"""Shared compiled-character helpers moved out of tests/test_auto_support.py.

That donor is slated for deletion in the ruthless test cut, but surviving
tests import ``ME``, ``SHEET``, ``_bundle``, ``_engine``, ``compiled``,
``fight`` and ``_do`` from it. The definitions below are verbatim copies of
the donor's, so no survivor imports a test module that is going away. The
donor's own tests are not moved here.
"""

import copy
import json
from pathlib import Path

from combat.factory_compiler import compile_character
from tests.generic_reactions_support import FOE, foe_bundle
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.support"
SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation", "key_ability": "CON"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 30}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 30, "technique_attack_bonus": 8,
    },
    "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.ash"],
                            "learned_talent_record_ids": ["ASH_BASE_ASHFALL", "tianxia.talent.ash.soot_in_the_lungs_ashfall_talent"]},
}


def _bundle(talents, aspect):
    return compile_character({**SHEET, "equipment": [], "aspects_and_talents": {"aspect_record_ids": [aspect], "learned_talent_record_ids": talents}},
                             actor_id=ME)


def _engine(bundle, foe_at=(4, 6), *, foe_cl=None):
    engine = Gate4ControllerEngine(ROOT, match_seed="SUPPORT", typed_bundles=(bundle, foe_bundle(cl=bundle["cl"] if foe_cl is None else foe_cl)),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def compiled(key, cl=20, dc=50, extras=(), pick=None):
    """Kept home for the helper STRIPALL stranded with
    reference/addons/tests/test_review_sw-monkey_style.py: compile one talent
    (with its aspect's base abilities) on the shared SHEET. Used by
    tests/test_mmx38_replacement_help_and_scoring.py."""
    authority = json.loads((ROOT / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']
    aspect = authority[key]['aspect_id']
    bases = [k for k, v in authority.items() if v.get('aspect_id') == aspect and v.get('kind') == 'base_ability']
    return compile_character({**SHEET,
        'equipment': [{'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.' + name, 'quantity': 1} for name in ('jian', 'gun', 'gong_jian')]}}],
        'identity': {**SHEET['identity'], 'cultivation_level': cl},
        'ability_scores_and_statistics': {**SHEET['ability_scores_and_statistics'], 'technique_save_dc': dc,
            'technique_attack_bonus': 40, 'primary_resource': {'name': 'Qi', 'maximum': 100}},
        'aspects_and_talents': {'aspect_record_ids': [aspect],
            'learned_talent_record_ids': list(dict.fromkeys([*bases, key, *extras]))}}, actor_id=ME,
        reaction_plan={"options": {key: pick}} if pick is not None else None)


def fight(key, cl=20, dc=50, extras=(), pick=None):
    """``compiled`` in a live engine, tuned for table-text and scoring reads."""
    bundle = copy.deepcopy(compiled(key, cl, dc, tuple(extras), pick))
    engine = _engine(bundle)
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    me.maximum_hp = me.current_hp = foe.maximum_hp = foe.current_hp = 2000
    foe.armor_class = -50
    me.resources['resource:core.martial_focus'] = 1
    me.resources['resource:core.stamina'] = 100
    me.resource_maximums['resource:core.stamina'] = 100
    return bundle, engine, me, foe


def _do(engine, name, actor=ME):
    candidate = next(c for c in engine.legal_candidates() if c.display_name == name)
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=actor, target_ids=candidate.target_ids,
                                       destination=candidate.destination))
