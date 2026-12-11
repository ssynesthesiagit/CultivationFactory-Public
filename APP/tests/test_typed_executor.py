"""Typed abilities run through the Gate 2 engine from data alone (owner 2026-09-24: combat is modular)."""

import json
import re
from pathlib import Path

import pytest

from combat import gate2_engine, typed_executor, typed_reactions
from combat import mark_limits as stacking_marks
from combat.typed_executor import slug
from combat.factory_compiler import compile_character
from combat.roll_modifiers import ROLL_RECORD, roll_modifiers
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN, LEE
from combat.gate2_runtime_models import ActionDefinition, ActionIntent, ActorState, ConditionInstance, EconomyKind, Position

from tests import hunt36_support as H
from tests import r1i_service_support as R
from tests.auto_worker1_support import LEFT, act, fight, reload
from tests.h1_support import FOE, ME, duel, sheet
from tests.hunt15_support import LEFT as _sd44_LEFT, RIGHT as _sd44_RIGHT
from tests.rw172_foundation_fixture import synthetic_foundations  # noqa: F401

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


def _condition_rule_actor(rule=None, *, instance="c", source="b", condition="condition:typed.synthetic"):
    actor = ActorState(
        entity_id="a", display_name="A", team_id="t", primary_combatant=True, armor_class=10,
        maximum_hp=10, current_hp=10, position=Position(x=0, y=0), speed_ft=30,
        movement_remaining_ft=30, initiative_bonus=0, dexterity_score=10, proficiency_bonus=2,
        saving_throws={}, resources={}, resource_maximums={})
    return _with_condition(actor, rule or {}, instance=instance, source=source, condition=condition)


def _with_condition(actor, rule, *, instance, source, condition="condition:typed.synthetic"):
    actor.conditions[instance] = ConditionInstance(
        instance_id=instance, condition_id=condition, source_definition_id="s",
        source_actor_id=source, target_id=actor.entity_id, applied_sequence=1, data={"rule": rule})
    return actor


def test_numeric_condition_rule_fields_are_read_by_one_general_reader():
    actor = _condition_rule_actor({"attack_penalty": -2, "check_penalty": -2, "save_penalty": -2, "exhaustion_level": 1})
    assert typed_executor.condition_attack_penalty(actor) == -2
    assert typed_executor.condition_check_penalty(actor) == -2
    assert typed_executor.condition_save_penalty(actor) == -2
    assert typed_executor.condition_exhaustion_level(actor) == 1
    assert typed_executor._exhaustion_attack_penalty(None, actor) == -2
    assert typed_executor._exhaustion_check_penalty(None, actor) == -2


def test_two_sources_of_one_condition_do_not_stack_its_rule():
    actor = _condition_rule_actor({"exhaustion_level": 1}, instance="c1", source="b1")
    _with_condition(actor, {"exhaustion_level": 1}, instance="c2", source="b2")
    assert typed_executor.condition_exhaustion_level(actor) == 1
    # A different condition's rule still adds: the cap is per condition, not on the reader.
    _with_condition(actor, {"exhaustion_level": 1}, instance="c3", source="b3", condition="condition:typed.other")
    assert typed_executor.condition_exhaustion_level(actor) == 2


def test_a_condition_with_no_numeric_rule_fields_changes_nothing():
    actor = _condition_rule_actor({})
    assert typed_executor.condition_attack_penalty(actor) == 0
    assert typed_executor.condition_check_penalty(actor) == 0
    assert typed_executor.condition_save_penalty(actor) == 0
    assert typed_executor.condition_exhaustion_level(actor) == 0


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


def test_deferred_on_hit_bonuses_are_carried_by_their_subject():
    """An ally-applies row (Weapon Hymn tunes an ally's weapon) is carried by the named ally, so the
    ally's own hits spend it; an ally row used with no ally named is carried by nobody, never the caster."""
    from types import SimpleNamespace

    caster, ally = object(), object()
    rows = [
        # effect row, the use's chosen target, the expected holder
        ({"applies_to": "target"}, ally, caster),
        ({"applies_to": "self"}, None, caster),
        ({"applies_to": "ally"}, ally, ally),
        ({"applies_to": "ally"}, None, None),
    ]
    for effect, target, expected in rows:
        ctx = SimpleNamespace(actor=caster, target=target)
        assert typed_executor._on_hit_holder(ctx, effect) is expected, (effect, target)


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

# MOVETYPE1A/AF2/MOVETYPE1B: each printed move retyped to the general block (riders_c2/c7, Body Refining, Pressure Points,
# and elements/thread).  One row per move: (typed mechanic, Bible file, Bible heading, pattern capturing the printed distance,
# row type, direction).  The row of that distance must do what the pinned Bible prints in play: a self step grants the movement
# free of Opportunity Attacks; a forced move moves the target that many feet in the printed direction.
MOVE_AUTHORITY = ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
MOVE_BODY = ROOT / "authority" / "bible" / "03_paths_and_subpaths" / "01_body_refining_subpaths.md"
MOVE_PRESSURE = ROOT / "authority" / "bible" / "02_aspects_of_the_dao" / "51_pressure_points.md"
MOVE_WATER = ROOT / "authority" / "bible" / "02_aspects_of_the_dao" / "79_water.md"
MOVE_THREAD = ROOT / "authority" / "bible" / "02_aspects_of_the_dao" / "73_thread.md"
MOVE_MOVER = "actor:factory.move-mover"
RETYPED_MOVES = [
    ("tianxia.talent.pressure_points.stolen_pulse_step", MOVE_PRESSURE, "- **Stolen Pulse Step", r"Move \*\*(\d+) feet\*\*", "movement", None),
    ("tianxia.subpath.body.heaven_binding_chain_body.feature.drag_the_heavens", MOVE_BODY, "#### CL6 - Drag the Heavens", r"move yourself (\d+) feet toward it", "movement", None),
    ("tianxia.subpath.body.nine_star_meridian_body.feature.star_lit_acupoints", MOVE_BODY, "#### CL3 - Star-Lit Acupoints", r"Move (\d+) feet without provoking", "movement", None),
    ("tianxia.subpath.body.nine_star_meridian_body.feature.orbital_body", MOVE_BODY, "#### CL6 - Orbital Body", r"move (\d+) feet without provoking", "movement", None),
    ("tianxia.subpath.body.still_water_draw_body.feature.empty_scabbard_step", MOVE_BODY, "#### CL6 - Empty-Scabbard Step", r"Move (\d+) feet before the attack roll", "movement", None),
    ("tianxia.subpath.body.stone_fist.feature.overwhelming_blow", MOVE_BODY, "#### CL6 - Overwhelming Blow", r"On a successful save, push the target (\d+) feet", "forced_movement", "away"),
    ("tianxia.subpath.body.sumo.feature.ring_breaker", MOVE_BODY, "#### CL10 - Ring Breaker", r"On a successful save, push it (\d+) feet", "forced_movement", "away"),
    ("TAL_WATER_PULL_OF_THE_RIVER", MOVE_WATER, "- **Pull of the River", r"`(\d+) ft` vs Soaked targets", "forced_movement", "toward"),
    ("insight.silk-reeling-foundation", MOVE_THREAD, "- **Silk-Reeling Foundation (Thread):**", r"shift \*{0,2}(\d+) feet", "movement", None),
]


def _move_engine() -> Gate2Engine:
    sheet = {
        "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation",
                     "key_ability": "INT"},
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
    for mechanic_id, bible, heading, pattern, row_type, direction in RETYPED_MOVES:
        printed = _move_printed(bible, heading, pattern)
        row = next(r for r in _move_rows(mechanic_id) if r.get("type") == row_type and r.get("distance_ft") == printed
                   and (r.get("no_opportunity_attacks") is True if row_type == "movement" else r.get("direction") == direction))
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
            squares = printed // engine.grid.square_size_ft
            # A pull stops at its caster and never passes through them, so start a pulled target
            # far enough east that the full printed pull lands beside the caster (79_water.md:51).
            target.position = Position(x=6 if direction == "away" else 6 + squares, y=5)
            engine.state.actors[AN].position = Position(x=15, y=15)
            typed_executor.run_effects(_move_context(engine, pusher, target), [row])
            if direction == "away":
                assert (target.position.x, target.position.y) == (6 + squares, 5), mechanic_id
            else:
                assert (target.position.x, target.position.y) == (6, 5), mechanic_id


def test_thread_through_the_crowd_row_passes_through_as_difficult_without_opportunity_attack(tmp_path):
    # RIDERRET9F1: printed record "Until the end of your turn, pass through connected creatures as Difficult Terrain
    # without provoking their Opportunity Attacks" (TAL_THREAD_THREAD_THROUGH_THE_CROWD), retyped from the bespoke
    # thread_line_passage row to the general creature_passage block. "Connected" is the mover's Thread Line mark
    # (riders_lane4 places it): the row scopes its grant with requires_mark, so an unmarked hostile is neither
    # passable nor denied its Opportunity Attack, and only the marked foe is.
    from combat import creature_passage
    from combat.typed_executor import bears_mark, mark_condition_id
    from tests.auto_worker1_support import LEFT, RIGHT, act, fight, reload, settle

    row = next(r for r in _move_rows("TAL_THREAD_THREAD_THROUGH_THE_CROWD") if r.get("type") == "creature_passage")
    assert row.get("requires_mark") == "Thread Line"
    silk = next(r for r in _move_rows("tianxia.talent.thread.silk_step") if r.get("type") == "creature_passage")
    assert silk.get("requires_mark") == "Thread Line"
    folder = tmp_path / "thread-passage"
    folder.mkdir()
    combat, table, mid = fight(folder, [], cl=10, extra_actions=[
        ("Fixture Thread Passage", {"effects": [row], "target_kind": "SELF", "economy": "NONE"}),
    ])
    settle(lambda a: act(table, mid, "Fixture Thread Passage", a))
    engine = reload(combat, mid)
    mover, foe = engine.state.actors[LEFT], engine.state.actors[RIGHT]
    marks = [c for c in mover.conditions.values() if c.condition_id == creature_passage.MARK]
    assert len(marks) == 1 and marks[0].data["no_oa"] == "crossed" and marks[0].data["mode"] == "difficult"
    assert marks[0].expires_on == "END_OF_CURRENT_TURN"
    # Unmarked: no passage grant at all, and a crossing recorded for another
    # reason does not deny the foe its Opportunity Attack (the grant's scope
    # gates remember_crossing/protection, not only through).
    assert creature_passage.permission(engine, mover, foe) is None
    creature_passage.remember_crossing(engine, mover, foe, None)
    assert creature_passage.protection(engine, foe, mover) is None
    # Marked with the mover's Thread Line: difficult passage, and crossing
    # that foe denies its Opportunity Attack.
    engine._apply_condition(foe, mark_condition_id("Thread Line", LEFT), "fixture:thread-line", LEFT,
                            expires_on="UNTIL_REMOVED")
    assert bears_mark(foe, LEFT, "Thread Line")
    assert ("difficult", None) in creature_passage.grants(engine, mover, foe)
    creature_passage.remember_crossing(engine, mover, foe, None)
    assert creature_passage.protection(engine, foe, mover) is False


def test_warleader_standard_state_applies_without_a_menu(tmp_path):
    # RIDERRET9F1: each Standard is its own talent action ("Set the Standard: ..."), so its state row carries no
    # menu/option tag. effect_eligibility refuses a menu-tagged effect whose menu no action defines, which left the
    # Warleader Standard marker unapplied; untagged, the act itself is the pick and the condition source records
    # which Standard set it.
    from tests.auto_worker1_support import LEFT, act, fight, reload, settle

    row = next(r for r in _move_rows("tianxia.talent.warleader.ironclad_line")
               if r.get("type") == "state" and r.get("name") == "warleader_standard")
    assert "menu" not in row and "option" not in row
    folder = tmp_path / "warleader-standard"
    folder.mkdir()
    combat, table, mid = fight(folder, ["tianxia.talent.warleader.ironclad_line"],
                               spheres=["tianxia.sphere.warleader"], cl=10)
    engine = reload(combat, mid)
    action = next(a for a in engine.action_catalog.values() if a.owner_id == LEFT
                  and any(r.get("type") == "state" and r.get("name") == "warleader_standard"
                          for r in (((a.parameters or {}).get("typed") or {}).get("effects") or [])))
    settle(lambda a: act(table, mid, action.display_name, a))
    engine = reload(combat, mid)
    assert _holds(engine, LEFT, "condition:typed.state.warleader_standard")
# RIDERRET14: rider rows retyped from bespoke types into the existing blocks (subpaths/support). One row per
# retyped clause: (label, mechanic, row finder, observe). Each behaviour row is lifted from the generated
# authority and run through typed_executor.run_effects on the synthetic _move_engine, so the printed effect
# is checked in play, not as data shape. Staff Form's two rows are compile-time passives (integrated weapon
# variants and reach variants are built by the compiler), so that row checks the sealed data shape instead.
RETYPED_RIDER_ROWS14 = [
    ("Funeral Candle sustained Disadvantage", "tianxia.tradition.spirit.candlemaker.feature.funeral_light",
     lambda rows: next(r for r in rows if r.get("type") == "disadvantage"),
     lambda engine, mover, target: any(
         (c.data or {}).get("rule", {}).get("concentration_mode") == "DISADVANTAGE"
         and (c.data or {}).get("rule", {}).get("next") is True
         for c in target.conditions.values() if c.condition_id == "condition:typed.concentration_mode")),
    ("Slip the Conclusion places an Unwritten Trace", "tianxia.tradition.spirit.unwritten_footprint.feature.step_no_record_keeps",
     lambda rows: next(r for r in rows if r.get("type") == "mark" and r.get("mark") == "Unwritten Trace"),
     lambda engine, mover, target: typed_executor.bears_mark(target, mover.entity_id, "Unwritten Trace")),
    ("Steal the Witness failure holds Unwritten with an end-of-turn repeat save",
     "tianxia.tradition.spirit.unwritten_footprint.feature.steal_the_witness",
     lambda rows: next(r for r in rows if r.get("type") == "condition" and r.get("condition") == "unwritten"),
     lambda engine, mover, target: any(((c.data or {}).get("repeat_save") or {}).get("ability") == "WIS"
                                        for c in target.conditions.values() if c.condition_id == "condition:typed.unwritten")),
    ("Black-Seal Edict failure holds the edict with an end-of-turn repeat save", "tianxia.talent.ink.black_seal_edict",
     lambda rows: next(r for r in rows if r.get("type") == "condition" and r.get("condition") == "ink_edict"
                       and r.get("repeat_save")),
     lambda engine, mover, target: any(((c.data or {}).get("repeat_save") or {}).get("ability") == "CHA"
                                        for c in target.conditions.values() if c.condition_id == "condition:typed.ink_edict")),
    ("Space Between Blades blocks the attacker's Opportunity Attacks", "tianxia.talent.space.space_between_blades",
     lambda rows: next(r for r in rows if r.get("type") == "reaction_denied"),
     lambda engine, mover, target: any(c.condition_id == typed_executor.NO_OPPORTUNITY for c in target.conditions.values())),
    ("Space Between Blades bonus arms Proficiency Bonus on the next damage roll", "tianxia.talent.space.space_between_blades",
     lambda rows: next(r for r in rows if r.get("type") == "roll_modifier" and r.get("amount") == "pb"),
     lambda engine, mover, target: any((c.data or {}).get("amount") == "pb" and (c.data or {}).get("consume") == "next"
                                        for c in mover.conditions.values() if c.condition_id == ROLL_RECORD)),
]


def test_each_retyped_rider_row14_does_what_the_bible_prints():
    for label, mechanic_id, find_row, observe in RETYPED_RIDER_ROWS14:
        engine = _move_engine()
        mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
        engine.state.actors[AN].position = Position(x=15, y=15)
        typed_executor.run_effects(_move_context(engine, mover, target), [find_row(_move_rows(mechanic_id))])
        assert observe(engine, mover, target), label
    staff_rows = _move_rows("tianxia.subpath.body.bojutsu.feature.staff_form")
    assert any(r.get("kind") == "integrated_weapon" and r.get("group") == "staff" for r in staff_rows)
    assert any(r.get("kind") == "reach_bonus" and r.get("feet") == 5 and r.get("own_turn") is True
               and r.get("attacks", {}).get("group") == "staff" for r in staff_rows)
    # Ambush Without Hatred stays NEEDS-SYSTEM (RIDERRET14F1): no damage roll record may arm from Step No
    # Record Keeps until a qualified, CL-scaled seam exists. The Bible grants it only "when you deal damage
    # to a creature that had not noticed you immediately before the attack or technique"
    # (03_spirit_awakening_traditions.md:5702), at 1d6 (2d6 at CL10, 3d6 at CL18); the unqualified held 1d6
    # dealt damage the printed clause does not grant, so the row is a rider again and the Slip save above
    # (mark row) is the part that still executes.
    slip_rows = _move_rows("tianxia.tradition.spirit.unwritten_footprint.feature.step_no_record_keeps")
    assert not any(r.get("type") == "roll_modifier" for r in slip_rows), "Ambush Without Hatred armed again"
    assert any(r.get("type") == "unwritten_ambush" for r in slip_rows), "Ambush Without Hatred rider row missing"
    # Black-Seal Edict deny rows: each deny lands its stop condition only when its menu option is the
    # stored pick; another pick gates the same row out (combat/effect_eligibility.picked), so forbidding
    # Teleport cannot also forbid turning Invisible.
    from combat.ext import menus

    edict_rows = _move_rows("tianxia.talent.ink.black_seal_edict")
    menu_row = next(r for r in edict_rows if r.get("type") == "menu")
    for row_type, option, condition_id in [
        ("deny_teleport", "Teleport", "condition:typed.deny_teleport"),
        ("deny_invisible", "Turn Invisible", typed_executor.NO_INVISIBLE),
    ]:
        deny_row = next(r for r in edict_rows if r.get("type") == row_type)
        for pick_option, expect in ((option, True), ("Speak commands", False)):
            engine = _move_engine()
            engine.__dict__["_menu_catalog"] = {"ink_edict": menu_row}
            mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
            engine.state.actors[AN].position = Position(x=15, y=15)
            menus.pick(engine, mover, "ink_edict", pick_option, "test:edict_pick")
            typed_executor.run_effects(_move_context(engine, mover, target), [deny_row])
            stops = [c for c in target.conditions.values() if c.condition_id == condition_id]
            assert bool(stops) is expect, f"{row_type} with pick {pick_option!r}"
            if expect:
                assert stops[0].expires_on == "CONCENTRATION_END", f"{row_type} on-fail expiry"
    # The on-fail stops share the edict's own lifetime (RIDERRET14F2): stamped ends_with_instance, they
    # end when the edict instance ends -- Concentration end, or the bearer's successful end-of-turn
    # repeat save (which removes only the edict instance; reconcile releases the stops). Before this,
    # Turn Invisible was stopped only until the caster's next turn and Teleport stayed stopped after a
    # successful repeat save. The on-success stops end at the start of the caster's next turn.
    for row_type, option, condition_id in [
        ("deny_teleport", "Teleport", "condition:typed.deny_teleport"),
        ("deny_invisible", "Turn Invisible", typed_executor.NO_INVISIBLE),
    ]:
        deny_rows = [r for r in edict_rows if r.get("type") == row_type]
        engine = _move_engine()
        engine.__dict__["_menu_catalog"] = {"ink_edict": menu_row}
        mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
        engine.state.actors[AN].position = Position(x=15, y=15)
        menus.pick(engine, mover, "ink_edict", option, "test:edict_pick")
        parent_row = next(r for r in edict_rows if r.get("type") == "condition"
                          and r.get("condition") == "ink_edict" and r.get("repeat_save"))
        typed_executor.run_effects(_move_context(engine, mover, target), [parent_row, deny_rows[0]])
        parent_iid = next(iid for iid, c in target.conditions.items()
                          if c.condition_id == "condition:typed.ink_edict")
        stop = next(c for c in target.conditions.values() if c.condition_id == condition_id)
        assert stop.expires_on == "CONCENTRATION_END", f"{row_type} on-fail expiry with edict live"
        assert (stop.data or {}).get("ends_with_instance") == parent_iid, f"{row_type} ends with edict instance"
        del target.conditions[parent_iid]  # a successful repeat save removes only the edict instance
        typed_executor.reconcile(engine)
        assert not any(c.condition_id == condition_id for c in target.conditions.values()), \
            f"{row_type} still stops after the edict ends"
        engine = _move_engine()
        engine.__dict__["_menu_catalog"] = {"ink_edict": menu_row}
        mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
        engine.state.actors[AN].position = Position(x=15, y=15)
        menus.pick(engine, mover, "ink_edict", option, "test:edict_pick")
        typed_executor.run_effects(_move_context(engine, mover, target), [deny_rows[1]])
        stop = next(c for c in target.conditions.values() if c.condition_id == condition_id)
        assert stop.expires_on == "START_OF_SOURCE_NEXT_TURN", f"{row_type} on-success expiry"


# RIDERRET6: rider rows retyped as data into the general blocks, run through the same Gate 2 table harness as
# RETYPED_MOVES above. One row per retyped kind checked here, each naming the mechanic that carries it for real:
# Hollow Step's Invisible / creature passage / first-attack Advantage
# ("Become Invisible"; "Move through creatures and nonartifact objects as difficult terrain";
# "When the effect ends, gain Advantage on your first attack roll before the end of your next turn",
# 01_body_refining_subpaths.md:1403-1409), Sumo Strike's size-gated push ("Push the target 10 feet",
# :296), Staggering Blow's Speed choice ("Reduce its Speed by 10 feet until the start of your next turn",
# :386) and Radiant Fist's "Prevent the target from benefiting from Invisible until the start of your
# next turn" (:1222). The rows are read from the built authority, so a dropped or mistyped retype fails here.
HOLLOW_STEP = "tianxia.subpath.body.kukishin.feature.hollow_step"
SUMO_STRIKE = "tianxia.subpath.body.sumo.feature.sumo_strike"
STAGGERING_BLOW = "tianxia.subpath.body.drunken_fist.feature.staggering_blow"
RADIANT_FIST = "tianxia.subpath.body.goruden.feature.radiant_fist"


def _rider_rows(mechanic_id: str, row_type: str, **want) -> list[dict]:
    return [r for r in _move_rows(mechanic_id) if r.get("type") == row_type
            and all(r.get(key) == value for key, value in want.items())]


