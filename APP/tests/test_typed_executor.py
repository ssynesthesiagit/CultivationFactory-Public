"""Typed abilities run through the Gate 2 engine from data alone (owner 2026-09-24: combat is modular)."""

import json
import re
from pathlib import Path

from combat import typed_executor
from combat.factory_compiler import compile_character
from combat.ext.states import slug
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN, LEE
from combat.gate2_runtime_models import ActionDefinition, ActionIntent, EconomyKind, Position

from tests.auto_worker1_support import LEFT, act, fight, reload

ROOT = Path(__file__).resolve().parents[1]
PALM = {
    "effects": [{
        "type": "save", "ability": "str",
        "on_fail": [
            {"type": "damage", "dice": {"count": 8, "sides": 8}, "damage_types": ["force"]},
            {"type": "forced_movement", "distance_ft": 30, "direction": "away"},
            {"type": "condition", "condition": "prone"},
        ],
        "on_success": [{"type": "half_damage"}, {"type": "forced_movement", "distance_ft": 10, "direction": "away"}],
    }],
    "riders": ["Temporary Barriers take double damage."],
    "numbers": {"pb": 6, "save_dc": 30, "attack_bonus": 9, "key_mod": 4},
    "duration": {"kind": "instant"},
}


def test_shared_static_formulas_match_execution_without_emitting_display_riders():
    from combat.display_values import display_formula_value
    from combat.typed_executor import Context, static_formula

    engine, actor_id = _engine_with(PALM, "SHARED-FORMULAS")
    actor = engine.state.actors[actor_id]
    action = engine.action_catalog["action:typed.test"]
    numbers = {"pb": 3, "cl": 5, "key_mod": -2}
    ctx = Context(engine, actor, action, None, {"numbers": numbers}, [])
    expected = {None: 0, "none": 0, "pb": 3, "cl": 5, "half_pb": 1,
                "double_pb": 6, "triple_pb": 9, "cl_x5": 25,
                "key_ability_modifier": -2, "text:twice your proficiency bonus + your key ability modifier": 4,
                "text:your key ability modifier, minimum 1": 1}
    before = len(engine.events)
    for formula, value in expected.items():
        assert static_formula(formula, numbers) == (value, "")
        assert display_formula_value(formula, numbers) == ctx.formula(formula) == value
    assert len(engine.events) == before
    assert numbers == {"pb": 3, "cl": 5, "key_mod": -2}

    import pytest
    assert static_formula("mod:STR", numbers) == (None, "")
    with pytest.raises(ValueError, match="unresolved display formula"):
        display_formula_value("mod:STR", numbers)
    assert ctx.formula("mod:STR") == int(typed_executor.rules()["defaults"].get("unknown_formula_value", 0))
    assert engine.events[-1].payload["rider"] == "Formula not typed: mod:STR"
    before = len(engine.events)

    formula = "text:your proficiency bonus and +1 AC"
    assert display_formula_value(formula, numbers) == 3
    assert len(engine.events) == before
    assert ctx.formula(formula) == 3
    assert engine.events[-1].event_type == "GM_RIDER"
    assert engine.events[-1].payload["rider"] == "Also: and +1 AC"

    engine._typed_trigger_damage = 99
    assert ctx.formula("half_trigger_damage") == 25
    assert ctx.formula("unresolved") == int(typed_executor.rules()["defaults"].get("unknown_formula_value", 0))
    assert engine.events[-1].payload["rider"] == "Formula not typed: unresolved"


def _intent(candidate):
    return ActionIntent(intent_id="test:typed", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                        state_version=candidate.state_version, actor_id=candidate.actor_id, target_ids=candidate.target_ids,
                        destination=candidate.destination)


def _engine_with(typed: dict, seed: str) -> tuple[Gate2Engine, str]:
    engine = Gate2Engine(ROOT, match_seed=seed)
    actor = engine.state.actors[engine.state.current_actor_id]
    action = ActionDefinition(source_definition_id="action:typed.test", display_name="Typed test", owner_id=actor.entity_id,
                              economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
                              range_ft=500, parameters={"typed": typed})
    engine.action_catalog[action.source_definition_id] = action
    actor.action_ids = (*actor.action_ids, action.source_definition_id)
    return engine, actor.entity_id


