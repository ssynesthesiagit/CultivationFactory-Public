"""Shared bundle compiler for the C8 recovery test.

Copied verbatim from the donor test modules moved to reference/addons/tests
(test_auto_h3_life._bundle/DEATHLESS, via test_auto_lane2._sheet/_mechanics/KIT),
so the staying recovery test keeps the same compiled-bundle contract without
importing a moved test module. Used by test_riders_c8_recovery.py (and,
through it, test_sol123_regressions.py's _recovery_case import).
"""
import json
from functools import lru_cache

import combat.factory_compiler as factory_compiler
from combat.factory_compiler import compile_character

DEATHLESS = "TAL_BERSERKER_DEATHLESS"
KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}]}}


@lru_cache(maxsize=4)
def _load_mechanics(path):
    return json.loads(open(path, "rb").read())["mechanics"]


def _mechanics():
    return _load_mechanics(str(factory_compiler.TYPED_AUTHORITY))


def _sheet(sphere, talents, *, cl=10, dc=16, path="Body Refining", extra_spheres=(), owned_extra=()):
    spheres = [sphere, *extra_spheres] if sphere else list(extra_spheres)
    bases = [key for key, mech in _mechanics().items() if mech.get("sphere_id") in spheres and mech.get("kind") == "base_ability"]
    return {
        "identity": {"proficiency_bonus": 4, "cultivation_level": cl, "path": path, "key_ability": "STR"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 16, "modifier": 3} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Stamina", "maximum": 60}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 80},
            "speed": {"walking_ft": 30}, "technique_save_dc": dc, "technique_attack_bonus": 8,
        },
        "path_and_subpath": {"path_record_ids": ["tianxia.path.body_refining"]},
        "equipment": [KIT],
        "spheres_and_talents": {"sphere_record_ids": spheres, "learned_talent_record_ids": [*talents, *owned_extra],
                                "automatic_sphere_component_record_ids": bases},
    }


def _bundle(actor, sphere=None, talents=(), **kw):
    return compile_character(_sheet(sphere, list(talents), **kw), actor_id=actor)