def test_retyped_rider_rows_do_what_the_bible_prints_in_play():
    # Hollow Step: no bespoke hollow_step row remains; its general rows land together on the mover.
    assert not _rider_rows(HOLLOW_STEP, "hollow_step")
    invisible = _rider_rows(HOLLOW_STEP, "condition", condition="invisible", applies_to="self")
    passage = _rider_rows(HOLLOW_STEP, "creature_passage", applies_to="self")
    advantage = _rider_rows(HOLLOW_STEP, "advantage", applies_to="self")
    assert len(invisible) == len(passage) == len(advantage) == 1
    engine = _move_engine()
    mover = engine.state.actors[MOVE_MOVER]
    typed_executor.run_effects(_move_context(engine, mover), [*invisible, *passage, *advantage])
    held = {c.condition_id for c in mover.conditions.values()}
    assert "condition:typed.invisible" in held
    assert "condition:typed.creature_passage" in held
    assert any(m.target_field == "attack_mode" and m.value == "ADVANTAGE" for m in mover.modifiers.values())

    # Sumo Strike: a target no more than one size larger is pushed the printed 10 feet.
    gate = _rider_rows(SUMO_STRIKE, "if_size_at_most", larger=1)
    assert len(gate) == 1
    engine = _move_engine()
    pusher, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    pusher.position = Position(x=5, y=5)
    target.position = Position(x=6, y=5)
    engine.state.actors[AN].position = Position(x=15, y=15)
    typed_executor.run_effects(_move_context(engine, pusher, target), gate)
    assert (target.position.x, target.position.y) == (6 + 10 // engine.grid.square_size_ft, 5)

    # Staggering Blow: the Reduce Speed choice carries a -10 speed modifier on the target.
    speed_rows = _rider_rows(STAGGERING_BLOW, "speed", applies_to="target", flat=-10)
    assert len(speed_rows) == 1
    engine = _move_engine()
    pusher, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    typed_executor.run_effects(_move_context(engine, pusher, target), speed_rows)
    assert any(m.target_field == "speed_ft" and m.value == -10 for m in target.modifiers.values())

    # Radiant Fist: Deny Invisible puts the no-invisible condition on the target.
    deny = _rider_rows(RADIANT_FIST, "deny_invisible", applies_to="target")
    assert len(deny) == 1
    engine = _move_engine()
    pusher, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    typed_executor.run_effects(_move_context(engine, pusher, target), deny)
    assert any(c.condition_id == "condition:typed.no_invisible" for c in target.conditions.values())


# NAMEDSTATE1D: per-ability named states now run as the general state / if_state pair (combat/ext/states.py), one
# table row per retyped state. The printed form comes from the pinned Bible; the sibling benefit is what its own row
# grants. The reader is a synthetic setup action, so the checked behaviour is the state, not an ability's add-on.
BIBLE = ROOT / "authority" / "bible"
NAMED_STATES = [
    {
        "talent": "TAL_WAX_LIVING_WAX_FORM",
        "sphere": "tianxia.sphere.wax",
        "cl": 10,
        "activate": "Living Wax Form: Set Body",
        "state": "condition:typed.state.living_wax_form",
        "also": "condition:typed.state.living_wax_form_set_body",
        "bible": ("02_aspects_of_the_dao/80_wax.md", "Duration:** 1 minute (no Concentration)"),
        "temporary_hp": 30,  # Set Body: 3 × your Cultivation Level at CL 10
        "modifiers": [],
    },
    {
        "talent": "tianxia.talent.blood.scarlet_mist_form",
        "sphere": "tianxia.sphere.blood",
        "cl": 15,
        "activate": "Scarlet Mist Form",
        "state": "condition:typed.state.scarlet_mist_form",
        "also": "condition:typed.creature_passage",
        "bible": ("02_aspects_of_the_dao/11_blood.md", "Scarlet Mist Form (Bonus Action, Conc 1 min, 6 CP)"),
        "temporary_hp": None,
        "modifiers": [("damage_resistance", kind) for kind in ("BLUDGEONING", "PIERCING", "SLASHING")],
    },
]


def _named_state(state_id: str) -> str:
    return state_id.rsplit(".", 1)[-1]


def _state_reader(state_id: str):
    """A synthetic setup action whose damage lands only while `state_id` runs."""
    return [("State Reader", {
        "effects": [{
            "type": "if_state",
            "names": [_named_state(state_id)],
            "effects": [{
                "type": "damage",
                "applies_to": "target",
                "flat": 5,
                "formula": "none",
                "damage_types": ["force"],
                "duration": "instant",
                "evidence": "synthetic state reader",
            }],
        }],
        "target_kind": "HOSTILE_ENTITY",
        "economy": "NONE",
    })]


def _holds(engine, actor_id: str, condition_id: str) -> bool:
    return any(c.condition_id == condition_id for c in engine.state.actors[actor_id].conditions.values())


def _rounds_until_expiry(combat, table, mid: str, actor_id: str, condition_id: str, bound: int = 60):
    """End committed table turns until the state expires; return (last round seen, first round gone).

    The printed minute is ten rounds from activation, counted on the engine's round clock, so a check that only says
    "gone within N turn ends" would pass for an early end too."""
    from tests.auto_worker1_support import act
    last_present = None
    for _ in range(bound):
        engine = combat._load_session(mid).engine
        if _holds(engine, actor_id, condition_id):
            last_present = engine.state.round_number
        elif last_present is not None:
            return last_present, engine.state.round_number
        table.state(mid)
        result = act(table, mid, "end")
        assert result["status"] == "COMMITTED", result
    raise AssertionError(f"{condition_id} did not end within {bound} turn ends")


def test_named_states_are_held_read_and_expire_at_the_printed_duration(tmp_path):
    from tests.auto_worker1_support import LEFT, RIGHT, act, fight, reload, settle, turn

    for row in NAMED_STATES:
        bible_file, printed = row["bible"]
        assert printed in (BIBLE / bible_file).read_text(encoding="utf-8")

        folder = tmp_path / _named_state(row["state"])
        folder.mkdir()
        combat, table, mid = fight(
            folder, [row["talent"]], spheres=[row["sphere"]], cl=row["cl"], maximum_rounds=30,
            extra_actions=_state_reader(row["state"]))
        engine = reload(combat, mid)
        assert not _holds(engine, LEFT, row["state"])

        settle(lambda a: act(table, mid, "State Reader", a, target_id=RIGHT))
        engine = reload(combat, mid)
        foe_hp = engine.state.actors[RIGHT].current_hp

        settle(lambda a: act(table, mid, row["activate"], a))
        engine = reload(combat, mid)
        activated_round = engine.state.round_number
        assert _holds(engine, LEFT, row["state"])
        assert _holds(engine, LEFT, row["also"])
        actor = engine.state.actors[LEFT]
        if row["temporary_hp"] is not None:
            assert actor.temporary_hp == row["temporary_hp"]
        assert set(row["modifiers"]) <= {(m.target_field, m.value) for m in actor.modifiers.values()}

        settle(lambda a: act(table, mid, "State Reader", a, target_id=RIGHT))
        engine = reload(combat, mid)
        assert engine.state.actors[RIGHT].current_hp == foe_hp - 5

        last_present, first_gone = _rounds_until_expiry(combat, table, mid, LEFT, row["state"])
        assert last_present == activated_round + 9, "a one-minute form lasts ten rounds"
        assert first_gone == activated_round + 10
        turn(table, mid, LEFT)
        engine = reload(combat, mid)
        assert not _holds(engine, LEFT, row["state"])

        settle(lambda a: act(table, mid, "State Reader", a, target_id=RIGHT))
        assert reload(combat, mid).state.actors[RIGHT].current_hp == foe_hp - 5
        assert combat._load_session(mid).verify()["status"] == "PASS"


# RIDERRET4 CL18: Primordial Dust's retyped resistance row (and its existing flight condition row) do what
# the Bible prints at the table. The rows are read from the generated authority, so the check follows the
# data the builder ships; the synthetic probe action only carries them through a real table commit.
def test_primordial_dust_resistance_and_fly_speed_at_the_table(tmp_path):
    from tests.auto_worker1_support import LEFT, act, fight, reload

    bible = (BIBLE / "03_paths_and_subpaths/02_qi_cultivation_subpaths.md").read_text()
    assert "Gain a Fly Speed of 40 feet and Hover." in bible
    assert "Gain Resistance to all damage except Force, Radiant, and Void." in bible
    mechanic = json.loads(MOVE_AUTHORITY.read_text())["mechanics"][
        "tianxia.subpath.qi.dust_cultivator.feature.primordial_dust"]
    rows = [row for row in mechanic["effects"] if row.get("type") in ("condition", "resistance")]
    assert [row["type"] for row in rows] == ["condition", "resistance"], rows
    combat, table, mid = fight(tmp_path, [], cl=18, extra_actions=[("Primordial Dust Probe", {"effects": rows})])
    act(table, mid, "Primordial Dust Probe")
    actor = reload(combat, mid).state.actors[LEFT]
    resisted = {str(m.value) for m in actor.modifiers.values() if m.target_field == "damage_resistance"}
    assert resisted == {"ACID", "BLUDGEONING", "COLD", "FIRE", "LIGHTNING", "NECROTIC",
                        "PIERCING", "POISON", "PSYCHIC", "SLASHING", "THUNDER"}
    flight = [c for c in actor.conditions.values()
              if c.condition_id == "condition:typed.dust_cultivator_primordial_dust_flight"]
    assert flight and flight[0].data["fly_speed_ft"] == 40 and flight[0].data["flight_hover"] == 1
    assert combat._load_session(mid).verify()["status"] == "PASS"


# RIDERRET4F1 / DUETRT-warleader: Fierce Shout adds PB to an ally's first hit (outgoing).
# The general next_damage_bonus block adds to damage the holder takes (incoming, consumed
# in defend), so typing this row with it taxed every affected ally instead; it must never
# become next_damage_bonus. The outgoing seam is the general roll_modifier record on the
# ally's next damage roll (amount pb, spent once). Rows come from the generated authority;
# the probe carries them through a real table commit and reload.
def test_fierce_shout_never_grants_incoming_damage_bonus_at_the_table(tmp_path):
    from tests.auto_worker1_support import LEFT, act, fight, reload

    bible = (BIBLE / "02_aspects_of_the_dao/78_warleader.md").read_text()
    assert "Affected allies add **`+PB` damage** to their first hit" in bible
    mechanic = json.loads(MOVE_AUTHORITY.read_text())["mechanics"]["WARLEADER_BASE_FIERCE_SHOUT"]
    rows = mechanic["effects"]
    assert [row["type"] for row in rows] == ["roll_modifier"], rows
    assert rows[0]["roll"] == "damage" and rows[0]["amount"] == "pb" and rows[0]["consume"] == "next", rows
    combat, table, mid = fight(tmp_path, [], extra_actions=[("Fierce Shout Probe", {"effects": rows})])
    act(table, mid, "Fierce Shout Probe")
    state = reload(combat, mid).state
    marked = [c.condition_id for actor in state.actors.values() for c in actor.conditions.values()
              if c.condition_id.startswith("condition:typed.mark.next_damage_bonus:")]
    assert marked == [], marked
    assert combat._load_session(mid).verify()["status"] == "PASS"


# NAMEDSTATE1C rows, folded into this file (RATCHET1: no new test file). One probe per
# behaviour a player hits in a normal fight; rows are named by id, never by printed prose.
_NAMED_C_STATE = "condition:typed.state."
_NAMED_C_MANTLE = "tianxia.talent.destruction.calamity_mantle"
_NAMED_C_JOINT_LOCK = "tianxia.subpath.body.mantis_style.feature.joint_lock"
_NAMED_C_SHUT_GATE = "tianxia.talent.pressure_points.shut_the_heaven_gate"


def _named_c_mechanics():
    return json.loads(MOVE_AUTHORITY.read_text())["mechanics"]


def _named_c_walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _named_c_walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _named_c_walk(child)


def _named_c_rows(mechanics, mechanic_id, kind):
    return [row for row in _named_c_walk(mechanics[mechanic_id]) if row.get("type") == kind]


def _named_c_ctx(engine, duration):
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    action = next(a for a in engine.action_catalog.values() if a.owner_id == ME)
    typed = {"effects": [], "riders": [], "duration": duration,
             "numbers": {"pb": 4, "cl": 10, "save_dc": 16, "attack_bonus": 5}}
    return typed_executor.Context(engine, me, action, None, typed, [foe], foe, {}), me, foe


def _named_c_rounds(engine, count):
    for _ in range(count * len(engine.state.initiative_order)):
        engine.end_turn()


def _named_c_modifiers(actor, field):
    return [m for m in actor.modifiers.values() if m.target_field == field]


def _probe_named_c_state_pair_sets_reads_and_expires():
    engine = duel([_NAMED_C_MANTLE])
    ctx, me, foe = _named_c_ctx(engine, {"kind": "minutes", "amount": 1})
    typed_executor.run_effects(ctx, [
        {"type": "state", "name": "regression_probe", "applies_to": "self",
         "duration": {"kind": "minutes", "amount": 1}},
        {"type": "if_state", "names": ["regression_probe"], "effects": [
            {"type": "speed", "applies_to": "target", "flat": -10, "duration": "one_minute",
             "evidence": "while the state runs"}]},
    ])
    state = next(c for c in me.conditions.values() if c.condition_id == _NAMED_C_STATE + "regression_probe")
    assert state.expires_on == typed_executor.clock_expiry(engine, "minutes", 1)
    assert [m.value for m in _named_c_modifiers(foe, "speed_ft")] == [-10]
    # An if_state of a state that is not running applies nothing.
    typed_executor.run_effects(ctx, [
        {"type": "if_state", "names": ["not_running"], "effects": [
            {"type": "speed", "applies_to": "target", "flat": -5, "duration": "one_minute",
             "evidence": "while the state runs"}]},
    ])
    assert [m.value for m in _named_c_modifiers(foe, "speed_ft")] == [-10]
    _named_c_rounds(engine, 9)
    assert any(c.condition_id == _NAMED_C_STATE + "regression_probe" for c in engine.state.actors[ME].conditions.values())
    _named_c_rounds(engine, 1)
    assert not any(c.condition_id == _NAMED_C_STATE + "regression_probe" for c in engine.state.actors[ME].conditions.values())


def _probe_named_c_mantle_state_ends_when_concentration_ends():
    mantle = _named_c_mechanics()[_NAMED_C_MANTLE]
    engine = duel([_NAMED_C_MANTLE])
    ctx, me, _foe = _named_c_ctx(engine, mantle["duration"])
    engine._start_concentration(me, ctx.source)
    typed_executor.run_effects(ctx, mantle["effects"])
    state = next(c for c in me.conditions.values() if c.condition_id == _NAMED_C_STATE + "calamity_mantle")
    assert state.expires_on == "CONCENTRATION_END"
    engine._end_concentration(me, "TEST")
    assert not any(c.condition_id == _NAMED_C_STATE + "calamity_mantle"
                   for c in engine.state.actors[ME].conditions.values())


def _probe_named_c_joint_lock_restraint_keeps_its_duration():
    mechanics = _named_c_mechanics()
    restrained = [row for row in _named_c_rows(mechanics, _NAMED_C_JOINT_LOCK, "condition") if row.get("condition") == "restrained"]
    assert len(restrained) == 1
    assert restrained[0]["duration"] == "until_start_of_next_turn"
    # until_escape would replace that duration with UNTIL_REMOVED (combat/typed_executor.py block_condition).
    assert "until_escape" not in restrained[0]


def _probe_named_c_press_mark_reaches_a_willing_target_without_a_save():
    effects = _named_c_mechanics()["INK_BASE_PRESS_MARK"]["effects"]
    assert [row["type"] for row in effects] == ["choose_willing"]
    willing = effects[0]
    assert willing["unwilling_save"]["ability"] == "dex"
    assert [row["type"] for row in willing["effects"]] == ["mark"]
    assert willing["effects"][0]["mark"] == "Ink Mark"


def _probe_named_c_shut_the_heaven_gate_failed_and_successful_save_rows():
    mechanics = _named_c_mechanics()
    assert not _named_c_rows(mechanics, _NAMED_C_SHUT_GATE, "pp_heaven_gate")
    stunned = [row for row in _named_c_rows(mechanics, _NAMED_C_SHUT_GATE, "condition") if row.get("condition") == "stunned"]
    assert stunned and stunned[0]["applies_to"] == "target"
    shocked = [row for row in _named_c_rows(mechanics, _NAMED_C_SHUT_GATE, "extra_damage") if row.get("damage_types") == ["force"]]
    assert shocked and shocked[0]["dice"] == {"count": 4, "sides": 10}
    dazed = [row for row in _named_c_rows(mechanics, _NAMED_C_SHUT_GATE, "condition") if row.get("condition") == "pp_dazed"]
    assert dazed and dazed[0]["applies_to"] == "target"


NAMED_STATE_C_PROBES = (
    ("a_state_is_set_read_by_if_state_and_ends_at_the_printed_time", _probe_named_c_state_pair_sets_reads_and_expires),
    ("calamity_mantle_state_ends_when_concentration_ends", _probe_named_c_mantle_state_ends_when_concentration_ends),
    ("joint_lock_restraint_keeps_its_printed_duration", _probe_named_c_joint_lock_restraint_keeps_its_duration),
    ("press_mark_reaches_a_willing_target_without_a_save", _probe_named_c_press_mark_reaches_a_willing_target_without_a_save),
    ("shut_the_heaven_gate_failed_and_successful_save_rows", _probe_named_c_shut_the_heaven_gate_failed_and_successful_save_rows),
)


@pytest.mark.parametrize("case,probe", NAMED_STATE_C_PROBES, ids=[case for case, _ in NAMED_STATE_C_PROBES])
def test_named_state_c_rows_behave_by_id(case, probe):
    probe()


# ---------------------------------------------------------------- rider retypes (RIDERRET15)
# One probe per retyped row group: the real rows from the generated authority run through
# run_effects in a duel, so a bespoke type creeping back fails here (it would only rider).
_R15_STANDARD = "condition:typed.state.warleader_standard"
_R15_WARLEADER = ("tianxia.talent.warleader.shieldbrothers", "tianxia.talent.warleader.courier_s_dash",
                  "tianxia.talent.warleader.marked_objective", "tianxia.talent.warleader.legion_unending")


def _r15_mechanics():
    return json.loads(MOVE_AUTHORITY.read_text())["mechanics"]


def _r15_rows(mechanics, mechanic_id, kind):
    return _named_c_rows(mechanics, mechanic_id, kind)


def _probe_r15_shieldbrothers_standard_state():
    mechanics = _r15_mechanics()
    for mid in _R15_WARLEADER:
        assert not _r15_rows(mechanics, mid, "warleader_standard"), mid
    mech = mechanics["tianxia.talent.warleader.shieldbrothers"]
    assert "+2 AC" in mech["effects"][0]["evidence"]  # Bible 78_warleader.md:43
    engine = duel([])
    ctx, me, _foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    typed_executor.run_effects(ctx, mech["effects"])
    assert any(c.condition_id == _R15_STANDARD for c in me.conditions.values())


def _probe_r15_focusing_cry_gains_martial_focus():
    mechanics = _r15_mechanics()
    rows = _r15_rows(mechanics, "tianxia.talent.warleader.focusing_cry", "gain_resource")
    assert len(rows) == 1 and rows[0].get("exclude_self") is True
    engine = duel([])
    ctx, me, _foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    me.resources[rows[0]["resource_id"]] = 0
    typed_executor.run_effects(ctx, [{**rows[0], "applies_to": "self"}])
    assert me.resources[rows[0]["resource_id"]] == 1


def _probe_r15_karma_invoke_holds_next_roll_records():
    # Bible 42_karma.md:39 prints ONE die on "the next attack roll, ability check, or saving
    # throw": one record holding all three kinds, spent by whichever kind comes first.
    mechanics = _r15_mechanics()
    options = {o["label"]: o for o in mechanics["TAL_KARMA_INVOKE_THE_LEDGER"]["options"]}
    for label, amount in (("Debt", "-1d4"), ("Grace", "1d4")):
        rows = [r for r in options[label]["effects"] if r["type"] == "roll_modifier"]
        assert len(rows) == 1 and rows[0].get("rolls") == ["attack", "check", "save"], label
        assert rows[0]["amount"] == amount and rows[0]["consume"] == "next", label  # Bible :39 base die
    debt_rows = [r for r in options["Debt"]["effects"] if r["type"] == "roll_modifier"]
    engine = duel([])
    ctx, _me, foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    typed_executor.run_effects(ctx, debt_rows)
    records = [c for c in foe.conditions.values() if c.condition_id == ROLL_RECORD]
    assert len(records) == 1 and records[0].data["rolls"] == ["attack", "check", "save"]
    assert roll_modifiers(engine, foe, "damage") == []  # an unlisted kind neither fires nor spends it
    got = roll_modifiers(engine, foe, "attack")
    assert len(got) == 1 and got[0]["amount"] <= -1
    # The one die is spent: a later save or check before the deadline gets nothing.
    assert roll_modifiers(engine, foe, "save") == []
    assert roll_modifiers(engine, foe, "check") == []
    assert not [c for c in foe.conditions.values() if c.condition_id == ROLL_RECORD]


def _probe_r15_karma_relief_ends_one_chosen_condition():
    mechanics = _r15_mechanics()
    grace = next(o for o in mechanics["TAL_KARMA_SETTLE_MINOR_ACCOUNT"]["options"] if o["label"] == "Grace")
    rows = [r for r in grace["effects"] if r["type"] == "end_effect"]
    assert len(rows) == 1 and rows[0]["conditions"] == ["grappled", "prone"]
    engine = duel([])
    ctx, me, foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    for name in ("grappled", "prone"):
        engine._apply_condition(foe, f"condition:typed.{name}", "test:r15", me.entity_id,
                                expires_on="UNTIL_REMOVED", data={})
    typed_executor.run_effects(ctx, rows)
    held = {c.condition_id for c in foe.conditions.values()}
    assert len({"condition:typed.grappled", "condition:typed.prone"} & held) == 1


def test_reapply_ended_hands_the_removed_condition_to_self():
    # REMOVED1: "you gain the condition you removed" (life_take_affliction) --
    # the condition the end_effect row ends is handed straight to the user.
    engine = duel([])
    ctx, me, foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    engine._apply_condition(foe, "condition:typed.grappled", "test:removed1", me.entity_id,
                            expires_on="UNTIL_REMOVED", data={})
    typed_executor.run_effects(ctx, [
        {"type": "end_effect", "applies_to": "target", "conditions": ["grappled"]},
        {"type": "reapply_ended", "applies_to": "self"},
    ])
    assert not any(c.condition_id == "condition:typed.grappled" for c in foe.conditions.values())
    assert any(c.condition_id == "condition:typed.grappled" for c in me.conditions.values())


def test_reapply_ended_hands_on_the_ended_affliction_not_its_companion():
    # REMOVED1F1: ending an affliction also ends the companion it supplied
    # (afflictions.remove_companions, on CONDITION_REMOVED). The hand-on must
    # carry the affliction the row ended, not that companion.
    engine = duel([])
    ctx, me, foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    engine._apply_condition(foe, "condition:typed.affliction", "test:removed1", me.entity_id,
                            expires_on="UNTIL_REMOVED",
                            data={"rule": {}, "speed": 0, "ac": 0, "periodic": [], "menu": "test_menu",
                                  "picks": [], "parts": {}, "pb": 2, "name": "Test Affliction",
                                  "label": "Test Affliction"})
    engine._apply_condition(foe, "condition:typed.silenced", "test:removed1", me.entity_id,
                            expires_on="UNTIL_REMOVED",
                            data={"companion_of": "affliction", "companion_menu": "test_menu"})
    typed_executor.run_effects(ctx, [
        {"type": "end_effect", "applies_to": "target", "conditions": ["affliction"]},
        {"type": "reapply_ended", "applies_to": "self"},
    ])
    held_foe = {c.condition_id for c in foe.conditions.values()}
    held_me = {c.condition_id for c in me.conditions.values()}
    assert "condition:typed.affliction" not in held_foe
    assert "condition:typed.silenced" not in held_foe
    assert "condition:typed.affliction" in held_me
    assert "condition:typed.silenced" not in held_me


def _probe_r15_dust_erode_ac_bonus():
    mechanics = _r15_mechanics()
    mech = mechanics["tianxia.subpath.qi.dust_cultivator.feature.dust_to_dust"]
    erode = next(o for o in mech["options"] if o["label"] == "Erode Defense")
    save = erode["effects"][0]
    fail_row, ok_row = save["on_fail"][0], save["on_success"][0]
    assert (fail_row["type"], fail_row["flat"]) == ("ac_bonus", -2)  # Bible 02_qi_cultivation_subpaths.md:1282
    assert (ok_row["type"], ok_row["flat"]) == ("ac_bonus", -1)      # Bible :1283
    engine = duel([])
    ctx, _me, foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    typed_executor.run_effects(ctx, [fail_row])
    assert any(m.value == -2 and "armor" in m.target_field for m in foe.modifiers.values())


def _probe_r15_regulated_and_steal_shapes():
    mechanics = _r15_mechanics()
    breathing = _r15_rows(mechanics, "TAL_QIWEAVING_REGULATED_BREATHING", "repeat_save")
    assert len(breathing) == 1 and breathing[0]["conditions"] == ["turbulent"] and breathing[0]["count"] == 1
    steal = _r15_rows(mechanics, "TAL_SCOUNDREL_STEAL_ONGOING_TECHNIQUE", "contest_against")
    assert len(steal) == 1
    assert steal[0]["actor_check"]["skill"] == "Sleight of Hand"
    assert steal[0]["target_check"] == {"kind": "dc", "basis": "cultivation",
                                         "label": "the creature's Cultivation Save DC"}
    inner = steal[0]["on_success"]
    assert len(inner) == 1 and inner[0]["type"] == "transfer_effect" and inner[0]["mode"] == "steal"


RIDERRET15_PROBES = (
    ("shieldbrothers_standard_state", _probe_r15_shieldbrothers_standard_state),
    ("focusing_cry_gains_martial_focus", _probe_r15_focusing_cry_gains_martial_focus),
    ("karma_invoke_next_roll_records", _probe_r15_karma_invoke_holds_next_roll_records),
    ("karma_relief_ends_one_chosen_condition", _probe_r15_karma_relief_ends_one_chosen_condition),
    ("dust_erode_ac_bonus", _probe_r15_dust_erode_ac_bonus),
    ("regulated_and_steal_shapes", _probe_r15_regulated_and_steal_shapes),
)


@pytest.mark.parametrize("case,probe", RIDERRET15_PROBES, ids=[case for case, _ in RIDERRET15_PROBES])
def test_riderret15_rows_behave(case, probe):
    probe()


# ---------------------------------------------------------------- DUETRT-warleader retypes
# The retired shout/standard/terror markers are gone from the generated authority: Fierce
# Shout is the general outgoing roll_modifier record, Fortifying Phalanx only sets the
# general state, and Frightful Roar's failed save applies the ordinary Frightened condition.
_DUETRT_SHOUTS = ("tianxia.talent.warleader.darklands_cry", "tianxia.talent.warleader.call_attention",
                  "tianxia.talent.warleader.frightful_roar", "tianxia.talent.warleader.thunder_banner_cry",
                  "tianxia.talent.warleader.rallying_speech", "tianxia.talent.warleader.rousing_claxon",
                  "tianxia.talent.warleader.focusing_cry", "tianxia.talent.warleader.harangue")


def _probe_duetrt_fierce_shout_holds_next_damage_record():
    mechanics = _r15_mechanics()
    rows = _named_c_rows(mechanics, "WARLEADER_BASE_FIERCE_SHOUT", "roll_modifier")
    assert len(rows) == 1 and rows[0]["roll"] == "damage" and rows[0]["amount"] == "pb" \
        and rows[0]["consume"] == "next"  # Bible 78_warleader.md:35
    assert not _named_c_rows(mechanics, "WARLEADER_BASE_FIERCE_SHOUT", "warleader_shout")
    engine = duel([])
    ctx, me, _foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    typed_executor.run_effects(ctx, [{**rows[0], "applies_to": "self"}])
    records = [c for c in me.conditions.values() if c.condition_id == ROLL_RECORD]
    assert len(records) == 1 and records[0].data["roll"] == "damage" and records[0].data["amount"] == "pb"
    got = roll_modifiers(engine, me, "damage")
    assert [row["amount"] for row in got] == [int(me.proficiency_bonus)]
    assert roll_modifiers(engine, me, "damage") == []  # spent on the first hit's damage roll


def _probe_duetrt_fortifying_phalanx_sets_only_the_state():
    mechanics = _r15_mechanics()
    mid = "tianxia.talent.warleader.fortifying_phalanx"
    assert not _r15_rows(mechanics, mid, "warleader_standard")
    mech = mechanics[mid]
    assert [row["type"] for row in mech["effects"]] == ["state"]
    assert "Constitution" in mech["effects"][0]["evidence"]  # Bible 78_warleader.md:45
    engine = duel([])
    ctx, me, _foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    typed_executor.run_effects(ctx, mech["effects"])
    assert any(c.condition_id == _R15_STANDARD for c in me.conditions.values())


def _probe_duetrt_frightful_roar_frightens_on_a_failed_save():
    mechanics = _r15_mechanics()
    mid = "tianxia.talent.warleader.frightful_roar"
    assert not _r15_rows(mechanics, mid, "warleader_terror")
    assert not _r15_rows(mechanics, mid, "warleader_shout")
    save = mechanics[mid]["effects"][0]
    assert save["type"] == "save" and len(save["on_fail"]) == 1
    fail = save["on_fail"][0]
    assert fail["type"] == "condition" and fail["condition"] == "frightened"  # Bible 78_warleader.md:55
    engine = duel([])
    ctx, _me, foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    typed_executor.run_effects(ctx, save["on_fail"])
    assert any(c.condition_id == "condition:typed.frightened" for c in foe.conditions.values())


def _probe_duetrt_shout_markers_are_gone():
    mechanics = _r15_mechanics()
    for mid in _DUETRT_SHOUTS:
        assert not _r15_rows(mechanics, mid, "warleader_shout"), mid
        assert mechanics[mid]["effects"], mid


DUETRT_WARLEADER_PROBES = (
    ("fierce_shout_holds_next_damage_record", _probe_duetrt_fierce_shout_holds_next_damage_record),
    ("fortifying_phalanx_sets_only_the_state", _probe_duetrt_fortifying_phalanx_sets_only_the_state),
    ("frightful_roar_frightens_on_a_failed_save", _probe_duetrt_frightful_roar_frightens_on_a_failed_save),
    ("shout_markers_are_gone", _probe_duetrt_shout_markers_are_gone),
)


@pytest.mark.parametrize("case,probe", DUETRT_WARLEADER_PROBES, ids=[case for case, _ in DUETRT_WARLEADER_PROBES])
def test_duetrt_warleader_rows_behave(case, probe):
    probe()


# ---------------------------------------------------------------- on_event seam (EVENTSEAM1)
# One row per event kind the seam handles (typed_reactions.on_event). Each probe runs the real executor block
# that emits its event: a Shove that lands Prone (condition_gained), a successful save (creature_save_succeeded),
# a spent mark (spend_mark). Every probe also runs a non-matching act first, which must fire nothing.
# The mechanics are synthetic: no authority record is read, so the same checks hold on the public copy.
PRONE = {"type": "condition", "condition": "prone", "applies_to": "target"}
SAVE_PROBE_MARK = "Save Probe Mark"
RIVALRY_PROBE_MARK = "Rivalry Probe Mark"
SPEND_PROBE_MARK = "Spend Probe Mark"
PROBE_SPEND = {"type": "spend_mark", "mark": SPEND_PROBE_MARK, "applies_to": "target"}
TURN_END_PROBE_MARK = "Turn End Probe Mark"
MARK_TRIGGER_PROBE_MARK = "Mark Trigger Probe Mark"
MARK_RESULT_PROBE_MARK = "Mark Result Probe Mark"
OTHER_PROBE_MARK = "Other Probe Mark"
ENDED_PROBE_MARK = "Ended Probe Mark"
TECHNIQUE_PROBE_MARK = "Technique Probe Mark"
ON_EVENT_MECHANICS = {
    "test.on_event.condition": {
        "mechanic_id": "test.on_event.condition", "name": "Condition Probe",
        "effects": [{"type": "on_event", "event": "condition_gained", "watcher": "target",
                     "condition": "prone", "cause": "unarmed.shove_prone",
                     "effects": [{"type": "extra_targets", "count": 1, "prefer": "hostile_or_decline",
                                  "choice_name": "Condition Probe",
                                  "choice_prompt": "Condition Probe: choose one other creature within 5 feet.",
                                  "within_ft_of_first": 5, "sight": False, "requires_perception": True, "range_from_user": False,
                                  "effects": [{"type": "save", "ability": "dex",
                                               "on_fail": [{"type": "condition", "condition": "prone"}], "on_success": []}]}]}],
    },
    "test.on_event.save": {
        "mechanic_id": "test.on_event.save", "name": "Save Probe",
        "effects": [{"type": "on_event", "event": "creature_save_succeeded", "watcher": "marked",
                     "mark": SAVE_PROBE_MARK, "cause": "probe.talent",
                     "effects": [{"type": "mark", "mark": RIVALRY_PROBE_MARK, "applies_to": "self"}]}],
    },
    "test.on_event.spend": {
        "mechanic_id": "test.on_event.spend", "name": "Spend Probe",
        "effects": [{"type": "on_event", "event": "spend_mark", "watcher": "self", "mark": SPEND_PROBE_MARK,
                     "limit": "once_per_round", "same_surface": True,
                     "effects": [{"type": "rider_step", "distance_ft": 5, "no_oa_from_target": True}]}],
    },
    "test.on_event.turn_end": {
        "mechanic_id": "test.on_event.turn_end", "name": "Turn End Probe",
        "effects": [{"type": "on_event", "event": "turn_end", "watcher": "self",
                     "effects": [{"type": "mark", "mark": TURN_END_PROBE_MARK, "applies_to": "self"}]}],
    },
    "test.on_event.mark_applied": {
        "mechanic_id": "test.on_event.mark_applied", "name": "Mark Applied Probe",
        "effects": [{"type": "on_event", "event": "mark_applied", "watcher": "self", "mark": MARK_TRIGGER_PROBE_MARK,
                     "effects": [{"type": "mark", "mark": MARK_RESULT_PROBE_MARK, "applies_to": "self"}]}],
    },
    "test.on_event.effect_ended": {
        "mechanic_id": "test.on_event.effect_ended", "name": "Effect Ended Probe",
        "effects": [{"type": "on_event", "event": "effect_ended", "watcher": "target",
                     "condition": "prone",
                     "effects": [{"type": "mark", "mark": ENDED_PROBE_MARK, "applies_to": "self"}]}],
    },
    "test.on_event.technique": {
        "mechanic_id": "test.on_event.technique", "name": "Technique Probe",
        "effects": [{"type": "on_event", "event": "technique_used", "watcher": "self",
                     "effects": [{"type": "mark", "mark": TECHNIQUE_PROBE_MARK, "applies_to": "self"}]}],
    },
}


def _on_event_context(engine, actor, source_id: str, targets: list):
    action = ActionDefinition(source_definition_id=source_id, display_name="On-event probe", owner_id=actor.entity_id,
                              economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
                              range_ft=500, parameters={"typed": {"effects": [], "numbers": {}, "duration": {"kind": "instant"}}})
    engine.action_catalog[source_id] = action
    return typed_executor.Context(engine, actor, action, None, action.parameters["typed"], targets, targets[0])


def _on_event_fired(engine, feature_id: str) -> list:
    return [event for event in engine.events if event.event_type == "PASSIVE_TRIGGERED"
            and event.source_definition_id == feature_id and event.payload.get("on_event")]


def _on_event_install(engine, actor, mechanic_id: str) -> list[dict]:
    rows = typed_reactions.compile_blocks([mechanic_id], pb=2, key_mod=0, saves={}, resource_ids={},
                                          mechanics={mechanic_id: ON_EVENT_MECHANICS[mechanic_id]})["passives"]
    engine.typed_passive_rows[actor.entity_id] = rows
    engine.typed_actor_ids.add(actor.entity_id)
    return rows


def _probe_condition(engine, actor, foe, bystander) -> None:
    actor.team_id, foe.team_id, bystander.team_id = "heroes", "foes", "foes"
    actor.position, foe.position, bystander.position = Position(x=0, y=0, z=0), Position(x=1, y=0, z=0), Position(x=1, y=1, z=0)
    for other in engine.state.actors.values():
        if other.entity_id not in (actor.entity_id, foe.entity_id, bystander.entity_id):
            other.position = Position(x=20, y=20, z=0)
    typed_executor.block_condition(_on_event_context(engine, actor, "action:typed.hero.unarmed.natural", [foe]), PRONE)
    assert not _on_event_fired(engine, "test.on_event.condition")  # Prone from anything but the Shove
    typed_executor.block_condition(_on_event_context(engine, actor, "action:typed.hero.unarmed.shove_prone", [foe]), PRONE)
    assert _on_event_fired(engine, "test.on_event.condition")
    # The second creature saves; the Prone one never does.
    assert [event.actor_id for event in engine.events if event.event_type == "SAVE_ROLLED"] == [bystander.entity_id]


def _probe_save(engine, actor, foe, bystander) -> None:
    engine._apply_condition(foe, typed_executor.mark_condition_id(SAVE_PROBE_MARK, actor.entity_id), "test", actor.entity_id, expires_on="UNTIL_REMOVED")
    rivalry = typed_executor.mark_condition_id(RIVALRY_PROBE_MARK, actor.entity_id)
    talent = "action:typed.hero.probe.talent.probe_form"

    def save(source_id: str) -> None:
        ctx = _on_event_context(engine, actor, source_id, [foe])
        typed_executor.block_save(ctx, {"type": "save", "ability": "dex", "on_fail": [], "on_success": []})

    foe.saving_throws["DEX"] = -30
    save(talent)  # a failed save: the printed trigger is a successful one
    assert not _on_event_fired(engine, "test.on_event.save")
    foe.saving_throws["DEX"] = 30
    save("action:typed.hero.other.source")  # a success, but not against your own talent
    assert not _on_event_fired(engine, "test.on_event.save")
    assert not any(condition.condition_id == rivalry for condition in actor.conditions.values())
    save(talent)
    assert len(_on_event_fired(engine, "test.on_event.save")) == 1  # the save emits one event, carrying its own source
    assert any(condition.condition_id == rivalry for condition in actor.conditions.values())


def _probe_spend(engine, actor, foe, bystander) -> None:
    # A finite solid column one square wide and 5 ft tall at (1, 0) carries the foe at z=1: a surface of its own,
    # not the ground the actor stands on. settle keeps the foe up there after the mark lands.
    engine.grid.blocked.add((1, 0))
    engine.grid.terrain_heights.setdefault("BLOCKED", {})[(1, 0)] = 5
    engine.grid.finite_heights = True
    actor.position, foe.position = Position(x=0, y=0, z=0), Position(x=1, y=0, z=1)

    def mark_then_spend() -> None:
        ctx = _on_event_context(engine, actor, "action:typed.hero.probe.burden_mark", [foe])
        typed_executor.block_mark(ctx, {"type": "mark", "mark": SPEND_PROBE_MARK, "applies_to": "target"})
        typed_executor.block_spend_mark(ctx, PROBE_SPEND)

    mark_then_spend()
    assert foe.position.z == 1  # still up on the column
    assert not _on_event_fired(engine, "test.on_event.spend")
    foe.position = Position(x=2, y=0, z=0)  # onto the ground: the same surface as the actor
    mark_then_spend()
    assert len(_on_event_fired(engine, "test.on_event.spend")) == 1
    mark_then_spend()
    assert len(_on_event_fired(engine, "test.on_event.spend")) == 1  # the printed once per round
    engine.state.round_number += 1
    mark_then_spend()
    assert len(_on_event_fired(engine, "test.on_event.spend")) == 2


def _probe_turn_end(engine, actor, foe, bystander) -> None:
    gate2_engine.turn_end_rules(engine, foe)  # someone else's turn end: nothing for a self watcher
    assert not _on_event_fired(engine, "test.on_event.turn_end")
    gate2_engine.turn_end_rules(engine, actor)
    assert len(_on_event_fired(engine, "test.on_event.turn_end")) == 1


def _probe_mark_applied(engine, actor, foe, bystander) -> None:
    ctx = _on_event_context(engine, actor, "action:typed.hero.probe.other_mark", [foe])
    typed_executor.block_mark(ctx, {"type": "mark", "mark": OTHER_PROBE_MARK, "applies_to": "target"})
    assert not _on_event_fired(engine, "test.on_event.mark_applied")
    typed_executor.block_mark(ctx, {"type": "mark", "mark": MARK_TRIGGER_PROBE_MARK, "applies_to": "target"})
    assert len(_on_event_fired(engine, "test.on_event.mark_applied")) == 1
    assert typed_executor.bears_mark(actor, actor.entity_id, MARK_RESULT_PROBE_MARK)


def _probe_effect_ended(engine, actor, foe, bystander) -> None:
    prone = typed_executor.CONDITION_PREFIX + "prone"
    other = typed_executor.CONDITION_PREFIX + "probe_other"
    engine._apply_condition(foe, other, "probe.source", actor.entity_id, expires_on="UNTIL_REMOVED")
    engine._remove_condition(foe, other, "probe.source")
    assert not _on_event_fired(engine, "test.on_event.effect_ended")
    engine._apply_condition(foe, prone, "probe.source", actor.entity_id, expires_on="UNTIL_REMOVED")
    engine._remove_condition(foe, prone, "probe.source")
    assert len(_on_event_fired(engine, "test.on_event.effect_ended")) == 1
    assert typed_executor.bears_mark(actor, actor.entity_id, ENDED_PROBE_MARK)


def _probe_technique(engine, actor, foe, bystander) -> None:
    typed_reactions.on_technique_start(engine, foe, [], {"source": "probe.other"})
    assert not _on_event_fired(engine, "test.on_event.technique")
    typed_reactions.on_technique_start(engine, actor, [foe], {"source": "probe.technique"})
    assert len(_on_event_fired(engine, "test.on_event.technique")) == 1
    assert typed_executor.bears_mark(actor, actor.entity_id, TECHNIQUE_PROBE_MARK)


def test_on_event_rows_fire_from_real_typed_blocks_and_stay_inert_without_a_row():
    rows = [
        ("condition_gained", "test.on_event.condition", _probe_condition),
        ("creature_save_succeeded", "test.on_event.save", _probe_save),
        ("spend_mark", "test.on_event.spend", _probe_spend),
        ("turn_end", "test.on_event.turn_end", _probe_turn_end),
        ("mark_applied", "test.on_event.mark_applied", _probe_mark_applied),
        ("effect_ended", "test.on_event.effect_ended", _probe_effect_ended),
        ("technique_used", "test.on_event.technique", _probe_technique),
    ]
    for kind, feature_id, probe in rows:
        engine = Gate2Engine(ROOT, match_seed=f"ON-EVENT-{kind}")
        actor = engine.state.actors[engine.state.current_actor_id]
        assert _on_event_install(engine, actor, feature_id), kind
        others = [row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id]
        probe(engine, actor, others[0], others[1])
    # Default-inert: a character with no on_event row sees the event and nothing changes.
    engine = Gate2Engine(ROOT, match_seed="ON-EVENT-INERT")
    actor = engine.state.actors[engine.state.current_actor_id]
    other = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    before = len(engine.events)
    typed_reactions.on_event(engine, {"kind": "spend_mark", "actor": actor, "subject": other, "mark": SPEND_PROBE_MARK})
    assert len(engine.events) == before


_BELL_RINGING = "TAL_IRON_FIST_BELL_RINGING_BODY_SHOT"
_COUNTER_PALM = "TAL_IRON_FIST_COUNTER_PALM"  # the real Counter Palm strike's source id (its mechanic id)
_PILEDRIVER = "TAL_WRESTLING_PILEDRIVER"
_RAGING_BULL = "TAL_RETRIBUTION_RAGING_BULL"
_POWERFUL_COUNTER = "TAL_RETRIBUTION_POWERFUL_COUNTER"
_HAYMAKER = "TAL_RETRIBUTION_HAYMAKER"
_INTENSE_CONDITIONING = "TAL_RETRIBUTION_INTENSE_CONDITIONING"


def _bell_probe_engine(source_id: str, *, opened: bool, pick: str | None = None):
    # The real Bell-Ringing record compiled the real way: compile_blocks derives the Counter Palm
    # passive from the talent's one modifier set (also_on_event_cause), menu row included.
    import copy

    from combat.ext.menus import pick as menu_pick

    mechanics = _named_c_mechanics()
    record = mechanics[_BELL_RINGING]
    marked = next(row for row in record["modifier"]["effects"] if row.get("type") == "if_marked")
    passives = typed_reactions.compile_blocks([_BELL_RINGING], pb=6, key_mod=0, saves={}, resource_ids={},
                                              mechanics=mechanics)["passives"]
    engine = Gate2Engine(ROOT, match_seed="ON-EVENT-BELL")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    # Teams first, as in _probe_condition: the stock match's actors sit on two PC teams, so the
    # first other actor can be a teammate and no HOSTILE_ENTITY candidate for the foe exists.
    actor.team_id, foe.team_id = "heroes", "foes"
    actor.position, foe.position = Position(x=0, y=0, z=0), Position(x=1, y=0, z=0)
    # Park the rest on distinct squares inside the court: the stock court is 20 by 14, so
    # (20, 20) is off the map and the executed intent's footprint invariant refuses it.
    others = [row for row in engine.state.actors.values()
              if row.entity_id not in (actor.entity_id, foe.entity_id)]
    for i, other in enumerate(others):
        other.team_id = "foes"
        other.position = Position(x=engine.grid.width - 1 - i, y=engine.grid.height - 1, z=0)
    engine.typed_passive_rows[actor.entity_id] = passives
    engine.typed_actor_ids.add(actor.entity_id)
    engine.typed_actor_ids.add(foe.entity_id)
    # The menu catalog reads menu rows from the action catalog (combat/ext/menus.catalog); a passive
    # talent's own toggle buttons carry its menu row the same way, so carry the real row here.
    menu_row = next(row for row in marked["effects"] if row.get("type") == "menu")
    carrier = ActionDefinition(source_definition_id="action:typed.test.bell_menu", display_name="Bell menu",
                               owner_id=actor.entity_id, economy=EconomyKind.NONE, resolution_kind="TYPED",
                               target_kind="SELF",
                               parameters={"typed": {"effects": [], "numbers": {}, "duration": {"kind": "instant"}},
                                           "menu_row": copy.deepcopy(menu_row)})
    engine.action_catalog[carrier.source_definition_id] = carrier
    if pick is not None:
        assert menu_pick(engine, actor, menu_row["id"], pick, "test.bell_pick")
    typed = {"effects": [{"type": "attack", "attack_kind": "saber", "count": 1,
                          "on_hit": [{"type": "damage", "weapon_damage": True}]}],
             "numbers": {"pb": 6, "save_dc": 17, "attack_bonus": 30, "key_mod": 4},
             "weapon": {"damage": {"count": 1, "sides": 8, "modifier": 4}, "damage_type": "SLASHING"},
             "duration": {"kind": "instant"}}
    action = ActionDefinition(source_definition_id=source_id, display_name="Bell probe", owner_id=actor.entity_id,
                              economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
                              range_ft=500, reach_ft=5, parameters={"typed": typed})
    engine.action_catalog[source_id] = action
    actor.action_ids = (*actor.action_ids, source_id)
    if opened:
        engine._apply_condition(foe, typed_executor.mark_condition_id("Opened", actor.entity_id),
                                "test", actor.entity_id, expires_on="UNTIL_REMOVED")
    candidate = next(c for c in engine.legal_candidates()
                     if c.source_definition_id == source_id and foe.entity_id in c.target_ids)
    engine.execute_intent(_intent(candidate))
    return engine, foe, passives


def test_bell_ringing_on_event_fires_only_on_counter_palm_hits_against_opened_foes():
    # Bible 40_iron_fist.md:68 Counter Palm + :90 Bell-Ringing Body Shot: hitting an
    # already-Opened foe with the Counter Palm strike applies the chosen shot -- the real
    # record's own menu, option gating and default, derived from its one modifier set.
    mechanics = _named_c_mechanics()
    record = mechanics[_BELL_RINGING]
    assert record["modifier"].get("also_on_event_cause") == "counter_palm"
    assert not [row for row in record.get("effects") or [] if row.get("type") == "on_event"]  # no second copy
    marked = next(row for row in record["modifier"]["effects"] if row.get("type") == "if_marked")
    engine, foe, passives = _bell_probe_engine(_COUNTER_PALM, opened=True)
    declarations = [row for row in passives if row.get("block") == "on_event"]
    assert len(declarations) == 1
    declaration = declarations[0]
    assert (declaration["event"], declaration["watcher"], declaration["mark"], declaration["cause"]) == \
        ("hit", "self", "Opened", "counter_palm")
    assert declaration["effects"] == marked["effects"]  # the modifier's one set, reused
    menu = declaration["effects"][0]
    assert menu["type"] == "menu" and menu["options"] == ["Blind spot", "No Dash", "Softened blows"]
    assert menu["default"] == ["Softened blows"]
    assert len(_on_event_fired(engine, _BELL_RINGING)) == 1
    # No pick stored: the printed default runs -- Softened blows, the ruled -1d4 on the target's
    # next attack roll (the general roll_modifier record), and only that option's row.
    softened = [c for c in foe.conditions.values() if c.condition_id == ROLL_RECORD]
    assert len(softened) == 1
    record = softened[0].data
    assert record.get("roll") == "attack" and record.get("amount") == "-1d4" and record.get("consume") == "next"
    assert not any(c.condition_id == "condition:typed.no_dash" for c in foe.conditions.values())
    # A stored pick gates the other option's row in, and the default's row out.
    engine, foe, _passives = _bell_probe_engine(_COUNTER_PALM,
                                                opened=True, pick="No Dash")
    assert len(_on_event_fired(engine, _BELL_RINGING)) == 1
    no_dash = next(c for c in foe.conditions.values() if c.condition_id == "condition:typed.no_dash")
    # Bible 40_iron_fist.md:90 groups all three choices "until the start of your next
    # turn", No Dash included -- not until the end of its next turn.
    assert no_dash.expires_on == "START_OF_SOURCE_NEXT_TURN"
    assert not any(c.condition_id == ROLL_RECORD for c in foe.conditions.values())
    engine, foe, _passives = _bell_probe_engine(_COUNTER_PALM, opened=False)
    assert not _on_event_fired(engine, _BELL_RINGING)  # the foe was not already Opened
    assert not any(c.condition_id in ("condition:typed.no_dash", ROLL_RECORD)
                   for c in foe.conditions.values())
    engine, foe, _passives = _bell_probe_engine("action:typed.hero.other.strike", opened=True)
    assert not _on_event_fired(engine, _BELL_RINGING)  # not a Counter Palm strike
    assert not any(c.condition_id in ("condition:typed.no_dash", ROLL_RECORD)
                   for c in foe.conditions.values())


def test_piledriver_rows_deal_scaled_damage_prone_and_con_save_stun():
    # Bible 83_wrestling.md:51 Piledriver: expend Focus before the roll on an Unarmed Strike
    # against a Grappled foe; on hit +1d8 Bludgeoning (+2d8 CL 11), Prone, Con save or Stunned.
    # The rows are the real record's sealed modifier rows (extra_damage carries the builder's
    # on_hit_bonus), with the paid/optional/precondition shape asserted from the same record.
    import copy

    mechanics = _named_c_mechanics()
    modifier = mechanics[_PILEDRIVER]["modifier"]
    assert modifier["targets"] == ["Unarmed Strike"] and modifier["when"] == "hit"
    assert modifier["optional"] is True and modifier["martial_focus"] is True
    assert modifier["precondition"] == "the target is Grappled by you"
    extra = next(row for row in _named_c_rows(mechanics, _PILEDRIVER, "extra_damage")
                 if row.get("damage_types") == ["bludgeoning"])
    assert "on_hit_bonus" in extra  # sealed by the builder; block_damage requires it
    assert extra["dice_by_cl"] == [[1, 10, 1, 8], [11, 20, 2, 8]]
    prone = next(row for row in _named_c_rows(mechanics, _PILEDRIVER, "condition")
                 if row.get("condition") == "prone" and row.get("applies_to") == "target")
    save = next(row for row in _named_c_rows(mechanics, _PILEDRIVER, "save")
                if row.get("ability") == "con" and row.get("dc") == "technique_save_dc")
    assert any(row.get("condition") == "stunned" for row in _named_c_walk(save.get("on_fail") or []))
    for cl, want in ((10, "1d8"), (11, "2d8")):
        engine = Gate2Engine(ROOT, match_seed=f"PILEDRIVER-{cl}")
        actor = engine.state.actors[engine.state.current_actor_id]
        foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
        ctx = _on_event_context(engine, actor, "action:typed.hero.piledriver", [foe])
        ctx.typed["numbers"] = {"cl": cl, "save_dc": 30, "pb": 2, "key_mod": 0}
        typed_executor.block_damage(ctx, copy.deepcopy(extra))
        rolled = [e for e in engine.events if e.event_type == "DAMAGE_ROLLED"]
        assert rolled and rolled[-1].payload["expression"].startswith(want), (cl, rolled)
        typed_executor.block_condition(ctx, copy.deepcopy(prone))
        assert any(c.condition_id == "condition:typed.prone" for c in foe.conditions.values())
        foe.saving_throws["CON"] = -30
        typed_executor.block_save(ctx, copy.deepcopy(save))
        assert any(c.condition_id == "condition:typed.stunned" for c in foe.conditions.values())
    # A successful Constitution save: Prone still lands, Stunned does not.
    engine = Gate2Engine(ROOT, match_seed="PILEDRIVER-SAVE")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.hero.piledriver", [foe])
    ctx.typed["numbers"] = {"cl": 11, "save_dc": 30, "pb": 2, "key_mod": 0}
    typed_executor.block_condition(ctx, copy.deepcopy(prone))
    foe.saving_throws["CON"] = 30
    typed_executor.block_save(ctx, copy.deepcopy(save))
    assert any(c.condition_id == "condition:typed.prone" for c in foe.conditions.values())
    assert not any(c.condition_id == "condition:typed.stunned" for c in foe.conditions.values())


def test_raging_bull_movement_grants_half_speed():
    # Bible 56_retribution.md:43 Raging Bull: charge up to half your Speed before striking.
    # The row is the real Counterstrike modifier's own movement row from the authority.
    import copy

    mechanics = _named_c_mechanics()
    modifier = mechanics[_RAGING_BULL]["modifier"]
    assert modifier["targets"] == ["Counterstrike"]
    row = next(row for row in _named_c_rows(mechanics, _RAGING_BULL, "movement")
               if row.get("applies_to") == "self")
    assert row["distance_ft"] == "half_speed"
    engine = Gate2Engine(ROOT, match_seed="RAGING-BULL")
    actor = engine.state.actors[engine.state.current_actor_id]
    ctx = _on_event_context(engine, actor, "action:typed.hero.raging_bull", [actor])
    half = engine._effective_speed(actor) // 2
    before = actor.movement_remaining_ft
    typed_executor.block_movement(ctx, copy.deepcopy(row))
    assert actor.movement_remaining_ft == before + half
    granted = [e for e in engine.events if e.event_type == "MOVEMENT_GRANTED"]
    assert granted and granted[-1].payload["distance_ft"] == half


def test_powerful_counter_advantage_row_spends_focus_for_next_attack():
    # Bible 56_retribution.md:42 Powerful Counter: "expend Martial Focus to gain Advantage
    # on that attack roll". The row is the real Counterstrike modifier from the authority:
    # a when=use advantage row whose variant pays Martial Focus (the forgone-attack dice
    # stay a GM rider; no forgone-attack pool exists to charge).
    import copy

    mechanics = _named_c_mechanics()
    modifier = mechanics[_POWERFUL_COUNTER]["modifier"]
    assert modifier["targets"] == ["Counterstrike"]
    assert modifier["when"] == "use" and modifier.get("martial_focus") is True
    row = next(row for row in _named_c_rows(mechanics, _POWERFUL_COUNTER, "advantage")
               if row.get("applies_to") == "self")
    assert row["roll_target"]["kind"] == "attack"
    engine = Gate2Engine(ROOT, match_seed="POWERFUL-COUNTER")
    actor = engine.state.actors[engine.state.current_actor_id]
    ctx = _on_event_context(engine, actor, "action:typed.hero.powerful_counter", [actor])
    typed_executor.block_advantage(ctx, copy.deepcopy(row))
    assert any(m.target_field == "attack_mode" and m.value == "ADVANTAGE"
               for m in actor.modifiers.values())


def test_haymaker_failed_save_applies_speech_damaged():
    # Bible 56_retribution.md:40 Haymaker: a failed Dexterity save damages the target's
    # speech and breath channel until magical healing or a rest. The row is the real
    # Counterstrike modifier's save from the authority.
    import copy

    mechanics = _named_c_mechanics()
    modifier = mechanics[_HAYMAKER]["modifier"]
    assert modifier["targets"] == ["Counterstrike"] and modifier["when"] == "hit"
    save = next(row for row in modifier["effects"]
                if row.get("type") == "save" and row.get("ability") == "dex")
    damaged = next(row for row in save["on_fail"] if row.get("type") == "condition")
    assert damaged["condition"] == "speech_damaged" and damaged["duration"] == "until_removed"
    engine = Gate2Engine(ROOT, match_seed="HAYMAKER-FAIL")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.hero.haymaker", [foe])
    foe.saving_throws["DEX"] = -20
    typed_executor.block_save(ctx, copy.deepcopy(save))
    assert any(c.condition_id == "condition:typed.speech_damaged" for c in foe.conditions.values())
    # A successful Dexterity save: no damage to the speech and breath channel.
    engine = Gate2Engine(ROOT, match_seed="HAYMAKER-SAVE")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.hero.haymaker", [foe])
    foe.saving_throws["DEX"] = 30
    typed_executor.block_save(ctx, copy.deepcopy(save))
    assert not any(c.condition_id == "condition:typed.speech_damaged" for c in foe.conditions.values())


def test_conditioning_failed_save_applies_conditioned_one_minute():
    # Bible 56_retribution.md:64 Intense Conditioning: expend Martial Focus; a failed
    # Charisma save conditions the target for 1 minute. The row is the real
    # Counterstrike modifier's save from the authority.
    import copy

    mechanics = _named_c_mechanics()
    modifier = mechanics[_INTENSE_CONDITIONING]["modifier"]
    assert modifier["targets"] == ["Counterstrike"] and modifier["when"] == "hit"
    assert modifier.get("martial_focus") is True
    save = next(row for row in modifier["effects"] if row.get("type") == "save")
    assert save["ability"] == "cha"
    conditioned = next(row for row in save["on_fail"] if row.get("type") == "condition")
    assert conditioned["condition"] == "conditioned" and conditioned["duration"] == "one_minute"
    engine = Gate2Engine(ROOT, match_seed="CONDITIONING-FAIL")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.hero.conditioning", [foe])
    foe.saving_throws["CHA"] = -20
    typed_executor.block_save(ctx, copy.deepcopy(save))
    assert any(c.condition_id == "condition:typed.conditioned" for c in foe.conditions.values())
    # A successful Charisma save: no conditioning.
    engine = Gate2Engine(ROOT, match_seed="CONDITIONING-SAVE")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.hero.conditioning", [foe])
    foe.saving_throws["CHA"] = 30
    typed_executor.block_save(ctx, copy.deepcopy(save))
    assert not any(c.condition_id == "condition:typed.conditioned" for c in foe.conditions.values())


def test_retribution_riders_carry_no_internal_ids():
    # Riders are player/GM text (sheet and log lines), so they state the plain
    # effect and the GM boundary only; lane codes and effect-kind ids belong
    # in reviewed_by. The rows are the real mechanics from the authority.
    mechanics = _named_c_mechanics()
    haymaker = "\n".join(mechanics[_HAYMAKER]["riders"])
    conditioning = "\n".join(mechanics[_INTENSE_CONDITIONING]["riders"])
    assert "speaks audibly" in haymaker and "GM calls these repeat saves" in haymaker
    assert "repeats the Charisma saving throw" in conditioning and "GM calls these repeat saves" in conditioning
    for text in (haymaker, conditioning):
        assert "DUETRT" not in text
    assert "retribution_haymaker" not in haymaker and "speech_damaged" not in haymaker
    assert "retribution_conditioning" not in conditioning


def test_dense_veil_makes_the_smoke_veil_heavily_obscured_only_for_its_owner():
    # Bible SMOKE_BASE_DENSE_SMOKE: "Dense smoke is Heavily Obscured for creatures
    # that rely on sight"; TAL_SMOKE_DENSE_VEIL: "When you create or move your
    # Smoke Veil, it becomes Dense until the start of your next turn. If you
    # maintain the same Smoke Veil without moving it on your next turn, it
    # remains Dense." DUETRT-smoke retyped smoke_dense_veil to a zone effect
    # (obscured heavy) that folds into the base Smoke Veil zone at compile time.
    def veil_spec(mids):
        bundle = compile_character(sheet(mids), actor_id=ME)
        rows = [row for row in bundle["action_catalog"] if row.get("display_name") == "Smoke Veil"]
        assert rows, [row.get("display_name") for row in bundle["action_catalog"]]
        return rows[0]["parameters"]["typed"].get("zone_spec") or {}

    plain = veil_spec(["SMOKE_BASE_SMOKE_VEIL"])
    assert plain.get("obscured") == "light"  # the printed veil is Lightly Obscured
    dense = veil_spec(["SMOKE_BASE_SMOKE_VEIL", "TAL_SMOKE_DENSE_VEIL"])
    assert dense.get("obscured") == "heavy"
    assert (dense.get("visual") or {}).get("obscured") == "heavy"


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


# ---------------------------------------------------------------- roll-modifier record (ROLLMOD1)
# One table for the typed roll_modifier record (combat/roll_modifiers.py): one row per field it
# carries (consume mode, source scope, once per turn, save/reload) and per printed ability that
# exercises it. Each row reads the printed text it relies on from its Bible line.
ROLL_BIBLE = ROOT / "authority" / "bible"


def roll_clause(path, needle, *, after=None):
    """The one Bible line that prints a clause, so every case names its source."""
    text = (ROLL_BIBLE / path).read_text().splitlines()
    if after is not None:
        matches = [index for index, line in enumerate(text) if after in line]
        assert matches, (path, after)
        # The named section is the heading, not an earlier table-of-contents or progression
        # line that also names it (CL3 appears in Sound Cultivator's progression first).
        start = next((index for index in matches if text[index].startswith("#")), matches[0])
        # One printed clause lives in one heading's section: stop at the next heading so a
        # needle shared with a later ability cannot match twice.
        end = next((index for index in range(start + 1, len(text)) if text[index].startswith("#### ")),
                   len(text))
        text = text[start:end]
    lines = [line for line in text if needle in line]
    assert len(lines) == 1, (path, needle, lines)
    return lines[0]


def hold_roll_record(engine, creature, data, source="test:record"):
    engine._apply_condition(creature, ROLL_RECORD, source, creature.entity_id,
                            expires_on="UNTIL_REMOVED", data={"scope": {}, "expires": "", **data})


def _probe_consume_next(tmp_path):
    engine = duel([])
    holder = engine.state.actors[ME]
    hold_roll_record(engine, holder, {"roll": "check", "amount": -2, "consume": "next"})
    assert [row["amount"] for row in roll_modifiers(engine, holder, "check")] == [-2]
    assert roll_modifiers(engine, holder, "check") == []
    assert not [c for c in holder.conditions.values() if c.condition_id == ROLL_RECORD]


def _probe_held(tmp_path):
    line = roll_clause("02_aspects_of_the_dao/70_stars.md", "Cold Star Mantle")
    assert "+PB" in line.replace("**", "").replace("`", "") and "per turn" in line
    engine = duel([])
    holder = engine.state.actors[ME]
    hold_roll_record(engine, holder, {"roll": "damage", "amount": "pb", "consume": "held",
                                      "damage_types": ["radiant", "force", "cold"],
                                      "once_per_turn": "cold_star_mantle"})
    assert [row["amount"] for row in roll_modifiers(engine, holder, "damage", damage_type="cold")] == [holder.proficiency_bonus]
    # The per-turn gate is spent, but the record is still held: a later turn reads it again.
    assert roll_modifiers(engine, holder, "damage", damage_type="cold") == []
    holder.turn_flags.clear()
    assert [row["amount"] for row in roll_modifiers(engine, holder, "damage", damage_type="cold")] == [holder.proficiency_bonus]
    assert roll_modifiers(engine, holder, "damage", damage_type="fire") == []
    engine._remove_condition(holder, ROLL_RECORD, "test:record")
    assert roll_modifiers(engine, holder, "damage", damage_type="cold") == []


def _probe_until_expiry(tmp_path):
    engine = duel([])
    holder = engine.state.actors[ME]
    hold_roll_record(engine, holder, {"roll": "save", "amount": 2, "consume": "until_expiry"})
    # Never spent by a roll: it lasts until its condition (its printed deadline) ends.
    assert [row["amount"] for row in roll_modifiers(engine, holder, "save")] == [2]
    assert [row["amount"] for row in roll_modifiers(engine, holder, "save")] == [2]
    assert [c for c in holder.conditions.values() if c.condition_id == ROLL_RECORD]
    engine._remove_condition(holder, ROLL_RECORD, "test:record")
    assert roll_modifiers(engine, holder, "save") == []


def _probe_source_scope(tmp_path):
    line = roll_clause("01_cultivators_handbook/06_spirit_awakening.md", "Opened Spirit")
    assert "Disadvantage" in line and "INT, WIS, or CHA save" in line
    engine = duel([])
    holder = engine.state.actors[ME]
    for source, scope in (("tianxia.path.spirit_awakening.feature.mind_spike", "tianxia.path.spirit_awakening"),
                          ("tianxia.talent.fire.white_hot_focus", "tianxia.talent.fire")):
        hold_roll_record(engine, holder, {"roll": "save", "mode": "DISADVANTAGE", "consume": "next",
                                          "scope": {"source": scope}}, source=source)
    got = roll_modifiers(engine, holder, "save", "tianxia.path.spirit_awakening.feature.mind_spike")
    assert [row["mode"] for row in got] == ["DISADVANTAGE"]
    remaining = [c for c in holder.conditions.values() if c.condition_id == ROLL_RECORD]
    assert len(remaining) == 1 and remaining[0].source_definition_id == "tianxia.talent.fire.white_hot_focus"


def _cast_on(combat, table, mid, name, actor):
    """Commit an action, choosing the option that can affect the actor itself."""
    menu = table.state(mid)["menu"]
    group = next(g for g in menu["actions"] if name in g["label"])
    option = next(o for o in group["options"] if not o.get("target_ids") or actor in o["target_ids"])
    return H.send(combat, table, mid, option["candidate_id"])


def _probe_once_per_turn_damage(tmp_path):
    line = roll_clause("02_aspects_of_the_dao/70_stars.md", "Cold Star Mantle")
    assert "PB" in line and "per turn" in line
    # Two Force packets in one activation (the mantle resists Cold, not Force): the real damage
    # path reads the held record for the first and the per-turn gate leaves the second alone.
    combat, table, mid = H.fight(
        tmp_path, ["tianxia.talent.stars.cold_star_mantle"], primary="Stamina", foe_ac=1,
        effects=[{"type": "damage", "flat": 5, "damage_types": ["force"], "applies_to": "self"},
                 {"type": "damage", "flat": 7, "damage_types": ["force"], "applies_to": "self"}])
    H.turn(combat, table, mid)
    _cast_on(combat, table, mid, "Cold Star Mantle", H.LEFT)
    engine = H.reload(combat, mid)
    left = engine.state.actors[H.LEFT]
    pb, before = left.proficiency_bonus, left.current_hp
    H.act(combat, table, mid, "Test setup")
    after = H.reload(combat, mid).state.actors[H.LEFT].current_hp
    assert before - after == (5 + pb) + 7


def _probe_save_reload(tmp_path):
    line = roll_clause("03_paths_and_subpaths/02_qi_cultivation_subpaths.md", "next attack roll",
                       after="CL3 — Instrument of Qi")
    penalty = re.search(r"subtract `(\d+d\d+)`", line).group(1)
    assert "next attack roll" in line and "start of your next turn" in line
    combat, table, mid, _send, commit = R.fixture(
        tmp_path, ["tianxia.subpath.qi.sound_cultivator.feature.instrument_of_qi"], owner_dc=50, foe_score=1)
    commit(R.candidate(table, mid, "Instrument of Qi: Psychic", target=R.FOE))

    # The table's next read after a restart: a cold reload of the committed fight.
    engine = R.reload(tmp_path, mid)
    foe = engine.state.actors[R.FOE]
    records = [c for c in foe.conditions.values() if c.condition_id == ROLL_RECORD]
    assert len(records) == 1
    assert records[0].data["roll"] == "attack"
    assert records[0].data["amount"] == f"-{penalty}"
    assert records[0].data["consume"] == "next"

    first = roll_modifiers(engine, foe, "attack")
    assert len(first) == 1 and first[0]["amount"] <= -1
    assert not [c for c in foe.conditions.values() if c.condition_id == ROLL_RECORD]
    assert roll_modifiers(engine, foe, "attack") == []


def _probe_empty_strike(tmp_path):
    line = roll_clause("03_paths_and_subpaths/01_body_refining_subpaths.md",
                       "Disadvantage on its next saving throw", after="CL6 - Empty Strike")
    assert "possession" in line and "forced transformation" in line and "soul-affecting" in line
    combat, table, mid = H.fight(
        tmp_path, ["tianxia.subpath.body.kukishin.feature.empty_strike"], primary="Stamina", foe_ac=1,
        right_effects=[
            {"type": "save", "ability": "WIS", "dc": 1, "applies_to": "self", "save_categories": ["ordinary"],
             "on_fail": [], "on_success": []},
            {"type": "save", "ability": "WIS", "dc": 1, "applies_to": "self", "save_categories": ["possession"],
             "on_fail": [], "on_success": []}])
    H.turn(combat, table, mid)
    menu = table.state(mid)["menu"]
    group = next(g for g in menu["actions"] if "Unarmed Strike" in g["label"])
    attack = next(o["candidate_id"] for o in group["options"] if H.RIGHT in o.get("target_ids", ()))
    H.send(combat, table, mid, attack, pick=lambda option: "possession" in option["label"].lower())
    assert any(c.condition_id == ROLL_RECORD
               for c in H.reload(combat, mid).state.actors[H.RIGHT].conditions.values())
    H.act(combat, table, mid, "end")
    H.act(combat, table, mid, "Test setup")
    engine = H.reload(combat, mid)
    saves = [roll for roll in engine.rolls if str(roll.reason).startswith("SAVE") and roll.actor_id == H.RIGHT]
    assert [roll.mode for roll in saves[-2:]] == ["NORMAL", "DISADVANTAGE"]
    assert not any(c.condition_id == ROLL_RECORD
                   for c in engine.state.actors[H.RIGHT].conditions.values())


def _authority_roll_row(mechanic_id, evidence):
    """The one roll_modifier row a mechanic's printed clause typed (ATKRET2 census retype)."""
    mechanics = json.loads(
        (ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"]
    rows = [e for e in mechanics[mechanic_id]["effects"] if e.get("evidence") == evidence]
    assert len(rows) == 1 and rows[0].get("type") == "roll_modifier", (mechanic_id, rows)
    return rows[0]


def _probe_diminish_aim(tmp_path):
    # "Diminish Aim" alone also matches Still the Bright Strike later in this file.
    line = roll_clause("02_aspects_of_the_dao/85_yin.md", "Diminish Aim:** Subtract")
    assert "Subtract" in line and "1d4" in line and "attack roll" in line
    row = _authority_roll_row("TAL_YIN_SPENDING_A_WANING_MARK", "Subtract 1d4 from the attack roll")
    assert row["applies_to"] == "target" and row["roll"] == "attack"
    assert row["amount"] == "-1d4" and row["consume"] == "next"
    engine, actor_id = _engine_with(
        {"effects": [row], "numbers": {"pb": 2, "cl": 1, "key_mod": 0, "save_dc": 10, "attack_bonus": 0},
         "duration": {"kind": "instant"}, "riders": []}, "ATKRET2-DIMINISH-AIM")
    actor = engine.state.actors[actor_id]
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    foe = engine.state.actors[candidate.target_ids[0]]
    engine.execute_intent(_intent(candidate))
    records = [c for c in foe.conditions.values() if c.condition_id == ROLL_RECORD]
    assert len(records) == 1 and records[0].data["roll"] == "attack" and records[0].data["amount"] == "-1d4"
    got = roll_modifiers(engine, foe, "attack")
    assert len(got) == 1 and -4 <= got[0]["amount"] <= -1
    assert roll_modifiers(engine, foe, "attack") == []
    assert not [c for c in actor.conditions.values() if c.condition_id == ROLL_RECORD]


def _probe_art_rotation(tmp_path):
    line = roll_clause("03_paths_and_subpaths/02_qi_cultivation_subpaths.md",
                       "Gain +1 to the next Cultivation Attack", after="Art Rotation")
    assert "next Cultivation Attack roll" in line and "start of your next turn" in line
    row = _authority_roll_row(
        "tianxia.subpath.qi.nine_arts_transcendent_cultivator.feature.art_rotation",
        "Gain +1 to the next Cultivation Attack roll you make before the start of your next turn.")
    assert row["applies_to"] == "self" and row["roll"] == "attack"
    assert row["amount"] == 1 and row["consume"] == "next"
    assert row["duration"] == "until_start_of_next_turn"
    engine, actor_id = _engine_with(
        {"effects": [row], "numbers": {"pb": 2, "cl": 6, "key_mod": 0, "save_dc": 10, "attack_bonus": 0},
         "duration": {"kind": "instant"}, "riders": []}, "ATKRET2-ART-ROTATION")
    actor = engine.state.actors[actor_id]
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    foe = engine.state.actors[candidate.target_ids[0]]
    engine.execute_intent(_intent(candidate))
    records = [c for c in actor.conditions.values() if c.condition_id == ROLL_RECORD]
    assert len(records) == 1 and records[0].data["roll"] == "attack" and records[0].data["amount"] == 1
    assert [held["amount"] for held in roll_modifiers(engine, actor, "attack")] == [1]
    assert roll_modifiers(engine, actor, "attack") == []
    assert not [c for c in foe.conditions.values() if c.condition_id == ROLL_RECORD]


def _authority_effect_rows(mechanic_id):
    """Every typed effect row of one mechanic in the built authority (ATKRET3 parked rows)."""
    data = json.loads((ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))
    rows = []

    def walk(node):
        if isinstance(node, dict):
            if "type" in node:
                rows.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data["mechanics"][mechanic_id].get("effects"))
    return rows


def _probe_patron_overwhelm_parked(tmp_path):
    # Parked (ATKRET3F1): the row rides the technique via _attach(when="use"), which appends it after
    # the technique's own save, so a consume:"next" record would land on a later save. It stays an
    # attack_modifier until a pre-save placement exists.
    line = roll_clause("03_paths_and_subpaths/02_qi_cultivation_subpaths.md",
                       "Subtract `1d4` from the first saving throw made against the technique")
    assert "Overwhelm" in line
    rows = _authority_effect_rows("tianxia.subpath.qi.shugenja.feature.patron_spirit_s_favor")
    assert not [row for row in rows if row.get("type") == "roll_modifier" and "Overwhelm" in str(row.get("evidence"))]
    found = [row for row in rows if row.get("type") == "attack_modifier" and "Overwhelm" in str(row.get("evidence"))]
    assert len(found) == 1
    row = found[0]
    assert row["applies_to"] == "target" and row["on"] == "the first saving throw made against the technique"
    assert row["dice"] == {"count": 1, "count_formula": None, "sides": 4, "bonus": None, "bonus_formula": None}


def _probe_court_alchemy_check_parked(tmp_path):
    # Parked (ATKRET3F1): no production checkpoint reads "check" roll records (only save, attack and
    # damage call roll_modifiers), so a roll_modifier row would be inert held data behind a pill.
    line = roll_clause("02_aspects_of_the_dao/02_alchemy.md", "Your Alchemy Checks gain `+2`",
                       after="Court of the Three-Legged Cauldron")
    assert "Alchemy Checks" in line
    rows = _authority_effect_rows("tianxia.talent.alchemy.court_of_the_three_legged_cauldron")
    assert not [row for row in rows if row.get("type") == "roll_modifier"
                and str(row.get("evidence")) == "your Alchemy Checks gain +2"]
    found = [row for row in rows if row.get("type") == "attack_modifier"
             and str(row.get("evidence")) == "your Alchemy Checks gain +2"]
    assert len(found) == 1
    row = found[0]
    assert row["flat"] == 2 and row["on"] == "Alchemy Checks" and row["applies_to"] == "self"


def _probe_gravity_sense_check_parked(tmp_path):
    # Parked (ATKRET3F1): same missing "check" checkpoint as Court, and the passive row has no
    # activation that applies it. The +2 stays printed as a rider until a check checkpoint exists.
    line = roll_clause("02_aspects_of_the_dao/31_gravity.md", "`+2` on Gravity Cultivation Checks")
    assert "Gravity Sense" in line
    rows = _authority_effect_rows("tianxia.talent.gravity.gravity_sense")
    assert not [row for row in rows if row.get("type") == "roll_modifier"]
    found = [row for row in rows if row.get("type") == "attack_modifier"
             and str(row.get("evidence")) == "You also gain a +2 bonus to Cultivation Checks made to identify or resist Gravity effects."]
    assert len(found) == 1
    assert found[0]["flat"] == 2 and found[0]["applies_to"] == "self"


def _probe_thread_the_weapon_parked(tmp_path):
    # Parked (ATKRET3F1): the reaction resolves after the triggering attack roll, so a
    # consume:"next" attack record misses that attack and penalizes the foe's next one instead.
    # It stays an attack_modifier until the reaction can apply at the pre-roll checkpoint.
    line = roll_clause("02_aspects_of_the_dao/53_puppetry.md", "reduce attack roll by `PB`")
    assert "Thread the Weapon" in line
    rows = _authority_effect_rows("tianxia.talent.puppetry.thread_the_weapon")
    assert not [row for row in rows if row.get("type") == "roll_modifier"
                and str(row.get("evidence")) == "reduce the attack roll by your Proficiency Bonus"]
    found = [row for row in rows if row.get("type") == "attack_modifier"
             and str(row.get("evidence")) == "reduce the attack roll by your Proficiency Bonus"]
    assert len(found) == 1
    row = found[0]
    assert row["flat"] == 0 and row["formula"] == "pb" and row["applies_to"] == "attacker"


def _printed_roll_record(row):
    """The record fields one printed roll_modifier row carries, as _record stores them."""
    return {key: row[key] for key in ("roll", "amount", "mode", "consume", "once_per_turn", "against", "damage_types")
            if row.get(key) is not None}


def _probe_fate_court_ally(tmp_path):
    line = roll_clause("02_aspects_of_the_dao/24_fate.md", "once per round roll your Fate Die",
                       after="Court of the Heavenly Ledger")
    assert "Fate Die" in line and "ally's d20 roll" in line
    engine = duel([])
    holder = engine.state.actors[ME]
    for roll in ("attack", "check", "save"):
        row = _printed_row("TAL_FATE_COURT_OF_THE_HEAVENLY_LEDGER", type="roll_modifier", roll=roll)
        assert row["applies_to"] == "ally" and row["amount"] == "1d6" and row["consume"] == "held"
        assert row["once_per_turn"] == "court_of_the_heavenly_ledger" and row["duration"] == "concentration"
        hold_roll_record(engine, holder, _printed_roll_record(row), source=f"test:fate_{roll}")
    attack = roll_modifiers(engine, holder, "attack")
    assert len(attack) == 1 and 1 <= attack[0]["amount"] <= 6
    assert roll_modifiers(engine, holder, "save") == []  # the round's one use is spent
    holder.turn_flags.clear()
    save = roll_modifiers(engine, holder, "save")
    assert len(save) == 1 and 1 <= save[0]["amount"] <= 6
    holder.turn_flags.clear()
    check = roll_modifiers(engine, holder, "check")
    assert len(check) == 1 and 1 <= check[0]["amount"] <= 6
    assert len([record for record in holder.conditions.values() if record.condition_id == ROLL_RECORD]) == 3


def _probe_fate_court_enemy(tmp_path):
    line = roll_clause("02_aspects_of_the_dao/24_fate.md", "subtract your Fate Die from an enemy's roll",
                       after="Court of the Heavenly Ledger")
    assert "subtract" in line.lower() and "enemy" in line.lower()
    row = _printed_row("TAL_FATE_COURT_OF_THE_HEAVENLY_LEDGER", type="roll_modifier", amount="-1d4")
    assert row["applies_to"] == "target" and row["roll"] == "attack" and row["consume"] == "next"
    assert row["duration"] == "until_start_of_next_turn"
    engine = duel([])
    holder = engine.state.actors[ME]
    hold_roll_record(engine, holder, _printed_roll_record(row))
    first = roll_modifiers(engine, holder, "attack")
    assert len(first) == 1 and -4 <= first[0]["amount"] <= -1
    assert roll_modifiers(engine, holder, "attack") == []
    assert not [record for record in holder.conditions.values() if record.condition_id == ROLL_RECORD]


def _probe_palace_lens_array(tmp_path):
    line = roll_clause("02_aspects_of_the_dao/30_glass.md", "foes take", after="Palace Lens Array")
    assert "first attack" in line
    rows = []
    for applies_to in ("enemies_in_area", "attacker"):
        row = _printed_row("TAL_GLASS_PALACE_LENS_ARRAY", type="roll_modifier", applies_to=applies_to)
        assert row["roll"] == "attack" and row["amount"] == -2 and row["consume"] == "held"
        assert row["once_per_turn"] == "palace_lens_array"
        rows.append(row)
        engine = duel([])
        holder = engine.state.actors[ME]
        hold_roll_record(engine, holder, _printed_roll_record(row), source=f"test:lens_{applies_to}")
        assert [held["amount"] for held in roll_modifiers(engine, holder, "attack")] == [-2]
        assert roll_modifiers(engine, holder, "attack") == []  # first attack roll each turn only
        holder.turn_flags.clear()
        assert [held["amount"] for held in roll_modifiers(engine, holder, "attack")] == [-2]
    # Both printed rows held on one creature still pay the -2 once per turn, never twice.
    engine = duel([])
    holder = engine.state.actors[ME]
    for index, row in enumerate(rows):
        hold_roll_record(engine, holder, _printed_roll_record(row), source=f"test:lens_both_{index}")
    assert [held["amount"] for held in roll_modifiers(engine, holder, "attack")] == [-2]


def _probe_frozen_trajectory_seal(tmp_path):
    line = roll_clause("02_aspects_of_the_dao/36_ice.md", "Frozen Trajectory Seal", after="World-Fang Icefall")
    assert "1d10" in line and "attack roll" in line
    row = _printed_row("TAL_ICE_FROZEN_TRAJECTORY_SEAL", type="roll_modifier", applies_to="attacker")
    assert row["roll"] == "attack" and row["amount"] == "-1d10" and row["consume"] == "next"
    assert row["duration"] == "instant"
    engine = duel([])
    holder = engine.state.actors[ME]
    hold_roll_record(engine, holder, _printed_roll_record(row))
    first = roll_modifiers(engine, holder, "attack")
    assert len(first) == 1 and -10 <= first[0]["amount"] <= -1
    assert roll_modifiers(engine, holder, "attack") == []
    assert not [record for record in holder.conditions.values() if record.condition_id == ROLL_RECORD]


def _probe_kindled_aim(tmp_path):
    line = roll_clause("02_aspects_of_the_dao/84_yang.md", "Add **`+1d4`** (`+1d6` CL 11) to an ally's attack roll",
                       after="Kindled Responses")
    assert "+1d4" in line and "attack roll" in line
    row = _printed_row("TAL_YANG_KINDLED_RESPONSES", type="roll_modifier", applies_to="target")
    assert row["roll"] == "attack" and row["amount"] == "1d4" and row["consume"] == "next"
    assert row["duration"] == "instant"
    engine = duel([])
    holder = engine.state.actors[ME]
    hold_roll_record(engine, holder, _printed_roll_record(row))
    first = roll_modifiers(engine, holder, "attack")
    assert len(first) == 1 and 1 <= first[0]["amount"] <= 4
    assert roll_modifiers(engine, holder, "attack") == []
    assert not [record for record in holder.conditions.values() if record.condition_id == ROLL_RECORD]


# One row per field of the record and per printed ability that exercises it.
ROLL_MODIFIER_ROWS = (
    ("consume next", _probe_consume_next),
    ("held", _probe_held),
    ("until_expiry", _probe_until_expiry),
    ("source scope", _probe_source_scope),
    ("once per turn damage", _probe_once_per_turn_damage),
    ("save reload", _probe_save_reload),
    ("Empty Strike", _probe_empty_strike),
    ("Diminish Aim", _probe_diminish_aim),
    ("Art Rotation", _probe_art_rotation),
    ("Patron Overwhelm parked", _probe_patron_overwhelm_parked),
    ("Court Alchemy check parked", _probe_court_alchemy_check_parked),
    ("Gravity Sense parked", _probe_gravity_sense_check_parked),
    ("Thread the Weapon parked", _probe_thread_the_weapon_parked),
    ("Fate Court ally", _probe_fate_court_ally),
    ("Fate Court enemy", _probe_fate_court_enemy),
    ("Palace Lens Array", _probe_palace_lens_array),
    ("Frozen Trajectory Seal", _probe_frozen_trajectory_seal),
    ("Kindled Aim", _probe_kindled_aim),
)


@pytest.mark.parametrize("field,probe", ROLL_MODIFIER_ROWS, ids=[field for field, _ in ROLL_MODIFIER_ROWS])
def test_roll_modifier_record(field, probe, tmp_path):
    probe(tmp_path)

# ---------------------------------------------------------------- counted marks: one table for the field
MARK_CAP_ACTION = "action:typed.mark_cap"
DEBT = {"type": "mark", "mark": "Debt Imprint", "applies_to": "target", "stacking": "PB"}
DEBT_SHARED = {"type": "mark", "mark": "Debt Imprint", "applies_to": "target",
               "stacking": {"cap": "PB", "shared": "Karmic Imprint"}}
GRACE_SHARED = {"type": "mark", "mark": "Grace Imprint", "applies_to": "target",
                "stacking": {"cap": "PB", "shared": "Karmic Imprint"}}
DOSE = {"type": "mark", "mark": "Dose Mark", "applies_to": "target", "stacking": "PB"}
FAULTLINE = {"type": "mark", "mark": "Faultline Mark", "applies_to": "target"}
SPEND_TWO_DEBT = {"type": "spend_mark", "mark": "Debt Imprint", "applies_to": "target", "count": 2}
SPEND_FAULTLINE = {"type": "spend_mark", "mark": "Faultline Mark", "applies_to": "target"}

# One row per behaviour of a mark's own "stacking" field: (name, row numbers, steps).
# Steps: ("place"|"spend", effect), ("offered", spend effect, expected), ("count", mark name, expected).
STACKING_CAP_ROWS = [
    ("pay and keep the rest", {"pb": 4},
     [("place", DEBT), ("place", DEBT), ("place", DEBT), ("spend", SPEND_TWO_DEBT), ("count", "Debt Imprint", 1)]),
    ("cap from its own row", {"pb": 4},
     [("place", DEBT), ("place", DEBT), ("place", DEBT), ("place", DEBT), ("place", DEBT), ("count", "Debt Imprint", 4)]),
    ("too few stacks not offered", {"pb": 4},
     [("place", DEBT), ("offered", SPEND_TWO_DEBT, False), ("place", DEBT), ("place", DEBT),
      ("offered", SPEND_TWO_DEBT, True)]),
    ("ordinary mark removed whole", {},
     [("place", FAULTLINE), ("count", "Faultline Mark", 1), ("spend", SPEND_FAULTLINE),
      ("count", "Faultline Mark", 0)]),
    ("PB cap", {"pb": 2},
     [("place", DOSE), ("place", DOSE), ("place", DOSE), ("count", "Dose Mark", 2)]),
    ("shared-pool cap", {"pb": 2},
     [("place", DEBT_SHARED), ("place", DEBT_SHARED), ("place", GRACE_SHARED),
      ("count", "Debt Imprint", 2), ("count", "Grace Imprint", 0)]),
]


def _mark_ctx(engine, actor, action, target):
    numbers = dict(((action.parameters or {}).get("typed") or {}).get("numbers") or {})
    return typed_executor.Context(engine, actor, action, None, {"numbers": numbers}, [target], target)


def _mark_target(engine, action):
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == action.source_definition_id)
    return engine.state.actors[candidate.target_ids[0]]


def test_a_marks_stacking_cap_comes_from_its_own_row():
    """The counted-mark field is tested once as a table, never per ability (RATCHET1/COVMAP)."""
    for name, numbers, steps in STACKING_CAP_ROWS:
        engine, actor_id = _engine_with({"effects": [], "numbers": numbers}, f"STACKING-{name}")
        actor = engine.state.actors[actor_id]
        action = engine.action_catalog["action:typed.test"]
        target = _mark_target(engine, action)
        for step in steps:
            kind = step[0]
            if kind == "place":
                typed_executor.block_mark(_mark_ctx(engine, actor, action, target), step[1])
            elif kind == "spend":
                typed_executor.block_spend_mark(_mark_ctx(engine, actor, action, target), step[1])
            elif kind == "offered":
                spend = ActionDefinition(source_definition_id=MARK_CAP_ACTION, display_name="Mark cap",
                                         owner_id=actor.entity_id, economy=EconomyKind.ACTION, resolution_kind="TYPED",
                                         target_kind="HOSTILE_ENTITY", range_ft=500,
                                         parameters={"typed": {"effects": [step[1]], "numbers": numbers}})
                engine.action_catalog[MARK_CAP_ACTION] = spend
                actor.action_ids = (*actor.action_ids, MARK_CAP_ACTION)
                offered = any(c.source_definition_id == MARK_CAP_ACTION for c in engine.legal_candidates())
                assert offered is step[2], name
            else:
                assert stacking_marks.count(engine, actor, target, step[1]) == step[2], name


def _speed_mods(engine, actor_id, value=-10):
    return [m for m in engine.state.actors[actor_id].modifiers.values()
            if m.target_field == "speed_ft" and m.value == value]


def test_spiritual_pressure_heavy_soul_lands_and_ends_at_start_of_your_next_turn(tmp_path):
    MIND_SPIKE = "tianxia.path.spirit_awakening.feature.mind_spike"

    def spirit(bundles):
        doc = sheet([MIND_SPIKE], cl=17, dc=100, primary="Resonance")
        doc["identity"].update(path="Spirit Awakening", display_name="Lin")
        doc["ability_scores_and_statistics"]["primary_resource"]["maximum"] = 100
        bundles[0] = compile_character(doc, actor_id=R.OWNER, reaction_plan={"ask": True})

    combat, table, mid, send, commit = R.fixture(tmp_path, [MIND_SPIKE], bundle_transform=spirit)
    # The standing Spiritual Pressure choice is offered as a free pick button.
    commit(R.candidate(table, mid, "Spiritual Pressure: Heavy Soul"))
    # First cast: the foe always fails (DC 100) and becomes Resonance Marked.
    commit(R.candidate(table, mid, "Mind Spike", R.FOE))
    # Finish this turn first: the second cast is on the user's next turn, when
    # the mark from the first cast is still running.
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != R.OWNER:
        commit(table.state(mid)["menu"]["end_turn"])
    # Second cast against the already-marked foe also imposes one ordinary
    # Spiritual Pressure effect: the picked Heavy Soul (Speed -10 feet).
    commit(R.candidate(table, mid, "Mind Spike", R.FOE))

    engine = R.reload(tmp_path, mid)
    assert _speed_mods(engine, R.FOE), "Heavy Soul's Speed reduction is not on the target"

    # It lasts until the start of your (the user's) next turn: pass the foe's
    # and the third actor's turns and reach the owner's next turn.
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != R.OWNER:
        commit(table.state(mid)["menu"]["end_turn"])
    engine = R.reload(tmp_path, mid)
    assert not _speed_mods(engine, R.FOE), "Heavy Soul did not end at the start of the user's next turn"


def test_spiritual_pressure_buttons_carry_the_menu_cl_gate():
    """The standing-pressure buttons carry the menu's min_cl, so the one engine gate hides them below CL5."""
    from combat.ext import menus
    from combat.technique_interception import min_cl_ready

    menu = {"type": "menu", "id": "spiritual_pressure", "name": "Spiritual Pressure",
            "options": ["Heavy Soul"], "min_cl": 5}
    info = {"owned_ids": ["feature"], "mechanics": {"feature": {"effects": [menu]}},
            "numbers": {"cl": 4, "pb": 2}, "short": "spirit", "actor_id": "actor:owner"}

    typed = menus.toggles(info)[0].parameters["typed"]
    assert typed["min_cl"] == 5
    assert min_cl_ready(None, typed) is False
    assert min_cl_ready(None, {**typed, "numbers": {"cl": 5}}) is None


def _pulse_of_fear_candidate(table, mid):
    for group in table.state(mid)["menu"]["actions"]:
        labels = [group["label"]] + [str(o.get("label", "")) for o in group["options"]]
        if any("Pulse of Fear" in label for label in labels):
            return next(o["candidate_id"] for o in group["options"] if R.FOE in o.get("target_ids", []))
    raise AssertionError("no Pulse of Fear candidate in the menu")


def _frightened(engine, actor_id):
    return [c for c in engine.state.actors[actor_id].conditions.values()
            if c.condition_id == "condition:typed.frightened"]


def test_pulse_of_fear_failed_save_frightens_until_start_of_your_next_turn(tmp_path):
    PULSE = "tianxia.subpath.qi.emotion_cultivator.feature.emotional_pulse"
    # DC 100: the foe always fails the Wisdom save, so the failed-save
    # branch (Frightened of you) lands on the target.
    combat, table, mid, send, commit = R.fixture(tmp_path / "fail", [PULSE], owner_dc=100)
    commit(_pulse_of_fear_candidate(table, mid))

    engine = R.reload(tmp_path / "fail", mid)
    assert _frightened(engine, R.FOE), "Pulse of Fear (failed save) did not Frighten the target"

    # It lasts until the start of your (the user's) next turn.
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != R.OWNER:
        commit(table.state(mid)["menu"]["end_turn"])
    engine = R.reload(tmp_path / "fail", mid)
    assert not _frightened(engine, R.FOE), "Pulse of Fear did not end at the start of the user's next turn"


def test_pulse_of_fear_successful_save_does_not_frighten(tmp_path):
    PULSE = "tianxia.subpath.qi.emotion_cultivator.feature.emotional_pulse"
    # DC 1: the foe always succeeds the Wisdom save, so only the
    # successful-save branch applies; the failed-save Frightened must not land.
    combat, table, mid, send, commit = R.fixture(tmp_path / "success", [PULSE], owner_dc=1)
    commit(_pulse_of_fear_candidate(table, mid))

    engine = R.reload(tmp_path / "success", mid)
    assert not _frightened(engine, R.FOE), "Pulse of Fear (successful save) Frightened the target anyway"
# ---------------------------------------------------------------- effect fields (CONDAPPLY1F5)
# One row per effect field, following ROLL_MODIFIER_ROWS above: (field, probe). The probes are
# keyed by the field they exercise, not named for an ability.
def _probe_speed_halved(tmp_path):
    record = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"]["TAL_ALCHEMY_POISON_PILL"]
    options = {option["label"]: option for option in record["options"]}
    on_fail = options["Nerve Pill"]["effects"][0]["on_fail"]
    speed = [row for row in on_fail if row.get("type") == "speed"]
    assert len(speed) == 1, "Nerve prints '(Speed halved)' and the Speed budget only honours a speed row with halved"
    assert speed[0].get("halved") is True
    assert speed[0].get("applies_to") == "target"
    assert speed[0].get("duration") == "one_minute"
    assert not [row for row in on_fail if row.get("condition") == "slowed"], "'slowed' has no automatic effect"
    assert "repeat_save" not in speed[0], "Nerve prints no repeat save"


SPEED_EFFECT_ROWS = (
    ("speed halved", _probe_speed_halved),
)


@pytest.mark.parametrize("field,probe", SPEED_EFFECT_ROWS, ids=[field for field, _ in SPEED_EFFECT_ROWS])
def test_speed_effect_field(field, probe, tmp_path):
    probe(tmp_path)


def _probe_effect_choices_ally(tmp_path):
    # The choice is inert unless the action carries a target: choose_effects returns early on ctx.target is None.
    from tests.worker2_support import ALLY, candidate, fixture, settle

    combat, table, mid = fixture(tmp_path, ["tianxia.talent.music.rallying_song"])
    cast = candidate(combat, mid, "Rallying Song", target=ALLY)
    prompts = settle(table, mid, cast.candidate_id)
    assert any(p["context"]["reaction_source_id"].startswith("choice:needle.effect_choices") for p in prompts), prompts


CHOICE_EFFECT_ROWS = (
    ("effect_choices ally", _probe_effect_choices_ally),
)


@pytest.mark.parametrize("field,probe", CHOICE_EFFECT_ROWS, ids=[field for field, _ in CHOICE_EFFECT_ROWS])
def test_choice_effect_field(field, probe, tmp_path):
    probe(tmp_path)


# ---------------------------------------------------------------- rider retype rows (RIDERRET1)
# Synthetic rows mirroring the reviewed_final.d rows retyped from bespoke types to existing engine
# blocks. Each probe runs the real executor block at table level (Gate2Engine), no authority record.


def _riderret_run(typed, seed):
    engine, actor_id = _engine_with(typed, seed)
    actor = engine.state.actors[actor_id]
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    foe = engine.state.actors[candidate.target_ids[0]]
    return engine, actor, foe, candidate


def test_riderret_source_lock_contest_against_save_dc():
    # Bible 66_source.md:71: "forcing it open requires beating your Save DC on a Str (Athletics) check."
    from combat.save_dcs import save_dc

    row = {
        "type": "contest_against", "applies_to": "target", "harmful": True,
        "actor_check": {"kind": "check", "ability": "STR", "skill": "Athletics", "label": "Strength (Athletics)"},
        "target_check": {"kind": "dc", "basis": "save_dc", "label": "your Source Save DC"},
        "on_success": [{"type": "damage", "applies_to": "target", "flat": 7, "formula": "none",
                        "damage_types": ["force"], "duration": "instant", "evidence": "forced open"}],
        "on_fail": [],
    }
    typed = {"effects": [row], "numbers": {"pb": 2, "key_mod": 2, "save_dc": 15},
             "duration": {"kind": "instant"}, "riders": []}
    engine, actor, foe, candidate = _riderret_run(typed, "RIDERRET-LOCK-HIGH")
    actor.skills = {"Athletics": 30}
    actor.saving_throws["STR"] = 30
    hp_before = foe.current_hp + foe.temporary_hp
    engine.execute_intent(_intent(candidate))
    assert foe.current_hp + foe.temporary_hp == hp_before - 7  # Athletics total beats the DC: the lock opens
    checked = [e for e in engine.events if e.event_type == "CHECK_ROLLED"
               and e.source_definition_id == "action:typed.test"]
    assert checked and checked[-1].payload["dc"] == save_dc(engine, foe, "save_dc")
    assert checked[-1].payload["skill"] == "Athletics"

    engine, actor, foe, candidate = _riderret_run(typed, "RIDERRET-LOCK-LOW")
    actor.skills = {"Athletics": -30}
    actor.saving_throws["STR"] = -30
    hp_before = foe.current_hp + foe.temporary_hp
    engine.execute_intent(_intent(candidate))
    assert foe.current_hp + foe.temporary_hp == hp_before  # below the DC: the lock holds


def test_riderret_foundations_temp_hp_and_next_save_advantage():
    # Bible foundations catalog: temp HP = PB + Path key modifier; Advantage on the next qualifying save.
    typed = {
        "effects": [
            {"type": "temp_hp", "applies_to": "target",
             "parts": [{"formula": "pb"}, {"formula": "key_ability_modifier"}],
             "evidence": "gains temporary Hit Points equal to your Proficiency Bonus + your Path key ability modifier"},
            {"roll_target": {"kind": "save", "next": True, "against": ["damage:cold", "poisoned"], "abilities": []},
             "type": "advantage", "applies_to": "target",
             "on": "the next saving throw it makes against cold or poison",
             "duration": "until_start_of_next_turn", "expires_on": "START_OF_SOURCE_NEXT_TURN",
             "evidence": "Advantage on the next saving throw it makes against cold or poison"},
        ],
        "numbers": {"pb": 3, "key_mod": 2, "save_dc": 15},
        "duration": {"kind": "instant"}, "riders": [],
    }
    engine, actor, foe, candidate = _riderret_run(typed, "RIDERRET-FOUNDATION")
    engine.execute_intent(_intent(candidate))
    assert foe.temporary_hp == 5  # PB 3 + key modifier 2
    grants = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.save_against"]
    assert len(grants) == 1
    rule = grants[0].data["rule"]["save_against"]
    assert rule["mode"] == "ADVANTAGE" and rule["next"] is True
    assert "poisoned" in rule["against"] and "damage:cold" in rule["against"]


def test_riderret_weather_storm_bolt_save_damage():
    # Bible 82_weather.md:84: Dex save or 6d10 Lightning/Thunder, half on save.
    row = {
        "type": "save", "applies_to": "target", "ability": "dex", "dc": "technique_save_dc",
        "evidence": "make a Dex save or take 6d10 Lightning/Thunder (half on save)",
        "on_fail": [{"type": "damage", "applies_to": "target", "dice": {"count": 6, "sides": 10},
                     "flat": 0, "formula": "none", "damage_types": ["lightning", "thunder"],
                     "duration": "instant", "evidence": "take 6d10 Lightning/Thunder"}],
        "on_success": [{"type": "half_damage", "evidence": "half damage on save"}],
    }

    def run(seed, dc, dex):
        typed = {"effects": [row], "numbers": {"pb": 2, "key_mod": 2, "save_dc": dc},
                 "duration": {"kind": "instant"}, "riders": []}
        engine, actor, foe, candidate = _riderret_run(typed, seed)
        foe.saving_throws["DEX"] = dex
        before = foe.current_hp + foe.temporary_hp
        engine.execute_intent(_intent(candidate))
        return before - (foe.current_hp + foe.temporary_hp)

    full = run("RIDERRET-WEATHER", 40, -30)
    half = run("RIDERRET-WEATHER", 5, 30)
    assert full >= 6        # failed save: full 6d10
    assert 0 < half < full  # successful save: half damage on save (printed), never none and never full


def test_riderret_floor_betrays_save_outcomes():
    # Bible 20_drunken_style.md:115: Fail = Prone and Dazed; Success = Prone or Dazed, your choice.
    save_row = {
        "type": "save", "applies_to": "target", "ability": "dex", "duration": "instant",
        "evidence": "The target must make a Dexterity saving throw",
        "on_fail": [
            {"type": "condition", "condition": "prone", "applies_to": "target",
             "duration": "until_start_of_your_next_turn", "evidence": "Failed Save: Prone and Dazed"},
            {"type": "condition", "condition": "drunken_dazed", "applies_to": "target",
             "duration": "until_start_of_your_next_turn", "evidence": "Failed Save: Prone and Dazed"},
        ],
        "on_success": [
            {"type": "choose_effects", "name": "The Floor Betrays You", "count": 1,
             "result": "succeeded on the Dexterity saving throw",
             "options": [
                 {"label": "Prone", "effects": [{"type": "condition", "condition": "prone", "applies_to": "target",
                                                  "duration": "until_start_of_your_next_turn", "evidence": "Prone"}]},
                 {"label": "Dazed", "effects": [{"type": "condition", "condition": "drunken_dazed", "applies_to": "target",
                                                  "duration": "until_start_of_your_next_turn", "evidence": "Dazed"}]},
             ]},
        ],
    }

    def run(seed, dc, dex):
        engine = Gate2Engine(ROOT, match_seed=seed)
        actor = engine.state.actors[engine.state.current_actor_id]
        foe = next(r for r in engine.state.actors.values() if r.active and r.entity_id != actor.entity_id)
        foe.saving_throws["DEX"] = dex
        ctx = _on_event_context(engine, actor, "action:typed.test.floor", [foe])
        # choose_effects is inert without a typed source (combat/ext/effect_choices.py): a real
        # compiled action carries its mechanic id as typed["source"], so the probe must too.
        ctx.typed = {**ctx.typed, "source": "action:typed.test.floor",
                     "numbers": {"save_dc": dc, "pb": 2, "key_mod": 0, "cl": 5}}
        typed_executor.block_save(ctx, save_row)
        return (_holds(engine, foe.entity_id, "condition:typed.prone"),
                _holds(engine, foe.entity_id, "condition:typed.drunken_dazed"))

    assert run("RIDERRET-FLOOR-FAIL", 40, -30) == (True, True)
    prone, dazed = run("RIDERRET-FLOOR-SAVE", 5, 30)
    # Successful save: exactly one of Prone or Dazed, the attacker's choice. With no answer
    # provider the choice falls back to its first option, so Prone lands and Dazed does not.
    assert (prone, dazed) == (True, False)


def test_riderret_phase_step_creature_passage():
    # Bible 67_space.md:90: pass through creatures as Difficult Terrain, ignore Opportunity Attacks.
    typed = {
        "effects": [{"type": "creature_passage", "applies_to": "self", "no_oa": "all",
                     "duration": "until_end_of_turn",
                     "evidence": "you may move through creatures and objects as Difficult Terrain; you ignore Opportunity Attacks"}],
        "numbers": {"pb": 2, "key_mod": 2, "save_dc": 15},
        "duration": {"kind": "instant"}, "riders": [],
    }
    engine, actor, foe, candidate = _riderret_run(typed, "RIDERRET-PHASE")
    engine.execute_intent(_intent(candidate))
    held = [c for c in actor.conditions.values() if c.condition_id == "condition:typed.creature_passage"]
    assert len(held) == 1
    assert held[0].data["mode"] == "difficult" and held[0].data["no_oa"] == "all"


def test_riderret_clinch_on_event_grapple():
    # Bible 56_retribution.md:38: on a Counterstrike hit, Grapple the target (Str/Dex save).
    mechanic = {
        "mechanic_id": "test.riderret.clinch", "name": "Clinch Probe",
        "effects": [{"type": "on_event", "event": "hit", "watcher": "self", "cause": "counterstrike",
                     "effects": [{"type": "save", "applies_to": "target", "ability": "STR_OR_DEX",
                                  "dc": "technique_save_dc", "target_choice": True,
                                  "evidence": "Strength or Dexterity saving throw, choosing which",
                                  "on_fail": [{"type": "condition", "condition": "grappled", "applies_to": "target",
                                               "until_escape": True, "hold_kind": "ordinary_physical",
                                               "evidence": "immediately Grapple the target"}],
                                  "on_success": []}]}],
    }

    def run(seed, source_id):
        engine = Gate2Engine(ROOT, match_seed=seed)
        actor = engine.state.actors[engine.state.current_actor_id]
        foe = next(r for r in engine.state.actors.values() if r.active and r.entity_id != actor.entity_id)
        rows = typed_reactions.compile_blocks(
            ["test.riderret.clinch"], pb=2, key_mod=0, saves={}, resource_ids={},
            mechanics={"test.riderret.clinch": mechanic})["passives"]
        assert rows, "the on_event declaration compiles to a passive row"
        engine.typed_passive_rows[actor.entity_id] = rows
        engine.typed_actor_ids.add(actor.entity_id)
        foe.saving_throws["STR"] = -30
        foe.saving_throws["DEX"] = -30
        typed_reactions.on_event(engine, {"kind": "hit", "actor": actor, "subject": foe, "source_id": source_id})
        return _holds(engine, foe.entity_id, "condition:typed.grappled")

    assert run("RIDERRET-CLINCH-HIT", "action:typed.hero.counterstrike") is True
    assert run("RIDERRET-CLINCH-OTHER", "action:typed.hero.other") is False


def test_riderret_borrowed_momentum_on_event_off_rhythm_step():
    # Bible 20_drunken_style.md:55: hitting an Off-Rhythm foe shifts yourself 5 feet freely.
    mechanic = {
        "mechanic_id": "test.riderret.borrowed", "name": "Borrowed Momentum Probe",
        "effects": [{"type": "on_event", "event": "hit", "watcher": "self", "mark": "Off-Rhythm",
                     "effects": [{"type": "rider_step", "distance_ft": 5, "no_oa_from_target": True,
                                  "evidence": "hitting an Off-Rhythm foe shifts it (or yourself) 5 feet freely"}]}],
    }

    def run(seed, marked):
        engine = Gate2Engine(ROOT, match_seed=seed)
        actor = engine.state.actors[engine.state.current_actor_id]
        foe = next(r for r in engine.state.actors.values() if r.active and r.entity_id != actor.entity_id)
        rows = typed_reactions.compile_blocks(
            ["test.riderret.borrowed"], pb=2, key_mod=0, saves={}, resource_ids={},
            mechanics={"test.riderret.borrowed": mechanic})["passives"]
        assert rows, "the on_event declaration compiles to a passive row"
        engine.typed_passive_rows[actor.entity_id] = rows
        engine.typed_actor_ids.add(actor.entity_id)
        if marked:
            engine._apply_condition(foe, typed_executor.mark_condition_id("Off-Rhythm", actor.entity_id),
                                    "test", actor.entity_id, expires_on="UNTIL_REMOVED")
        typed_reactions.on_event(engine, {"kind": "hit", "actor": actor, "subject": foe,
                                          "source_id": "action:typed.hero.unarmed"})
        bad = [e for e in engine.events if e.event_type == "GM_RIDER"
               and "could not run" in str(e.payload.get("rider") or "")]
        return len(_on_event_fired(engine, "test.riderret.borrowed")), bad

    fired, bad = run("RIDERRET-BORROWED-MARKED", True)
    assert fired == 1 and not bad  # Off-Rhythm foe hit: the free step row runs (headless: no destination answer, so it stays)
    fired, bad = run("RIDERRET-BORROWED-UNMARKED", False)
    assert fired == 0 and not bad  # no Off-Rhythm mark: the row stays inert


def _riderret_placed(seed):
    engine = Gate2Engine(ROOT, match_seed=seed)
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(r for r in engine.state.actors.values() if r.active and r.entity_id != actor.entity_id)
    actor.position, foe.position = Position(x=0, y=0, z=0), Position(x=1, y=0, z=0)
    for other in engine.state.actors.values():
        if other.entity_id not in (actor.entity_id, foe.entity_id):
            other.position = Position(x=20, y=20, z=0)
    return engine, actor, foe


def test_riderret_folded_reflexes_reaction_teleport():
    # Bible insights:3082 (Fold Step, 67_space.md:31): teleport up to 20 feet as a Reaction.
    from combat.ext.teleport_steps import reaction_teleport

    engine, actor, foe = _riderret_placed("RIDERRET-FOLDED")
    ctx = _on_event_context(engine, actor, "action:typed.test.folded", [foe])
    start, foe_distance = actor.position, engine.grid.distance_ft(actor.position, foe.position)
    moved = reaction_teleport(ctx, {"type": "reaction_teleport", "applies_to": "self", "distance_ft": 20,
                                    "evidence": "Once per scene, use Fold Step as a Reaction when targeted by an attack."})
    assert moved is True
    assert actor.position != start
    assert engine.grid.distance_ft(start, actor.position) <= 20
    assert engine.grid.distance_ft(actor.position, foe.position) > foe_distance


def test_riderret_blink_guard_teleport():
    # Bible 67_space.md:67: teleport 15 feet to a visible unoccupied space.
    from combat.ext.teleport_steps import destinations

    engine, actor, foe = _riderret_placed("RIDERRET-BLINK")
    cells = destinations(engine, actor, 15)
    assert cells, "Blink Guard must have legal landing squares within 15 feet"
    destination = max(cells, key=lambda cell: engine.grid.distance_ft(actor.position, cell))
    ctx = _on_event_context(engine, actor, "action:typed.test.blink", [foe])
    ctx.destination = destination
    typed_executor.block_movement(ctx, {"type": "teleport", "applies_to": "self", "distance_ft": 15,
                                        "duration": "instant",
                                        "evidence": "Teleport up to 15 feet to an unoccupied space you can see"})
    assert actor.position == destination
    assert any(e.event_type == "MOVEMENT_COMMITTED" and e.payload.get("teleport") is True
               for e in engine.events)


# ---------------------------------------------------------------- printed conditions: general condition rows by ability id
CONDITION_AUTHORITY = ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"


def _printed_row(mechanic_id: str, **match) -> dict:
    """The first effect row of one generated mechanic whose keys equal the given values."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if all(node.get(key) == value for key, value in match.items()):
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads(CONDITION_AUTHORITY.read_text(encoding="utf-8"))["mechanics"][mechanic_id])
    assert found, (mechanic_id, match)
    return found[0]


def _condition_held(target, condition_id: str):
    return next((c for c in target.conditions.values() if c.condition_id == condition_id), None)


def _typed_condition_run(row: dict, seed: str, save_bonus: int | None = None):
    engine, actor_id = _engine_with({"effects": [row], "numbers": {"pb": 4}, "duration": {"kind": "instant"}}, seed)
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    target = engine.state.actors[candidate.target_ids[0]]
    if save_bonus is not None:
        target.saving_throws["WIS"] = save_bonus
    speed_before = engine._effective_speed(target)
    engine.execute_intent(_intent(candidate))
    return engine, actor_id, target, speed_before


def _probe_flustered(mechanic_id: str):
    row = _printed_row(mechanic_id, type="condition", condition="flustered")
    engine, actor_id, target, _ = _typed_condition_run(row, "COND-FLUSTERED")
    condition = _condition_held(target, "condition:typed.flustered")
    assert condition is not None and condition.expires_on == "START_OF_SOURCE_NEXT_TURN"
    assert any(rule.get("no_reactions") for rule in typed_executor.condition_rules(target))
    assert target.reaction_available is False
    engine._expire_for_checkpoint("START_OF_TURN", actor_id)
    assert _condition_held(target, "condition:typed.flustered") is None


def _probe_drowsy(mechanic_id: str):
    row = _printed_row(mechanic_id, type="condition", condition="drowsy")
    engine, actor_id, target, speed_before = _typed_condition_run(row, "COND-DROWSY")
    condition = _condition_held(target, "condition:typed.drowsy")
    assert condition is not None and condition.expires_on == "START_OF_SOURCE_NEXT_TURN"
    rules = typed_executor.condition_rules(target)
    assert any(rule.get("no_reactions") for rule in rules)
    assert any((rule.get("check_mode") or {}).get("Perception") == "DISADVANTAGE" for rule in rules)
    assert any(rule.get("concentration_mode") == "DISADVANTAGE" for rule in rules)
    assert target.reaction_available is False
    assert engine._effective_speed(target) == speed_before - 10
    engine._expire_for_checkpoint("START_OF_TURN", actor_id)
    assert _condition_held(target, "condition:typed.drowsy") is None


def _probe_dizzying_tumble_immunity(mechanic_id: str):
    """A failed save gives Dizzy; a successful one gives immunity to this ability only, not to Dizzy."""
    row = _printed_row(mechanic_id, type="save")
    engine, _, target, _ = _typed_condition_run(row, "COND-DIZZY-FAIL", save_bonus=-100)
    assert _condition_held(target, "condition:typed.dizzy") is not None
    assert not typed_executor.condition_immune(engine, target, "dizzy")
    engine, _, target, _ = _typed_condition_run(row, "COND-DIZZY-SAVED", save_bonus=100)
    assert _condition_held(target, "condition:typed.dizzy") is None
    immunity = _condition_held(target, "condition:typed.resist_ability")
    assert immunity is not None and immunity.data["mode"] == "immune"
    assert not typed_executor.condition_immune(engine, target, "dizzy")


PRINTED_CONDITION_ROWS = (
    ("tianxia.talent.jester.ten_thousand_masks_procession", _probe_flustered),
    ("TAL_DREAM_HALF_WAKING_HAZE", _probe_drowsy),
    ("TAL_ATHLETICS_DIZZYING_TUMBLE", _probe_dizzying_tumble_immunity),
)


@pytest.mark.parametrize("mechanic_id,probe", PRINTED_CONDITION_ROWS, ids=[m for m, _ in PRINTED_CONDITION_ROWS])
def test_printed_condition_row(mechanic_id, probe):
    probe(mechanic_id)


# ---------------------------------------------------------------- RIDERRET7: retyped rider rows (review_sw death/earth/force/gravity/hunger/imbuement/jester)
# One table row per retyped printed clause (death_sovereign fly + Withering Hand damage, disease_purge,
# earth_listen, glass_lens, ice_frost_guard Temporary HP, illusion_sting_premise, ink_edict menu choice,
# karma_psychic x2). The generated-authority shapes are asserted here so the synthetic behaviour runs below
# cannot drift from the reviewed data; the behaviour rows themselves are the generated rows, run through the
# real blocks on a synthetic engine (no printed-text asserts, so the public copy runs the same checks).
RIDERRET7_AUTHORITY = ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"


def _rr7_mechanic(mechanic_id: str) -> dict:
    return json.loads(RIDERRET7_AUTHORITY.read_text(encoding="utf-8"))["mechanics"][mechanic_id]


def test_riderret7_retyped_rows_are_typed_in_the_generated_authority():
    flight = _printed_row("TAL_DEATH_DEATH_SOVEREIGN_INCARNATION", type="general_flight")
    assert flight["speed_ft"] == 40 and flight["hover"] is True and flight["applies_to"] == "self"
    modifier = _rr7_mechanic("TAL_DEATH_DEATH_SOVEREIGN_INCARNATION")["modifier"]
    assert modifier["targets"] == ["Withering Hand"]
    withering = modifier["effects"][0]
    assert withering["type"] == "damage" and withering["dice"]["count"] == 6 and withering["dice"]["sides"] == 10
    assert withering["damage_types"] == ["necrotic"]
    free_use_state = _printed_row("TAL_DEATH_DEATH_SOVEREIGN_INCARNATION", type="state")
    assert free_use_state["name"] == "death_sovereign_incarnation"
    assert free_use_state["free_use"][0]["of"] == ["Withering Hand"] and free_use_state["free_use"][0]["once"] == "turn"
    assert not any("without using an Action" in rider
                   for rider in _rr7_mechanic("TAL_DEATH_DEATH_SOVEREIGN_INCARNATION").get("riders") or [])

    suppress = _printed_row("tianxia.talent.disease.purging_breath", type="end_effect")
    assert suppress["conditions"] == ["sickened"] and suppress["on_success"] == "suppress"
    assert suppress["until"] == "actor_start"

    listen = _printed_row("TAL_EARTH_TREMOR_LISTENING_PALM", type="gain_sense")
    assert listen["sense"] == "tremorsense" and listen["range_by_cl"] == [[1, 9, 30], [10, 40, 60]]

    lens = _rr7_mechanic("TAL_GLASS_LENS_OF_THE_HONEST_CRACK")
    assert [row["type"] for row in lens["effects"]] == ["mark", "on_event"]
    assert lens["effects"][0]["mark"] == "Glass Lens"
    watcher = lens["effects"][1]
    assert watcher["event"] == "creature_acted" and watcher["watcher"] == "marked" and watcher["mark"] == "Glass Lens"
    assert watcher["effects"][0]["mark"] == "Faultline Mark"

    frost = _printed_row("TAL_ICE_FROST_SHEATHED_GUARD", type="temp_hp")
    assert frost["formula"] == "pb+key" and frost["applies_to"] == "target"

    sting = _printed_row("TAL_ILLUSION_PHANTOM_STING", type="save", ability="wis")
    assert sting["on_fail"][0]["type"] == "mark" and sting["on_fail"][0]["mark"] == "False Premise"

    writ = _printed_row("tianxia.talent.ink.heaven_sealing_writ", type="menu")
    assert writ["id"] == "ink_edict_function" and len(writ["options"]) == 8
    assert "Invisibility" in writ["options"] and "Teleportation" in writ["options"]

    for mechanic_id, dice in (("tianxia.talent.karma.chain_of_consequence", None),
                              ("tianxia.talent.karma.ten_thousand_debts_return_to_source", (4, 10))):
        save = _printed_row(mechanic_id, type="save", ability="cha")
        assert [row["type"] for row in save["on_success"]] == ["damage", "reaction_denied"]
        damage = save["on_success"][0]
        assert damage["damage_types"] == ["psychic"]
        if dice is None:
            assert damage["formula"] == "pb+key"
        else:
            assert (damage["dice"]["count"], damage["dice"]["sides"]) == dice


def _rr7_engine(numbers: dict, seed: str):
    typed = {"effects": [], "numbers": numbers, "duration": {"kind": "instant"}}
    engine, actor_id = _engine_with(typed, seed)
    actor = engine.state.actors[actor_id]
    others = [row for row in engine.state.actors.values() if row.active and row.entity_id != actor_id]
    foe, bystander = others[0], others[1]
    actor.position, foe.position, bystander.position = Position(x=0, y=0), Position(x=1, y=0), Position(x=20, y=20)
    foe.maximum_hp = foe.current_hp = 500
    foe.temporary_hp = 0
    foe.modifiers.clear()
    action = engine.action_catalog["action:typed.test"]
    return engine, actor, foe, bystander, action, typed


def _rr7_run(engine, actor, action, typed, row, target):
    typed_executor.run_effects(
        typed_executor.Context(engine, actor, action, None, typed, [target] if target is not None else [], target), [row])


def test_riderret7_retyped_row_blocks_do_what_the_printed_clause_says():
    from combat import senses

    numbers = {"pb": 6, "key_mod": 4, "save_dc": 15, "cl": 5}

    # Death-Sovereign Incarnation: Fly Speed 40 feet and Hover for 1 minute; walking Speed is unchanged.
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-FLY")
    walking_before = engine._effective_speed(actor)
    _rr7_run(engine, actor, action, typed, _printed_row("TAL_DEATH_DEATH_SOVEREIGN_INCARNATION", type="general_flight"), None)
    flight = _condition_held(actor, "condition:typed.general_flight")
    assert flight is not None and flight.data["fly_speed_ft"] == 40 and flight.data["flight_hover"] == 1
    assert engine._effective_speed(actor) == walking_before

    # The Withering Hand damage row deals its printed 6d10 Necrotic when it lands on a target.
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-WITHERING")
    damage = _rr7_mechanic("TAL_DEATH_DEATH_SOVEREIGN_INCARNATION")["modifier"]["effects"][0]
    _rr7_run(engine, actor, action, typed, damage, foe)
    assert 6 <= 500 - foe.current_hp <= 60

    # Death-Sovereign Incarnation: the state row starts the shared free-use grant for Withering Hand.
    from combat.ext import free_uses

    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-FREEUSE")
    _rr7_run(engine, actor, action, typed, _printed_row("TAL_DEATH_DEATH_SOVEREIGN_INCARNATION", type="state"), None)
    assert typed_executor.active(engine, actor, "death_sovereign_incarnation") is not None
    declared = [row for row in free_uses.declarations(
        {"owned_ids": ["TAL_DEATH_DEATH_SOVEREIGN_INCARNATION"], "actions": [],
         "mechanics": {"TAL_DEATH_DEATH_SOVEREIGN_INCARNATION": _rr7_mechanic("TAL_DEATH_DEATH_SOVEREIGN_INCARNATION")}})
        if row.get("state") == "death_sovereign_incarnation"]
    assert len(declared) == 1 and declared[0]["of"] == ["Withering Hand"] and declared[0]["once"] == "turn"

    # Purging Breath: Sickened is suppressed (not ended) until the start of your next turn.
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-PURGE")
    engine._apply_condition(foe, "condition:typed.sickened", "test:setup", actor.entity_id, expires_on="UNTIL_REMOVED")
    assert _condition_held(foe, "condition:typed.sickened") is not None
    _rr7_run(engine, actor, action, typed, _printed_row("tianxia.talent.disease.purging_breath", type="end_effect"), foe)
    assert _condition_held(foe, "condition:typed.sickened") is None
    assert _condition_held(foe, "condition:typed.suppressed.sickened") is not None

    # Tremor-Listening Palm: tremorsense 30 feet below CL 10, 60 feet at CL 10.
    for cl, feet in ((5, 30), (10, 60)):
        engine, actor, foe, _, action, typed = _rr7_engine({**numbers, "cl": cl}, f"RIDERRET7-LISTEN-{cl}")
        listen_typed = {**typed, "duration": {"kind": "until_start_of_next_turn"}}
        _rr7_run(engine, actor, action, listen_typed, _printed_row("TAL_EARTH_TREMOR_LISTENING_PALM", type="gain_sense"), None)
        assert senses.of(engine, actor)["tremorsense"]["range_ft"] == feet

    # Frost-Sheathed Guard: Temporary HP equal to Proficiency Bonus + key modifier.
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-FROST")
    _rr7_run(engine, actor, action, typed, _printed_row("TAL_ICE_FROST_SHEATHED_GUARD", type="temp_hp"), foe)
    assert foe.temporary_hp == 10  # PB 6 + key modifier 4

    # Phantom Sting: a failed Wisdom save gives a False Premise; a successful save does not.
    sting = _printed_row("TAL_ILLUSION_PHANTOM_STING", type="save", ability="wis")
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-STING-FAIL")
    foe.saving_throws["WIS"] = -100
    _rr7_run(engine, actor, action, typed, sting, foe)
    assert typed_executor.bears_mark(foe, actor.entity_id, "False Premise")
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-STING-SAVE")
    foe.saving_throws["WIS"] = 100
    _rr7_run(engine, actor, action, typed, sting, foe)
    assert not typed_executor.bears_mark(foe, actor.entity_id, "False Premise")

    # Karma psychic rows: successful Charisma save takes the printed Psychic damage and no Reactions.
    chain_save = _printed_row("tianxia.talent.karma.chain_of_consequence", type="save", ability="cha")
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-CHAIN")
    foe.saving_throws["CHA"] = 100
    _rr7_run(engine, actor, action, typed, chain_save, foe)
    assert foe.current_hp == 490  # PB 6 + key modifier 4 Psychic damage
    assert _condition_held(foe, "condition:typed.reaction_denied") is not None

    ten_save = _printed_row("tianxia.talent.karma.ten_thousand_debts_return_to_source", type="save", ability="cha")
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-TEN")
    foe.saving_throws["CHA"] = 100
    _rr7_run(engine, actor, action, typed, ten_save, foe)
    assert 4 <= 500 - foe.current_hp <= 40  # 4d10 Psychic damage
    assert _condition_held(foe, "condition:typed.reaction_denied") is not None


def test_riderret7_glass_lens_first_act_places_a_faultline_mark_only_on_the_lensed_creature():
    mechanic_id = "TAL_GLASS_LENS_OF_THE_HONEST_CRACK"
    engine, actor, foe, bystander, action, typed = _rr7_engine({"pb": 6, "key_mod": 4}, "RIDERRET7-LENS")
    mechanic = _rr7_mechanic(mechanic_id)
    rows = typed_reactions.compile_blocks([mechanic_id], pb=2, key_mod=0, saves={}, resource_ids={},
                                          mechanics={mechanic_id: mechanic})["passives"]
    assert rows, mechanic_id
    engine.typed_passive_rows[actor.entity_id] = rows
    engine.typed_actor_ids.add(actor.entity_id)

    typed_reactions.on_creature_event(engine, bystander, "creature_acted")
    assert not _on_event_fired(engine, mechanic_id)

    token = next(row for row in mechanic["effects"] if row["type"] == "mark")
    typed_executor.block_mark(typed_executor.Context(engine, actor, action, None, typed, [foe], foe), token)
    assert typed_executor.bears_mark(foe, actor.entity_id, "Glass Lens")

    typed_reactions.on_creature_event(engine, foe, "creature_acted")
    assert len(_on_event_fired(engine, mechanic_id)) == 1
    assert typed_executor.bears_mark(foe, actor.entity_id, "Faultline Mark")

    typed_reactions.on_creature_event(engine, foe, "creature_acted")
    assert len(_on_event_fired(engine, mechanic_id)) == 1  # the first time only, within the lens window


def test_riderret7_ink_edict_menu_records_the_chosen_function():
    from combat.ext import menus

    engine, actor, foe, _, action, typed = _rr7_engine({"pb": 6}, "RIDERRET7-INK")
    menu = _printed_row("tianxia.talent.ink.heaven_sealing_writ", type="menu")
    # menus.catalog reads the menu from the action catalog, so register the row
    # on the catalog action itself (typed is that action's typed dict), not on a copy.
    typed["effects"] = [menu]
    engine.__dict__.pop("_menu_catalog", None)
    _rr7_run(engine, actor, action, typed, menu, foe)
    assert any(event.event_type == "GM_RIDER" and "Teleportation" in str(event.payload.get("rider") or "")
               for event in engine.events)
    assert menus.pick(engine, actor, "ink_edict_function", "Invisibility", "action:typed.test") == ["Invisibility"]
def _run_synthetic(typed, seed):
    engine, actor_id = _engine_with(typed, seed)
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    actor = engine.state.actors[actor_id]
    target = next((engine.state.actors[t] for t in candidate.target_ids), actor)
    return engine, actor, target


def _run_synthetic13(typed, seed, *, self_target=False):
    engine, actor_id = _engine_with(typed, seed)
    if self_target:
        action = engine.action_catalog["action:typed.test"]
        engine.action_catalog["action:typed.test"] = action.model_copy(update={"target_kind": "SELF", "range_ft": None})
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    actor = engine.state.actors[actor_id]
    target = next((engine.state.actors[t] for t in candidate.target_ids), actor)
    return engine, actor, target


def test_retyped_rider12_rows_do_what_the_bible_prints():
    # RIDERRET12 synthetic rows mirror the retyped reviewed_final.d shapes.
    # Soul-Stirring Refrain, Courage (rules_text: "The target is immune to Frightened and gains +1 AC"):
    # the immunity rides the ongoing condition's rule, the AC is its own modifier.
    courage = {"effects": [
        {"type": "ongoing", "condition": "music_courage", "applies_to": "target", "duration": "concentration",
         "rule": {"condition_immunities": ["frightened"]},
         "repeat_save": {"ability": "WIS", "timing": "END_OF_TURN"}},
        {"type": "ac_bonus", "applies_to": "target", "flat": 1, "duration": "concentration"}],
        "numbers": {"pb": 4, "save_dc": 15}, "duration": {"kind": "minutes", "amount": 1, "concentration": True}}
    engine, actor_id = _engine_with(courage, "RIDER12-COURAGE")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    target = engine.state.actors[candidate.target_ids[0]]
    ac_before = engine._ac_modifier(target)
    engine.execute_intent(_intent(candidate))
    assert _condition_held(target, "condition:typed.music_courage") is not None
    assert typed_executor.condition_immune(engine, target, "frightened")
    assert engine._ac_modifier(target) == ac_before + 1

    # Soul-Stirring Refrain, Calm ("grant Advantage on Concentration saving throws").
    calm = {"effects": [
        {"roll_target": {"kind": "concentration", "next": False,
                         "preview": {"kind": "save", "group": "saving throws made to maintain concentration"}},
         "type": "advantage", "applies_to": "target", "on": "Concentration saving throws",
         "duration": "concentration"}],
        "numbers": {"pb": 4}, "duration": {"kind": "minutes", "amount": 1, "concentration": True}}
    _, _, target = _run_synthetic(calm, "RIDER12-CALM")
    mode = _condition_held(target, "condition:typed.concentration_mode")
    assert mode is not None and mode.data["rule"] == {"concentration_mode": "ADVANTAGE", "next": False}

    # Shadow Fang on a miss ("apply Shadow Mark ... even when the attack misses"): the attack cannot hit.
    fang = {"effects": [{"type": "attack", "attack_kind": "cultivation_ranged", "count": 1,
                         "on_hit": [], "on_miss": [
                             {"type": "mark", "mark": "Shadow Mark", "applies_to": "target",
                              "duration": {"kind": "until_start_of_your_next_turn"}}]}],
            "numbers": {"pb": 4, "attack_bonus": -30}, "duration": {"kind": "instant"},
            "weapon": {"damage": {"count": 1, "sides": 8, "modifier": 0}, "damage_type": "PSYCHIC"}}
    _, actor, target = _run_synthetic(fang, "RIDER12-FANG")
    assert typed_executor.bears_mark(target, actor.entity_id, "Shadow Mark")

    # Heaven-Breaking Knuckle on a failed save ("choose two" of Push 15 Feet / Reduce AC by 2).
    # Real compiled actions carry "source" in their typed dict (factory_compiler); choose_effects is
    # inert without an owned typed source (combat/ext/effect_choices.py), so the synthetic row names it.
    knuckle = {"source": "tianxia.subpath.body.adamant_thunderbolt_body.feature.heaven_breaking_knuckle",
               "effects": [{"type": "save", "ability": "con", "on_fail": [
        {"type": "choose_effects", "name": "Heaven-Breaking Knuckle",
         "result": "failed its Constitution saving throw", "count": 2, "options": [
             {"label": "Push 15 Feet", "effects": [
                 {"type": "forced_movement", "applies_to": "target", "distance_ft": 15, "direction": "away"}]},
             {"label": "Reduce AC", "effects": [
                 {"type": "ac_bonus", "applies_to": "target", "amount": -2,
                  "expires_on": "START_OF_SOURCE_NEXT_TURN"}]}]}], "on_success": []}],
        "numbers": {"pb": 4, "save_dc": 30}, "duration": {"kind": "instant"}}
    engine, _ = _engine_with(knuckle, "RIDER12-KNUCKLE")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    target = engine.state.actors[candidate.target_ids[0]]
    place_before, ac_before = target.position, engine._ac_modifier(target)
    engine.execute_intent(_intent(candidate))
    assert target.position != place_before and engine._ac_modifier(target) == ac_before - 2

    # Thunder Runs Through Bone ("move up to 10 feet without provoking"): granted free movement.
    # As a plain action this proves only the movement payload (free step + oa_free_ft); the
    # only_if_zero gate itself is reaction-layer (combat/typed_reactions) and is not exercised here.
    step = {"effects": [{"type": "movement", "applies_to": "self", "distance_ft": 10,
                         "no_opportunity_attacks": True, "only_if_zero": True}],
            "numbers": {"pb": 4}, "duration": {"kind": "instant"}}
    engine, actor_id = _engine_with(step, "RIDER12-STEP")
    action = engine.action_catalog["action:typed.test"]
    engine.action_catalog["action:typed.test"] = action.model_copy(update={"target_kind": "SELF", "range_ft": None})
    actor = engine.state.actors[actor_id]
    before = actor.movement_remaining_ft
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    assert actor.movement_remaining_ft == before + 10
    assert actor.turn_flags.get("oa_free_ft") == 10


def test_ore_root_snare_trigger_is_the_plain_first_enemy_save():
    private = ROOT / "authority/typed_mechanics/reviewed_final.d/riders_lane4.json"
    if not private.exists():
        pytest.skip("the public mirror ships no reviewed_final.d")
    mechanics = json.loads(private.read_text())["mechanics"]
    trigger = mechanics["TAL_METAL_ORE_ROOT_SNARE"]["effects"][0]["triggers"][0]
    assert trigger["first_each_round"] is True
    assert [row["type"] for row in trigger["effects"]] == ["save"]
    assert "first_zone_subject" not in json.dumps(mechanics["TAL_METAL_ORE_ROOT_SNARE"])


def test_retyped_rider13_rows_do_what_the_bible_prints():
    # RIDERRET13 synthetic rows mirror the retyped reviewed_final.d shapes.
    # The One False Premise Beneath Heaven (Bible 37_illusion.md:47-50): on a failed
    # Wisdom save, choose two Misdirection Responses; False Opening gives Advantage on
    # the next attack roll against the target, Lost Timing denies its Reactions.
    premise = {"source": "action:typed.test", "effects": [{"type": "save", "ability": "wis", "dc": "technique_save_dc", "on_fail": [
        {"type": "choose_effects", "name": "The One False Premise Beneath Heaven", "count": 2,
         "result": "failed its Wisdom saving throw", "options": [
             {"label": "False Opening", "effects": [
                 {"type": "advantage", "applies_to": "target",
                  "roll_target": {"kind": "incoming_attack", "preview": {"kind": "attack", "group": "attack"}},
                  "on": "the next attack roll made against it", "duration": "until_start_of_your_next_turn"}]},
             {"label": "Lost Timing", "effects": [
                 {"type": "reaction_denied", "applies_to": "target", "duration": "until_start_of_your_next_turn"}]}]}],
        "on_success": []}], "numbers": {"pb": 4, "save_dc": 30}, "duration": {"kind": "instant"}}
    _, _, target = _run_synthetic13(premise, "RIDER13-PREMISE")
    assert target.reaction_available is False
    assert any(m.target_field == "incoming_attack_mode" for m in target.modifiers.values())

    # Bell Strike (Bible 01_body_refining_subpaths.md:136-141): on a hit, choose one;
    # Push 5 feet moves the target, Temporary Hit Points grants PB Temporary HP.
    strike = {"source": "action:typed.test", "effects": [{"type": "attack", "attack_kind": "weapon", "count": 1, "on_hit": [
        {"type": "damage", "weapon_damage": True},
        {"type": "choose_effects", "name": "Bell Strike", "count": 1, "result": "was hit", "options": [
            {"label": "Push 5 feet", "effects": [
                {"type": "forced_movement", "applies_to": "target", "distance_ft": 5, "direction": "away"}]}]}],
        "on_miss": []}], "numbers": {"pb": 4, "attack_bonus": 30},
        "weapon": {"damage": {"count": 1, "sides": 8, "modifier": 0}, "damage_type": "BLUDGEONING"},
        "duration": {"kind": "instant"}}
    engine, actor_id = _engine_with(strike, "RIDER13-BELL-PUSH")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    actor = engine.state.actors[actor_id]
    target = engine.state.actors[candidate.target_ids[0]]
    step = 1 if actor.position.x + 8 < engine.grid.width else -1
    target.position = Position(x=actor.position.x + 2 * step, y=actor.position.y)
    before = target.position
    engine.execute_intent(_intent(candidate))
    assert target.current_hp < target.maximum_hp
    assert target.position != before

    ward = {"source": "action:typed.test", "effects": [{"type": "save", "ability": "con", "dc": "technique_save_dc", "on_fail": [
        {"type": "choose_effects", "name": "Bell Strike", "count": 1, "result": "was hit", "options": [
            {"label": "Temporary Hit Points", "effects": [
                {"type": "temp_hp", "applies_to": "self", "formula": "pb"}]}]}], "on_success": []}],
        "numbers": {"pb": 4, "save_dc": 30}, "duration": {"kind": "instant"}}
    _, actor, _ = _run_synthetic13(ward, "RIDER13-BELL-TEMP")
    assert actor.temporary_hp == 4

    # Hundred Needles Fan (rules_text: Dexterity save, 3d6 Piercing and Disadvantage
    # on the next weapon attack roll on a failure, half damage on a success).
    fan = {"effects": [{"type": "save", "ability": "dex", "dc": "technique_save_dc", "on_fail": [
        {"type": "damage", "dice": {"count": 3, "sides": 6}, "damage_types": ["piercing"]},
        {"type": "disadvantage", "applies_to": "target",
         "roll_target": {"kind": "attack", "preview": {"kind": "attack", "group": "attack"}},
         "on": "the next weapon attack roll", "duration": "until_start_of_next_turn"}],
        "on_success": [{"type": "half_damage"}]}], "numbers": {"pb": 4, "save_dc": 30},
        "duration": {"kind": "instant"}}
    engine, _, target = _run_synthetic13(fan, "RIDER13-FAN")
    assert target.current_hp < target.maximum_hp
    assert any(m.target_field == "attack_mode" for m in target.modifiers.values())

    # Draw Into the Palm (Bible 03_spirit_awakening_traditions.md:7162): a creature
    # not at least two sizes larger is moved to a legal space adjacent to you.
    draw = {"effects": [{"type": "if_size_at_most", "larger": 1, "effects": [
        {"type": "forced_movement", "applies_to": "target", "distance_ft": 30, "direction": "toward"}]}],
        "numbers": {"pb": 4}, "duration": {"kind": "instant"}}
    engine, actor_id = _engine_with(draw, "RIDER13-DRAW")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    actor = engine.state.actors[actor_id]
    target = engine.state.actors[candidate.target_ids[0]]
    step = 1 if actor.position.x + 10 < engine.grid.width else -1
    target.position = Position(x=actor.position.x + 10 * step, y=actor.position.y)
    before = engine._distance_actor_to_actor(actor, target)
    engine.execute_intent(_intent(candidate))
    assert engine._distance_actor_to_actor(actor, target) < before

    # Court-Hermit Step's Hide (Bible 41_jester.md:96-97 via the row's evidence):
    # the hide block runs from data and stays unhidden without concealment.
    hide = {"effects": [{"type": "hide", "evidence": "Hide as fbyw of olak Rmttvsps if you end Hvhlutd Otewlgdf or iivlhn Tasao Cidfe and favuhokns cbeg the 2024 Hide krrlrkbifipo."}],
            "numbers": {"pb": 4}, "duration": {"kind": "instant"}}
    _, actor, _ = _run_synthetic13(hide, "RIDER13-HIDE", self_target=True)
    assert _condition_held(actor, "condition:typed.hidden") is None


def _types13(node):
    if isinstance(node, dict):
        yield node.get("type")
        for value in node.values():
            yield from _types13(value)
    elif isinstance(node, list):
        for value in node:
            yield from _types13(value)


def test_retyped_rider13_data_rows():
    private = ROOT / "authority/typed_mechanics/reviewed_final.d"
    if not private.exists():
        pytest.skip("the public mirror ships no reviewed_final.d")
    lane9 = json.loads((private / "riders_lane9.json").read_text())["mechanics"]
    jester = lane9["tianxia.talent.jester.dongfang_shuo_s_court_hermit_step"]
    assert [row["type"] for row in jester["effects"]] == ["jester_passage_move", "hide"]
    premise = lane9["tianxia.talent.illusion.the_one_false_premise_beneath_heaven"]
    assert "illusion_two_responses" not in _types13(premise)
    choice = premise["effects"][0]["on_fail"][0]
    assert choice["type"] == "choose_effects" and choice["count"] == 2
    assert [o["label"] for o in choice["options"]] == ["False Opening", "Wrong Angle", "Lost Timing", "Wasted Step"]
    wasted = choice["options"][3]["effects"][0]
    assert wasted["type"] == "speed" and wasted["duration"] == "until_end_of_next_turn"

    bell = json.loads((private / "selfally.json").read_text())["mechanics"]["tianxia.subpath.body.iron_shirt.feature.bell_strike"]
    assert "path_results" not in _types13(bell)
    assert bell["effects"][0]["on_hit"][0]["type"] == "choose_effects"

    palm = json.loads((private / "shi.json").read_text())["mechanics"]["tianxia.tradition.spirit.last_inch_palm.feature.palm_across_emptiness"]
    assert "handspan_draw" not in _types13(palm)
    assert "handspan_protected_save" in _types13(palm)
    assert not any("protected by bodily" in r for r in palm["riders"])

    fan = json.loads((private / "solauto_metal1.json").read_text())["mechanics"]["TAL_METAL_HUNDRED_NEEDLES_FAN"]
    assert "metal_fan" not in _types13(fan)
    assert fan["effects"][0]["type"] == "save" and fan["effects"][0]["ability"] == "dex"
    assert "metal_fan_scrap" in _types13(fan)
    assert not any("actual metal needles" in r for r in fan["riders"])

    one_line = json.loads((private / "spear_auto56.json").read_text())["mechanics"]["TAL_SPEAR_ONE_LINE_CANNOT_BE_CROSSED"]
    assert "attach_spear_weapon" not in _types13(one_line)
    assert one_line["weapon_delivery"] == {"kind": "melee", "family": "spear", "special_attack": False}

    second = json.loads((private / "spear_second_pass.json").read_text())["mechanics"]
    assert "attach_spear_weapon" not in _types13(second["TAL_SPEAR_FLOWERS_IN_THE_STORM"])
    assert second["TAL_SPEAR_FLOWERS_IN_THE_STORM"]["weapon_delivery"] == {"kind": "melee", "family": "spear", "special_attack": False}
    assert "attach_spear_weapon" not in _types13(second["TAL_SPEAR_METEOR_NET_SPEAR_ART"])

    heartbeat = json.loads((private / "speech.json").read_text())["mechanics"]["tianxia.talent.pressure_points.the_point_between_heartbeats"]
    save = heartbeat["effects"][0]
    assert [r.get("type") for r in save["on_success"]] == ["reaction_denied", "speed", "disadvantage", "advantage"]
    assert any(r.get("type") == "pp_heartbeat_opening" and r.get("damage") is True for r in save["on_fail"])


def test_retyped_jester_end_scene_rows():
    # DUETRT-jester: Set the Scene ends after a Punchline (Bible
    # JESTER_BASE_SET_THE_SCENE: "one fulfilled Proposition allows one
    # Punchline; after you deliver a Punchline, Set the Scene ends"). The
    # retired jester_end_scene effect dropped every Foil mark its Jester had
    # placed; the rows now spend the Foil mark of each Proposition the talent
    # answers (its trigger reading's requires_mark) through general spend_mark.
    # Court-Hermit Step's Hide likewise reads as the general hide block, so no
    # reviewed row in either file still names jester_hide_after.
    private = ROOT / "authority/typed_mechanics/reviewed_final.d"
    if not private.exists():
        pytest.skip("the public mirror ships no reviewed_final.d")
    lane9 = json.loads((private / "riders_lane9.json").read_text())["mechanics"]
    menus = json.loads((private / "sys_menus-forms.json").read_text())["mechanics"]
    for records in (lane9, menus):
        assert "jester_end_scene" not in _types13(records)
        assert "jester_hide_after" not in _types13(records)

    def foil_spends(record):
        found = []

        def walk(node):
            if isinstance(node, dict):
                if node.get("type") == "spend_mark" and str(node.get("mark") or "").startswith("Foil:"):
                    found.append(node["mark"])
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(record)
        return found

    expected = {
        "tianxia.talent.jester.reductio_ad_absurdum": ["Foil: Show Your Hand"],
        "tianxia.talent.jester.thrown_slipper_rebuke": ["Foil: Ignore the Fool", "Foil: Show Your Hand"],
        "tianxia.talent.jester.borrowed_gesture": ["Foil: Show Your Hand", "Foil: Ignore the Fool"],
        "tianxia.talent.jester.borrowed_action_honest_consequence": ["Foil: Ignore the Fool", "Foil: Show Your Hand"],
    }
    for mechanic_id, marks in expected.items():
        assert foil_spends(lane9[mechanic_id]) == marks, mechanic_id
    expected_menus = {
        "tianxia.talent.jester.excellent_idea": ["Foil: Show Your Hand"],
        "tianxia.talent.jester.after_you_honored_guest": ["Foil: Come Closer"],
        "tianxia.talent.jester.applaud_the_master": ["Foil: Ignore the Fool"],
        "tianxia.talent.jester.the_audience_chooses_the_hero": ["Foil: Ignore the Fool"],
        "tianxia.talent.jester.absurd_agreement": ["Foil: Show Your Hand"],
    }
    for mechanic_id, marks in expected_menus.items():
        assert foil_spends(menus[mechanic_id]) == marks, mechanic_id

    # The spend ends the scene it names and leaves another Proposition's Foil
    # mark on the same creature standing.
    scene = {"effects": [
        {"type": "mark", "mark": "Foil: Show Your Hand", "applies_to": "target",
         "duration": {"kind": "until_start_of_your_next_turn"}},
        {"type": "mark", "mark": "Foil: Come Closer", "applies_to": "target",
         "duration": {"kind": "until_start_of_your_next_turn"}},
        {"type": "spend_mark", "mark": "Foil: Show Your Hand", "applies_to": "target",
         "evidence": "after you deliver a Punchline, Set the Scene ends"}],
        "numbers": {"pb": 4}, "duration": {"kind": "instant"}}
    _, actor, target = _run_synthetic13(scene, "DUETRT-JESTER-END-SCENE")
    assert not typed_executor.bears_mark(target, actor.entity_id, "Foil: Show Your Hand")
    assert typed_executor.bears_mark(target, actor.entity_id, "Foil: Come Closer")


# ---------------------------------------------------------------- retyped rider rows (RIDERRET5)
# One probe per mechanic whose bespoke rider row became general blocks. The probes read the
# printed row from the generated authority and run its inner general rows through the synthetic
# engine above, so the check fails while the row is still the dead bespoke type.
def _run_printed_row(row: dict, seed: str):
    engine, actor_id = _engine_with({"effects": [row], "numbers": {"pb": 4}, "duration": {"kind": "instant"}}, seed)
    actor = engine.state.actors[actor_id]
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    target = engine.state.actors[candidate.target_ids[0]]
    return engine, actor, target, candidate


def _probe_chain_counter(_mechanic_id):
    # Bible (13_chains.md, Chain Counter): "Successful Save: Pull the target 5 feet or
    # reduce its remaining movement by 5 feet" (rules text of tianxia.talent.chains.chain_counter).
    row = _printed_row("tianxia.talent.chains.chain_counter", type="choose_effects")
    options = {option["label"]: option for option in row["options"]}
    pull = options["Pull it 5 feet toward you"]["effects"][0]
    assert pull["type"] == "forced_movement" and pull["direction"] == "toward" and pull["distance_ft"] == 5
    engine, actor, target, candidate = _run_printed_row(pull, "RET5-CHAIN-PULL")
    actor.position, target.position = Position(x=2, y=6, z=0), Position(x=8, y=6, z=0)
    assert engine.grid.distance_ft(actor.position, target.position) == 30
    engine.execute_intent(_intent(candidate))
    assert (target.position.x, target.position.y) == (7, 6)
    assert engine.grid.distance_ft(actor.position, target.position) == 25
    slow = options["Reduce its remaining movement by 5 feet"]["effects"][0]
    assert slow["type"] == "remaining_movement" and slow["flat"] == -5
    engine, _actor, target, candidate = _run_printed_row(slow, "RET5-CHAIN-SLOW")
    target.movement_remaining_ft = 30
    engine.execute_intent(_intent(candidate))
    assert target.movement_remaining_ft == 25


def _probe_pill_of_restoration(_mechanic_id):
    # Bible (02_alchemy.md:109, Pill of Restoration): "Ends one Disease, Poisoned condition,
    # or 1 level of non-0-CP Exhaustion, and restores 4d8 + key mod HP."
    row = _printed_row("TAL_ALCHEMY_PILL_OF_RESTORATION", type="remove_condition", condition="poisoned")
    assert row["applies_to"] == "self"
    engine, actor_id = _engine_with({"effects": [row], "numbers": {"pb": 4}, "duration": {"kind": "instant"}}, "RET5-PILL")
    actor = engine.state.actors[actor_id]
    # Poison first, then generate the candidate: _apply_condition advances
    # event_sequence, so a candidate fetched before it is stale (GATE2_STALE_INTENT).
    engine._apply_condition(actor, "condition:typed.poisoned", "action:typed.test", actor.entity_id, expires_on=None)
    assert _condition_held(actor, "condition:typed.poisoned") is not None
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    assert _condition_held(actor, "condition:typed.poisoned") is None


def _probe_unmake_the_answer(_mechanic_id):
    # Bible (75_unmaking.md:97, Unmake the Answer): "Unmaking Check—on success, the defense
    # starts Cracked and shatters after absorbing its very first hit; if you succeed by 5 or
    # more, also deal 5d10 Ruin damage to the effect or its creator". The printed failure cost
    # (rules text): "Failure: You take Ruin self-damage equal to 3d10 and gain 1 Black Vein Strain."
    row = _printed_row("TAL_UNMAKING_UNMAKE_THE_ANSWER", type="contest_against")
    assert row["actor_check"] == {"kind": "cultivation", "label": "Unmaking Check"}
    assert row["target_check"]["kind"] == "dc" and row["target_check"]["basis"] == "save_dc"
    fail = row["on_fail"]
    assert [effect["type"] for effect in fail] == ["damage", "gain_resource"]
    assert fail[0]["applies_to"] == "self" and fail[0]["dice"] == {"count": 3, "sides": 10}
    assert fail[0]["damage_types"] == ["ruin"]
    assert fail[1]["resource_id"] == "resource:named.black_vein_strain" and fail[1]["flat"] == 1
    margin = row["success_by"][0]
    assert margin["margin"] == 5
    bonus = margin["effects"][0]
    assert bonus["type"] == "damage" and bonus["dice"] == {"count": 5, "sides": 10}
    assert bonus["damage_types"] == ["ruin"] and bonus["applies_to"] == "target"


RETYPED_RIDER_ROWS = (
    ("tianxia.talent.chains.chain_counter", _probe_chain_counter),
    ("TAL_ALCHEMY_PILL_OF_RESTORATION", _probe_pill_of_restoration),
    ("TAL_UNMAKING_UNMAKE_THE_ANSWER", _probe_unmake_the_answer),
)


@pytest.mark.parametrize("mechanic_id,probe", RETYPED_RIDER_ROWS, ids=[m for m, _ in RETYPED_RIDER_ROWS])
def test_retyped_rider_row(mechanic_id, probe):
    probe(mechanic_id)


def _plant_condition(engine, target, condition_id, source_actor_id):
    """State the synthetic scenario needs (already Buried, already marked) without an event.

    ``engine._apply_condition`` appends a CONDITION_APPLIED event, which moves the
    decision point (``decision_id`` embeds ``event_sequence``) and can short-circuit
    on immunity; the candidate picked for ``execute_intent`` then goes stale or
    lands on a different creature. Direct insertion leaves state version and event
    sequence untouched, so the one picked candidate stays the legal intent, while
    the handlers still read the live condition exactly as in play.
    """
    instance_id = f"test-plant:{condition_id}"
    target.conditions[instance_id] = ConditionInstance(
        instance_id=instance_id, condition_id=condition_id,
        source_definition_id="action:typed.test", source_actor_id=source_actor_id,
        target_id=target.entity_id, applied_sequence=engine.state.event_sequence,
        expires_on="UNTIL_REMOVED", data={})


def _run_typed(typed, seed, *, plant=None):
    """Run one synthetic typed action at the first legal hostile target; return (engine, actor, target)."""
    engine, actor_id = _engine_with(typed, seed)
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    target = engine.state.actors[candidate.target_ids[0]]
    if plant:
        plant(engine, engine.state.actors[actor_id], target)
    engine.execute_intent(_intent(candidate))
    return engine, engine.state.actors[actor_id], target


def _held(actor, condition_id):
    return [c for c in actor.conditions.values() if c.condition_id == condition_id]


def test_retyped_buried_and_restrained_conditions_run_from_data():
    # RIDERRET8: sand_bury rows retyped to condition rows (Burial of the Nameless Army).
    def typed(dc):
        return {"effects": [{"type": "save", "ability": "str", "dc": "technique_save_dc",
                             "on_fail": [
                                 {"type": "condition", "applies_to": "target", "condition": "buried",
                                  "duration": "concentration", "condition_data": {"escape_move": "half_speed"}},
                                 {"type": "condition", "applies_to": "target", "condition": "restrained",
                                  "duration": "concentration"}],
                             "on_success": [
                                 {"type": "condition", "applies_to": "target", "condition": "buried",
                                  "duration": "until_start_of_your_next_turn"}]}],
                "numbers": {"save_dc": dc, "pb": 2}, "duration": {"kind": "instant"}}
    _, _, target = _run_typed(typed(30), "RETYPE-BURY-FAIL")
    buried = _held(target, "condition:typed.buried")
    assert buried and buried[0].data.get("escape_move") == "half_speed"
    assert _held(target, "condition:typed.restrained")
    _, _, target = _run_typed(typed(-100), "RETYPE-BURY-OK")
    assert _held(target, "condition:typed.buried") and not _held(target, "condition:typed.restrained")


def test_retyped_already_buried_gate_adds_restrained_only_when_already_buried():
    # RIDERRET8: Devouring Dune Mouth / Quicksand Gate "if already Buried" retyped to if_condition before the buried row.
    typed = {"effects": [{"type": "save", "ability": "str", "dc": "technique_save_dc",
                          "on_fail": [
                              {"type": "if_condition", "condition": "buried", "effects": [
                                  {"type": "condition", "applies_to": "target", "condition": "restrained",
                                   "duration": "concentration"}]},
                              {"type": "condition", "applies_to": "target", "condition": "buried",
                               "duration": "concentration"}]}],
             "numbers": {"save_dc": 30, "pb": 2}, "duration": {"kind": "instant"}}

    def plant(engine, actor, target):
        _plant_condition(engine, target, "condition:typed.buried", actor.entity_id)
    _, _, target = _run_typed(typed, "RETYPE-ALREADY-BURIED", plant=plant)
    assert _held(target, "condition:typed.restrained")
    _, _, target = _run_typed(typed, "RETYPE-NOT-BURIED")
    assert _held(target, "condition:typed.buried") and not _held(target, "condition:typed.restrained")


def test_retyped_ac_penalty_and_resistance_next_run_from_data():
    # RIDERRET8: sand_abrasion -> ac_bonus -1; retribution_dug_in -> resistance_next.
    # radiance_cure_disease stays NEEDS-SYSTEM: no `diseased` condition exists to remove yet.
    typed = {"effects": [{"type": "ac_bonus", "applies_to": "target", "amount": -1,
                          "duration": "until_end_of_your_next_turn"}],
             "numbers": {"pb": 2}, "duration": {"kind": "instant"}}
    engine, _, target = _run_typed(typed, "RETYPE-AC-PENALTY")
    assert engine._ac_modifier(target) == -1

    typed = {"source": "test:retyped", "effects": [{"type": "resistance_next", "applies_to": "self",
             "damage_types": ["bludgeoning", "piercing", "slashing"], "duration": "until_start_of_next_turn"}],
             "numbers": {"pb": 2}, "duration": {"kind": "instant"}}
    engine = Gate2Engine(ROOT, match_seed="RETYPE-RES-NEXT")
    actor = engine.state.actors[engine.state.current_actor_id]
    action = ActionDefinition(source_definition_id="action:typed.test", display_name="Typed test",
                              owner_id=actor.entity_id, economy=EconomyKind.ACTION, resolution_kind="TYPED",
                              target_kind="SELF", parameters={"typed": typed})
    engine.action_catalog[action.source_definition_id] = action
    actor.action_ids = (*actor.action_ids, action.source_definition_id)
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    assert {m.value for m in actor.modifiers.values() if m.target_field == "damage_resistance_next"} == {
        "BLUDGEONING", "PIERCING", "SLASHING"}


def test_retyped_marked_cover_ignore_and_hit_choice_run_from_data():
    # RIDERRET8: stars_no_half_cover -> if_marked + target_cover_ignored; magma_glob_expression -> menu + choose_effects.
    typed = {"effects": [{"type": "if_marked", "mark": "Stellar Mark", "effects": [
        {"type": "target_cover_ignored", "applies_to": "target", "by_sphere": "tianxia.sphere.stars",
         "duration": "until_start_of_your_next_turn"}]}],
        "numbers": {"pb": 2}, "duration": {"kind": "instant"}}

    def plant(engine, actor, target):
        _plant_condition(engine, target,
                         typed_executor.mark_condition_id("Stellar Mark", actor.entity_id), actor.entity_id)
    _, _, target = _run_typed(typed, "RETYPE-COVER-MARKED", plant=plant)
    held = _held(target, "condition:typed.target_cover_ignored")
    assert held and held[0].data.get("by_sphere") == "tianxia.sphere.stars"
    _, _, target = _run_typed(typed, "RETYPE-COVER-UNMARKED")
    assert not _held(target, "condition:typed.target_cover_ignored")

    typed = {"source": "test:retyped", "effects": [{"type": "save", "ability": "str", "dc": "technique_save_dc",
             "on_fail": [{"type": "choose_effects", "name": "Magma Glob", "result": "was hit", "count": 1,
                          "options": [
                              {"label": "Molten Terrain Patch", "effects": [
                                  {"type": "condition", "applies_to": "target", "condition": "prone"}]},
                              {"label": "Obsidian Terrain Patch", "effects": [
                                  {"type": "condition", "applies_to": "target", "condition": "blinded"}]}]}]}],
             "numbers": {"save_dc": 30, "pb": 2}, "duration": {"kind": "instant"}}
    # No reaction provider answers the choice, so the first option runs (the menu default).
    _, _, target = _run_typed(typed, "RETYPE-CHOOSE")
    assert _held(target, "condition:typed.prone") and not _held(target, "condition:typed.blinded")


def test_an_origin_choice_row_offers_marked_creatures_as_starting_points():
    """An origin_choice row offers creatures bearing the user's mark as starting points, and only those."""
    from combat import action_geometry

    typed = {**PALM, "effects": [*PALM["effects"], {"type": "origin_choice", "mark": "Probe Anchor", "reach_ft": 500}]}
    engine, actor_id = _engine_with(typed, "ORIGIN-CHOICE")
    actor, action = engine.state.actors[actor_id], engine.action_catalog["action:typed.test"]
    bearer = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor_id)
    assert action_geometry.origins(engine, actor, action) == []
    mark_id = sorted(typed_executor.mark_requirement_ids("Probe Anchor", actor_id))[0]
    engine._apply_condition(bearer, mark_id, "action:typed.test", actor_id, expires_on=None)
    record = {"id": bearer.entity_id, "label": bearer.display_name,
              "position": {"x": bearer.position.x, "y": bearer.position.y, "z": bearer.position.z}}
    assert action_geometry.origins(engine, actor, action) == [record]
    # The menu offers the ability from the marked creature, and it runs from there.
    offered = [c for c in engine.legal_candidates()
               if c.source_definition_id == "action:typed.test" and c.metadata.get("effect_origin") == record]
    assert offered
    engine.execute_intent(_intent(next((c for c in offered if bearer.entity_id not in c.target_ids), offered[0])))
    assert any(event.event_type == "SAVE_ROLLED" and event.source_definition_id == "action:typed.test" for event in engine.events)
    # A place nobody offers is refused.
    with action_geometry.activate(engine, actor, "action:typed.test", {"position": {"x": 0, "y": 0, "z": 9}}):
        assert not action_geometry.valid(engine, actor, action)