def test_a_typed_save_ability_runs_from_data():
    engine, actor_id = _engine_with(PALM, "TYPED-PALM")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    target = engine.state.actors[candidate.target_ids[0]]
    hp_before, position_before = target.current_hp + target.temporary_hp, target.position
    engine.execute_intent(_intent(candidate))
    kinds = [event.event_type for event in engine.events if event.source_definition_id == "action:typed.test"]
    assert "SAVE_ROLLED" in kinds and "DAMAGE_ROLLED" in kinds
    # DC 30 cannot be met: full damage, pushed and knocked prone.
    assert target.current_hp + target.temporary_hp < hp_before or not target.active
    assert any(c.condition_id == "condition:typed.prone" for c in target.conditions.values()) or not target.active
    assert target.position != position_before or not target.active
    assert any(e.event_type == "GM_RIDER" and e.payload.get("rider") == "Temporary Barriers take double damage." for e in engine.events)


def test_condition_rules_are_data():
    rows = typed_executor.rules()["conditions"]
    assert rows["restrained"]["speed_zero"] is True
    # Prone (owner 2026-09-26): Advantage only from within 5 ft, Disadvantage beyond; it ends when the creature stands.
    assert (rows["prone"]["attacked_within_5ft"], rows["prone"]["attacked_beyond_5ft"]) == ("ADVANTAGE", "DISADVANTAGE")
    # Every block type the parser emits has a building block.
    for kind in ("save", "attack", "damage", "condition", "forced_movement", "temp_hp", "ac_bonus", "resistance", "advantage"):
        assert kind in typed_executor.BLOCKS


def test_a_typed_attack_and_a_self_buff_run_from_data():
    cut = {"effects": [{"type": "attack", "attack_kind": "saber", "count": 1,
                        "on_hit": [{"type": "damage", "weapon_damage": True}]}],
           "numbers": {"pb": 6, "save_dc": 17, "attack_bonus": 30, "key_mod": 4},
           "weapon": {"damage": {"count": 1, "sides": 8, "modifier": 4}, "damage_type": "SLASHING"},
           "duration": {"kind": "instant"}}
    engine, _ = _engine_with(cut, "TYPED-CUT")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    assert any(e.event_type == "ATTACK_ROLLED" or e.event_type.startswith("ATTACK") for e in engine.events if e.source_definition_id == "action:typed.test")

    armor = {"effects": [{"type": "ac_bonus", "amount": 2}, {"type": "resistance", "damage_types": ["slashing"]}],
             "numbers": {"pb": 6}, "duration": {"kind": "minutes", "amount": 1}}
    engine, actor_id = _engine_with(armor, "TYPED-ARMOR")
    action = engine.action_catalog["action:typed.test"]
    engine.action_catalog["action:typed.test"] = action.model_copy(update={"target_kind": "SELF", "range_ft": None})
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    actor = engine.state.actors[actor_id]
    assert engine._ac_modifier(actor) == 2
    assert any(m.target_field == "damage_resistance" and m.value == "SLASHING" for m in actor.modifiers.values())


def test_a_fixed_amount_with_no_dice_does_not_crash():
    """'Temporary HP equal to your PB' has no dice (found by the 2026-09-24 tournament: Lian Feng crashed every fight)."""
    ward = {"effects": [{"type": "temp_hp", "applies_to": "self", "formula": "pb", "dice": {"count": None, "sides": None}}],
            "numbers": {"pb": 3}, "duration": {"kind": "instant"}}
    engine, actor_id = _engine_with(ward, "TYPED-FLAT")
    action = engine.action_catalog["action:typed.test"]
    engine.action_catalog["action:typed.test"] = action.model_copy(update={"target_kind": "SELF", "range_ft": None})
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    assert engine.state.actors[actor_id].temporary_hp == 3

    flat_hit = {"effects": [{"type": "attack", "count": 1, "on_hit": [{"type": "damage", "flat": 2, "damage_types": ["force"]}]}],
                "numbers": {"pb": 3, "attack_bonus": 40}, "weapon": {"damage": {"count": 1, "sides": 6, "modifier": 0}, "damage_type": "FORCE"},
                "duration": {"kind": "instant"}}
    engine, _ = _engine_with(flat_hit, "TYPED-FLAT-HIT")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))  # the attack rolls weapon dice plus the fixed 2
    assert any(e.event_type == "DAMAGE_COMMITTED" for e in engine.events if e.source_definition_id == "action:typed.test")


