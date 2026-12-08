"""MOVETYPE1B: one-off movement rows retyped to the general movement blocks.

The rows this checks live in the typed authority (reviewed_final.d). Each printed
distance is read from the pinned Bible line itself, so the test fails when a row
keeps a one-off type no block runs, or when its distance drifts from the Bible.
"""
import json
import re
from pathlib import Path

from combat import typed_executor
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import Position

ROOT = Path(__file__).resolve().parents[1]
FINAL = ROOT / "authority" / "typed_mechanics" / "reviewed_final.d"
BIBLE = ROOT / "authority" / "bible" / "02_aspects_of_the_dao"

OWNER = "actor:test.mover"
FOE = "actor:test.moved"

SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 15, "technique_attack_bonus": 7,
    },
    "spheres_and_talents": {"learned_talent_record_ids": []},
}


def _engine() -> Gate2Engine:
    bundle = compile_character(SHEET, actor_id=OWNER, typed_authority={"mechanics": {}})
    engine = Gate2Engine(ROOT, match_seed="MOVETYPE1B", typed_bundles=(bundle,),
                         roster_setup={"primary_actor_ids": [OWNER, FOE],
                                       "team_by_actor": {OWNER: "team:a", FOE: "team:b"}})
    engine.typed_actor_ids = {*engine.typed_actor_ids, FOE}
    engine.state.actors[OWNER].position = Position(x=5, y=6)
    engine.state.actors[FOE].position = Position(x=9, y=6)
    return engine


def _context(engine, actor, target):
    action = next(engine.action_catalog[a] for a in actor.action_ids)
    return typed_executor.Context(engine, actor, action, None, {"numbers": {}, "effects": []},
                                  [target] if target is not None else [actor], target)


def _row(path: Path, *keys):
    node = json.loads(path.read_text())
    for key in keys:
        node = node[key]
    return node


def _bible_distance(name: str, pattern: str) -> int:
    text = "\n".join(p.read_text() for p in sorted(BIBLE.rglob("*.md")))
    line = next(line for line in text.splitlines() if name in line)
    return int(re.search(pattern, line).group(1))


def test_soaked_pull_moves_the_printed_distance():
    bible = _bible_distance("Pull of the River", r"(\d+) ft")
    row = _row(FINAL / "elements.json", "mechanics", "TAL_WATER_PULL_OF_THE_RIVER", "modifier", "effects", 0)
    assert row["type"] == "forced_movement", "the printed pull is not a general forced movement"
    assert row["distance_ft"] == bible
    engine = _engine()
    owner, foe = engine.state.actors[OWNER], engine.state.actors[FOE]
    typed_executor.run_effects(_context(engine, owner, foe), [row])
    # (9, 6) pulled toward the owner at (5, 6): 15 ft is three squares.
    assert (foe.position.x, foe.position.y) == (6, 6)


def test_printed_self_step_grants_movement_without_opportunity_attacks():
    bible = _bible_distance("Silk-Reeling Foundation", r"shift \*{0,2}(\d+) feet")
    row = _row(FINAL / "z_a2_thread.json", "mechanics", "insight.silk-reeling-foundation", "modifier", "effects", 0)
    assert row["type"] == "movement", "the printed step is not a general movement"
    assert row["distance_ft"] == bible
    engine = _engine()
    owner = engine.state.actors[OWNER]
    before = owner.movement_remaining_ft
    typed_executor.run_effects(_context(engine, owner, None), [row])
    assert owner.movement_remaining_ft == before + bible
    assert owner.turn_flags.get("oa_free_ft") == bible