# ---------------------------------------------------------------- DUETRT-life: Purify augments retyped to end_effect
# Bible (rules_text.json): Mind-Cooling Pulse "Augment - 1 CP: Purify the Pulse may remove one effect causing one of
# the following conditions: Charmed; Frightened; Stunned; Unconscious."; Meridian Unbinding "Augment - 1 CP: Purify
# the Pulse may remove one of the following: Petrified; Restrained; one effect reducing the target's Speed below its
# normal value; one effect preventing the target from standing; one effect preventing the target from using Reactions
# due to bodily restraint."; Deep Root Restoration "Augment - 2 CP: ... you may remove any number of conditions
# affecting the target that Purify the Pulse or your Life talents could remove individually."; Restorative Mend
# "you may also use Purify the Pulse on the same target as part of the same Action" over Purify's base list
# "Blinded; Deafened; Paralyzed; Poisoned". Each probe runs the generated row itself through the real executor.
def _life_end_row(mechanic_id):
    return _printed_row(mechanic_id, type="end_effect")


def _life_plant(engine, foe, source_actor, names):
    for name in names:
        engine._apply_condition(foe, f"condition:typed.{name}", "test:duetrt-life",
                                source_actor.entity_id, expires_on="UNTIL_REMOVED", data={})


def _life_ctx():
    engine = duel([])
    ctx, me, foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    return engine, ctx, me, foe