def test_the_history_feed_spells_out_typed_ability_events():
    """Owner 2026-09-24: the fight feed records actions and rolls; GM calls must read as text."""
    from combat.history_feed import format_history_feed

    events = [
        {"event_type": "GM_RIDER", "actor_id": "a", "target_ids": ["b"], "source_definition_id": "action:typed.x.palm",
         "payload": {"rider": "Ordinary unsecured objects move automatically."}, "sequence": 1},
        {"event_type": "HEALING_APPLIED", "actor_id": "a", "target_ids": ["a"], "source_definition_id": "action:typed.x.mend",
         "payload": {"offered": 7, "before": 10, "after": 17}, "sequence": 2},
        {"event_type": "SAVE_AUTO_FAILED", "actor_id": "b", "target_ids": [], "source_definition_id": "action:typed.x.palm",
         "payload": {"ability": "DEX"}, "sequence": 3},
    ]
    rows = format_history_feed(events, [], pre_state=None, post_state={}, actor_names={"a": "Lian Feng", "b": "Wu Yun"},
                               definition_names={"action:typed.x.palm": "Mountain Palm", "action:typed.x.mend": "Mend"})
    text = [row["summary"] for row in rows]
    # Every expected word comes from this synthetic event and the renderer's
    # fixed framing, rather than private source/rules prose. Keep the complete
    # equality check while distinguishing that framing from the fixture rider.
    expected_rider = events[0]["payload"]["rider"]
    expected_summary = (
        "Lian Feng's Mountain Palm on Wu Yun: additional effect reminder. "
        "Resolve only effects that the recorded outcomes have not already applied. "
        "Rule reminder: " + expected_rider)
    assert text[0] == expected_summary
    assert "healed Lian Feng for 7; HP 10 → 17" in text[1]
    assert "automatically failed the DEX save against Mountain Palm" in text[2]
    assert all("not recorded" not in line for line in text)


def test_cl_scaled_dice_roll_the_row_for_the_characters_cl():
    """Playtest 2026-09-24: Mind Spike's 'listed dice' (a CL table) were untyped, so at CL 10 it dealt only WIS."""
    spike = {"effects": [{"type": "damage", "dice": "", "dice_by_cl": [[1, 4, 1, 8], [5, 10, 2, 8], [11, 16, 3, 8], [17, 20, 4, 8]],
                          "damage_types": ["psychic"], "applies_to": "target"}],
             "numbers": {"pb": 4, "cl": 10, "key_mod": 3}, "duration": {"kind": "instant"}}
    engine, _ = _engine_with(spike, "TYPED-CL-DICE")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    rolled = [e for e in engine.events if e.source_definition_id == "action:typed.test" and e.event_type == "DAMAGE_ROLLED"]
    assert rolled and rolled[0].payload["expression"].startswith("2d8")


def test_the_parser_reads_both_printed_cl_scaling_forms():
    from factory_authoring.typed_mechanics import cl_dice_table, dice_for_cl

    table = cl_dice_table("| CL | Damage |\n|---:|---:|\n| 1–4 | `1d8 + Wisdom modifier` |\n| 5–10 | `2d8` |\n| 11–16 | `3d8` |\n| 17–20 | `4d8` |")
    assert dice_for_cl(table, 10) == {"count": 2, "sides": 8} and dice_for_cl(table, 17) == {"count": 4, "sides": 8}
    growth = cl_dice_table("The target takes 1d8 bludgeoning damage. The damage increases by 1d8 at CL 5, CL 11, and CL 17.", {"count": 1, "sides": 8})
    assert dice_for_cl(growth, 4) == {"count": 1, "sides": 8} and dice_for_cl(growth, 11) == {"count": 3, "sides": 8}


def _reactor(seed: str, rows: list[dict], resource: str = "resource:core.stamina", amount: int = 5):
    engine = Gate2Engine(ROOT, match_seed=seed)
    target = next(a for a in engine.state.actors.values() if a.entity_id != engine.state.current_actor_id)
    attacker = engine.state.actors[engine.state.current_actor_id]
    engine.typed_actor_ids.add(target.entity_id)
    engine.typed_reaction_rows[target.entity_id] = rows
    target.resource_maximums = {**target.resource_maximums, resource: 10}
    target.resources = {**target.resources, resource: amount}
    target.reaction_available = True
    return engine, attacker, target


