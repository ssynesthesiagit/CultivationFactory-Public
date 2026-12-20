"""Indexed damage replacement contract preserves the recorded draw and flat bonuses."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from combat import typed_executor
from combat.damage_roll_replacements import DieReplacement, apply
from combat.factory_compiler import TYPED_AUTHORITY, compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import Position, RollRecord
from combat.typed_executor import Context
from tests.cw2_service_support import add_action, seal
from tests.generic_reactions_support import foe_bundle
from tests.worker2_support import OWNER, FOE, candidate, fixture, reload, settle, turn


def original():
    return RollRecord(roll_id='damage', counter_start=0, counter_end=2, expression='2d6+3',
                      actor_id='actor:test', reason='DAMAGE:test', dice=(1, 2), modifier=3, total=6)


def test_replacements_keep_identity_and_original_journal():
    recorded = original()
    effective = apply(recorded, DieReplacement({0: 6}, bonus=2))
    assert effective.dice == (6, 2) and effective.total == 13
    assert recorded.dice == (1, 2) and recorded.total == 6
    assert effective.roll_id == recorded.roll_id


def test_no_replacement_preserves_roll_and_additive_adjustments_keep_dice():
    recorded = original()
    assert apply(recorded, None) is recorded
    effective = apply(recorded, -2)
    assert effective.dice == recorded.dice and effective.total == 4


@pytest.mark.parametrize('reply', [True, 1.5, DieReplacement({2: 1}), DieReplacement({0: 0}),
                                  DieReplacement({False: 2}), DieReplacement({0: 2}, bonus=1.5)])
def test_invalid_replacements_fail_transaction(reply):
    with pytest.raises(ValueError):
        apply(original(), reply)


# DMGVARIANT1: printed Destruction and Lightning damage rows run the general damage blocks.
ROOT = Path(__file__).resolve().parents[1]
BIBLE = ROOT / "authority" / "bible"
ME = "actor:factory.damage_variant"
SECOND = "actor:factory.damage_variant_second"

SHEET = {
    "identity": {"key_ability": "INT", "proficiency_bonus": 2, "cultivation_level": 1, "path": "Qi Cultivation"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14},
        "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
        "technique_save_dc": 30, "technique_attack_bonus": 20,
    },
    "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.lightning"],
                            "learned_talent_record_ids": [],
                            "automatic_aspect_component_record_ids": []},
}


# Synthetic stand-in for the Thousand-Spark Volley secondary clause. The printed numbers (20 ft, 2d8 half on a
# Dexterity save, Proficiency Bonus targets) are still asserted against the bible text below, so the row cannot drift
# from the printed rule without a failure; this clause's row stays synthetic (DMGVARIANT1F4).
THOUSAND_SPARK_SECONDARY = {
    "type": "extra_targets", "count": "pb", "who": "hostile", "range_ft": 20, "range_from_user": False,
    "within_ft_of_first": 20, "sight": False,
    "effects": [{
        "type": "save", "ability": "dex", "dc": "technique_save_dc",
        "on_fail": [
            {"type": "damage", "applies_to": "target", "dice": {"count": 2, "sides": 8}, "flat": 0,
             "formula": "none", "damage_types": ["lightning"], "duration": "instant"},
            {"type": "reaction_denied", "applies_to": "target", "duration": "until_start_of_next_turn"},
        ],
        "on_success": [{"type": "half_damage", "applies_to": "target", "damage_types": ["lightning"]}],
    }],
}


def _bible_text(relative: str) -> str:
    # The pinned Bible ships only when its pin releases the file (every pinned file ships in the
    # public export); without the printed page there is nothing to drift-check against.
    path = BIBLE / relative
    if not path.exists():
        pytest.skip(f"pinned Bible file {relative} is not in this tree")
    return path.read_text(encoding="utf-8")


def _bible_line(relative: str, needle: str) -> str:
    for line in _bible_text(relative).splitlines():
        if needle in line:
            return line
    raise AssertionError(f"{needle!r} not in {relative}")


def _bible_section(relative: str, heading: str) -> str:
    lines = _bible_text(relative).splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(heading))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("#")), len(lines))
    return chr(10).join(lines[start:end])


_MECHANICS: dict | None = None


def _row(mechanic_id: str, effect_type: str) -> dict:
    # Rows come from the generated typed authority the engine itself reads, not from a
    # reviewed_final.d file named at runtime: the public export ships only a test's static
    # dependency closure, and a bare reviewed-file name is not in it (riders_c7.json was absent).
    global _MECHANICS
    if _MECHANICS is None:
        _MECHANICS = json.loads(TYPED_AUTHORITY.read_bytes())["mechanics"]
    entry = _MECHANICS[mechanic_id]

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
    engine = Gate2Engine(ROOT, match_seed="DMGVARIANT1", typed_bundles=(bundle, foe_bundle(FOE)),
                         roster_setup={"primary_actor_ids": [ME, FOE],
                                       "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                       "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 6, "y": 6}}})
    first = engine.state.actors[FOE]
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
    # The hit's own +3d8 Lightning comes first; the secondary clause is the one this row carries.
    secondary = line.split("secondary enemies", 1)[1]
    printed_range = int(re.search(r"within (\d+) feet", secondary).group(1))
    printed_dice = re.search(r"(\d+)d(\d+)`?\s*Lightning", secondary)
    row = THOUSAND_SPARK_SECONDARY
    assert row["within_ft_of_first"] == printed_range
    assert row["range_from_user"] is False
    save = row["effects"][0]
    assert save["type"] == "save"
    damage = next(effect for effect in save["on_fail"] if effect.get("type") == "damage")
    assert damage["dice"] == {"count": int(printed_dice.group(1)), "sides": int(printed_dice.group(2))}

    engine = _engine()
    actor, first, second = engine.state.actors[ME], engine.state.actors[FOE], engine.state.actors[SECOND]
    first_hp, second_hp = first.current_hp, second.current_hp
    typed_executor.run_effects(
        Context(engine, actor, _action(engine), None, {"numbers": {"pb": 2, "save_dc": 30}}, [first], first), [row])
    assert second.current_hp < second_hp, "the secondary target was skipped"
    assert first.current_hp == first_hp, "the aimed creature was damaged a second time"
    assert len(_damage_events(engine, SECOND)) == 1
    assert not _damage_events(engine, FOE)


def test_lightning_chains_links_the_second_creature_within_the_bible_range():
    line = _bible_line("02_aspects_of_the_dao/44_lightning.md", "Lightning Chains")
    printed_range = int(re.search(r"within (\d+) feet of each other", line).group(1))
    row = _row("tianxia.talent.lightning.meridian_stopping_spark_overload_ward_control_arts#lightning_chains", "extra_targets")
    assert row["within_ft_of_first"] == printed_range
    assert row["count"] == 1, "the aimed creature plus one linked creature is the printed pair"


def test_empty_strike_dice_include_the_printed_incarnation_upgrade():
    path = "03_paths_and_subpaths/01_body_refining_subpaths.md"
    base = re.search(r"Deal an additional `(\d+)d(\d+)`", _bible_section(path, "#### CL6 - Empty Strike"))
    upgraded = re.search(r"Empty Strike deals `(\d+)d(\d+)`", _bible_line(path, "Empty Strike deals"))
    row = _row("tianxia.subpath.body.kukishin.feature.empty_strike", "path_passive")
    base_dice = [effect["dice"] for option in row["options"] for effect in option["effects"]
                 if effect.get("type") == "damage"]
    assert base_dice and all(dice == {"count": int(base.group(1)), "sides": int(base.group(2))} for dice in base_dice)
    upgrade = next(effect for effect in row["effects"] if effect.get("type") == "if_state")
    assert "empty_world_incarnation" in upgrade["names"]
    upgrade_dice = [effect["dice"] for effect in upgrade["effects"] if effect.get("type") == "damage"]
    assert upgrade_dice == [{"count": int(upgraded.group(1)) - int(base.group(1)), "sides": int(base.group(2))}]


def test_destructive_blast_hit_deals_the_printed_force_dice():
    section = _bible_section("02_aspects_of_the_dao/17_destruction.md", "### Destructive Blast")
    mortal = next(line for line in section.splitlines() if "Mortal (CL 1" in line)
    printed = re.search(r"(\d+)d(\d+) \+ key mod", mortal)
    row = _row("TAL_DESTRUCTION_DESTRUCTIVE_BLAST", "damage")
    assert row["dice_by_cl"][0] == [1, 4, int(printed.group(1)), int(printed.group(2))]
    assert row["damage_types"] == ["force"]
    assert row["formula"] == "key_ability_modifier"

    engine = _engine()
    actor, foe = engine.state.actors[ME], engine.state.actors[FOE]
    before = foe.current_hp
    typed_executor.block_damage(Context(engine, actor, _action(engine), None,
                                       {"numbers": {"cl": 1, "key_mod": 3, "pb": 2}}, [foe], foe), row)
    events = _damage_events(engine, FOE)
    assert len(events) == 1
    assert events[0].payload["damage_type"] == "FORCE"
    assert 1 + 3 <= before - foe.current_hp <= 8 + 3


def test_calamity_curtain_zone_trigger_deals_the_printed_force_dice():
    section = _bible_section("02_aspects_of_the_dao/17_destruction.md", "### Destructive Blast")
    mortal = next(line for line in section.splitlines() if "Mortal (CL 1" in line)
    printed = re.search(r"(\d+)d(\d+) \+ key mod", mortal)
    row = _row("tianxia.talent.destruction.persistent_blast_shapes#calamity_curtain", "save")
    assert row["ability"] == "dex" and row["dc"] == "technique_save_dc"
    damage = next(effect for effect in row["on_fail"] if effect.get("type") == "damage")
    assert damage["dice_by_cl"][0] == [1, 4, int(printed.group(1)), int(printed.group(2))]
    assert damage["damage_types"] == ["force"]
    assert damage["formula"] == "key_ability_modifier"

    engine = _engine()
    actor, foe = engine.state.actors[ME], engine.state.actors[FOE]
    numbers = {"numbers": {"cl": 1, "key_mod": 3, "pb": 2, "save_dc": 30}}
    foe.saving_throws["DEX"] = -50
    before = foe.current_hp
    typed_executor.block_save(Context(engine, actor, _action(engine), None, numbers, [foe], foe), row)
    assert 1 + 3 <= before - foe.current_hp <= 8 + 3, "a failed save must roll Destruction dice, not key mod only"

    foe.saving_throws["DEX"] = 1000
    before = foe.current_hp
    typed_executor.block_save(Context(engine, actor, _action(engine), None, numbers, [foe], foe), row)
    assert foe.current_hp == before, "a passed save takes no damage from this 0-CP shape"


# Merged from test_damage_cache_identity.py: Short-lived damage rows must not inherit a different recipient's roll.
def test_distinct_temporary_damage_rows_roll_separately(monkeypatch):
    rolls = []
    monkeypatch.setattr(typed_executor, "_effect_dice", lambda ctx, effect: None)
    monkeypatch.setattr(typed_executor, "damage_choices", lambda *args: [])
    monkeypatch.setattr(typed_executor, "_damage_dice", lambda ctx, dice, effect, kinds: dice)

    def roll(ctx, spec, reason, **kwargs):
        total = len(rolls) + 1
        rolls.append((reason, total))
        return total

    monkeypatch.setattr(typed_executor, "_roll", roll)
    # No combat.ext.run_strict stub: HOOKCUT5A deleted the hook framework and this path no longer dispatches through it.
    ctx = SimpleNamespace(damage_cache={}, targets=[object()], target=None, typed={},
                          engine=SimpleNamespace(), critical_hit=False, numbers={},
                          dice=lambda *args, **kwargs: None)
    first = {"type": "damage", "flat": 1}
    first_total = typed_executor._damage_roll(ctx, first)[0]
    del first
    second = {"type": "damage", "flat": 2}
    second_total = typed_executor._damage_roll(ctx, second)[0]
    assert rolls == [("DAMAGE", 1), ("DAMAGE", 2)]
    assert (first_total, second_total) == (1, 2)


# Merged from test_damage_priority_regression.py: Table regression for a paid damage response during declaration priority.
def test_paid_damage_row_does_not_break_attack_declaration(tmp_path):
    def prepare(bundles):
        bundles[0]['typed_reactions'].extend([
            {'block': 'generic', 'kind': 'attacked', 'feature_id': 'test:early_guard',
             'name': 'Early guard', 'costs': [], 'effects': []},
            {'block': 'generic', 'kind': 'damaged', 'feature_id': 'test:damage_answer',
             'name': 'Damage answer', 'costs': [['resource:core.qi', 1]],
             'effects': [{'type': 'temp_hp', 'flat': 1, 'applies_to': 'self'}]},
        ])
        add_action(bundles[2], 'Attack probe',
                   [{'type': 'attack', 'attack_kind': 'unarmed', 'count': 1}],
                   typed={'attack_bonus': 100})
        for bundle in bundles:
            seal(bundle)
    combat, table, mid = fixture(tmp_path, [], ask=False, bundle_transform=prepare)
    turn(table, mid, FOE)
    settle(table, mid, candidate(combat, mid, 'Attack probe', target=OWNER).candidate_id)
    engine = reload(tmp_path, mid)
    assert any(event.event_type == 'REACTION_RESOLVED'
               and event.source_definition_id == 'test:early_guard'
               for event in engine.events)
