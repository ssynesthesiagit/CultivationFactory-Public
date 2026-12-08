"""DMGVARIANT1: printed Destruction and Lightning damage rows use the general damage blocks.

The reviewed rows used one-off effect types (destructive_blast_damage, arc ...) that no live
block ran, so their printed damage never happened at the table.  These rows now carry the
ordinary damage/extra_targets forms the executor already runs.  The dice and range asserted
here are read from the pinned Bible line, the authority for the row.
"""
import json
import re
from pathlib import Path

from combat import typed_executor
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import Position
from combat.typed_executor import Context

ROOT = Path(__file__).resolve().parents[1]
REVIEWED = ROOT / "authority" / "typed_mechanics" / "reviewed_final.d"
BIBLE = ROOT / "authority" / "bible"
ME = "actor:factory.damage_variant"
SECOND = "actor:factory.damage_variant_second"

SHEET = {
    "identity": {"proficiency_bonus": 2, "cultivation_level": 1, "path": "Qi Cultivation"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14},
        "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
        "technique_save_dc": 30, "technique_attack_bonus": 20,
    },
    "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.lightning"],
                            "learned_talent_record_ids": [],
                            "automatic_sphere_component_record_ids": []},
}


def _bible_line(relative: str, needle: str) -> str:
    for line in (BIBLE / relative).read_text(encoding="utf-8").splitlines():
        if needle in line:
            return line
    raise AssertionError(f"{needle!r} not in {relative}")


def _bible_section(relative: str, heading: str) -> str:
    lines = (BIBLE / relative).read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(heading))
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].startswith("## ") or lines[i].startswith("### ")), len(lines))
    return chr(10).join(lines[start:end])


def _row(relative: str, mechanic_id: str, effect_type: str) -> dict:
    data = json.loads((REVIEWED / relative).read_text(encoding="utf-8"))
    entry = (data.get("mechanics") or data)[mechanic_id]

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == effect_type:
                return node
            for value in node.values():
                found = walk(value)
                if found is not None:
                    return found
        elif isinstance(node, list):
            for value in node:
                found = walk(value)
                if found is not None:
                    return found
        return None

    found = walk(entry)
    assert found is not None, (mechanic_id, effect_type)
    return found


def _engine() -> Gate2Engine:
    bundle = compile_character(SHEET, actor_id=ME)
    engine = Gate2Engine(ROOT, match_seed="DMGVARIANT1", typed_bundles=(bundle,),
                         roster_setup={"primary_actor_ids": [ME, AN],
                                       "team_by_actor": {ME: "team:a", AN: "team:b"},
                                       "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 6, "y": 6}}})
    first = engine.state.actors[AN]
    second = first.model_copy(deep=True, update={"entity_id": SECOND, "modifiers": {}, "conditions": {},
                                                 "position": Position(x=8, y=6)})
    engine.state.actors[SECOND] = second
    engine.typed_actor_ids.add(SECOND)
    engine.typed_reaction_rows[SECOND] = []
    return engine


def _action(engine: Gate2Engine):
    return next(iter(engine.action_catalog.values()))


def _damage_events(engine: Gate2Engine, actor_id: str) -> list:
    return [event for event in engine.events
            if event.event_type == "DAMAGE_COMMITTED" and actor_id in (event.target_ids or ())]


def test_thousand_spark_volley_secondary_target_uses_extra_targets_once():
    line = _bible_line("02_aspects_of_the_dao/44_lightning.md", "Thousand-Spark Volley")
    printed_range = int(re.search(r"within (\d+) feet", line).group(1))
    printed_dice = re.search(r"(\d+)d(\d+)`?\s*Lightning", line)
    row = _row("riders_lane1.json", "TAL_LIGHTNING_THOUSAND_SPARK_VOLLEY", "extra_targets")
    assert row["within_ft_of_first"] == printed_range
    assert row["range_from_user"] is False
    save = row["effects"][0]
    assert save["type"] == "save"
    damage = next(effect for effect in save["on_fail"] if effect.get("type") == "damage")
    assert damage["dice"] == {"count": int(printed_dice.group(1)), "sides": int(printed_dice.group(2))}

    engine = _engine()
    actor, first, second = engine.state.actors[ME], engine.state.actors[AN], engine.state.actors[SECOND]
    first_hp, second_hp = first.current_hp, second.current_hp
    typed_executor.run_effects(
        Context(engine, actor, _action(engine), None, {"numbers": {"pb": 2, "save_dc": 30}}, [first], first), [row])
    assert second.current_hp < second_hp, "the secondary target was skipped"
    assert first.current_hp == first_hp, "the aimed creature was damaged a second time"
    assert len(_damage_events(engine, SECOND)) == 1
    assert not _damage_events(engine, AN)


def test_destructive_blast_hit_deals_the_printed_force_dice():
    section = _bible_section("02_aspects_of_the_dao/17_destruction.md", "### Destructive Blast")
    mortal = next(line for line in section.splitlines() if "Mortal (CL 1" in line)
    printed = re.search(r"(\d+)d(\d+) \+ key mod", mortal)
    row = _row("destruction.json", "TAL_DESTRUCTION_DESTRUCTIVE_BLAST", "damage")
    assert row["dice_by_cl"][0] == [1, 4, int(printed.group(1)), int(printed.group(2))]
    assert row["damage_types"] == ["force"]
    assert row["formula"] == "key_ability_modifier"

    engine = _engine()
    actor, foe = engine.state.actors[ME], engine.state.actors[AN]
    before = foe.current_hp
    typed_executor.block_damage(Context(engine, actor, _action(engine), None,
                                       {"numbers": {"cl": 1, "key_mod": 3, "pb": 2}}, [foe], foe), row)
    events = _damage_events(engine, AN)
    assert len(events) == 1
    assert events[0].payload["damage_type"] == "FORCE"
    assert 1 + 3 <= before - foe.current_hp <= 8 + 3