def test_a_save_rescue_turns_a_near_miss_into_a_success_once():
    """Owner 2026-09-25: Cultivated/Soulward/Tempered Response (combat/rules/feature_blocks.json)."""
    from combat import typed_reactions

    row = {"feature_id": "f.rescue", "block": "save_rescue", "resource_id": "resource:core.qi", "abilities": ["DEX"], "cost": 1, "bonus": 3, "reaction": True}
    engine, _, target = _reactor("RESCUE", [row], "resource:core.qi", 2)
    roll = engine.roller.d20(modifier=0, actor_id=target.entity_id, reason="t")
    dc = roll.total + 2  # failed by 2: +3 turns it into a success
    rescued = typed_reactions.on_save(engine, target, "DEX", dc, roll, "src")
    assert rescued.total >= dc and target.resources["resource:core.qi"] == 1 and not target.reaction_available
    # Not for another ability, and not when the bonus cannot reach the DC.
    target.reaction_available = True
    assert typed_reactions.on_save(engine, target, "WIS", dc, roll, "src").total == roll.total
    assert typed_reactions.on_save(engine, target, "DEX", roll.total + 9, roll, "src").total == roll.total


def test_damage_soak_rolls_dice_against_a_big_hit():
    from combat import typed_reactions

    row = {"feature_id": "f.soak", "block": "damage_soak", "resource_id": "resource:core.stamina", "max_spend": 3, "die": 10, "minimum_damage": 5}
    engine, _, target = _reactor("SOAK", [row])
    left = typed_reactions.on_damage(engine, target, 30, 0)
    assert left < 30 and target.resources["resource:core.stamina"] == 2  # 3 spent against 30 damage
    target.reaction_available = True
    assert typed_reactions.on_damage(engine, target, 3, 0) == 3  # too small to bother


def test_hit_ac_reaction_turns_a_ranged_hit_into_a_miss():
    from combat import typed_reactions

    row = {"feature_id": "f.qi_armor", "block": "hit_ac", "resource_id": "resource:core.qi", "cost": 2, "ac": 3, "ranged_only": True}
    engine, attacker, target = _reactor("QIARMOR", [row], "resource:core.qi", 4)
    assert typed_reactions.on_attack_hit(engine, attacker, target, {"range_ft": None}, 16, 12, 15) == (15, True)  # melee: no
    assert typed_reactions.on_attack_hit(engine, attacker, target, {"range_ft": 60}, 20, 15, 15) == (15, True)    # would still hit
    ac, hit = typed_reactions.on_attack_hit(engine, attacker, target, {"range_ft": 60}, 16, 12, 15)
    assert (ac, hit) == (18, False) and target.resources["resource:core.qi"] == 2 and engine._ac_modifier(target) == 3


def test_feature_blocks_compile_from_the_rules_file():
    from combat.factory_compiler import RESOURCE_IDS
    from combat.typed_reactions import compile_blocks

    # Ownership overrides are runtime directory inputs. This real Path row
    # replaces the base declaration; reduced test snapshots must retain it.
    path_rows = json.loads((ROOT / "combat/rules/feature_blocks.d/auto1_paths_a.json").read_text())["features"]
    assert path_rows["tianxia.path.body_refining.feature.tempered_response"]["block"] == "save_rescue"

    ids = ["tianxia.path.body_refining.feature.iron_fist", "tianxia.path.body_refining.feature.stamina_guard",
           "tianxia.path.body_refining.feature.tempered_response", "tianxia.path.qi_cultivation.feature.qi_technique_potency", "unrelated"]
    blocks = compile_blocks(ids, pb=6, key_mod=5, saves={"STR": 4, "DEX": 1, "CON": 3}, resource_ids=RESOURCE_IDS)
    by_block = {row["block"]: row for row in blocks["reactions"] + blocks["passives"]}
    assert by_block["damage_soak"]["max_spend"] == 6 and by_block["damage_soak"]["resource_id"] == "resource:core.stamina"
    assert by_block["save_rescue"]["abilities"] == ["DEX"] and by_block["save_rescue"]["bonus"] == 6  # weakest listed save
    assert by_block["technique_potency"]["bonus_value"] == 5 and by_block["natural_weapon"]["dice"] == "1d8"
    assert "unrelated" not in blocks["automated"] and len(blocks["automated"]) == 4