def test_retyped_life_mind_cooling_ends_one_chosen_condition():
    row = _life_end_row("tianxia.talent.life.mind_cooling_pulse")
    assert row["conditions"] == ["charmed", "frightened", "stunned", "unconscious"]
    assert row["choose_instance"] is True
    engine, ctx, me, foe = _life_ctx()
    _life_plant(engine, foe, me, ("charmed", "frightened"))
    typed_executor.run_effects(ctx, [row])
    held = {c.condition_id for c in foe.conditions.values()}
    # "remove one effect causing one of the following conditions": exactly one of the two ends.
    assert len({"condition:typed.charmed", "condition:typed.frightened"} & held) == 1


def test_retyped_life_meridian_unbinding_ends_petrified_and_reaction_lock():
    row = _life_end_row("tianxia.talent.life.meridian_unbinding")
    assert row["conditions"] == ["petrified", "reaction_denied"] and row["categories"] == ["speed"]
    for name in ("petrified", "reaction_denied"):
        engine, ctx, me, foe = _life_ctx()
        _life_plant(engine, foe, me, (name,))
        typed_executor.run_effects(ctx, [row])
        assert not _held(foe, f"condition:typed.{name}")


def test_retyped_life_deep_root_ends_all_base_conditions_only():
    row = _life_end_row("tianxia.talent.life.deep_root_restoration")
    assert row["conditions"] == ["blinded", "deafened", "paralyzed", "poisoned"] and row["count"] == "all"
    engine, ctx, me, foe = _life_ctx()
    _life_plant(engine, foe, me, ("blinded", "poisoned", "charmed"))
    typed_executor.run_effects(ctx, [row])
    assert not _held(foe, "condition:typed.blinded") and not _held(foe, "condition:typed.poisoned")
    # Charmed is removable only through the owned Mind-Cooling talent; Deep Root's row does not include it (GM rider).
    assert _held(foe, "condition:typed.charmed")


