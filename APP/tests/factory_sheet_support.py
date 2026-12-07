"""Pure-data sheet constants shared by the factory tests.

Copied from the retired factory-compiler add-on test when the add-on came out of the game.
SHEET and ACTOR are plain data; _weapons_of compiles a sheet with chosen weapons and _duel seats the
compiled character across from a foe. Used by the factory, tabletop, insight, status-text and
damage-defense tests.
"""
import copy
import json
from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN

ROOT = Path(__file__).resolve().parents[1]
ACTOR = "actor:factory.test"
SHEET = {
    "identity": {"display_name": "Test Cultivator", "cultivation_level": 17, "proficiency_bonus": 6, "key_ability": "CON"},
    "ability_scores_and_statistics": {
        "abilities": json.dumps([{"ability": a, "modifier": m, "score": 10 + 2 * m} for a, m in
                                 (("STR", 4), ("DEX", 2), ("CON", 4), ("INT", 0), ("WIS", 0), ("CHA", 0))]),
        "armor_class": json.dumps({"base_value": 14}), "hit_points": json.dumps({"maximum": 120}),
        "initiative": json.dumps({"bonus": 2}), "speed": json.dumps({"walking_ft": 30}),
        "primary_resource": json.dumps({"name": "Stamina", "maximum": 40}),
        "technique_attack_bonus": 10, "technique_save_dc": 18,
    },
    "spheres_and_talents": {
        "sphere_record_ids": ["tianxia.sphere.brute", "tianxia.sphere.sabers"],
        "learned_talent_record_ids": ["TAL_BRUTE_MOUNTAIN_MOVING_PALM", "tianxia.talent.sabers.forward_cut"],
    },
    "equipment": [{"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao"}]}}],
}


def factory_sheet():
    return copy.deepcopy(SHEET)


def _weapons_of(items, paths=("tianxia.path.qi_cultivation",), extra_ids=(), strength=None, features=(), spheres=()):
    abilities = [{"ability": a, "modifier": m, "score": 10 + 2 * m} for a, m in (("STR", 4), ("DEX", 2), ("CON", 4), ("INT", 0), ("WIS", 0), ("CHA", 0))]
    if strength is not None:
        abilities[0] = {"ability": "STR", "modifier": (strength - 10) // 2, "score": strength}
    sheet = {**SHEET, "equipment": [{"starting_kit": {"items": [{"item_id": item} for item in items]}}],
             "ability_scores_and_statistics": {**SHEET["ability_scores_and_statistics"], "abilities": json.dumps(abilities)},
             "path_and_subpath": {"path_record_ids": list(paths), "path_feature_record_ids": list(features)},
             "spheres_and_talents": {**SHEET["spheres_and_talents"], "automatic_sphere_component_record_ids": list(extra_ids)}}
    bundle = compile_character(sheet, actor_id=ACTOR, granted_spheres=list(spheres))
    return bundle, {row["source_definition_id"].split(".weapon.")[-1]: row for row in bundle["action_catalog"]
                    if ".weapon." in row["source_definition_id"] and not row["source_definition_id"].endswith(".pickup")}


def _duel(bundle, seed, *, gap=1):
    engine = Gate2Engine(ROOT, match_seed=seed, typed_bundles=(bundle,),
                         roster_setup={"primary_actor_ids": [ACTOR, AN], "team_by_actor": {ACTOR: "team:a", AN: "team:b"}})
    me, foe = engine.state.actors[ACTOR], engine.state.actors[AN]
    me.position, foe.position = me.position.model_copy(update={"x": 3, "y": 6}), foe.position.model_copy(update={"x": 3 + gap, "y": 6})
    engine.state.current_actor_id = ACTOR
    return engine, me, foe