def test_second_wave_blocks_compile_and_extra_attack_scales_with_cl():
    """Owner 2026-09-25: Extra Attack, Body Tempering, Guard-Cutting Parry, Conductive Strike, Unarmored Defense."""
    from combat.factory_compiler import RESOURCE_IDS
    from combat.typed_reactions import compile_blocks

    ids = ["tianxia.path.body_refining.feature.extra_attack", "tianxia.path.body_refining.feature.body_tempering",
           "tianxia.path.body_refining.feature.unarmored_defense", "tianxia.talent.sabers.guard_cutting_parry", "TAL_LIGHTNING_CONDUCTIVE_STRIKE"]
    for cl, attacks in ((5, 2), (11, 3), (20, 4)):
        blocks = compile_blocks(ids, pb=6, key_mod=0, cl=cl, saves={}, resource_ids=RESOURCE_IDS)
        assert next(row for row in blocks["passives"] if row["block"] == "extra_attack")["attacks"] == attacks
    by_block = {row["block"]: row for row in blocks["reactions"] + blocks["passives"]}
    assert by_block["resistance"]["mundane_only"] and "SLASHING" in by_block["resistance"]["damage_types"]
    assert by_block["damage_reduction"]["bonus"] == 6 and by_block["damage_reduction"]["dice"] == "1d8"
    assert by_block["on_hit_damage"]["bonus_value"] == 6 and by_block["on_hit_damage"]["once_per_turn"]
    assert set(blocks["automated"]) == set(ids)  # Unarmored Defense is already in the sheet's AC


def test_extra_attacks_each_roll_and_a_once_per_turn_rider_lands_once():
    cut = {"effects": [{"type": "attack", "attack_kind": "weapon", "count": 3,
                        "on_hit": [{"type": "damage", "weapon_damage": True},
                                   {"type": "damage", "dice": {"count": 1, "sides": 6}, "damage_types": ["COLD"]},
                                   {"type": "damage", "flat": 5, "damage_types": ["LIGHTNING"], "once_per_turn": "f.conductive"}]}],
           "numbers": {"pb": 6, "save_dc": 17, "attack_bonus": 30, "key_mod": 4},
           "weapon": {"damage": {"count": 1, "sides": 4, "modifier": 0}, "damage_type": "SLASHING"},
           "duration": {"kind": "instant"}}
    engine, _ = _engine_with(cut, "TYPED-EXTRA-ATTACK")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    committed = [e.payload["damage_type"] for e in engine.events if e.event_type == "DAMAGE_COMMITTED" and e.source_definition_id == "action:typed.test"]
    cold_rolls = [roll for roll in engine.rolls if roll.reason == "DAMAGE:action:typed.test" and roll.expression.startswith("1d6")]
    assert committed.count("SLASHING") >= 2 and committed.count("LIGHTNING") == 1  # the rider lands on one hit per turn
    assert len(cold_rolls) == committed.count("COLD") == committed.count("SLASHING")  # every hit rolls its own on-hit dice


def test_attack_consumption_phase_is_per_roll_and_inherited_by_late_packets(monkeypatch):
    from combat.ext import charm_rules, path_riders
    from tests.h1_support import script

    cut = {'effects': [{'type': 'attack', 'attack_kind': 'weapon', 'count': 2,
                       'on_hit': [{'type': 'damage', 'weapon_damage': True},
                                  {'type': 'damage', 'flat': 3, 'damage_types': ['FORCE']}]}],
           'numbers': {'pb': 6, 'attack_bonus': 30, 'key_mod': 4},
           'weapon': {'damage': {'count': 1, 'sides': 4}, 'damage_type': 'SLASHING'}}
    engine, actor_id = _engine_with(cut, 'CONSUMPTION-PHASE')
    target = next(a for a in engine.state.actors.values() if a.team_id != engine.state.actors[actor_id].team_id)
    target.armor_class = 0
    seen = []

    def damage(ctx, target, amount):
        if ctx.source == 'action:typed.test':
            seen.append(('damage', ctx.attack_mode_consumption_pending, ctx.attack_damage_context is not None))

    def resolved(ctx, target, hit, effect):
        if ctx.source == 'action:typed.test':
            seen.append(('resolved', ctx.attack_mode_consumption_pending, ctx.attack_damage_context is not None))

    # The executor calls these engine readers directly (combat/typed_executor.py _notify_damage_dealt and the
    # attack's resolved consequence), so they are the probes for the damage report and the attack's resolution.
    monkeypatch.setattr(charm_rules, 'judged', damage)
    monkeypatch.setattr(path_riders, 'consume_unarmed_damage', resolved)
    script(engine, [15] * 100)
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == 'action:typed.test')
    engine.execute_intent(_intent(candidate))
    # attack_resolved is the hit's consequence and follows all hit-text packets (on-hit ruling 10-28; hit_settlement).
    assert seen == [('damage', True, True), ('damage', False, True), ('resolved', False, True)] * 2
    ctx = typed_executor.Context(engine, engine.state.actors[actor_id],
                                 engine.action_catalog['action:typed.test'], None, cut, [target], target)
    assert ctx.attack_mode_consumption_pending is False
    assert ctx.on_hit_context(target).attack_mode_consumption_pending is False