def test_retyped_life_restorative_mend_purifies_one_condition():
    row = _life_end_row("tianxia.talent.life.restorative_mend")
    assert row["conditions"] == ["blinded", "deafened", "paralyzed", "poisoned"]
    assert row["choose_instance"] is True
    engine, ctx, me, foe = _life_ctx()
    _life_plant(engine, foe, me, ("paralyzed", "deafened"))
    typed_executor.run_effects(ctx, [row])
    held = {c.condition_id for c in foe.conditions.values()}
    # Restorative Mend also uses Purify the Pulse once: one condition ends, the other remains.
    assert len({"condition:typed.paralyzed", "condition:typed.deafened"} & held) == 1


# ---------------------------------------------------------------- SDMERGE36 folded probes
# Folded from test_a2r_body_as_center.py, test_ash_mercy_runtime_inputs.py and
# test_ash_movement_accumulation.py (SDMERGE36 test cut). Probe bodies keep the
# source assertions; the source files' unused helpers and imports are dropped.


def _owner_bundle_sd36(talents, *, insight=True, cl=11):
    from tests.worker2_support import OWNER

    document = sheet(talents, cl=cl)
    # Each centered talent prints "Cost: N CP or Stamina", so the
    # character keeps a Stamina Path pool beside its Qi pool: the
    # compiler then publishes the Stamina way to pay beside the
    # Cultivation Points way, and Body as Center centers both.
    document['ability_scores_and_statistics']['primary_resource']['definitions'] = [
        {'name': 'Stamina', 'max': 30}]
    if insight:
        document['spheres_and_talents']['cultivation_insight_record_ids'] = ['insight.body-as-center']
    return compile_character(document, actor_id=OWNER, reaction_plan={'ask': True})


