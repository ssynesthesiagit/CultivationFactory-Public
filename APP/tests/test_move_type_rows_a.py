"""MOVETYPE1A: a printed move retyped from a one-off type to the general block.

The authority must type the row as the general block, and running that row on a grid
fight must do what the pinned Bible prints.  The distances are read from the Bible
text, never hard-coded here.
"""

import json
import re
from pathlib import Path

from combat import typed_executor
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN, LEE
from combat.gate2_runtime_models import Position

ROOT = Path(__file__).resolve().parents[1]
AUTHORITY = ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
BIBLE = ROOT / "authority" / "bible" / "03_paths_and_subpaths" / "01_body_refining_subpaths.md"
MOVER = "actor:factory.move-mover"

SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14},
        "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
        "technique_save_dc": 15, "technique_attack_bonus": 7,
    },
    "spheres_and_talents": {"learned_talent_record_ids": []},
}


def _engine() -> Gate2Engine:
    bundle = compile_character(SHEET, actor_id=MOVER, typed_authority={"mechanics": {}})
    engine = Gate2Engine(
        ROOT, match_seed="MOVETYPE1A", typed_bundles=(bundle,),
        roster_setup={"primary_actor_ids": [MOVER, LEE, AN],
                      "team_by_actor": {MOVER: "team:a", LEE: "team:b", AN: "team:a"}},
    )
    engine.typed_actor_ids = {*engine.typed_actor_ids, MOVER, LEE, AN}
    return engine


def _context(engine: Gate2Engine, actor, target=None) -> typed_executor.Context:
    action = next(engine.action_catalog[action_id] for action_id in actor.action_ids)
    return typed_executor.Context(engine, actor, action, None, {"numbers": {}, "effects": []}, [], target=target)


def _rows(mechanic_id: str) -> list[dict]:
    mechanic = json.loads(AUTHORITY.read_text())["mechanics"][mechanic_id]
    found: list[dict] = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("type"):
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(mechanic)
    return found


def _printed(section_heading: str, pattern: str) -> int:
    text = BIBLE.read_text()
    start = text.index(section_heading)
    end = text.find("\n#### ", start + len(section_heading))
    section = text[start:end if end != -1 else len(text)]
    match = re.search(pattern, section, re.IGNORECASE)
    assert match, f"the Bible no longer prints {pattern!r} under {section_heading}"
    return int(match.group(1))


def test_a_retyped_push_moves_the_target_the_printed_distance():
    printed = _printed("#### CL10 - Ring Breaker", r"push it (\d+) feet")
    row = next(row for row in _rows("tianxia.subpath.body.sumo.feature.ring_breaker")
               if row.get("type") == "forced_movement" and row.get("distance_ft") == printed
               and row.get("direction") == "away")
    engine = _engine()
    pusher, target = engine.state.actors[MOVER], engine.state.actors[LEE]
    pusher.position = Position(x=5, y=5)
    target.position = Position(x=6, y=5)
    engine.state.actors[AN].position = Position(x=15, y=15)

    typed_executor.run_effects(_context(engine, pusher, target), [row])

    assert (target.position.x, target.position.y) == (6 + printed // engine.grid.square_size_ft, 5)


def test_a_retyped_self_step_grants_the_printed_movement_without_provoking():
    printed = _printed("#### CL3 - Star-Lit Acupoints", r"Move (\d+) feet without provoking")
    row = next(row for row in _rows("tianxia.subpath.body.nine_star_meridian_body.feature.star_lit_acupoints")
               if row.get("type") == "movement" and row.get("distance_ft") == printed
               and row.get("no_opportunity_attacks") is True)
    engine = _engine()
    mover = engine.state.actors[MOVER]
    before = mover.movement_remaining_ft

    typed_executor.run_effects(_context(engine, mover), [row])

    assert mover.movement_remaining_ft == before + printed
    assert int(mover.turn_flags.get("oa_free_ft") or 0) == printed