def test_parry_meets_only_melee_weapon_hits_and_body_tempering_only_mundane_weapons():
    from types import SimpleNamespace

    from combat import typed_reactions

    parry = {"feature_id": "f.parry", "block": "damage_reduction", "resource_id": "", "dice": "1d8", "bonus": 6, "cost": 0,
             "minimum_damage": 5, "trigger": "melee_weapon_hit"}
    engine, attacker, target = _reactor("PARRY", [parry])
    engine.action_catalog["src.blade"] = SimpleNamespace(parameters={"typed": {"effects": [{"type": "attack", "attack_kind": "weapon"}], "range_ft": None, "mundane": True}})
    engine.action_catalog["src.palm"] = SimpleNamespace(parameters={"typed": {"effects": [{"type": "save"}]}})
    assert typed_reactions.on_damage(engine, target, 20, 0, "src.palm", attacker.entity_id) == 20  # a technique: no parry
    left = typed_reactions.on_damage(engine, target, 20, 0, "src.blade", attacker.entity_id)
    assert 6 <= left <= 13 and not target.reaction_available

    engine.typed_passive_rows[target.entity_id] = [{"feature_id": "f.tempering", "block": "resistance", "damage_types": ["SLASHING"], "mundane_only": True}]
    assert typed_reactions.resists(engine, target, "SLASHING", "src.blade")
    assert not typed_reactions.resists(engine, target, "SLASHING", "src.palm") and not typed_reactions.resists(engine, target, "FIRE", "src.blade")
    hp = target.current_hp
    engine._commit_damage(target, 10, "SLASHING", "src.blade", attacker.entity_id, None, reaction_depth=0)
    assert hp - target.current_hp == 5


def test_a_dash_effect_grants_movement_equal_to_speed():
    dash = {"effects": [{"type": "movement", "distance_ft": "speed"}], "numbers": {"pb": 3}, "duration": {"kind": "instant"}}
    engine, actor_id = _engine_with(dash, "TYPED-DASH")
    actor = engine.state.actors[actor_id]
    action = engine.action_catalog["action:typed.test"]
    before = actor.movement_remaining_ft
    typed_executor.run_effects(typed_executor.Context(engine, actor, action, None, dash, [], None), dash["effects"])
    assert actor.movement_remaining_ft == before + engine._effective_speed(actor)