def _probe_body_as_center_without_insight(tmp_path):
    # A fighter without the Body as Center Insight gets no centered variants.
    bundle = _owner_bundle_sd36(['TAL_GRAVITY_CRUSHING_FIELD', 'TAL_GRAVITY_GRAVITY_WELL',
                                 'TAL_GRAVITY_FLIGHT_SUPPRESSION',
                                 'tianxia.talent.gravity.gravitic_pull'], insight=False)
    assert not [a for a in bundle['action_catalog']
                if 'centered on you' in a['display_name']]


def _probe_foundation_generation_data_packaged(tmp_path):
    data = json.loads((ROOT / 'combat/rules/feature_blocks.d/foundations3.json').read_text())
    assert data['features']['foundation.red_lotus_ash_returning_v0_2B.generate_funeral_ash']['block'] == 'generate'


def _probe_foundation_generation_registration_kept(tmp_path):
    from tests.foundation_table_support import owner_bundle

    for kind in ['ash', 'mirror', 'lotus', 'bitter', 'spirit']:
        bundle = owner_bundle(kind, initial=0)
        assert any(row.get('block') == 'generate' and 'foundations3_' + kind in row.get('on', [])
                   for row in bundle['typed_passives'])


def _sd36_turn(table, match_id, commit, actor_id):
    for _ in range(30):
        if table.state(match_id)["menu"]["actor_id"] == actor_id:
            return
        commit(table.state(match_id)["menu"]["end_turn"])
    raise AssertionError("actor turn unavailable")


