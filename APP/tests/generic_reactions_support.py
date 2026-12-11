"""Generic-reaction fixtures shared by APP tests and tools.

Re-homed verbatim from the generic-reactions donor test (moved to
reference/addons/tests/ in REFHELPB2) for its remaining APP users:
tests/test_insights_are_chosen.py, tests/test_typed_amount_contract.py
and tools/compare_anchor_ai.py. Imports nothing under reference/.
"""
from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ compiler
def _mechanic(key: str, name: str, economy: str, effects: list, *, trigger: str | None = None,
             modifier: dict | None = None, cost: list | None = None) -> dict:
    return {"mechanic_id": key, "name": name, "sphere_id": "tianxia.sphere.test", "kind": "talent",
            "activation": {"economy": economy, "trigger": trigger}, "effects": effects, "riders": [],
            "range": None, "area": None, "duration": {"kind": "instant"}, "cost": cost or [],
            **({"modifier": modifier} if modifier else {})}


AUTHORITY = {"mechanics": {
    "GUARD_REFLEX": _mechanic("GUARD_REFLEX", "Guard Reflex", "reaction",
        [{"type": "ac_bonus", "amount": 5}], trigger="A creature hits you with a melee attack"),
    "IRON_SKIN": _mechanic("IRON_SKIN", "Iron Skin", "reaction",
        [{"type": "resistance", "damage_types": ["fire"]}], trigger="You take damage",
        cost=[[{"resource": "cp", "amount": 2}]]),
    "RIPOSTE": _mechanic("RIPOSTE", "Riposte", "reaction",
        [{"type": "damage", "dice": {"count": 1, "sides": 6}, "damage_types": ["force"], "applies_to": "attacker"}],
        trigger="A creature misses you with a melee attack"),
    "WARD_STANCE": _mechanic("WARD_STANCE", "Ward Stance", "reaction",
        [{"type": "ac_bonus", "amount": 2}], trigger="A creature makes an attack roll against you"),
    "WARD_MASTERY": _mechanic("WARD_MASTERY", "Ward Mastery", "passive", [], modifier={
        "targets": ["Ward Stance"], "scope": "named", "when": "use", "optional": False, "limit": "none",
        "effects": [{"type": "condition", "condition": "reaction_denied", "applies_to": "attacker"}]}),
}}
REACTOR = "actor:factory.generic_reactor"
REACTOR_SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation", "key_ability": "INT"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 15, "technique_attack_bonus": 7,
    },
    "spheres_and_talents": {"learned_talent_record_ids": ["GUARD_REFLEX", "IRON_SKIN", "RIPOSTE", "WARD_STANCE", "WARD_MASTERY"]},
}


# ------------------------------------------------------------------ engine hooks
def _engine() -> Gate2Engine:
    bundle = compile_character(REACTOR_SHEET, actor_id=REACTOR, typed_authority=AUTHORITY)
    return Gate2Engine(ROOT, match_seed="GENERIC-REACTIONS-ENGINE", typed_bundles=(bundle,),
                       roster_setup={"primary_actor_ids": [REACTOR, AN], "team_by_actor": {REACTOR: "team:a", AN: "team:b"}})