# MOVETYPE1A/AF2: each printed move retyped to the general block (riders_c2/c7, Body Refining, Pressure Points).  One row per move:
# (typed mechanic, Bible file, Bible heading, pattern capturing the printed distance, row type).  The row of that distance must do
# what the pinned Bible prints in play: a self step grants the movement free of Opportunity Attacks; a push moves the target that many feet.
MOVE_AUTHORITY = ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
MOVE_BODY = ROOT / "authority" / "bible" / "03_paths_and_subpaths" / "01_body_refining_subpaths.md"
MOVE_PRESSURE = ROOT / "authority" / "bible" / "02_aspects_of_the_dao" / "51_pressure_points.md"
MOVE_MOVER = "actor:factory.move-mover"
RETYPED_MOVES = [
    ("tianxia.talent.pressure_points.stolen_pulse_step", MOVE_PRESSURE, "- **Stolen Pulse Step", r"Move \*\*(\d+) feet\*\*", "movement"),
    ("tianxia.subpath.body.heaven_binding_chain_body.feature.drag_the_heavens", MOVE_BODY, "#### CL6 - Drag the Heavens", r"move yourself (\d+) feet toward it", "movement"),
    ("tianxia.subpath.body.nine_star_meridian_body.feature.star_lit_acupoints", MOVE_BODY, "#### CL3 - Star-Lit Acupoints", r"Move (\d+) feet without provoking", "movement"),
    ("tianxia.subpath.body.nine_star_meridian_body.feature.orbital_body", MOVE_BODY, "#### CL6 - Orbital Body", r"move (\d+) feet without provoking", "movement"),
    ("tianxia.subpath.body.still_water_draw_body.feature.empty_scabbard_step", MOVE_BODY, "#### CL6 - Empty-Scabbard Step", r"Move (\d+) feet before the attack roll", "movement"),
    ("tianxia.subpath.body.stone_fist.feature.overwhelming_blow", MOVE_BODY, "#### CL6 - Overwhelming Blow", r"On a successful save, push the target (\d+) feet", "forced_movement"),
    ("tianxia.subpath.body.sumo.feature.ring_breaker", MOVE_BODY, "#### CL10 - Ring Breaker", r"On a successful save, push it (\d+) feet", "forced_movement"),
]


def _move_engine() -> Gate2Engine:
    sheet = {
        "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14},
            "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
            "technique_save_dc": 15, "technique_attack_bonus": 7,
        },
        "spheres_and_talents": {"learned_talent_record_ids": []},
    }
    bundle = compile_character(sheet, actor_id=MOVE_MOVER, typed_authority={"mechanics": {}})
    engine = Gate2Engine(
        ROOT, match_seed="MOVETYPE1AF2", typed_bundles=(bundle,),
        roster_setup={"primary_actor_ids": [MOVE_MOVER, LEE, AN],
                      "team_by_actor": {MOVE_MOVER: "team:a", LEE: "team:b", AN: "team:a"}},
    )
    engine.typed_actor_ids = {*engine.typed_actor_ids, MOVE_MOVER, LEE, AN}
    return engine


def _move_context(engine: Gate2Engine, actor, target=None) -> typed_executor.Context:
    action = next(engine.action_catalog[action_id] for action_id in actor.action_ids)
    return typed_executor.Context(engine, actor, action, None, {"numbers": {}, "effects": []}, [], target=target)


def _move_rows(mechanic_id: str) -> list[dict]:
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

    walk(json.loads(MOVE_AUTHORITY.read_text())["mechanics"][mechanic_id])
    return found


def _move_printed(bible: Path, heading: str, pattern: str) -> int:
    text = bible.read_text()
    start = text.index(heading)
    end = text.find("\n#### ", start + len(heading))
    section = text[start:end if end != -1 else len(text)]
    match = re.search(pattern, section, re.IGNORECASE)
    assert match, f"the Bible no longer prints {pattern!r} under {heading}"
    return int(match.group(1))