def _sd36_move(table, match_id, commit, x, y):
    move = next(row for row in table.state(match_id)["menu"]["moves"]
                if row["destination"] == {"x": x, "y": y})
    commit(move["candidate_id"])


def _probe_ash_movement_accumulates_across_moves(tmp_path):
    from combat.gate5_service import CombatService
    from tests.placement_support import square_candidate
    from tests.r1i_service_support import fixture, OWNER, FOE, SECOND
    from tests.h1_support import ROOT

    combat, table, match_id, _send, commit = fixture(
        tmp_path, ["ASH_BASE_ASHFALL"],
        positions={OWNER: {"x": 2, "y": 6}, FOE: {"x": 4, "y": 4}, SECOND: {"x": 17, "y": 12}},
        seed="ASH-SPLIT-MOVEMENT-REGRESSION",
    )
    commit(square_candidate(table, match_id, "Ashfall", (4, 6)))
    _sd36_turn(table, match_id, commit, FOE)

    for y in (5, 6, 7):
        _sd36_move(table, match_id, commit, 4, y)

    engine = combat._load_session(match_id).engine
    triggers = [event for event in engine.events
                if event.event_type == "PASSIVE_TRIGGERED"
                and event.payload.get("moment") == "move_through"
                and FOE in event.target_ids]
    assert triggers, "three committed 5-foot moves through Ash Terrain exceed its 10-foot threshold"

    fresh = CombatService(ROOT, tmp_path)._load_session(match_id)
    assert fresh.engine.state.model_dump(mode="json") == engine.state.model_dump(mode="json")
    assert fresh.verify()["status"] == "PASS"
    assert fresh.mechanical.replay()["status"] == "PASS"


SDMERGE36_ROWS = (
    ("body as center off without insight", _probe_body_as_center_without_insight),
    ("foundation generation data packaged", _probe_foundation_generation_data_packaged),
    ("foundation generation registration kept", _probe_foundation_generation_registration_kept),
    ("ash movement accumulates across moves", _probe_ash_movement_accumulates_across_moves),
)


@pytest.mark.parametrize("field,probe", SDMERGE36_ROWS, ids=[field for field, _ in SDMERGE36_ROWS])
def test_sdmerge36_folded_probes(field, probe, tmp_path):
    probe(tmp_path)


# ---------------------------------------------------------------- SDMERGE44 folded probes
# Folded from test_foundation_hp_tier.py, test_hunt12_sword.py,
# test_hunt15_sight.py, test_hunt15_soul_gaze_geometry.py and
# test_hunt26_exploit.py (SDMERGE44 test cut). Probe bodies keep the source
# assertions; unused source helpers are dropped. Every probe takes
# (tmp_path, monkeypatch, request) plus its row parameters.
# SDMERGE44F1 restored test_greater_invisibility_targets.py,
# test_h212_mantle_fix1.py, test_hunt10_spend.py, test_hunt13_hymn.py and
# test_hunt18_neutral_target.py as standalone files: their folded rows were
# red on the tip (BRANCH-ONLY) from state carried by this shared module, so
# the table form cannot express them equivalently here.

from functools import partial as _sd44_partial
from itertools import product as _sd44_product


def _sd44_probe_foundation_hp_tier(tmp_path, monkeypatch, request):
    # A Refined feature that raises its Foundation's Hit Point increase.
    request.getfixturevalue("synthetic_foundations")
    from tests.worker2_support import OWNER, fixture, reload

    foundation = 'ancient_desolate_sacred_body_v0_2C'
    golden = 'foundation.' + foundation + '.refined_golden_blood_root'
    frame = 'foundation.' + foundation + '.saint_body_frame'
    doc = sheet([frame, golden], foundation={'foundation_id': foundation, 'stage': 'Refined'})
    _, _, mid = fixture(tmp_path, [], owner_bundle=compile_character(doc, actor_id=OWNER), seed='HP-TIER-LEGACY')
    assert reload(tmp_path, mid).state.actors[OWNER].maximum_hp == 60


def _sd44_probe_sword_saint(tmp_path, monkeypatch, request, auto, option):
    from tests.hunt12_support import ME, FOE, STAMINA, candidate, fight, hit_dice, reload, send

    sword = "tianxia.subpath.body.kensei.feature.sword_saint_incarnation"
    combat, table, mid = fight(tmp_path, [sword, "TAL_IRON_FIST_IRON_FIST_TRAINING"], dc=18)
    # riders/c7 (merge de0c0817) asks for the reach result after a failed save,
    # not at activation; one state/zone plug-in replaces the old typed options.
    chosen = candidate(combat, mid, lambda c: c.display_name == "Sword Saint Incarnation")
    before = combat._load_session(mid).engine.state.actors[ME]
    hp, stamina = before.current_hp, before.resources[STAMINA]
    if auto:
        combat.set_controller_mode(mid, actor_id=ME, controller_mode="LOCAL_AUTO")
    result = send(combat, table, mid, chosen, auto=auto)
    assert result["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    assert engine.state.actors[ME].current_hp == hp
    assert engine.state.actors[ME].resources[STAMINA] == stamina - 7
    assert any(c.condition_id == "condition:typed.state.sword_saint_incarnation"
               for c in engine.state.actors[ME].conditions.values())
    assert not any(e.event_type == "DAMAGE_COMMITTED" and ME in e.target_ids for e in engine.events)
    hit_dice(monkeypatch)
    chosen = candidate(combat, mid, lambda c: ".natural.iron_fist" in c.source_definition_id and "#" not in c.source_definition_id and tuple(c.target_ids) == (FOE,))
    assert send(combat, table, mid, chosen, auto=auto)["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    bonus = [e for e in engine.events if e.event_type == "DAMAGE_ROLLED" and e.payload.get("expression") == "3d8+0"]
    assert len(bonus) == 1 and bonus[0].target_ids == (FOE,)

    # The owner chooses separately when the enemy starts its turn in reach.
    # Keep both old option cases, now at the printed failed-save checkpoint.
    combat.set_controller_mode(mid, actor_id=ME, controller_mode="MANUAL")
    hit_dice(monkeypatch, save_roll=1)
    chosen = candidate(combat, mid, lambda c: c.kind.value == "END_TURN")
    before = combat._load_session(mid).engine.state.model_dump(mode="json")
    result = send(combat, table, mid, chosen)
    assert result["status"] == "REACTION_REQUIRED"
    prompt = result["reaction"]
    assert prompt["context"]["reaction_source_id"] == "choice:needle.path_results.sword_saint"
    assert prompt["context"]["reactor_id"] == ME
    assert "Sword Saint Incarnation" in prompt["moment"] and "failed its save" in prompt["moment"]
    assert {o["id"] for o in prompt["choice"]["options"]} == {"No Reactions", "Speed -10"}
    assert combat._load_session(mid).engine.state.model_dump(mode="json") == before
    assert send(combat, table, mid, chosen)["reaction"] == prompt
    selected = "No Reactions" if option == "Deny Reactions" else "Speed -10"
    answer = {**prompt["context"], "selection": "USE", "option_ids": [selected]}
    assert send(combat, table, mid, chosen, [answer])["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    foe = engine.state.actors[FOE]
    assert engine.state.current_actor_id == FOE
    assert engine.state.actors[ME].resources[STAMINA] == stamina - 7
    reach_damage = [e for e in engine.events if e.event_type == "DAMAGE_ROLLED"
                    and e.payload.get("expression") == "3d8+0" and e.target_ids == (FOE,)]
    assert len(reach_damage) == 2  # one hit rider, one independent failed reach save
    if option == "Deny Reactions":
        rows = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.reaction_denied"]
        assert not any(m.target_field == "speed_ft" and m.value == -10 for m in foe.modifiers.values())
    else:
        rows = [m for m in foe.modifiers.values() if m.target_field == "speed_ft" and m.value == -10]
        assert not any(c.condition_id == "condition:typed.reaction_denied" for c in foe.conditions.values())
    assert len(rows) == 1
    if option == "Deny Reactions":
        assert rows[0].expires_on == f"START_OF_TURN_AT:{FOE}:{foe.turns_started + 1}"
        stored_id = rows[0].instance_id
    else:
        # A Speed reduction is filed under the creature that applied it: the
        # Sword Saint, whose reach ran the save, not the enemy whose turn it is.
        # "Until the start of its next turn" is the enemy's turn, so the row
        # names that turn exactly instead of the native source-turn expiry.
        assert rows[0].source_actor_id == ME
        assert rows[0].expires_on == f"START_OF_TURN_AT:{FOE}:{foe.turns_started + 1}"
        stored_id = rows[0].modifier_id
    from tests.test_lock2_persistence import act

    assert act(table, mid, "end")["status"] == "COMMITTED"
    foe = reload(tmp_path, mid).state.actors[FOE]
    assert stored_id in {**foe.conditions, **foe.modifiers}
    # Passing the next save avoids a second failed-save choice and must remove
    # the previous result, replacing it only with the printed 5-foot slowdown.
    monkeypatch.undo()  # restore the saving-roll helper before scripting success
    hit_dice(monkeypatch, save_roll=20)
    assert act(table, mid, "end")["status"] == "COMMITTED"
    foe = reload(tmp_path, mid).state.actors[FOE]
    assert stored_id not in {**foe.conditions, **foe.modifiers}
    assert not any(c.condition_id == "condition:typed.reaction_denied" for c in foe.conditions.values())
    assert [m.value for m in foe.modifiers.values() if m.target_field == "speed_ft"] == [-5]


def _sd44_probe_sight_unseen(tmp_path, monkeypatch, request, ai, legacy):
    from combat import senses
    from tests.hunt15_support import LEFT, RIGHT, act, action_sender, fight, reload, turn

    response = "TAL_FLOWING_RIVER_FLOWING_RESPONSE"
    combat, table, mid = fight(tmp_path, [response], legacy_reactions=legacy, effects=[
        {"type": "condition", "condition": "invisible", "applies_to": "self", "expires_on": "UNTIL_REMOVED"}])
    turn(table, mid, RIGHT)
    assert act(table, mid, "Test setup")["status"] == "COMMITTED"
    act(table, mid, "end")
    act(table, mid, "end")
    engine = reload(combat, mid)
    assert engine.state.current_actor_id == RIGHT
    assert any(c.condition_id == "condition:typed.invisible" for c in engine.state.actors[RIGHT].conditions.values())
    assert not senses.sees_hidden(engine, engine.state.actors[LEFT], engine.state.actors[RIGHT])
    row = next(r for r in engine.typed_reaction_rows[LEFT] if r["feature_id"] == response)
    assert row.get("requires_sight") is (None if legacy else True)
    result = action_sender(combat, table, mid, ".weapon.bi_shou", ai=ai)([])
    assert result["status"] == "COMMITTED"
    engine = reload(combat, mid)
    assert any(e.event_type == "ATTACK_ROLLED" and e.actor_id == RIGHT for e in engine.events)
    assert not any(e.event_type == "REACTION_WINDOW_OPENED" and e.source_definition_id == response for e in engine.events)


def _sd44_probe_sight_visible(tmp_path, monkeypatch, request):
    from tests.hunt15_support import RIGHT, act, fight, turn

    response = "TAL_FLOWING_RIVER_FLOWING_RESPONSE"
    combat, table, mid = fight(tmp_path, [response])
    turn(table, mid, RIGHT)
    result = act(table, mid, ".weapon.bi_shou")
    assert result["status"] == "REACTION_REQUIRED"
    assert result["reaction"]["reaction"] == "Flowing Response"


def _sd44_sg_move(table, mid, destination):
    state = table.state(mid)
    menu = state["menu"]
    choice = next(c for c in menu["moves"] if c["destination"] == destination)
    assert table.act(mid, choice["candidate_id"], menu["decision_id"],
                     menu["state_version"], state["last_sequence"], [])["status"] == "COMMITTED"


def _sd44_sg_mark_and_return(combat, table, mid, marker, ai):
    from combat.typed_executor import bears_mark
    from tests.hunt15_support import ALLY, LEFT, act, action_sender, reload, turn

    turn(table, mid, marker)
    assert action_sender(combat, table, mid, "Test setup", ai=ai,
                         target_id=ALLY)([])["status"] == "COMMITTED"
    if ai:
        combat.set_controller_mode(mid, actor_id=marker, controller_mode="MANUAL")
    assert act(table, mid, "end")["status"] == "COMMITTED"
    turn(table, mid, LEFT)
    engine = reload(combat, mid)
    assert bears_mark(engine.state.actors[ALLY], marker, "Resonance")


def _sd44_sg_offered(table, mid):
    from tests.hunt15_support import ALLY

    return any(ALLY in o.get("target_ids", [])
               for g in table.state(mid)["menu"]["actions"]
               if g["label"] == "Soul Gaze" for o in g["options"])


def _sd44_sg_diagnose(combat, table, mid, ai):
    from tests.hunt15_support import ALLY, LEFT, action_sender, reload

    before = reload(combat, mid).state.actors[LEFT].resources["resource:core.resonance"]
    assert action_sender(combat, table, mid, "Soul Gaze", ai=ai,
                         target_id=ALLY)([])["status"] == "COMMITTED"
    engine = reload(combat, mid)
    assert engine.state.actors[LEFT].resources["resource:core.resonance"] == before - 1
    from combat.typed_executor import bears_mark
    assert bears_mark(engine.state.actors[ALLY], LEFT, "Resonance")
    assert any("Soul Gaze on Guarding Friend:" in r["summary"] and ALLY not in r["summary"]
               for r in table.events(mid, 0)["events"])


def _sd44_probe_soul_gaze_pillar(tmp_path, monkeypatch, request, marker):
    # The AI case needs Soul Gaze's automation, which STRIPALL moved to reference/.
    from combat.typed_executor import bears_mark
    from tests.hunt15_support import ALLY, LEFT, RIGHT, fight, reload

    soul_gaze = "tianxia.path.spirit_awakening.feature.soul_gaze"
    mark = [{"type": "mark", "mark": "Resonance", "applies_to": "target",
             "duration": {"kind": "until_removed"}}]
    ai = False
    combat, table, mid = fight(tmp_path, [soul_gaze], primary="Resonance", ally=[],
        effects=mark, target="ALLY_OR_SELF" if marker == LEFT else "HOSTILE_ENTITY",
        positions={LEFT: {"x": 8, "y": 5}, ALLY: {"x": 11, "y": 5},
                   RIGHT: {"x": 11, "y": 4}})
    _sd44_sg_mark_and_return(combat, table, mid, marker, ai)
    engine = reload(combat, mid)
    assert engine._line_of_sight_actor_to_actor(engine.state.actors[LEFT], engine.state.actors[ALLY])
    _sd44_sg_move(table, mid, {"x": 8, "y": 6})
    engine = reload(combat, mid)
    observer, target = engine.state.actors[LEFT], engine.state.actors[ALLY]
    assert observer.position.model_dump(mode="json") == {"x": 8, "y": 6}
    assert engine._distance_actor_to_actor(observer, target) < 60
    assert not engine._line_of_sight_actor_to_actor(observer, target)
    assert bears_mark(target, marker, "Resonance")
    assert _sd44_sg_offered(table, mid) == (marker == LEFT), \
        "Soul Gaze must allow only the caster's mark through ordinary blocked sight"
    if marker == LEFT:
        _sd44_sg_diagnose(combat, table, mid, ai)


def _sd44_probe_soul_gaze_range(tmp_path, monkeypatch, request, distance_ft):
    # The AI case needs Soul Gaze's automation, which STRIPALL moved to reference/.
    from tests.hunt15_support import ALLY, LEFT, RIGHT, fight, reload

    soul_gaze = "tianxia.path.spirit_awakening.feature.soul_gaze"
    mark = [{"type": "mark", "mark": "Resonance", "applies_to": "target",
             "duration": {"kind": "until_removed"}}]
    ai = False
    combat, table, mid = fight(tmp_path, [soul_gaze], primary="Resonance", ally=[],
        effects=mark, target="ALLY_OR_SELF",
        positions={LEFT: {"x": 1, "y": 1}, ALLY: {"x": 13, "y": 1},
                   RIGHT: {"x": 17, "y": 12}})
    _sd44_sg_mark_and_return(combat, table, mid, LEFT, ai)
    if distance_ft == 65:
        _sd44_sg_move(table, mid, {"x": 0, "y": 1})
    engine = reload(combat, mid)
    observer, target = engine.state.actors[LEFT], engine.state.actors[ALLY]
    assert engine._distance_actor_to_actor(observer, target) == distance_ft
    assert engine._line_of_sight_actor_to_actor(observer, target)
    from combat.typed_executor import bears_mark
    assert bears_mark(target, LEFT, "Resonance")
    assert _sd44_sg_offered(table, mid) == (distance_ft == 60)
    if distance_ft == 60:
        _sd44_sg_diagnose(combat, table, mid, ai)


def _sd44_probe_exploit_unanalyzed(tmp_path, monkeypatch, request, auto):
    from tests.hunt26_support import (EXPLOIT, FOE, ME, attack_candidate, fight, reload, submit)

    combat, table, mid = fight(tmp_path, [EXPLOIT], auto=auto)
    assert submit(combat, table, mid, attack_candidate(table, mid, FOE), auto=auto)["status"] == "COMMITTED"
    engine = reload(combat, mid)
    assert not engine.state.actors[ME].turn_flags.get("exploit_weakness_used")
    assert not any(e.payload.get("trigger") == "Exploit Weakness declared" for e in engine.events)


SDMERGE44_ROWS = (
    ("foundation hp tier legacy sheet", _sd44_probe_foundation_hp_tier),
    *(
        (
            f"sword saint auto={auto} option={option}",
            _sd44_partial(_sd44_probe_sword_saint, auto=auto, option=option),
        )
        for auto, option in _sd44_product([False, True], ["Deny Reactions", "Reduce Speed"])
    ),
    *(
        (
            f"sight unseen attacker ai={ai} legacy={legacy}",
            _sd44_partial(_sd44_probe_sight_unseen, ai=ai, legacy=legacy),
        )
        for ai, legacy in _sd44_product([False, True], [False, True])
    ),
    ("sight visible attacker offers response", _sd44_probe_sight_visible),
    *(
        (
            f"soul gaze pillar mark exception marker={marker}",
            _sd44_partial(_sd44_probe_soul_gaze_pillar, marker=marker),
        )
        for marker in [_sd44_LEFT, _sd44_RIGHT]
    ),
    *(
        (
            f"soul gaze own mark range {distance_ft}ft",
            _sd44_partial(_sd44_probe_soul_gaze_range, distance_ft=distance_ft),
        )
        for distance_ft in [60, 65]
    ),
    *(
        (
            f"exploit unanalyzed attack auto={auto}",
            _sd44_partial(_sd44_probe_exploit_unanalyzed, auto=auto),
        )
        for auto in [False, True]
    ),
)


@pytest.mark.parametrize("field,probe", SDMERGE44_ROWS, ids=[field for field, _ in SDMERGE44_ROWS])
def test_sdmerge44_folded_probes(field, probe, tmp_path, monkeypatch, request):
    probe(tmp_path, monkeypatch, request)