def test_each_retyped_move_does_what_the_bible_prints_in_play():
    for mechanic_id, bible, heading, pattern, row_type in RETYPED_MOVES:
        printed = _move_printed(bible, heading, pattern)
        row = next(r for r in _move_rows(mechanic_id) if r.get("type") == row_type and r.get("distance_ft") == printed
                   and (r.get("no_opportunity_attacks") is True if row_type == "movement" else r.get("direction") == "away"))
        engine = _move_engine()
        if row_type == "movement":
            mover = engine.state.actors[MOVE_MOVER]
            before = mover.movement_remaining_ft
            typed_executor.run_effects(_move_context(engine, mover), [row])
            assert mover.movement_remaining_ft == before + printed, mechanic_id
            assert int(mover.turn_flags.get("oa_free_ft") or 0) == printed, mechanic_id
        else:
            pusher, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
            pusher.position = Position(x=5, y=5)
            target.position = Position(x=6, y=5)
            engine.state.actors[AN].position = Position(x=15, y=15)
            typed_executor.run_effects(_move_context(engine, pusher, target), [row])
            assert (target.position.x, target.position.y) == (6 + printed // engine.grid.square_size_ft, 5), mechanic_id


MANTLE_BIBLE = ROOT / "authority/bible/02_aspects_of_the_dao/35_hunger.md"
MANTLE_MENU = "mantle_benefit"


def printed_benefits():
    """Every basic Mantle benefit name, read from the bullets printed under the Digestive Mantle line."""
    lines = MANTLE_BIBLE.read_text().splitlines()
    start = next((i for i, line in enumerate(lines) if "one basic Mantle benefit" in line), None)
    assert start is not None, "Digestive Mantle prints one basic Mantle benefit"
    names = []
    for line in lines[start + 1:]:
        if not line.startswith("- **"):
            break
        names.append(line[len("- **"):].split(":**", 1)[0])
    assert "Beast Strength" in names and "Thick Hide" in names, names
    return names


def mantle_actions(benefits):
    """One synthetic activation whose choice is made by the real menu/menu_pick rows."""
    def pick(label):
        return {"effects": [{"type": "menu_pick", "menu": MANTLE_MENU, "option": label}]}

    def gated(label, granted):
        return {"type": "if_state", "names": ["digestive_mantle"],
                "payload": {"menu_id": MANTLE_MENU, "pick": label},
                "effects": [{"type": "state", "name": granted}]}

    ignite = {"effects": [
        {"type": "menu", "id": MANTLE_MENU, "name": "Digestive Mantle", "count": 1,
         "label": "Choose one benefit", "options": list(benefits)},
        {"type": "state", "name": "digestive_mantle", "duration": "one_minute"},
        *[gated(label, f"{slug(label)}_granted") for label in benefits],
    ]}

    return [
        (f"Pick {label}", pick(label)) for label in benefits
    ] + [
        ("Ignite Mantle", ignite),
        # A second printed option is its own action with its own source: it must still replace the state.
        ("Ignite Mantle Again", ignite),
        ("Plain State", {"effects": [
            {"type": "state", "name": "plain_state"},
            {"type": "if_state", "names": ["plain_state"], "effects": [{"type": "state", "name": "plain_granted"}]},
        ]}),
    ]


def states_named(actor, suffix):
    return [c for c in actor.conditions.values() if c.condition_id == "condition:typed.state." + suffix]


def test_state_records_pick_replaces_it_and_if_state_applies_only_it(tmp_path):
    benefits = printed_benefits()
    combat, table, mid = fight(tmp_path, [], extra_actions=mantle_actions(benefits))

    act(table, mid, f"Pick {benefits[1]}")
    act(table, mid, "Ignite Mantle")
    actor = reload(combat, mid).state.actors[LEFT]
    mantle = states_named(actor, "digestive_mantle")
    assert len(mantle) == 1
    assert mantle[0].data["payload"] == {"menu_id": MANTLE_MENU, "pick": benefits[1]}
    assert states_named(actor, "thick_hide_granted")
    assert not states_named(actor, "beast_strength_granted")

    # Choosing again replaces the payload: one state, the new pick, never a stack.
    act(table, mid, f"Pick {benefits[0]}")
    act(table, mid, "Ignite Mantle")
    actor = reload(combat, mid).state.actors[LEFT]
    mantle = states_named(actor, "digestive_mantle")
    assert len(mantle) == 1
    assert mantle[0].data["payload"] == {"menu_id": MANTLE_MENU, "pick": benefits[0]}
    assert states_named(actor, "beast_strength_granted")


def test_a_different_option_replaces_the_state_never_stacks(tmp_path):
    benefits = printed_benefits()
    combat, table, mid = fight(tmp_path, [], extra_actions=mantle_actions(benefits))

    act(table, mid, f"Pick {benefits[0]}")
    act(table, mid, "Ignite Mantle")
    act(table, mid, f"Pick {benefits[1]}")
    act(table, mid, "Ignite Mantle Again")
    actor = reload(combat, mid).state.actors[LEFT]
    mantle = states_named(actor, "digestive_mantle")
    assert len(mantle) == 1
    assert mantle[0].data["payload"] == {"menu_id": MANTLE_MENU, "pick": benefits[1]}
    assert states_named(actor, "thick_hide_granted")


def test_state_without_payload_is_unchanged(tmp_path):
    combat, table, mid = fight(tmp_path, [], extra_actions=mantle_actions(printed_benefits()))
    act(table, mid, "Plain State")
    actor = reload(combat, mid).state.actors[LEFT]
    plain = states_named(actor, "plain_state")
    assert len(plain) == 1
    assert "payload" not in plain[0].data
    assert states_named(actor, "plain_granted")
