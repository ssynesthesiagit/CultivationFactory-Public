"""Typed abilities run through the Gate 2 engine from data alone (owner 2026-09-24: combat is modular)."""

import json
import re
import zipfile
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_seats.runner import SeatRunner
from combat import gate2_engine, gate3_storage, senses, target_knowledge, typed_executor, typed_reactions
from combat import mark_limits as stacking_marks
from combat.canonical import canonical_sha256
from combat.diagnostics import CombatGate1Error
from combat.typed_executor import slug
from combat.factory_compiler import compile_character
from combat import save_adjustments as repeat_saves  # folded from combat/ext/repeat_saves.py on main (ENGINLIVE15)
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN, LEE
from combat.gate2_runtime_models import ActionDefinition, ActionIntent, ActorState, ConditionInstance, EconomyKind, Position, ReactionDecision
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate5_service import CombatService, CombatServiceError
from combat.history_feed import format_history_feed
from combat.roll_modifiers import ROLL_RECORD, roll_modifiers
from combat.tabletop import TabletopError, dice_rows
from combat.tabletop_service import TabletopService

from tests import athletics_sweep_support as sweep
from tests import hunt36_support as H
from tests import r1i_service_support as R
from tests.auto_worker1_support import LEFT, act, fight, reload
from tests.h1_support import ALLY, FOE, ME, duel, script, sheet
from tests.hunt12_support import FOE as _FIX12_FOE, ME as _FIX12_ME, candidate as _hunt12_candidate, hit_dice, send
from tests.hunt15_support import LEFT as _sd44_LEFT, RIGHT as _sd44_RIGHT
from tests.rw172_foundation_fixture import synthetic_foundations  # noqa: F401
from tests.test_carry import KIT
from tests.test_hidden_targeting import act as _lock2_act  # identical local copy; test_lock2_persistence imports the STRIPALL-moved test_lock_choices at its top
from tests.test_unarmed_strike_options import fight as _unarmed_fight
from tests.test_zones import SHEET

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


def test_healing_flat_by_cl_picks_the_cl_band_and_not_at_zero_skips_zero_hp():
    """BYCL1 (DUETKIND1): a printed "at <Realm> it becomes ..." flat heal, and no regain from 0 Hit Points."""
    mend = {"effects": [{"type": "healing", "applies_to": "self", "flat_by_cl": [[1, 20, 3]]}],
            "numbers": {"cl": 5, "pb": 2}, "duration": {"kind": "instant"}}
    engine, actor_id = _engine_with(mend, "DUETKIND1-HEAL")
    action = engine.action_catalog["action:typed.test"]
    engine.action_catalog["action:typed.test"] = action.model_copy(update={"target_kind": "SELF", "range_ft": None})
    actor = engine.state.actors[actor_id]
    actor.current_hp = actor.maximum_hp - 10
    before = actor.current_hp
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    assert actor.current_hp == before + 3

    # The same row with not_at_zero on a subject at 0 Hit Points gains nothing.
    engine, actor_id = _engine_with(mend, "DUETKIND1-ZERO")
    action = engine.action_catalog["action:typed.test"]
    actor = engine.state.actors[actor_id]
    foe = next(a for a in engine.state.actors.values() if a.entity_id != actor_id)
    foe.current_hp = 0
    ctx = typed_executor.Context(engine, actor, action, None, {"numbers": {"cl": 5, "pb": 2}}, [foe], target=foe)
    typed_executor.block_healing(ctx, {"type": "healing", "applies_to": "target",
                                       "flat_by_cl": [[1, 20, 3]], "not_at_zero": True})
    assert foe.current_hp == 0


def test_if_target_state_in_my_zone_runs_only_inside_the_actors_zone():
    """INZONE1 (DUETKIND1): "a creature inside your <zone>" gates the nested rows."""
    from combat.gate2_runtime_models import ZoneState

    veiled = {"effects": [{"type": "if_target_state", "in_my_zone": True,
                           "effects": [{"type": "damage", "flat": 5, "damage_types": ["force"], "applies_to": "target"}]}],
              "numbers": {"pb": 2, "cl": 5}, "duration": {"kind": "instant"}}
    for inside in (True, False):
        engine, actor_id = _engine_with(veiled, f"DUETKIND1-ZONE-{inside}")
        # Place the zone before generating the executed candidate, and move
        # nothing afterwards: execute_intent revalidates the candidate in the
        # current state, so a target moved after generation goes stale.
        probe = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
        probed_target = engine.state.actors[probe.target_ids[0]]
        if inside:
            center, radius = probed_target.position, 2
        else:
            # Another creature's cell: the target stands elsewhere, so it is
            # outside however close the two combatants start.
            center, radius = engine.state.actors[actor_id].position, 0
        engine.state.zones["zone:test:duetkind"] = ZoneState(
            zone_id="zone:test:duetkind", source_definition_id="action:typed.test", owner_id=actor_id,
            center=center, radius_cells=radius, affected_cells=engine.grid.cells_in_radius(center, radius),
            concentration_link=False, created_round=engine.state.round_number,
            trigger_profile={"shape": "sphere", "size_ft": 10})
        candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
        target = engine.state.actors[candidate.target_ids[0]]
        before = target.current_hp + target.temporary_hp
        engine.execute_intent(_intent(candidate))
        if inside:
            assert target.current_hp + target.temporary_hp == before - 5
        else:
            assert target.current_hp + target.temporary_hp == before


def test_stored_healing_stores_a_roll_and_releases_only_what_is_missing():
    """Fount of Life (POOLHEAL1): a healing row naming into_resource stores its roll in the named pool
    instead of healing anybody; a from_resource row releases no more than the creature is missing
    and spends only that from the pool."""
    from combat.factory_compiler import _named_amount
    from tests.h1_support import script

    pool = "resource:named.stored_healing"
    engine, actor_id = _engine_with(
        {"effects": [{"type": "healing", "applies_to": "self"}], "numbers": {"pb": 2, "cl": 3},
         "duration": {"kind": "instant"}}, "POOLHEAL-STORE")
    actor = engine.state.actors[actor_id]
    actor.resources[pool] = 0
    actor.resource_maximums[pool] = 30
    ally = next(a for a in engine.state.actors.values() if a.entity_id != actor_id)
    ally.team_id = actor.team_id
    ally.modifiers.clear()
    ally.conditions.clear()
    ally.maximum_hp = max(ally.maximum_hp, 20)
    action = engine.action_catalog["action:typed.test"]
    typed = {"numbers": {"pb": 2, "cl": 3}}
    hp_before = {a.entity_id: a.current_hp for a in engine.state.actors.values()}

    # Store: a scripted 8 on the healing die plus the row's flat 4 lands 12 in the pool, healing nobody.
    script(engine, [8])
    store_ctx = typed_executor.Context(engine, actor, action, None, typed, [actor], actor)
    typed_executor.block_healing(store_ctx, {"type": "healing", "dice": {"count": 1, "sides": 8}, "flat": 4,
                                             "into_resource": pool})
    assert actor.resources[pool] == 12
    assert {a.entity_id: a.current_hp for a in engine.state.actors.values()} == hp_before

    # Release into an ally missing 7 HP: the ally is healed 7 and the pool drops by 7 only.
    ally.current_hp = ally.maximum_hp - 7
    release_ctx = typed_executor.Context(engine, actor, action, None, typed, [ally], ally)
    typed_executor.block_healing(release_ctx, {"type": "healing", "from_resource": pool, "applies_to": "target"})
    assert ally.current_hp == ally.maximum_hp
    assert actor.resources[pool] == 5

    # Release into a creature at full HP spends nothing.
    typed_executor.block_healing(release_ctx, {"type": "healing", "from_resource": pool, "applies_to": "target"})
    assert ally.current_hp == ally.maximum_hp
    assert actor.resources[pool] == 5

    # The pool maximum form the desk types for Fount of Life: 10 times Cultivation Level.
    assert _named_amount("10xcl", {"cl": 3}, 99) == 30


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
           "tianxia.path.body_refining.feature.unarmored_defense", "tianxia.talent.sabers.guard_cutting_parry_parry_reaction_when_hit_in_melee_0_cp", "tianxia.talent.lightning.conductive_strike_0_cp_1_turn_on_weapon_or_unarmed_hit"]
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
    from combat import relations
    from combat import path_numbers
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
    monkeypatch.setattr(relations, 'judged', damage)
    monkeypatch.setattr(path_numbers, 'consume_unarmed_damage', resolved)
    script(engine, [15] * 100)
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == 'action:typed.test')
    engine.execute_intent(_intent(candidate))
    # attack_resolved is the hit's consequence and follows all hit-text packets (on-hit ruling 10-28; hit_settlement).
    assert seen == [('damage', True, True), ('damage', False, True), ('resolved', False, True)] * 2
    ctx = typed_executor.Context(engine, engine.state.actors[actor_id],
                                 engine.action_catalog['action:typed.test'], None, cut, [target], target)
    assert ctx.attack_mode_consumption_pending is False
    assert ctx.on_hit_context(target).attack_mode_consumption_pending is False


def test_shared_next_attack_grant_is_spent_for_every_recipient_by_the_first_attack():
    # SHAREDNEXT1 (Bible 78_warleader.md:52, "the first foe attacking an ally instead of you
    # has Disadvantage"): one shout's grant is one application shared by every recipient, so
    # the first real attack roll against any of them spends it for all of them. A shout nobody
    # attacks still ends at the start of the shouter's next turn. The row below is the desk's
    # Call Attention shape delivered to the shouter's allies.
    from tests.h1_support import ALLY, attack

    def shout(engine):
        me = engine.state.actors[ME]
        ally = engine.state.actors[ALLY]
        ally.position = Position(x=5, y=6)
        action = next(a for a in engine.action_catalog.values() if a.owner_id == ME)
        typed = {"effects": [], "riders": [], "duration": {"kind": "instant"},
                 "numbers": {"pb": 4, "cl": 10, "save_dc": 16, "attack_bonus": 5}}
        ctx = typed_executor.Context(engine, me, action, None, typed, [me, ally], None, {})
        typed_executor.run_effects(ctx, [{
            "type": "disadvantage", "roll_target": {"kind": "incoming_attack"},
            "shared_next_attack": True, "applies_to": "allies",
            "expires_on": "START_OF_SOURCE_NEXT_TURN"}])
        return me, ally

    def grants(actor):
        return [m for m in actor.modifiers.values() if m.target_field == "incoming_attack_mode"]

    engine = duel([], ally_mids=[], seed="SHAREDNEXT1")
    me, ally = shout(engine)
    foe = engine.state.actors[FOE]
    held = grants(me) + grants(ally)
    assert len(grants(me)) == len(grants(ally)) == 1
    assert all(m.applies_to == "NEXT_ATTACK" and m.value == "DISADVANTAGE" for m in held)
    assert len({m.application_id for m in held}) == 1 and held[0].application_id
    assert str(engine._attack_mode(foe, ally)) == "DISADVANTAGE"
    assert str(engine._attack_mode(foe, me)) == "DISADVANTAGE"

    mark = len(engine.events)
    attack(engine, FOE, ALLY)
    rolled = [e for e in engine.events[mark:] if e.event_type == "ATTACK_ROLLED"]
    assert rolled and rolled[0].payload.get("mode") == "DISADVANTAGE"
    assert grants(me) == [] and grants(ally) == []

    mark = len(engine.events)
    attack(engine, FOE, ME)
    attack(engine, FOE, ALLY)
    rolled = [e for e in engine.events[mark:] if e.event_type == "ATTACK_ROLLED"]
    assert rolled and all(e.payload.get("mode") == "NORMAL" for e in rolled)

    engine = duel([], ally_mids=[], seed="SHAREDNEXT1-EXPIRY")
    me, ally = shout(engine)
    assert grants(me) and grants(ally)
    engine._expire_for_checkpoint("START_OF_TURN", ME)
    assert grants(me) == [] and grants(ally) == []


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


def test_movement_distance_and_creature_count_read_amount_formulas():
    # F2 (FORMSPEC1214): a movement distance and a target count are amounts, read by the one
    # typed_amounts evaluator damage uses, so a spend-scaled row moves 10 ft per unit spent.
    from combat.target_selection import target_count

    typed = {"effects": [{"type": "spend_pool_scaled", "resource_id": "resource:core.qi", "counted_cost": 3,
                          "maximum": 3, "effects": [{"type": "movement", "distance_ft": "pool_spent*10"}]}],
             "numbers": {"pb": 2}, "duration": {"kind": "instant"}}
    engine, actor_id = _engine_with(typed, "F2-AMOUNT-FORMULAS")
    actor = engine.state.actors[actor_id]
    action = engine.action_catalog["action:typed.test"]
    ctx = typed_executor.Context(engine, actor, action, None, typed, [], None)
    before = actor.movement_remaining_ft
    typed_executor.run_effects(ctx, typed["effects"])
    assert actor.movement_remaining_ft == before + 30
    granted = [e for e in engine.events if e.event_type == "MOVEMENT_GRANTED"]
    assert granted[-1].payload["distance_ft"] == 30
    speed = engine._effective_speed(actor)
    assert typed_executor.movement_distance_ft(engine, actor, "speed+5") == speed + 5
    assert typed_executor.movement_distance_ft(engine, actor, "speed") == speed
    assert typed_executor.movement_distance_ft(engine, actor, "pb*10", {"pb": 2}) == 20
    assert typed_executor.movement_distance_ft(engine, actor, 15) == 15
    ctx.typed["numbers"] = {"pb": 2, "pool_spent": 3}
    assert target_count(ctx, {"count": "pool_spent+1"}) == 4
    assert target_count(ctx, {"count": "pb"}) == 2
    assert target_count(ctx, {"count": "double_pb"}) == 4

# MOVETYPE1A/AF2/MOVETYPE1B: each printed move retyped to the general block (riders_c2/c7, Body Refining, Pressure Points,
# and elements/thread).  One row per move: (typed mechanic, Bible file, Bible heading, pattern capturing the printed distance,
# row type, direction).  The row of that distance must do what the pinned Bible prints in play: a self step grants the movement
# free of Opportunity Attacks; a forced move moves the target that many feet in the printed direction.
MOVE_AUTHORITY = ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
MOVE_BODY = ROOT / "authority" / "bible" / "03_paths_and_subpaths" / "01_body_refining_subpaths.md"
MOVE_PRESSURE = ROOT / "authority" / "bible" / "02_aspects_of_the_dao" / "51_pressure_points.md"
MOVE_WATER = ROOT / "authority" / "bible" / "02_aspects_of_the_dao" / "79_water.md"
MOVE_THREAD = ROOT / "authority" / "bible" / "02_aspects_of_the_dao" / "73_thread.md"
MOVE_DRUNKEN = ROOT / "authority" / "bible" / "02_aspects_of_the_dao" / "20_drunken_style.md"
MOVE_MOVER = "actor:factory.move-mover"
RETYPED_MOVES = [
    ("tianxia.talent.pressure_points.foundation_points_seals_counterpoints#stolen_pulse_step", MOVE_PRESSURE, "- **Stolen Pulse Step", r"Move \*\*(\d+) feet\*\*", "movement", None),
    ("tianxia.subpath.body.heaven_binding_chain_body.feature.drag_the_heavens", MOVE_BODY, "#### CL6 - Drag the Heavens", r"move yourself (\d+) feet toward it", "movement", None),
    ("tianxia.subpath.body.nine_star_meridian_body.feature.star_lit_acupoints", MOVE_BODY, "#### CL3 - Star-Lit Acupoints", r"Move (\d+) feet without provoking", "movement", None),
    ("tianxia.subpath.body.nine_star_meridian_body.feature.orbital_body", MOVE_BODY, "#### CL6 - Orbital Body", r"move (\d+) feet without provoking", "movement", None),
    ("tianxia.subpath.body.still_water_draw_body.feature.empty_scabbard_step", MOVE_BODY, "#### CL6 - Empty-Scabbard Step", r"Move (\d+) feet before the attack roll", "movement", None),
    ("tianxia.subpath.body.stone_fist.feature.overwhelming_blow", MOVE_BODY, "#### CL6 - Overwhelming Blow", r"On a successful save, push the target (\d+) feet", "forced_movement", "away"),
    ("tianxia.subpath.body.sumo.feature.ring_breaker", MOVE_BODY, "#### CL10 - Ring Breaker", r"On a successful save, push it (\d+) feet", "forced_movement", "away"),
    ("tianxia.talent.water.pull_of_the_river_current", MOVE_WATER, "- **Pull of the River", r"`(\d+) ft` vs Soaked targets", "forced_movement", "toward"),
    ("insight.silk-reeling-foundation", MOVE_THREAD, "- **Silk-Reeling Foundation (Thread):**", r"shift \*{0,2}(\d+) feet", "rider_step", None),
    # RETYPE98: printed sway scales at CL 5 (20_drunken_style.md:34, "`20 ft` at CL 5+");
    # the optional 7th field is (cl_threshold, scaled_ft) checked against distance_by_cl.
    ("TAL_DRUNKEN_STYLE_REELING_STEP", MOVE_DRUNKEN, "### Reeling Step", r"Sway up to \*\*(\d+) feet\*\*", "rider_step", None, (5, 20)),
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
        "aspects_and_talents": {"learned_talent_record_ids": []},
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


def _move_section(bible: Path, heading: str) -> str:
    text = bible.read_text()
    start = text.index(heading)
    end = text.find("\n#### ", start + len(heading))
    return text[start:end if end != -1 else len(text)]


def _move_printed(bible: Path, heading: str, pattern: str) -> int:
    section = _move_section(bible, heading)
    match = re.search(pattern, section, re.IGNORECASE)
    assert match, f"the Bible no longer prints {pattern!r} under {heading}"
    return int(match.group(1))


def test_each_retyped_move_does_what_the_bible_prints_in_play():
    for mechanic_id, bible, heading, pattern, row_type, direction, *rest in RETYPED_MOVES:
        scaled = rest[0] if rest else None
        printed = _move_printed(bible, heading, pattern)
        row = next(r for r in _move_rows(mechanic_id) if r.get("type") == row_type and r.get("distance_ft") == printed
                   and (r.get("no_opportunity_attacks") is True if row_type == "movement"
                        else r.get("no_oa_from_target") is True if row_type == "rider_step"
                        else r.get("direction") == direction))
        engine = _move_engine()
        if row_type == "movement":
            mover = engine.state.actors[MOVE_MOVER]
            before = mover.movement_remaining_ft
            typed_executor.run_effects(_move_context(engine, mover), [row])
            assert mover.movement_remaining_ft == before + printed, mechanic_id
            assert int(mover.turn_flags.get("oa_free_ft") or 0) == printed, mechanic_id
        elif row_type == "rider_step":
            # An immediate prompted step, not a movement-pool grant: it offers
            # nothing without an intent on the table, so this table row guards
            # the printed distance and OA exemption in the data (found above);
            # the in-play prompt, move and OA suppression are proven end to
            # end by tests/test_a2_silk_reeling.py.
            assert row.get("no_oa_from_target") is True, mechanic_id
            if scaled is not None:
                # RETYPE98 cl_scaling: the printed CL-step distance must be in the
                # Bible section and the typed bands must tile CL 1-20 around it.
                threshold, scaled_ft = scaled
                section = _move_section(bible, heading)
                assert f"`{scaled_ft} ft` at CL {threshold}+" in section, mechanic_id
                assert row.get("distance_by_cl") == [[1, threshold - 1, printed], [threshold, 20, scaled_ft]], mechanic_id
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


def test_starpath_step_ignores_ability_ground_only_for_the_glide_feet():
    # Bible 02_aspects_of_the_dao/70_stars.md:52 prints bare "ignores Difficult Terrain"
    # (contrast Lotus Step's printed nonmagical scope, 26_flowers.md:62), and the benefit
    # belongs to the glide itself: spend the 20 ft glide through ground an ability made at
    # single cost, then ordinary movement through the same zone pays double again.
    from combat import motion, zones
    from combat.gate2_runtime_models import ZoneState
    from combat.movement_routes import explicit_candidate

    engine = _move_engine()
    mover, other = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    mover.position = Position(x=3, y=8)
    other.position = Position(x=15, y=12)
    engine.state.actors[AN].position = Position(x=15, y=13)
    engine.state.zones["zone:test:starpath-difficult"] = ZoneState(
        zone_id="zone:test:starpath-difficult", source_definition_id="fixture:difficult-zone",
        owner_id=AN, center=Position(x=8, y=8), radius_cells=0,
        affected_cells=tuple(Position(x=x, y=8) for x in range(4, 13)),
        concentration_link=False, created_round=engine.state.round_number,
        trigger_profile={"kind": "TYPED", "name": "Fixture difficult ground", "difficult": "all"})
    engine.state.current_slot_index = engine.state.initiative_order.index(MOVE_MOVER)
    engine.state.current_actor_id = MOVE_MOVER
    engine._system_start_turn()
    assert (4, 8) in zones.difficult_cells(engine, mover)  # the fixture zone costs the mover
    assert motion.ignores_area_difficult(engine, mover) is False
    assert motion.terrain_free_ft(mover) == 0

    effects = json.loads(MOVE_AUTHORITY.read_text())["mechanics"]["tianxia.talent.stars.starpath_step_bonus_action_20_ft_10_ft_aligned_1_cp"]["effects"]
    before = mover.movement_remaining_ft
    typed_executor.run_effects(_move_context(engine, mover), effects)
    assert mover.movement_remaining_ft == before + 20
    assert motion.terrain_free_ft(mover) == 20
    assert motion.ignores_difficult(engine, mover) is True
    assert motion.ignores_area_difficult(engine, mover) is True
    assert (4, 8) not in zones.difficult_cells(engine, mover)

    def move_along(squares):
        path = tuple(Position(x=x, y=8) for x in squares)
        candidate = explicit_candidate(engine, MOVE_MOVER, path, "walk")
        engine.execute_intent(ActionIntent(
            intent_id=f"test:starpath-move-{candidate.destination.x}", decision_id=candidate.decision_id,
            candidate_id=candidate.candidate_id, state_version=candidate.state_version,
            actor_id=MOVE_MOVER, destination=candidate.destination,
            movement_path=path, movement_mode="walk"))
        return candidate

    glide = move_along((3, 4, 5, 6, 7))
    assert glide.movement_cost_ft == 20  # the 20 ft glide at 5 ft a square through the zone
    assert (mover.position.x, mover.position.y) == (7, 8)
    assert mover.movement_remaining_ft == before  # only the granted glide feet were spent
    assert motion.terrain_free_ft(mover) == 0
    assert motion.ignores_area_difficult(engine, mover) is False
    assert (8, 8) in zones.difficult_cells(engine, mover)

    ordinary = move_along((7, 8, 9))
    assert ordinary.movement_cost_ft == 20  # two squares at double cost: the glide is spent
    assert (mover.position.x, mover.position.y) == (9, 8)
    assert mover.movement_remaining_ft == before - 20
    assert motion.ignores_area_difficult(engine, other) is False
    assert motion.terrain_free_ft(other) == 0


def test_taste_the_radiance_rows_use_general_effects_and_apply_them():
    # RETYPE112: the Halo Eater feature's spirit_tradition kind had no core handler, so its whole
    # benefit fell back to a GM rider. The savored mark is a general row and stays automated.
    # RETYPE112F1: the printed Temporary Hit Points are gated on the triggering creature being a
    # meaningful hostile creature, and no general trigger-hostility gate exists, so that grant is
    # parked as a rider for Karpal instead of running unconditionally (an ally's buff or heal
    # must not grant it). The learned information and the Stolen Radiance pool stay riders.
    authority = json.loads((ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json").read_text())
    record = authority["mechanics"]["tianxia.tradition.spirit.halo_eater.feature.taste_the_radiance"]
    effect_types = [row.get("type") for row in record["effects"]]
    assert "mark" in effect_types
    assert "temp_hp" not in effect_types
    from combat.status_text import printed_rules

    printed = printed_rules()[record["mechanic_id"]]
    assert "meaningful hostile" in printed and "Temporary Hit Points" in printed
    typed = {"numbers": {"pb": 3}, "effects": record["effects"]}
    engine, actor_id = _engine_with(typed, "RETYPE112-TASTE")
    actor, target = engine.state.actors[actor_id], engine.state.actors[LEE]
    action = engine.action_catalog["action:typed.test"]
    before = actor.temporary_hp
    typed_executor.run_effects(typed_executor.Context(engine, actor, action, None, typed, [], target), record["effects"])
    assert actor.temporary_hp == before
    assert any(condition.condition_id.startswith("condition:typed.mark.savored.")
               for condition in target.conditions.values())


def test_thread_through_the_crowd_row_passes_through_as_difficult_without_opportunity_attack(tmp_path):
    # RIDERRET9F1: printed record "Until the end of your turn, pass through connected creatures as Difficult Terrain
    # without provoking their Opportunity Attacks" (tianxia.talent.thread.qi_thread_scripture_meridian_snares_silk_webs#thread_through_the_crowd), retyped from the bespoke
    # thread_line_passage row to the general creature_passage block. "Connected" is the mover's Thread Line mark
    # (riders_lane4 places it): the row scopes its grant with requires_mark, so an unmarked hostile is neither
    # passable nor denied its Opportunity Attack, and only the marked foe is.
    from combat import creature_passage
    from combat.typed_executor import bears_mark, mark_condition_id
    from tests.auto_worker1_support import LEFT, RIGHT, act, fight, reload, settle

    row = next(r for r in _move_rows("tianxia.talent.thread.qi_thread_scripture_meridian_snares_silk_webs#thread_through_the_crowd") if r.get("type") == "creature_passage")
    assert row.get("requires_mark") == "Thread Line"
    silk = next(r for r in _move_rows("tianxia.talent.thread.silk_step_bonus_action_0_cp_mundane_1_cp_qi") if r.get("type") == "creature_passage")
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


def test_yin_sinking_step_passes_only_marked_creatures_without_their_opportunity_attack(tmp_path):
    # RETYPE138: printed "you can move through spaces occupied by marked creatures, and marked creatures
    # cannot make Opportunity Attacks against you" (85_yin.md, Yin Sinking Step). The row was a
    # zero-distance movement grant (no passage through occupied spaces) plus a reaction_denied against
    # every attacker; it is now the general creature_passage row scoped by requires_mark Waning Mark,
    # so an unmarked foe still blocks the path and keeps its Opportunity Attack.
    from combat import creature_passage
    from combat.typed_executor import bears_mark, mark_condition_id
    from tests.auto_worker1_support import LEFT, RIGHT, act, fight, reload, settle

    rows = _move_rows("TAL_YIN_YIN_SINKING_STEP")
    assert not any(r.get("type") in ("movement", "reaction_denied") for r in rows)
    row = next(r for r in rows if r.get("type") == "creature_passage")
    assert row.get("requires_mark") == "Waning Mark" and row.get("no_oa") == "all"
    folder = tmp_path / "yin-sinking-step"
    folder.mkdir()
    fight_combat, table, mid = fight(folder, [], cl=10, extra_actions=[
        ("Fixture Yin Sinking Step", {"effects": [row], "target_kind": "SELF", "economy": "NONE"}),
    ])
    settle(lambda a: act(table, mid, "Fixture Yin Sinking Step", a))
    engine = reload(fight_combat, mid)
    mover, foe = engine.state.actors[LEFT], engine.state.actors[RIGHT]
    marks = [c for c in mover.conditions.values() if c.condition_id == creature_passage.MARK]
    assert len(marks) == 1 and marks[0].data["requires_mark"] == "Waning Mark" and marks[0].data["no_oa"] == "all"
    assert marks[0].expires_on == "END_OF_CURRENT_TURN"
    assert creature_passage.permission(engine, mover, foe) is None
    assert creature_passage.protection(engine, foe, mover) is None
    engine._apply_condition(foe, mark_condition_id("Waning Mark", LEFT), "fixture:waning-mark", LEFT,
                            expires_on="UNTIL_REMOVED")
    assert bears_mark(foe, LEFT, "Waning Mark")
    assert ("difficult", None) in creature_passage.grants(engine, mover, foe)
    assert creature_passage.protection(engine, foe, mover) is False


def test_warleader_standard_state_applies_without_a_menu(tmp_path):
    # RIDERRET9F1: each Standard is its own talent action ("Set the Standard: ..."), so its state row carries no
    # menu/option tag. effect_eligibility refuses a menu-tagged effect whose menu no action defines, which left the
    # Warleader Standard marker unapplied; untagged, the act itself is the pick and the condition source records
    # which Standard set it.
    from tests.auto_worker1_support import LEFT, act, fight, reload, settle

    row = next(r for r in _move_rows("tianxia.talent.warleader.standards#ironclad_line")
               if r.get("type") == "state" and r.get("name") == "warleader_standard")
    assert "menu" not in row and "option" not in row
    folder = tmp_path / "warleader-standard"
    folder.mkdir()
    combat, table, mid = fight(folder, ["tianxia.talent.warleader.standards#ironclad_line"],
                               aspects=["tianxia.aspect.warleader"], cl=10)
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
def _space_between_blades_row(rows):
    # block_reaction_denied decides no-opportunity vs generic reaction-denied from the row's
    # evidence wording ("Opportunity Attacks ... against you"). The public mirror scrambles
    # that long evidence sentence, which silently flipped the probe to the generic condition
    # there. Every field but evidence comes from the real row; the synthetic evidence carries
    # the same two trigger phrases in plain short words (short strings ship unscrambled).
    row = next(r for r in rows if r.get("type") == "reaction_denied")
    assert row.get("evidence")
    if "Opportunity" in row["evidence"]:  # readable (private) copy: pin the printed trigger
        assert "against you" in row["evidence"]
    return {**row, "evidence": "cannot make Opportunity Attacks against you"}


def _cruel_seal_weaken_row(rows):
    # RETYPE122: Break the Cruel Seal's weaken Advantage carried roll_target null, so
    # block_advantage left it as GM text and granted nothing. The retyped row carries
    # the save selector its printed text names (69_spirit_companions.md, Break the
    # Cruel Seal: "the bound spirit has Advantage on saving throws to resist commands,
    # possession, forced manifestation, or punishment through the seal" for 1 minute).
    row = next(r for r in rows if r.get("type") == "advantage")
    target = row.get("roll_target") or {}
    assert target.get("kind") == "save" and target.get("next") is False
    assert {"seal_command", "possession", "forced_manifestation", "seal_punishment"} <= set(target.get("against") or [])
    assert row.get("duration") == "one_minute" and row.get("applies_to") == "target"
    return row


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
    ("Black-Seal Edict failure holds the edict with an end-of-turn repeat save", "tianxia.talent.ink.scripture_prison_black_seal_edict_living_illustration#black_seal_edict",
     lambda rows: next(r for r in rows if r.get("type") == "condition" and r.get("condition") == "ink_edict"
                       and r.get("repeat_save")),
     lambda engine, mover, target: any(((c.data or {}).get("repeat_save") or {}).get("ability") == "CHA"
                                        for c in target.conditions.values() if c.condition_id == "condition:typed.ink_edict")),
    ("Space Between Blades blocks the attacker's Opportunity Attacks", "tianxia.talent.space.blink_guard_close_gate_spatial_displacement#space_between_blades",
     _space_between_blades_row,
     lambda engine, mover, target: any(c.condition_id == typed_executor.NO_OPPORTUNITY for c in target.conditions.values())),
    ("Space Between Blades bonus arms Proficiency Bonus on the next damage roll", "tianxia.talent.space.blink_guard_close_gate_spatial_displacement#space_between_blades",
     lambda rows: next(r for r in rows if r.get("type") == "roll_modifier" and r.get("amount") == "pb"),
     lambda engine, mover, target: any((c.data or {}).get("amount") == "pb" and (c.data or {}).get("consume") == "next"
                                        for c in mover.conditions.values() if c.condition_id == ROLL_RECORD)),
    ("Echoing Step ignores nonmagical difficult terrain until end of turn", "tianxia.talent.music.echoing_step_bonus_action_1_cp",
     lambda rows: next(r for r in rows if r.get("type") == "condition" and r.get("condition") == "ignore_difficult"),
     lambda engine, mover, target: any(c.condition_id == "condition:typed.ignore_difficult"
                                       and c.expires_on == "END_OF_CURRENT_TURN"
                                       for c in mover.conditions.values())),
    ("Shadow Step grants Advantage on Stealth checks until end of turn", "tianxia.subpath.qi.ninpo_adept.feature.shadow_step",
     lambda rows: next(r for r in rows if r.get("type") == "advantage"
                       and (r.get("roll_target") or {}).get("checks") == ["Stealth"]),
     lambda engine, mover, target: any(c.condition_id == "condition:typed.check_mode"
                                       and (((c.data or {}).get("rule") or {}).get("check_mode") or {}).get("Stealth") == "ADVANTAGE"
                                       and c.expires_on == "END_OF_CURRENT_TURN"
                                       for c in mover.conditions.values())),
    ("Break the Cruel Seal weaken grants Advantage on saves against the seal", "tianxia.talent.spirit_companions.combat_manifestations_weapon_spirits_oaths#break_the_cruel_seal",
     _cruel_seal_weaken_row,
     lambda engine, mover, target: any(
         ((c.data or {}).get("rule") or {}).get("save_against", {}).get("mode") == "ADVANTAGE"
         and ((c.data or {}).get("rule") or {}).get("save_against", {}).get("next") is False
         and "seal_command" in (((c.data or {}).get("rule") or {}).get("save_against", {}).get("against") or [])
         for c in target.conditions.values() if c.condition_id == "condition:typed.save_against")),
]


def test_each_retyped_rider_row14_does_what_the_bible_prints():
    for label, mechanic_id, find_row, observe in RETYPED_RIDER_ROWS14:
        row = find_row(_move_rows(mechanic_id))
        # block_reaction_denied picks no_opportunity_attacks by regex on the row's
        # on/evidence prose; the public copy scrambles that prose, so the wording
        # (and the behaviour it drives) is only checkable where it ships real.
        if row.get("type") == "reaction_denied" and not re.search(
                r"opportunity attacks?", f"{row.get('on') or ''} {row.get('evidence') or ''}", re.I):
            continue
        engine = _move_engine()
        mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
        engine.state.actors[AN].position = Position(x=15, y=15)
        typed_executor.run_effects(_move_context(engine, mover, target), [row])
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
    from combat import effect_eligibility as menus

    edict_rows = _move_rows("tianxia.talent.ink.scripture_prison_black_seal_edict_living_illustration#black_seal_edict")
    menu_row = next(r for r in edict_rows if r.get("type") == "menu")
    # RETYPE138: all eight printed forbiddances are choosable; the six the table cannot stop by itself
    # (everything but Teleport and Turn Invisible) carry the menu's GM entries.
    assert menu_row["options"] == ["Speak commands", "Teleport", "Turn Invisible", "Shapeshift",
                                   "Open a marked passage", "Draw a marked weapon", "Cast through a marked focus",
                                   "Move more than 30 feet from the seal point"]
    assert {o for o in menu_row["options"] if o not in ("Teleport", "Turn Invisible")} == set((menu_row.get("gm") or {}).keys())
    # RETYPE138F2: the row rider must not invent damage the printed edict does not deal; before this it
    # told the GM a violation deals 4d8 Psychic damage, which no printed clause grants.
    edict_riders = " ".join(_printed_mechanic("tianxia.talent.ink.scripture_prison_black_seal_edict_living_illustration#black_seal_edict").get("riders") or [])
    assert "4d8" not in edict_riders and "Psychic" not in edict_riders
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


# ENGPUSH364 (conditions_control pattern): Heaven-Sealing Writ's failed save used to carry only the dead
# model_v2 ink_edict_apply row (no block in combat/effect_kinds.py), so choosing Teleportation or
# Invisibility suppressed nothing in play. The writ now rides the same general rows as Black-Seal Edict:
# a concentration condition parent plus deny_teleport / deny_invisible rows gated by the menu pick, ending
# with the writ instance. A successful save lands only the disrupted condition until the start of the
# caster's next turn (printed: "the full suppression does not take hold"), so no deny row rides on_success.
# The other six functions have no general deny kind on main and stay GM riders. The RIDERRET7 writ checks
# above only pin the menu shape and the recorded pick, which the dead row passed.
def test_retype_conditions_heaven_sealing_writ_suppresses_only_the_chosen_function():
    from combat import effect_eligibility as menus

    rows = _move_rows("tianxia.talent.ink.world_as_canvas_heaven_sealing_writ_grand_scriptures#heaven_sealing_writ")
    assert not any(r.get("type") == "ink_edict_apply" for r in rows)
    menu_row = next(r for r in rows if r.get("type") == "menu")
    save_row = next(r for r in rows if r.get("type") == "save")
    parent_row = next(r for r in save_row["on_fail"] if r.get("type") == "condition"
                      and r.get("condition") == "heaven_sealing_writ")
    assert "repeat_save" not in parent_row
    for row_type, option, condition_id in [
        ("deny_teleport", "Teleportation", "condition:typed.deny_teleport"),
        ("deny_invisible", "Invisibility", typed_executor.NO_INVISIBLE),
    ]:
        deny_row = next(r for r in save_row["on_fail"] if r.get("type") == row_type)
        for pick_option, expect in ((option, True), ("Possession", False)):
            engine = _move_engine()
            engine.__dict__["_menu_catalog"] = {"ink_edict_function": menu_row}
            mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
            engine.state.actors[AN].position = Position(x=15, y=15)
            menus.pick(engine, mover, "ink_edict_function", pick_option, "test:writ_pick")
            typed_executor.run_effects(_move_context(engine, mover, target), [parent_row, deny_row])
            stops = [c for c in target.conditions.values() if c.condition_id == condition_id]
            assert bool(stops) is expect, f"{row_type} with pick {pick_option!r}"
            if expect:
                assert stops[0].expires_on == "CONCENTRATION_END", f"{row_type} on-fail expiry"
    # The stops end with the writ instance, as Black-Seal Edict's do: deleting the parent (Concentration
    # end) and reconciling releases the stop instead of leaving it on a clock of its own.
    deny_row = next(r for r in save_row["on_fail"] if r.get("type") == "deny_teleport")
    engine = _move_engine()
    engine.__dict__["_menu_catalog"] = {"ink_edict_function": menu_row}
    mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    engine.state.actors[AN].position = Position(x=15, y=15)
    menus.pick(engine, mover, "ink_edict_function", "Teleportation", "test:writ_pick")
    typed_executor.run_effects(_move_context(engine, mover, target), [parent_row, deny_row])
    parent_iid = next(iid for iid, c in target.conditions.items()
                      if c.condition_id == "condition:typed.heaven_sealing_writ")
    stop = next(c for c in target.conditions.values() if c.condition_id == "condition:typed.deny_teleport")
    assert (stop.data or {}).get("ends_with_instance") == parent_iid, "deny_teleport ends with writ instance"
    del target.conditions[parent_iid]
    typed_executor.reconcile(engine)
    assert not any(c.condition_id == "condition:typed.deny_teleport" for c in target.conditions.values()), \
        "deny_teleport still stops after the writ ends"
    # Successful save: printed disruption only, until the start of your next turn; no suppression row rides it.
    assert not any(r.get("type") in ("deny_teleport", "deny_invisible") for r in save_row["on_success"])
    disrupted = next(r for r in save_row["on_success"] if r.get("type") == "condition")
    assert (disrupted.get("duration") or {}).get("kind") == "until_start_of_your_next_turn"
    engine = _move_engine()
    mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    engine.state.actors[AN].position = Position(x=15, y=15)
    typed_executor.run_effects(_move_context(engine, mover, target), save_row["on_success"])
    assert any(c.condition_id == "condition:typed.heaven_sealing_writ" for c in target.conditions.values())


# RETYPE8 (roll_modes_bonuses): Daemonic Augment's two roll clauses already run on general blocks on main
# (RIDERRET4): "add Proficiency Bonus to one damage roll" folds into the triggering damage roll, and
# "impose Disadvantage on one Concentration saving throw caused by the triggering effect" lands the
# concentration-mode condition. One row per clause, lifted from the built authority; the Concentration
# row runs in play on the synthetic _move_engine, the Bonus Damage row is a shape row because the fold
# itself is combat/roll_modifiers' recognition of the printed evidence.
RETYPED_ROLL_ROWS8 = [
    ("Daemonic Augment Concentration Disadvantage", "TAL_DAEMONIC_CULTIVATION_DAEMONIC_AUGMENT",
     lambda rows: next(r for r in rows if r.get("type") == "disadvantage"
                       and (r.get("roll_target") or {}).get("kind") == "concentration"),
     lambda engine, mover, target: any(
         (c.data or {}).get("rule", {}).get("concentration_mode") == "DISADVANTAGE"
         and (c.data or {}).get("rule", {}).get("next") is True
         for c in target.conditions.values() if c.condition_id == "condition:typed.concentration_mode")),
]


def test_each_retyped_roll_row8_does_what_the_bible_prints():
    for label, mechanic_id, find_row, observe in RETYPED_ROLL_ROWS8:
        row = find_row(_move_rows(mechanic_id))
        engine = _move_engine()
        mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
        engine.state.actors[AN].position = Position(x=15, y=15)
        typed_executor.run_effects(_move_context(engine, mover, target), [row])
        assert observe(engine, mover, target), label
    bonus = next(r for r in _move_rows("TAL_DAEMONIC_CULTIVATION_DAEMONIC_AUGMENT")
                 if r.get("type") == "extra_damage" and r.get("formula") == "pb")
    assert not bonus.get("dice"), "Daemonic Augment Bonus Damage grew dice of its own"
    if "damage roll" in str(bonus.get("evidence") or ""):
        # Readable copy: the printed words must still fold into the triggering roll, not deal a packet.
        from combat.roll_modifiers import is_roll_modifier

        assert is_roll_modifier(bonus), "Daemonic Augment Bonus Damage stops folding into the damage roll"


# ENGPUSH373 (authority_exceptions): Qi-Needle Tap prints a Constitution save; on failure the user chooses
# one ongoing body-enhancing, movement-enhancing or breath-enhancing effect on the target and suppresses it
# until the start of the user's next turn, and it cannot suppress a Domain, Secret Inheritance, artifact,
# Path, Realm or permanent transformation. Typed as the general save + end_effect rows Internal Hammer uses:
# beneficial effects only, bodily_only (the authority filter: protected or unclassifiable effects stay GM
# decisions), choose_instance, suppress until actor_start. The pinned Bible prints only this
# save/suppress clause, so no rider is asserted beyond the typed row.
def test_qi_needle_tap_suppresses_chosen_bodily_effect_on_failed_save():
    mechanic_id = "tianxia.talent.pressure_points.foundation_points_seals_counterpoints#qi_needle_tap"
    row = next(r for r in _move_rows(mechanic_id) if r.get("type") == "end_effect")
    assert row["select"] == "beneficial" and row["bodily_only"] is True
    assert row["choose_instance"] is True and row["on_success"] == "suppress"
    assert row["until"] == "actor_start" and row["success_rounds"] == 1
    save = next(r for r in _move_rows(mechanic_id) if r.get("type") == "save" and r.get("ability") == "con")
    assert row in save["on_fail"]
    engine = _move_engine()
    mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    # Primordial Dust's flight is a printed movement enhancement the authority filter accepts: its reviewed
    # row carries bodily_martial_effect and its printed record names no protected category.
    engine.action_catalog["test:qi_needle_dust"] = SimpleNamespace(parameters={"typed": {
        "source": "tianxia.subpath.qi.dust_cultivator.feature.primordial_dust",
        "effects": [{"type": "condition", "bodily_martial_effect": True}]}})
    engine._apply_condition(target, "condition:typed.dust_cultivator_primordial_dust_flight", "test:qi_needle_dust",
                            target.entity_id, expires_on="START_OF_SOURCE_NEXT_TURN",
                            data={"rule": {"effect_kind": "benefit"}})
    typed_executor.run_effects(_move_context(engine, mover, target), [row])
    held = {c.condition_id for c in target.conditions.values()}
    assert "condition:typed.dust_cultivator_primordial_dust_flight" not in held
    assert "condition:typed.suppressed.dust_cultivator_primordial_dust_flight" in held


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

    # One With The Night (ENGPUSH287): "You may move through creatures and objects as though they
    # were difficult terrain" rides the general creature_passage row for creatures (the engine
    # grant never covers walls/objects; that part and the end-in-object damage stay GM riders).
    from combat import creature_passage
    night_passage = _rider_rows("TAL_DARK_ONE_WITH_THE_NIGHT", "creature_passage", applies_to="self")
    assert len(night_passage) == 1 and night_passage[0].get("duration") == "concentration"
    engine = _move_engine()
    mover, foe = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    assert creature_passage.permission(engine, mover, foe) is None
    typed_executor.run_effects(_move_context(engine, mover), night_passage)
    assert "condition:typed.creature_passage" in {c.condition_id for c in mover.conditions.values()}
    assert creature_passage.permission(engine, mover, foe) == "difficult"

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


def test_weight_of_the_mountain_spares_foes_larger_than_huge():
    # OLDDATAODRC24 (Bible 31_gravity.md:72): a Huge or smaller foe saves (4d8 Force and
    # Restrained, or half damage and -10 ft Speed); a Gargantuan foe is outside the bound.
    for gargantuan, harmed in ((False, True), (True, False)):
        engine = duel(["tianxia.talent.gravity.crushing_field_gravity_well_weight_of_the_mountain_field_arts"], cl=10)
        foe = engine.state.actors[FOE]
        if gargantuan:
            foe.transformed_size_category = "Gargantuan"
        before = foe.current_hp + foe.temporary_hp
        candidate = next(c for c in engine.legal_candidates()
                         if c.display_name.startswith("Weight of the Mountain") and c.target_ids == (FOE,))
        engine.execute_intent(_intent(candidate))
        assert (foe.current_hp + foe.temporary_hp < before) is harmed


def test_heaven_falling_star_pays_eleven_cp_and_rolls_fourteen_d10_on_a_failed_save():
    # OLDDATAODRC24F1 (Bible 70_stars.md:116): Action, 11 CP, Dexterity save or 14d10 and Prone.
    engine = duel(["tianxia.talent.stars.sovereign_celestial_arts#heaven_falling_star"], cl=10)
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    me.resources["resource:core.qi"] = 30
    foe.saving_throws["DEX"] = -30  # a save no die can pass, so the failed-save branch must run
    foe.maximum_hp = foe.current_hp = 500
    foe.temporary_hp = 0
    candidate = next(c for c in engine.legal_candidates()
                     if c.display_name.startswith("Heaven-Falling Star") and c.destination is not None
                     and (c.destination.x, c.destination.y) == (foe.position.x, foe.position.y))
    engine.execute_intent(_intent(candidate))
    assert me.resources["resource:core.qi"] == 19  # the printed 11 CP price, paid in play
    rolled = [e for e in engine.events if e.event_type == "DAMAGE_ROLLED"
              and e.source_definition_id == candidate.source_definition_id]
    assert any(str(e.payload.get("expression", "")).startswith("14d10") for e in rolled)
    assert foe.current_hp < 500
    assert any(c.condition_id == "condition:typed.prone" for c in foe.conditions.values())  # failed-save Prone


def test_retype18_bob_and_weave_rows_carry_the_general_forms():
    # RETYPE18 (objects/materials ledger jobs): Bob and Weave was typed as a dead state row
    # (cover_anchor filed a label condition nothing reads) under a dead scoundrel_talent/bob_and_weave
    # feature block with no compiler on main. The printed amounts ("You gain Half Cover (+2 AC and
    # +2 to Dexterity saving throws) until the start of your next turn") now ride the general
    # ac_bonus and save_bonus rows; choosing the anchor and ending the benefit when adjacency to
    # it ends stay GM riders (no existing generic form).
    authority = json.loads(MOVE_AUTHORITY.read_text())["mechanics"]
    bob = authority["tianxia.talent.scoundrel.bob_and_weave_bonus_action_0_cp"]
    assert not _rider_rows("tianxia.talent.scoundrel.bob_and_weave_bonus_action_0_cp", "state")
    ac_rows = _rider_rows("tianxia.talent.scoundrel.bob_and_weave_bonus_action_0_cp", "ac_bonus", applies_to="self")
    assert len(ac_rows) == 1 and ac_rows[0]["flat"] == 2
    assert ac_rows[0]["duration"] == "until_start_of_next_turn"
    save_rows = _rider_rows("tianxia.talent.scoundrel.bob_and_weave_bonus_action_0_cp", "save_bonus", applies_to="self")
    assert len(save_rows) == 1 and save_rows[0]["flat"] == 2
    assert save_rows[0]["abilities"] == ["DEX"]
    rules_text = json.loads((ROOT / "authority" / "typed_mechanics" / "rules_text.json")
                            .read_text(encoding="utf-8"))
    printed = rules_text["tianxia.talent.scoundrel.bob_and_weave_bonus_action_0_cp"]
    assert printed.startswith("### Escape, Focus & Empty-Sleeve Talents")
    if "Half Cover" in printed:  # readable (private) copy
        assert "adjacent" in printed and "ends early" in printed

    # In play both general rows land on the user: the AC row is the table's ranged-only cover
    # bonus (armor_class_vs_ranged, never plain armor_class), and the save row files the
    # Dexterity save_bonus condition.
    engine = _move_engine()
    mover = engine.state.actors[MOVE_MOVER]
    typed_executor.run_effects(_move_context(engine, mover), [*ac_rows, *save_rows])
    assert any(m.target_field == "armor_class_vs_ranged" and m.value == 2 for m in mover.modifiers.values())
    assert not any(m.target_field == "armor_class" and m.value == 2 for m in mover.modifiers.values())
    assert any((c.data or {}).get("rule", {}).get("save_bonus", {}).get("bonus") == 2
               and (c.data or {}).get("rule", {}).get("save_bonus", {}).get("abilities") == ["DEX"]
               for c in mover.conditions.values() if c.condition_id == "condition:typed.save_bonus")


def test_engpush338_hall_of_mirrors_grants_the_casters_ac_in_play():
    # ENGPUSH338F1 (fix round): Hall of Mirrors plays through its real action. The caster's
    # +1 AC rides the general ac_bonus row until Concentration ends, beside the plain
    # concentration zone. The two clauses the first round typed wrongly stay parked as
    # riders because no general form carries them faithfully: Reflected Passage (a chosen
    # creature, once per turn, ending inside the field -- the movement rows move only the
    # actor and grant an allowance, so activation grants no step) and the chosen-ally Half
    # Cover (the zone inside rows cover every ally inside, with no caster choice, so an
    # ally standing in the field gains no ranged cover modifier).
    hall_id = "tianxia.subpath.qi.mirror_cultivator.feature.hall_of_mirrors"
    hall = json.loads(MOVE_AUTHORITY.read_text())["mechanics"][hall_id]
    assert [row["type"] for row in hall["effects"]] == ["ac_bonus", "zone"]
    assert not next(row for row in hall["effects"] if row["type"] == "zone").get("inside")

    from combat import zones

    caster_id = "actor:factory.engpush338-hall"
    sheet = {
        "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation",
                     "key_ability": "INT"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 14, "modifier": 2}
                          for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14},
            "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
            "technique_save_dc": 15, "technique_attack_bonus": 7,
        },
        "aspects_and_talents": {"learned_talent_record_ids": []},
        "path_and_subpath": {"path_feature_record_ids": [hall_id]},
    }
    bundle = compile_character(sheet, actor_id=caster_id)
    engine = Gate2Engine(
        ROOT, match_seed="ENGPUSH338F1", typed_bundles=(bundle,),
        roster_setup={"primary_actor_ids": [caster_id, AN, LEE],
                      "team_by_actor": {caster_id: "team:a", AN: "team:a", LEE: "team:b"},
                      "starting_positions": {caster_id: {"x": 5, "y": 5}, AN: {"x": 6, "y": 5},
                                             LEE: {"x": 7, "y": 5}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(caster_id)
    engine.state.current_actor_id = caster_id
    engine._system_start_turn()
    caster = engine.state.actors[caster_id]
    ally = engine.state.actors[AN]
    movement_before = caster.movement_remaining_ft

    candidate = next(c for c in engine.legal_candidates() if c.display_name == "Hall of Mirrors")
    engine.execute_intent(ActionIntent(intent_id="engpush338-hall", decision_id=candidate.decision_id,
                                       candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=candidate.actor_id,
                                       target_ids=candidate.target_ids, destination=candidate.destination))

    assert any(m.target_field == "armor_class" and m.value == 1 and m.expires_on == "CONCENTRATION_END"
               for m in caster.modifiers.values())
    [zone] = zones.typed_zones(engine)
    assert zone.active and caster.position in zone.affected_cells
    assert caster.movement_remaining_ft == movement_before
    assert not any(m.target_field == "armor_class_vs_ranged" for m in ally.modifiers.values())

    engine._end_concentration(caster, "ENGPUSH338F1")
    assert not any(m.target_field == "armor_class" for m in caster.modifiers.values())
    assert not zones.typed_zones(engine)


def test_olddata_odrc13_shadow_monkey_rows_carry_the_bible_amounts():
    # OLDDATAODRC13 (REVIEW-CLAUSE wave): the sixteen Monkey Style / Shadow records in
    # riders_lane10.json typed the pre-Bible catalog text (wrong CP costs, a linked-modifier
    # Feint, dead monkey_bait/shadow_* rows with no engine reader since STRIPALL, a catalog
    # Fly Speed where the Bible prints shadow-blinking). Each changed row now carries its
    # pinned-Bible amount (61_shadow.md / 47_monkey_style.md) in a general form or is parked
    # as a rider naming the missing form; the dead declarations stay gone.
    authority = json.loads(MOVE_AUTHORITY.read_text())["mechanics"]

    def rows(mid, kind):
        return [r for r in _move_rows(mid) if r.get("type") == kind]

    def cost_cp(mid):
        return [[(part.get("resource"), part.get("amount")) for part in alt]
                for alt in authority[mid].get("cost") or []]

    feint = authority["tianxia.talent.monkey_style.mischievous_feint_bonus_action"]
    assert feint["activation"]["economy"] == "bonus_action"
    assert feint["range"]["feet"] == 15
    assert feint.get("modifier") is None
    assert not rows("tianxia.talent.monkey_style.mischievous_feint_bonus_action", "monkey_bait")
    feint_save = rows("tianxia.talent.monkey_style.mischievous_feint_bonus_action", "save")[0]
    assert [r["type"] for r in feint_save["on_fail"]] == ["reaction_denied", "advantage"]

    staff = authority["tianxia.talent.monkey_style.cloud_skipping_step_staff_of_the_laughing_sage#staff_of_the_laughing_sage"]
    assert staff["activation"]["economy"] == "bonus_action"
    assert staff["duration"] == {"kind": "minutes", "amount": 1, "concentration": False}
    reach = [r for r in rows("tianxia.talent.monkey_style.cloud_skipping_step_staff_of_the_laughing_sage#staff_of_the_laughing_sage", "path_passive")
             if r.get("kind") == "reach_bonus"]
    assert len(reach) == 1 and reach[0]["feet"] == 5 and reach[0]["state"] == "staff_of_the_laughing_sage"
    assert reach[0]["feet_by_cl"] == [[1, 10, 5], [11, 40, 10]]
    staff_stance = rows("tianxia.talent.monkey_style.cloud_skipping_step_staff_of_the_laughing_sage#staff_of_the_laughing_sage", "stance")[0]
    assert staff_stance["hit_riders"][0]["weapon_groups"] == ["staff"]
    assert staff_stance["hit_riders"][0]["once_per_turn"] is True

    ambush_damage = rows("tianxia.talent.shadow.shadow_ambush_binding_lurks#ambush_from_below", "damage")[0]
    assert ambush_damage["dice_by_cl"] == [[5, 9, 3, 8], [10, 14, 5, 8], [15, 20, 7, 8]]
    assert ambush_damage["damage_types"] == ["psychic", "necrotic", "slashing"]
    assert ambush_damage["formula"] == "key_ability_modifier"
    assert not rows("tianxia.talent.shadow.shadow_ambush_binding_lurks#ambush_from_below", "shadow_ambush_policy")

    court = authority["tianxia.talent.shadow.court_of_the_second_silhouette_domain"]
    assert cost_cp("tianxia.talent.shadow.court_of_the_second_silhouette_domain") == [[("cp", 6)]]
    court_zone = rows("tianxia.talent.shadow.court_of_the_second_silhouette_domain", "zone")[0]
    menu = court_zone["triggers"][0]["effects"][0]["on_fail"][0]
    assert [o["id"] for o in menu["options"]] == ["reactions", "mark", "damage", "speed"]
    damage_option = next(o for o in menu["options"] if o["id"] == "damage")
    assert damage_option["effects"][0]["dice"] == {"count": 3, "sides": 8}
    assert court_zone["triggers"][0]["effects"][0]["on_success"] == []
    inside_rules = {ins["who"]: ins["rule"] for ins in court_zone["inside"]}
    assert inside_rules["ally"]["step_after_enemy_miss_ft"] == 5
    assert inside_rules["hostile"]["suppress_hide_invisibility_against_source"] is True
    assert inside_rules["hostile"]["hazards"] == ["visual_concealment"]
    ally_inside = next(ins for ins in court_zone["inside"] if ins["who"] == "ally")
    assert ally_inside["modifiers"] == [{"field": "armor_class", "operation": "ADD", "value": 1}]

    assert cost_cp("tianxia.talent.shadow.core_shadow_arts#seize_the_second_body") == [[("cp", 4)]]
    seize = authority["tianxia.talent.shadow.core_shadow_arts#seize_the_second_body"]
    assert [o["label"] for o in seize["options"]] == [
        "Yank 20 Feet Via Its Shadow", "Speed to 0 and No Reactions", "Prone and 5d8 Damage"]
    assert not rows("tianxia.talent.shadow.core_shadow_arts#seize_the_second_body", "shadow_drag")
    prone_option = seize["options"][2]["effects"][0]["on_fail"]
    assert [r["type"] for r in prone_option] == ["condition", "damage"]
    assert prone_option[1]["dice"] == {"count": 5, "sides": 8}
    assert prone_option[1]["damage_types"] == ["psychic", "necrotic"]

    assert cost_cp("tianxia.talent.shadow.sovereign_silhouette_techniques#sever_the_second_silhouette") == [[("cp", 10)]]
    assert not rows("tianxia.talent.shadow.sovereign_silhouette_techniques#sever_the_second_silhouette", "shadow_sever_anchor")

    assert cost_cp("tianxia.talent.shadow.core_shadow_arts#shadowless_reversal") == [[("cp", 4)]]
    reversal_zone = rows("tianxia.talent.shadow.core_shadow_arts#shadowless_reversal", "zone")[0]
    assert reversal_zone["triggers"][0]["on"] == ["enter", "start"]
    assert reversal_zone["triggers"][0]["first_each_round"] is True
    reversal_damage = reversal_zone["triggers"][0]["effects"][0]["on_fail"][0]
    assert reversal_damage["dice"] == {"count": 4, "sides": 8}
    teleport = [r for r in rows("tianxia.talent.shadow.core_shadow_arts#shadowless_reversal", "teleport") if r.get("applies_to") == "self"]
    assert len(teleport) == 1 and teleport[0]["distance_ft"] == "half_speed"
    assert reversal_zone["only_if_attack_misses"] is True and reversal_zone["placed_at"] == "departure"
    assert [r["type"] for r in _move_rows("tianxia.talent.shadow.core_shadow_arts#shadowless_reversal")
            if r.get("type") in ("teleport", "zone")] == ["teleport", "zone"]

    assert cost_cp("tianxia.talent.shadow.shadow_ambush_binding_lurks#shadow_bind") == [[("cp", 3)]]

    assert cost_cp("tianxia.talent.shadow.core_shadow_arts#shadow_doppelganger") == [[("cp", 5)]]
    assert authority["tianxia.talent.shadow.core_shadow_arts#shadow_doppelganger"]["effects"] == [
        {"type": "summon", "group": "shadow_twin",
         "evidence": "Summon a combat-ready shadow twin (AC 15, HP equal to 5 x your CL, Speed 35 feet) within 30 feet"}]

    assert cost_cp("tianxia.talent.shadow.shadow_ambush_binding_lurks#shadow_exchange") == [[("cp", 3)]]
    exchange = rows("tianxia.talent.shadow.shadow_ambush_binding_lurks#shadow_exchange", "teleport")[0]
    assert exchange["choose_subject_destination"] is True and exchange["distance_ft"] == 20

    assert not [r for r in rows("tianxia.talent.shadow.shadow_ambush_binding_lurks#shadow_mantle", "condition") if r.get("condition") == "shadow_mantle"]
    mantle_rows = rows("tianxia.talent.shadow.shadow_ambush_binding_lurks#shadow_mantle", "disadvantage")
    assert any(r.get("roll_target", {}).get("side") == "target" for r in mantle_rows)

    sovereign = authority["tianxia.talent.shadow.shadow_sovereign_incarnation_phantom_subterfuge_apex"]
    assert cost_cp("tianxia.talent.shadow.shadow_sovereign_incarnation_phantom_subterfuge_apex") == [[("cp", 10)]]
    assert not rows("tianxia.talent.shadow.shadow_sovereign_incarnation_phantom_subterfuge_apex", "shadow_sovereign")
    assert not [r for r in rows("tianxia.talent.shadow.shadow_sovereign_incarnation_phantom_subterfuge_apex", "condition")
                if (r.get("condition_data") or {}).get("fly_speed_ft")]
    resistance = rows("tianxia.talent.shadow.shadow_sovereign_incarnation_phantom_subterfuge_apex", "resistance")[0]
    assert resistance["damage_types"] == ["psychic", "necrotic", "bludgeoning", "piercing", "slashing"]

    assert not rows("tianxia.talent.shadow.shadow_ambush_binding_lurks#two_shadows_crossing", "shadow_carry")


def _odrc13f1_engine(talents, cl, seed):
    bundle = compile_character(sheet(talents, cl=cl), actor_id=ME)
    return Gate2Engine(ROOT, match_seed=seed, typed_bundles=(bundle,),
                       roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                     "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 4, "y": 6}}})


def test_odrc13f1_shadowless_zone_only_when_the_step_leaves_reach():
    # OLDDATAODRC13F1 (review finding 1): the abandoned-shadow damage happens only when the
    # step takes the defender out of the triggering attack's reach or sight, at the square
    # the defender left; land still in reach and the attack hits with no zone left behind.
    from combat import zones as zones_mod
    from combat.factory_compiler import _zone_spec

    def run(destination):
        engine = _odrc13f1_engine(["tianxia.talent.shadow.core_shadow_arts#shadowless_reversal"], 12, "ODRC13F1-SHADOWLESS")
        me, foe = engine.state.actors[ME], engine.state.actors[AN]
        source_id = "tianxia.talent.shadow.core_shadow_arts#shadowless_reversal"
        row = next(r for r in engine.typed_reaction_rows[ME] if r.get("feature_id") == source_id)
        mechanic = json.loads(MOVE_AUTHORITY.read_text())["mechanics"][source_id]
        action = ActionDefinition(
            source_definition_id=source_id, display_name=row["name"], owner_id=me.entity_id,
            economy=EconomyKind.REACTION, resolution_kind="TYPED", target_kind="SELF",
            range_ft=5, radius_ft=5,
            parameters={"typed": {"effects": row["effects"], "numbers": row["numbers"],
                                  "duration": {"kind": "instant"}}})
        engine.action_catalog[source_id] = action
        typed = action.parameters["typed"]
        # The zone a reaction leaves behind is compiled by the same reader an
        # action's persistent area uses; the generic reaction row carries only
        # the effect, so build the profile from the reviewed record here.
        typed["zone_spec"] = _zone_spec(action, mechanic, {})
        assert typed["zone_spec"] is not None
        ctx = typed_executor.Context(engine, me, action, None, typed, [foe], foe)
        ctx.destination = destination
        engine._typed_pending_attack = {"attacker": AN, "target": ME, "reach": 5, "bonus": 0,
                                        "action_name": "Strike"}
        typed_executor.run_effects(ctx, typed["effects"])
        return engine, me, foe

    engine, me, foe = run(Position(x=0, y=6, z=0))
    assert me.position == Position(x=0, y=6, z=0)
    zones = [z for z in engine.state.zones.values() if z.active]
    assert len(zones) == 1 and zones[0].center == Position(x=3, y=6, z=0), zones
    hp_before = foe.current_hp + foe.temporary_hp
    foe.position = Position(x=3, y=6, z=0)
    zones_mod.on_moved(engine, foe, Position(x=5, y=6, z=0), foe.position)
    assert foe.current_hp + foe.temporary_hp < hp_before  # first enemy in the abandoned shadow
    hp_after_first = foe.current_hp + foe.temporary_hp
    foe.position = Position(x=0, y=0, z=0)
    zones_mod.on_moved(engine, foe, Position(x=3, y=6, z=0), foe.position)
    foe.position = Position(x=3, y=6, z=0)
    zones_mod.on_moved(engine, foe, Position(x=0, y=0, z=0), foe.position)
    assert foe.current_hp + foe.temporary_hp == hp_after_first  # first_each_round: once only

    engine, me, foe = run(Position(x=3, y=6, z=0))
    assert me.position == Position(x=3, y=6, z=0)
    assert not [z for z in engine.state.zones.values() if z.active]  # still in reach: no zone


def test_odrc13f1_court_suppression_only_against_the_caster():
    # OLDDATAODRC13F1 (review finding 2): Court's "cannot benefit from invisibility against
    # you" masks Hidden/Invisible only for the zone owner who cast it, never for an ally.
    from combat import zones as zones_mod

    engine = _move_engine()
    caster = engine.state.actors[MOVE_MOVER]
    ally = engine.state.actors[AN]
    foe = engine.state.actors[LEE]
    caster.position, ally.position, foe.position = Position(x=5, y=5, z=0), Position(x=5, y=6, z=0), Position(x=6, y=5, z=0)
    engine._apply_condition(foe, "condition:typed.invisible", "test:court", MOVE_MOVER,
                            expires_on="UNTIL_REMOVED", data={})
    engine._apply_condition(foe, zones_mod.ZONE_EFFECT, "test:court", MOVE_MOVER,
                            expires_on="UNTIL_REMOVED", data={"rule": {"suppress_hide_invisibility_against_source": True}})
    assert senses.perceives(engine, caster, foe) is True
    assert senses.perceives(engine, ally, foe) is False
    engine._apply_condition(foe, "condition:typed.hidden", "test:court", MOVE_MOVER,
                            expires_on="UNTIL_REMOVED", data={})
    for bearer_id, condition_id in ((foe.entity_id, "condition:typed.invisible"),
                                    (foe.entity_id, "condition:typed.hidden")):
        iid = next(i for i, c in foe.conditions.items() if c.condition_id == condition_id)
        masked_for_caster = zones_mod.visible_residue(engine, caster, foe) or {}
        assert iid in masked_for_caster.get(bearer_id, set()), condition_id
        masked_for_ally = zones_mod.visible_residue(engine, ally, foe) or {}
        assert iid not in masked_for_ally.get(bearer_id, set()), condition_id


def test_odrc13f1_ash_court_suppresses_hide_for_every_viewer_but_not_invisibility():
    # OLDDATAODRC13F2 (review finding 2): Court of the Last Ember prints only "cannot Hide unless
    # behind Total Cover" (03_ash.md) -- area-wide Hide suppression any viewer benefits from, with no
    # invisibility clause, so its caster gains no invisibility piercing. Its typed row carries the
    # area-wide suppress_hide key, never the Shadow Court's owner-scoped one.
    from combat import zones as zones_mod

    ash_zone = _rider_rows("tianxia.talent.ash.court_of_the_last_ember_ash_domain", "zone")[0]
    ash_hostile = next(ins["rule"] for ins in ash_zone["inside"] if ins["who"] == "hostile")
    assert ash_hostile.get("suppress_hide") is True
    assert "suppress_hide_invisibility_against_source" not in ash_hostile
    assert "suppress_hide_invisibility" not in ash_hostile

    engine = _move_engine()
    caster = engine.state.actors[MOVE_MOVER]
    ally = engine.state.actors[AN]
    foe = engine.state.actors[LEE]
    caster.position, ally.position, foe.position = Position(x=5, y=5, z=0), Position(x=5, y=6, z=0), Position(x=6, y=5, z=0)
    engine._apply_condition(foe, "condition:typed.hidden", "test:ash-court", MOVE_MOVER,
                            expires_on="UNTIL_REMOVED", data={})
    engine._apply_condition(foe, "condition:typed.invisible", "test:ash-court", MOVE_MOVER,
                            expires_on="UNTIL_REMOVED", data={})
    engine._apply_condition(foe, zones_mod.ZONE_EFFECT, "test:ash-court", MOVE_MOVER,
                            expires_on="UNTIL_REMOVED", data={"rule": {"suppress_hide": True}})
    hidden_iid = next(i for i, c in foe.conditions.items() if c.condition_id == "condition:typed.hidden")
    invisible_iid = next(i for i, c in foe.conditions.items() if c.condition_id == "condition:typed.invisible")
    for viewer in (caster, ally):
        masked = zones_mod.visible_residue(engine, viewer, foe) or {}
        assert hidden_iid in masked.get(foe.entity_id, set()), viewer.entity_id
        assert invisible_iid not in masked.get(foe.entity_id, set()), viewer.entity_id


def test_odrc13f1_mantle_opportunity_disadvantage():
    # OLDDATAODRC13F1 (review finding 3): Shadow Mantle's rider-parked opportunity clause runs through
    # the target-side opportunity mode reader.
    engine = _move_engine()
    mover, lee = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    rows = _move_rows("tianxia.talent.shadow.shadow_ambush_binding_lurks#shadow_mantle")
    typed_executor.run_effects(_move_context(engine, mover, lee),
                               [r for r in rows if r.get("type") == "disadvantage"])
    from combat.native_reactions import opportunity_attack_mode_against_target

    probe = SimpleNamespace(engine=engine, actor=lee)
    assert opportunity_attack_mode_against_target(probe, mover) is None  # inert outside an OA window
    engine._typed_oa_attacker = LEE
    assert opportunity_attack_mode_against_target(probe, mover) == "DISADVANTAGE"
    engine._typed_oa_attacker = None


def test_odrc13f1_staff_stance_hit_rider_damages_and_knocks_once_per_turn():
    # OLDDATAODRC13F1 (review finding 3): a staff hit under the stance deals +2d6 and knocks
    # the target 10 feet, once per turn (combat/stances.py hit riders).
    from combat import stances

    engine = _move_engine()
    mover, lee = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    mover.position, lee.position = Position(x=5, y=5, z=0), Position(x=6, y=5, z=0)
    engine.state.actors[AN].position = Position(x=15, y=15, z=0)
    stance_row = next(r for r in _move_rows("tianxia.talent.monkey_style.cloud_skipping_step_staff_of_the_laughing_sage#staff_of_the_laughing_sage")
                      if r.get("type") == "stance")
    ctx = _move_context(engine, mover, lee)
    typed_executor.run_effects(ctx, [stance_row])
    assert stances.active(mover), "the stance itself must be on the user before its hit rider can run"

    def hit():
        hit_ctx = ctx.on_hit_context(lee, typed={**ctx.typed, "source": "tianxia.mortal.weapon.gun",
                                                 "weapon": {"damage": {"count": 1, "sides": 8, "modifier": 0}}})
        stances.after_hit(hit_ctx, lee, kind="weapon")

    hp_before, x_before = lee.current_hp + lee.temporary_hp, lee.position.x
    hit()
    dealt = hp_before - (lee.current_hp + lee.temporary_hp)
    assert 2 <= dealt <= 12, dealt
    assert lee.position.x > x_before  # knocked away from the mover
    hp_after, position_after = lee.current_hp + lee.temporary_hp, lee.position
    hit()
    assert lee.current_hp + lee.temporary_hp == hp_after and lee.position == position_after


def test_odrc13f1_step_behind_grants_the_next_attack_advantage():
    # OLDDATAODRC13F1 (review finding 3): Step Behind's paid modifier grants Advantage on
    # the next attack roll through the general attack-mode modifier.
    engine = _move_engine()
    mover, lee = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    row = next(r for r in _move_rows("tianxia.talent.shadow.shadow_ambush_binding_lurks#step_behind_the_body") if r.get("type") == "advantage")
    typed_executor.run_effects(_move_context(engine, mover, lee), [row])
    assert any(m.target_field == "attack_mode" and m.value == "ADVANTAGE" for m in mover.modifiers.values())


def test_odrc13f1_staff_reach_scales_at_cl_11():
    # OLDDATAODRC13F1 (review finding 3): the staff reach variant is +5 feet at CL 5 and
    # +10 feet at CL 11 (feet_by_cl in combat/attack_reach.py).
    kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.gun", "name": "Gun (Staff)",
                                       "quantity": 1, "wielded": True}]}}
    for cl, feet, total in ((5, 5, 15), (11, 10, 20)):
        bundle = compile_character(sheet(["tianxia.talent.monkey_style.cloud_skipping_step_staff_of_the_laughing_sage"], cl=cl, kit=kit),
                                   actor_id=ME)
        engine = Gate2Engine(ROOT, match_seed=f"ODRC13F1-STAFF{cl}", typed_bundles=(bundle,),
                             roster_setup={"primary_actor_ids": [ME, AN],
                                           "team_by_actor": {ME: "team:a", AN: "team:b"},
                                           "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 12, "y": 6}}})
        variants = [a for a in engine.action_catalog.values()
                    if a.owner_id == ME and f".reach_{feet}." in a.source_definition_id]
        assert variants and all(a.range_ft == total for a in variants), (
            cl, [(a.source_definition_id, a.range_ft) for a in variants])
def test_olddataodrc15_rows_carry_the_bible_forms():
    # OLDDATAODRC15/F1 (riders_lane10, Bible-only switch): the kept records carried legacy
    # numbers and dead rows (music_mark, shadow_grasping, the poison menu) that no engine
    # kind on main reads. Printed amounts now ride general rows and are exercised in play
    # below, not only as data shape. Nine records (rallying_song, shared_measure,
    # soul_stirring_refrain, war_song, virulent_presence, halo_of_the_merciful_sovereign,
    # heavenly_radiance, shadow_lurk, shadow_ward) were stopped in F1: their remaining
    # combat clauses have no general form on main, so they stay exactly as main has them
    # until a general form exists. No other test asserts the kept rows (git grep: only
    # heavenly_radiance flight and radiant_aegis targeting touch them).
    import copy

    authority = json.loads(MOVE_AUTHORITY.read_text())["mechanics"]
    def mech(mid):
        return authority[mid]
    def costs(mid):
        return [(c.get("resource"), c.get("amount")) for group in mech(mid).get("cost") or [] for c in group]
    def rider_text(mid):
        return " ".join(mech(mid).get("riders") or []) + " " + str(mech(mid).get("notes") or "")

    for mid in ("tianxia.talent.music.choruses_echoes_counter_harmonies#lullaby_of_settled_breath", "tianxia.talent.shadow.grasping_silhouette_imprint_1_cp_on_shadow_mark"):
        types = {r.get("type") for r in _move_rows(mid)}
        assert not types & {"music_mark", "shadow_grasping", "menu"}, (mid, types)
    # Player-facing rider text states the effect; it never carries pipeline workflow.
    for mid in ("tianxia.talent.force.immovable_anchor_pressure_sense#pressure_sense", "tianxia.talent.music.choruses_echoes_counter_harmonies#lullaby_of_settled_breath",
                "tianxia.talent.shadow.grasping_silhouette_imprint_1_cp_on_shadow_mark"):
        assert "STOPPED" not in rider_text(mid) and "Karpal" not in rider_text(mid), mid
    assert "crossed, struck, or broken" in rider_text("tianxia.talent.force.immovable_anchor_pressure_sense#pressure_sense")

    lullaby = mech("tianxia.talent.music.choruses_echoes_counter_harmonies#lullaby_of_settled_breath")
    assert costs("tianxia.talent.music.choruses_echoes_counter_harmonies#lullaby_of_settled_breath") == [("cp", 2)]
    assert lullaby["area"]["shape"] == "sphere" and lullaby["area"]["size_ft"] == 15
    lullaby_save = next(r for r in _move_rows("tianxia.talent.music.choruses_echoes_counter_harmonies#lullaby_of_settled_breath")
                        if r.get("type") == "save" and r.get("ability") == "wis")
    assert {r.get("type") for r in lullaby_save["on_fail"]} == {"speed", "reaction_denied", "disadvantage"}
    assert next(r for r in lullaby_save["on_fail"] if r.get("type") == "speed").get("halved") is True

    assert costs("tianxia.talent.radiance.foundation_exorcism_dawn_arts#radiant_aegis_of_the_heart") == [("cp", 2)]
    aegis_res = _rider_rows("tianxia.talent.radiance.foundation_exorcism_dawn_arts#radiant_aegis_of_the_heart", "resistance", applies_to="target")
    assert len(aegis_res) == 1
    assert {str(d).lower() for d in aegis_res[0].get("damage_types")} == {"necrotic", "psychic"}
    aegis_imm = _rider_rows("tianxia.talent.radiance.foundation_exorcism_dawn_arts#radiant_aegis_of_the_heart", "immunity", applies_to="target")
    assert len(aegis_imm) == 1 and set(aegis_imm[0].get("conditions")) == {"frightened", "possession"}
    aegis_adv = _rider_rows("tianxia.talent.radiance.foundation_exorcism_dawn_arts#radiant_aegis_of_the_heart", "advantage", applies_to="target")
    assert any("curse" in ((r.get("roll_target") or {}).get("against") or []) for r in aegis_adv)

    grasping = mech("tianxia.talent.shadow.grasping_silhouette_imprint_1_cp_on_shadow_mark")
    assert grasping["modifier"]["targets"] == ["Shadow Mark"]
    grasping_save = next(r for r in _move_rows("tianxia.talent.shadow.grasping_silhouette_imprint_1_cp_on_shadow_mark")
                         if r.get("type") == "save" and r.get("ability") == "dex")
    assert any(r.get("condition") == "restrained" for r in grasping_save["on_fail"])

    fang = next(r for r in _move_rows("tianxia.talent.shadow.shadow_fang") if r.get("type") == "attack")
    fang_dmg = next(r for r in fang["on_hit"] if r.get("type") == "damage")
    assert fang_dmg["dice_by_cl"] == [[1, 4, 1, 8], [5, 9, 2, 8], [10, 14, 3, 8], [15, 20, 4, 8]]
    assert not any(r.get("type") == "mark" for r in fang.get("on_miss") or [])

    def run_save(engine, row, save_dc, rolls):
        me, foe = engine.state.actors[ME], engine.state.actors[FOE]
        action = next(iter(engine.action_catalog.values()))
        numbers = {"pb": 4, "save_dc": save_dc, "attack_bonus": 8, "key_mod": 2, "cl": 10}
        ctx = typed_executor.Context(engine, me, action, None, {"numbers": numbers}, [foe], foe, {})
        script(engine, rolls)
        typed_executor.run_effects(ctx, [copy.deepcopy(row)])
        return foe

    # In play the lullaby save lands its printed effects on a failed Wis save, and nothing on a success.
    foe = run_save(duel(["tianxia.talent.music.choruses_echoes_counter_harmonies#lullaby_of_settled_breath"], seed="ODRC15-LULLABY"),
                   lullaby_save, 30, [1])
    assert any(m.target_field == "speed_halved" for m in foe.modifiers.values())
    assert any("reaction_denied" in c.condition_id for c in foe.conditions.values())
    assert any(m.target_field == "attack_mode" and m.value == "DISADVANTAGE" for m in foe.modifiers.values())
    foe = run_save(duel(["tianxia.talent.music.choruses_echoes_counter_harmonies#lullaby_of_settled_breath"], seed="ODRC15-LULLABY-OK"),
                   lullaby_save, 10, [20])
    assert not any(m.target_field == "speed_halved" for m in foe.modifiers.values())

    # In play the aegis general rows land on the protected ally.
    engine = _move_engine()
    mover, ally = engine.state.actors[MOVE_MOVER], engine.state.actors[AN]
    typed_executor.run_effects(_move_context(engine, mover, ally), [*aegis_res, *aegis_imm])
    assert {"NECROTIC", "PSYCHIC"} <= {str(m.value).upper() for m in ally.modifiers.values()
                                       if m.target_field == "damage_resistance"}
    assert any(m.target_field == "condition_immunity" and m.value == "frightened"
               for m in ally.modifiers.values())

    # Grasping Silhouette prints "when you apply Shadow Mark (+1 CP)": Shadow Mark is a mark
    # inside abilities, not an ability itself, so compiling a character who knows both must
    # offer the +1 CP variant on the mark-producing actions, with its Dex save riding where
    # the mark lands (OLDDATAODRC15F1R finding 1: at the top level the save fired even on a
    # miss, when no mark was ever applied). The variant itself runs below: miss, hit-fail, hit-success.
    sheet = {
        "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation",
                     "key_ability": "INT"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14},
            "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
            "technique_save_dc": 15, "technique_attack_bonus": 7,
        },
        "aspects_and_talents": {"learned_talent_record_ids": [
            "tianxia.talent.shadow.shadow_fang", "TAL_SHADOW_SECOND_SILHOUETTE",
            "tianxia.talent.shadow.grasping_silhouette_imprint_1_cp_on_shadow_mark"]},
    }
    bundle = compile_character(sheet, actor_id="actor:factory.odrc15", typed_authority={"mechanics": authority})
    report = next(r for r in bundle["modifiers"] if r["name"] == "Grasping Silhouette")
    assert {"Shadow Fang", "Second Silhouette: Willing Creature",
            "Second Silhouette: Unwilling Creature"} <= set(report["targets"]), report["targets"]
    assert not report["not_automated_targets"]

    def variant_named(name):
        return next(a for a in bundle["action_catalog"] if a["display_name"] == name)

    def variant_effects(name):
        return variant_named(name)["parameters"]["typed"]["effects"]

    def nested_save(rows):
        save = next(r for r in rows if r.get("type") == "save")
        assert save["ability"] == "dex"
        assert any(r.get("condition") == "restrained" for r in save["on_fail"])
        return save

    variant = variant_named("Shadow Fang + Grasping Silhouette")
    assert variant["parameters"]["typed"]["modifier"]["id"] == "tianxia.talent.shadow.grasping_silhouette_imprint_1_cp_on_shadow_mark"
    assert [amount for _resource, amount in variant["costs"]] == [1]
    variant_effects_all = variant["parameters"]["typed"]["effects"]
    assert not any(e.get("type") == "save" for e in variant_effects_all)  # the save is not top-level
    fang_attack = next(e for e in variant_effects_all if e.get("type") == "attack")
    assert [r.get("type") for r in fang_attack["on_hit"]] == ["damage", "mark", "save"]
    nested_save(fang_attack["on_hit"])
    unwilling_attack = next(e for e in variant_effects("Second Silhouette: Unwilling Creature + Grasping Silhouette")
                            if e.get("type") == "attack")
    assert [r.get("type") for r in unwilling_attack["on_hit"]] == ["mark", "save"]
    nested_save(unwilling_attack["on_hit"])
    willing_row = next(e for e in variant_effects("Second Silhouette: Willing Creature + Grasping Silhouette")
                       if e.get("type") == "choose_willing")
    assert [r.get("type") for r in willing_row["effects"]] == ["mark", "save"]
    nested_save(willing_row["effects"])

    from tests.h1_support import use

    def run_variant(save_dc, rolls, seed):
        # The compiled variant itself, taken as a menu action in a duel (h1_support.use), so the
        # attack roll, its on_hit branch and the nested save all run through the shipped path.
        engine = duel(["tianxia.talent.shadow.shadow_fang",
                       "tianxia.talent.shadow.grasping_silhouette_imprint_1_cp_on_shadow_mark"], seed=seed, dc=save_dc)
        script(engine, rolls)
        use(engine, "Shadow Fang + Grasping Silhouette", FOE)
        return engine.state.actors[FOE]

    # Miss: no mark lands, so no Grasping save either -- no Restrained, no Speed change.
    foe = run_variant(30, [1] * 24, "ODRC15-GRASP-MISS")
    assert not typed_executor.bears_mark(foe, ME, "Shadow Mark")
    assert not any("restrained" in c.condition_id for c in foe.conditions.values())
    assert not any(m.target_field == "speed_ft" and m.value == -10 for m in foe.modifiers.values())
    # Hit legs script every die with one value, so rolls the shipped path makes before the
    # attack (menu generation included) cannot consume the single intended hit roll and turn
    # the attack into a miss (F2R finding 1: [15] + [1] * 24 left the attack reading a 1).
    # 15 hits AC 10 at +8 and fails the DC 30 Dex save even at the foe's +4 (19 < 30); 19 hits
    # AC 10 without a natural 20 and makes the DC 10 Dex save (23 >= 10). Damage dice cap at
    # their size (3d8 + 2 keys at most 26 against the foe's 55 HP), so the mark and save still run.
    # Hit, failed Dex save: the mark lands and the target is Restrained.
    foe = run_variant(30, [15] * 40, "ODRC15-GRASP-HITFAIL")
    assert typed_executor.bears_mark(foe, ME, "Shadow Mark")
    assert any("restrained" in c.condition_id for c in foe.conditions.values())
    # Hit, successful Dex save: the mark still lands and Speed drops instead.
    foe = run_variant(10, [19] * 40, "ODRC15-GRASP-HITSAVE")
    assert typed_executor.bears_mark(foe, ME, "Shadow Mark")
    assert not any("restrained" in c.condition_id for c in foe.conditions.values())
    assert any(m.target_field == "speed_ft" and m.value == -10 for m in foe.modifiers.values())


def test_engpush337_ten_thousand_lantern_road_allies_ignore_difficult_terrain():
    # ENGPUSH337: the printed bullet "Allies ignore difficult terrain" now rides the general
    # ignore_difficult condition (the Cloud Immortal / Waterfall Stance form, ally recipients,
    # one minute matching the field). The bullet's other half (move 15 feet without provoking at
    # the start of their turns) and the Lanterns-connected, lower-CL, Passage-cost, Guide the
    # Traveler, Flame Refuses Extinction and Ten Thousand Revelations clauses stay GM riders:
    # no existing dispatched kind carries their timing, recipient or scope.
    from combat import motion

    mechanic_id = "tianxia.subpath.qi.lantern_keeper.feature.ten_thousand_lantern_road"
    rows = _rider_rows(mechanic_id, "condition", condition="ignore_difficult", applies_to="ally")
    assert len(rows) == 1 and rows[0]["duration"] == "one_minute"
    from combat.status_text import printed_rules

    printed = printed_rules()[mechanic_id]
    assert "Allies ignore difficult terrain" in printed
    assert "may move 15 feet without provoking at the start of their turns" in printed
    assert "Guide the Traveler" in printed
    assert "Flame Refuses Extinction" in printed

    engine = _move_engine()
    mover, ally, foe = (engine.state.actors[key] for key in (MOVE_MOVER, AN, LEE))
    assert motion.ignores_difficult(engine, ally) is False
    typed_executor.run_effects(_move_context(engine, mover, ally), rows)
    assert motion.ignores_difficult(engine, ally) is True
    assert any(row.get("ignore_difficult") for row in typed_executor.condition_rules(ally, engine=engine))
    assert motion.ignores_difficult(engine, foe) is False


# NAMEDSTATE1D: per-ability named states now run as the general state / if_state pair (combat/ext/states.py), one
# table row per retyped state. The printed form comes from the pinned Bible; the sibling benefit is what its own row
# grants. The reader is a synthetic setup action, so the checked behaviour is the state, not an ability's add-on.
BIBLE = ROOT / "authority" / "bible"
NAMED_STATES = [
    {
        "talent": "TAL_WAX_LIVING_WAX_FORM",
        "aspect": "tianxia.aspect.wax",
        "cl": 10,
        "activate": "Living Wax Form: Set Body",
        "state": "condition:typed.state.living_wax_form",
        "also": "condition:typed.state.living_wax_form_set_body",
        "bible": ("02_aspects_of_the_dao/80_wax.md", "Duration:** 1 minute (no Concentration)"),
        "temporary_hp": 30,  # Set Body: 3 × your Cultivation Level at CL 10
        "modifiers": [],
    },
    {
        "talent": "tianxia.talent.blood.scarlet_mist_form_blood_river_passage#scarlet_mist_form",
        "aspect": "tianxia.aspect.blood",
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


@pytest.mark.slow
def test_named_states_are_held_read_and_expire_at_the_printed_duration(tmp_path):
    from tests.auto_worker1_support import LEFT, RIGHT, act, fight, reload, settle, turn

    for row in NAMED_STATES:
        bible_file, printed = row["bible"]
        assert printed in (BIBLE / bible_file).read_text(encoding="utf-8")

        folder = tmp_path / _named_state(row["state"])
        folder.mkdir()
        combat, table, mid = fight(
            folder, [row["talent"]], aspects=[row["aspect"]], cl=row["cl"], maximum_rounds=30,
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
_NAMED_C_MANTLE = "tianxia.talent.destruction.persistent_blast_shapes#calamity_mantle"
_NAMED_C_JOINT_LOCK = "tianxia.subpath.body.mantis_style.feature.joint_lock"
_NAMED_C_SHUT_GATE = "tianxia.talent.pressure_points.sovereign_meridian_techniques#shut_the_heaven_gate"
_NAMED_C_SINGULARITY = "tianxia.talent.gravity.singularity_seed_local_down_black_star_grip_field_arts#singularity_seed"
_NAMED_C_MOUNTAIN_STEP = "tianxia.talent.gravity.weight_arts_counters#mountain_crushing_step"
_NAMED_C_EYE_WATERING = "tianxia.talent.pressure_points.eye_watering_point"
_NAMED_C_JOINT_SEAL = "tianxia.talent.pressure_points.seal_talents_consume_1_point_on_target#joint_seal"
_NAMED_C_WEAK_PULSE = "tianxia.talent.pressure_points.weak_pulse_point"
_NAMED_C_INTERCEPTING = "tianxia.talent.pressure_points.counterpoints_diagnostics#intercepting_tap"
_NAMED_C_RETALIATORY = "tianxia.talent.pressure_points.counterpoints_diagnostics#retaliatory_nerve"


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


def _probe_named_c_singularity_seed_bible_damage_and_enemies_only():
    import copy

    mechanics = _named_c_mechanics()
    save = mechanics[_NAMED_C_SINGULARITY]["effects"][0]
    # Target filtering (enemies only, no chosen recipients) stays a data assert: a 1v1 duel
    # has no second creature whose exclusion could be shown in play. The damage and the
    # Restrained consequence run through the executor below.
    assert save["applies_to"] == "enemies_in_area"
    assert not _named_c_rows(mechanics, _NAMED_C_SINGULARITY, "rider_choose_area_recipients")
    engine = duel([_NAMED_C_SINGULARITY], seed="ODRC26-SING")
    ctx, _me, foe = _named_c_ctx(engine, mechanics[_NAMED_C_SINGULARITY]["duration"])
    fail_rows = [copy.deepcopy(row) for row in save["on_fail"] if row["type"] in ("damage", "condition")]
    script(engine, [1] * 8)
    before = foe.current_hp
    typed_executor.run_effects(ctx, fail_rows)
    assert foe.current_hp == before - 8  # scripted 8d6 Force, every die a 1
    assert any("restrained" in c.condition_id for c in foe.conditions.values())


def _probe_named_c_mountain_crushing_step_choice_menu():
    import copy

    mechanics = _named_c_mechanics()
    save = mechanics[_NAMED_C_MOUNTAIN_STEP]["effects"][0]["on_hit"][0]
    assert save["type"] == "save" and [row["type"] for row in save["on_fail"]] == ["rider_menu"]
    engine = duel([_NAMED_C_MOUNTAIN_STEP], seed="ODRC26-MOUNT")
    ctx, _me, foe = _named_c_ctx(engine, mechanics[_NAMED_C_MOUNTAIN_STEP]["duration"])
    script(engine, [1])  # the Strength save fails against the ctx DC
    before = (foe.position.x, foe.position.y)
    typed_executor.run_effects(ctx, [copy.deepcopy(save)])
    # The unanswered menu takes its first option (Prone): the target falls but is not also pushed.
    assert any("prone" in c.condition_id for c in foe.conditions.values())
    assert (foe.position.x, foe.position.y) == before


def _probe_named_c_eye_watering_point_typed_disadvantage():
    import copy

    mechanics = _named_c_mechanics()
    rows = mechanics[_NAMED_C_EYE_WATERING]["effects"]
    # The ranged/past-10-ft attack clause is stopped (no scoped form): no attack roll_target
    # row may return, because block_advantage would store it as an unconditional NEXT_ATTACK.
    assert not any((row.get("roll_target") or {}).get("kind") == "attack" for row in rows)
    assert not _named_c_rows(mechanics, _NAMED_C_EYE_WATERING, "pp_eye_watering")
    engine = duel([_NAMED_C_EYE_WATERING], seed="ODRC26-EYE")
    ctx, _me, foe = _named_c_ctx(engine, mechanics[_NAMED_C_EYE_WATERING]["duration"])
    typed_executor.run_effects(ctx, copy.deepcopy(rows))
    checks = [c for c in foe.conditions.values() if "check_mode" in c.condition_id]
    assert checks and checks[0].data["rule"]["check_mode"] == {"Perception": "DISADVANTAGE"}
    assert not _named_c_modifiers(foe, "attack_mode")  # a nearby melee attack is untouched


def _probe_named_c_joint_seal_no_success_penalty():
    import copy

    mechanics = _named_c_mechanics()
    save = mechanics[_NAMED_C_JOINT_SEAL]["effects"][0]
    assert not save.get("on_success")  # no success rows exist to run; the runs below prove none fire
    engine = duel([_NAMED_C_JOINT_SEAL], seed="ODRC26-JOINT")
    ctx, _me, foe = _named_c_ctx(engine, mechanics[_NAMED_C_JOINT_SEAL]["duration"])
    script(engine, [20])  # the Strength save succeeds
    typed_executor.run_effects(ctx, [copy.deepcopy(save)])
    assert not _named_c_modifiers(foe, "speed_ft") and not _named_c_modifiers(foe, "speed_halved")
    assert not any("disarmed" in c.condition_id for c in foe.conditions.values())
    script(engine, [1])  # a failed save answers the limb menu with its first option (leg)
    typed_executor.run_effects(ctx, [copy.deepcopy(save)])
    assert _named_c_modifiers(foe, "speed_halved")


def _probe_named_c_counterpoint_hit_attack_without_fake_point():
    # OLDDATAODRC26F1: "apply 1 Point" on a counterpoint hit is stopped (choosing and applying a
    # known Point talent has no general form on main), so the reactions keep only their attack.
    # The attacks run in play below; a generic Pressure Point mark must not appear instead.
    import copy

    mechanics = _named_c_mechanics()
    for mid, seed in ((_NAMED_C_INTERCEPTING, "ODRC26-TAP"), (_NAMED_C_RETALIATORY, "ODRC26-RET")):
        attack = mechanics[mid]["effects"][0]
        assert attack["type"] == "attack" and not attack.get("on_hit"), mid
        assert not [row for row in _named_c_walk(mechanics[mid]) if str(row.get("type") or "").startswith("pp_")], mid
        engine = duel([mid], seed=seed)
        me, foe = engine.state.actors[ME], engine.state.actors[FOE]
        action = next(a for a in engine.action_catalog.values() if a.owner_id == ME)
        typed = {"numbers": {"pb": 4, "key_mod": 2, "cl": 10, "attack_bonus": 8},
                 "weapon": {"damage": {"count": 1, "sides": 6, "modifier": 0}, "damage_type": "SLASHING"},
                 "duration": {"kind": "instant"}}
        ctx = typed_executor.Context(engine, me, action, None, typed, [foe], foe, {})
        script(engine, [20] * 40)  # every die a 20 (capped by sides): the attack hits
        before = foe.current_hp + foe.temporary_hp
        typed_executor.run_effects(ctx, [copy.deepcopy(attack)])
        assert foe.current_hp + foe.temporary_hp < before, mid
        assert not any("pressure_point" in c.condition_id for c in foe.conditions.values()), mid


def _probe_retype3_face_strike_physiology_gate_and_darkness_zone_row():
    # RETYPE3: Face Strike's printed face/eyes immunity is the general forbids_physiology gate
    # (vulnerable_face trait); the dead needle_face_strike_mark row is gone and the Utilize
    # clause stays a rider. Darkness states heavy obscurement and the supported area scope.
    import copy

    mechanics = _named_c_mechanics()
    face = mechanics["tianxia.talent.the_piercing_needle.exploit_talents_apply_1_exploit_per_fatal_thrust#face_strike"]
    save = face["effects"][0]
    assert save["type"] == "save" and save["ability"] == "dex"
    assert save["forbids_physiology"] == {"any": ["vulnerable_face"]}
    assert "needle_face_strike_mark" not in json.dumps(face["effects"])
    assert [row["type"] for row in save["on_fail"]] == ["condition"]
    assert save["on_fail"][0]["condition"] == "blinded"
    line = roll_clause("02_aspects_of_the_dao/49_the_piercing_needle.md", "Face Strike")
    assert "Utilize" in line and "Blinded" in line
    traits = json.loads((ROOT / "combat/rules/creature_physiology.json").read_text())["traits"]
    assert "vulnerable_face" in traits
    zone = next(row for row in mechanics["DARK_BASE_DARKNESS"]["effects"] if row["type"] == "zone")
    assert zone["applies_to"] == "creatures_in_area" and zone["obscured"] == "heavy" and zone["mundane"] is False
    engine = duel(["tianxia.talent.the_piercing_needle.exploit_talents_apply_1_exploit_per_fatal_thrust#face_strike"], seed="RETYPE3-FACE")
    me = engine.state.actors[ME]
    foe_actor = engine.state.actors[FOE]
    numbers = {"pb": 4, "save_dc": 30, "attack_bonus": 8, "key_mod": 2, "cl": 10}

    def run_face_strike():
        action = next(iter(engine.action_catalog.values()))
        ctx = typed_executor.Context(engine, me, action, None, {"numbers": dict(numbers)}, [foe_actor], foe_actor, {})
        typed_executor.run_effects(ctx, [copy.deepcopy(save)])

    foe_actor.creature_types = (*foe_actor.creature_types, "physiology:vulnerable_face:0")
    run_face_strike()
    assert not any("blinded" in c.condition_id for c in foe_actor.conditions.values())
    foe_actor.creature_types = tuple(t for t in foe_actor.creature_types if not t.startswith("physiology:"))
    script(engine, [1])
    run_face_strike()
    assert any("blinded" in c.condition_id for c in foe_actor.conditions.values())


def _probe_retype256_awe_before_violence_declaration_bar():
    # ENGPUSH256: Awe Before Violence's printed declaration save is the general declare_save
    # bar on a self aura (combat/relations): vs source, perception, immune until the source's
    # next turn, three passes to scene immunity. A failed save loses the attack (loss-only
    # bar); choosing a different legal target and the damage ending stay riders.
    import copy

    from combat import relations
    from combat.effect_eligibility import resist_ability_CONDITION as RESIST

    mechanics = _named_c_mechanics()
    awe = mechanics["tianxia.talent.beauty.awe_before_violence_beauty_in_motion#awe_before_violence"]
    assert awe["typing_status"] == "reviewed_final" and awe["coverage"] == "CORE_WITH_RIDERS", awe.get("coverage")
    row = awe["effects"][0]
    assert row["type"] == "condition" and row["condition"] == "awe_before_violence" and row["applies_to"] == "self"
    assert row["duration"] == "concentration"
    bar = row["condition_data"]["bar"]["declare_save"]
    assert bar == {"ability": "wis", "vs": "source", "perception": True,
                   "immune_until": "start_of_source_next_turn", "passes": 3}, bar
    conditions = json.loads((ROOT / "combat/rules/typed_conditions.json").read_text())["conditions"]
    assert conditions["awe_before_violence"]["pill_tone"] == "beneficial"

    engine = duel(["tianxia.talent.beauty.awe_before_violence_beauty_in_motion#awe_before_violence"], seed="RETYPE256-AWE")
    me = engine.state.actors[ME]
    foe = engine.state.actors[FOE]
    action = next(a for a in engine.action_catalog.values() if a.owner_id == ME)
    typed = {"numbers": {"pb": 4, "cl": 10, "save_dc": 16},
             "source": "tianxia.talent.beauty.awe_before_violence_beauty_in_motion#awe_before_violence",
             "duration": {"kind": "minutes", "amount": 1, "concentration": True}}
    ctx = typed_executor.Context(engine, me, action, None, typed, [me], me, {})
    typed_executor.run_effects(ctx, [copy.deepcopy(row)])
    held = [c for c in me.conditions.values() if c.condition_id == "condition:typed.awe_before_violence"]
    assert held and held[0].expires_on == "CONCENTRATION_END", held
    rule = held[0].data["bar"]["declare_save"]
    assert rule["dc"] == 16 and rule["resists"] == "tianxia.talent.beauty.awe_before_violence_beauty_in_motion#awe_before_violence", rule

    def declare():
        return relations.declaration_redirect(engine, foe, me, None,
                                              {"source_id": "action:probe_attack", "attack_index": 1, "range_ft": 5})

    def fresh_foe_turn():
        for _ in range(6):
            if engine.state.current_actor_id == FOE and not any(k.startswith("bar_rule:") for k in foe.turn_flags):
                return
            engine.end_turn()
        raise AssertionError("foe turn never came round")

    # Failed save: the declared attack is lost, and only that attack.
    script(engine, [1])
    assert declare() is None
    loss = relations.declare(engine, foe, me, None, {"source_id": "action:probe_attack", "attack_index": 1})
    assert loss and loss["force_miss"] is True, loss

    # Successful saves: immune until the source's next turn is over; the third pass makes
    # the creature immune for the rest of the fight (the printed 24 hours).
    for expected in (1, 2, 3):
        fresh_foe_turn()
        script(engine, [20])
        assert declare() is None
        passes = [c for c in foe.conditions.values() if c.condition_id == relations.PASSES]
        assert passes and passes[-1].data["count"] == expected, passes
        immune = [c for c in foe.conditions.values() if c.condition_id == RESIST]
        assert immune and immune[-1].data["ability"] == "tianxia.talent.beauty.awe_before_violence_beauty_in_motion#awe_before_violence", immune
        assert immune[-1].expires_on == ("UNTIL_REMOVED" if expected == 3 else "START_OF_SOURCE_NEXT_TURN"), immune


NAMED_STATE_C_PROBES = (
    ("retype256_awe_before_violence_declaration_bar", _probe_retype256_awe_before_violence_declaration_bar),
    ("retype3_face_strike_physiology_gate_and_darkness_zone_row", _probe_retype3_face_strike_physiology_gate_and_darkness_zone_row),
    ("a_state_is_set_read_by_if_state_and_ends_at_the_printed_time", _probe_named_c_state_pair_sets_reads_and_expires),
    ("calamity_mantle_state_ends_when_concentration_ends", _probe_named_c_mantle_state_ends_when_concentration_ends),
    ("joint_lock_restraint_keeps_its_printed_duration", _probe_named_c_joint_lock_restraint_keeps_its_duration),
    ("press_mark_reaches_a_willing_target_without_a_save", _probe_named_c_press_mark_reaches_a_willing_target_without_a_save),
    ("shut_the_heaven_gate_failed_and_successful_save_rows", _probe_named_c_shut_the_heaven_gate_failed_and_successful_save_rows),
    ("singularity_seed_bible_damage_and_enemies_only", _probe_named_c_singularity_seed_bible_damage_and_enemies_only),
    ("mountain_crushing_step_choice_menu", _probe_named_c_mountain_crushing_step_choice_menu),
    ("eye_watering_point_typed_disadvantage", _probe_named_c_eye_watering_point_typed_disadvantage),
    ("joint_seal_no_success_penalty", _probe_named_c_joint_seal_no_success_penalty),
    ("counterpoint_hit_attack_without_fake_point", _probe_named_c_counterpoint_hit_attack_without_fake_point),
)


@pytest.mark.parametrize("case,probe", NAMED_STATE_C_PROBES, ids=[case for case, _ in NAMED_STATE_C_PROBES])
def test_named_state_c_rows_behave_by_id(case, probe):
    probe()


def test_weak_pulse_point_reduces_next_temp_hp_then_healing_at_the_table(tmp_path):
    # OLDDATAODRC26F1: the printed next healing *or Temp HP* reduction (PB + key mod) must cut a
    # real Temp HP grant at the table, be spent by it, and leave the following healing whole.
    # OLDDATAODRC26F2: a standing healing reduction and a next-healing-only reduction ride along;
    # the Temp HP grant is cut only by the Weak Pulse row and spends only that row, while both
    # healing-only rows still cut (and the next-only row is spent by) the following healing.
    # The stored values survive commit + reload between each step.
    import copy

    from tests.auto_worker1_support import RIGHT, act, fight, reload, settle

    bible = (BIBLE / "02_aspects_of_the_dao/51_pressure_points.md").read_text()
    assert "next healing or Temp HP" in bible and "PB + key mod" in bible
    weak = copy.deepcopy(_named_c_mechanics()[_NAMED_C_WEAK_PULSE]["effects"][0])
    assert weak["type"] == "healing_reduction" and weak["formula"] == "pb+key"
    folder = tmp_path / "weak-pulse"
    folder.mkdir()
    combat, table, mid = fight(folder, [], cl=10, extra_actions=[
        ("Weak Pulse Probe", {"effects": [weak], "target_kind": "HOSTILE_ENTITY", "economy": "NONE"}),
        ("Standing Probe", {"effects": [{"type": "healing_reduction", "applies_to": "target", "formula": "pb",
                                         "evidence": "healing received is reduced by your Proficiency Bonus"}],
                            "target_kind": "HOSTILE_ENTITY", "economy": "NONE"}),
        ("Next-Healing Probe", {"effects": [{"type": "healing_reduction", "applies_to": "target", "formula": "pb",
                                             "evidence": "The next healing the target receives is reduced by your Proficiency Bonus"}],
                                "target_kind": "HOSTILE_ENTITY", "economy": "NONE"}),
        ("Temp Probe", {"effects": [{"type": "temp_hp", "applies_to": "target", "flat": 20, "formula": "none",
                                     "evidence": "gains 20 Temporary Hit Points"}],
                        "target_kind": "HOSTILE_ENTITY", "economy": "NONE"}),
        ("Hurt Probe", {"effects": [{"type": "damage", "applies_to": "target", "flat": 100, "formula": "none",
                                     "damage_types": ["force"], "duration": "instant",
                                     "evidence": "takes 100 Force damage"}],
                        "target_kind": "HOSTILE_ENTITY", "economy": "NONE"}),
        ("Heal Probe", {"effects": [{"type": "healing", "applies_to": "target", "flat": 20, "formula": "none",
                                     "evidence": "regains 20 Hit Points"}],
                        "target_kind": "HOSTILE_ENTITY", "economy": "NONE"}),
    ])
    def reductions(actor):
        return sorted(str(m.value) for m in actor.modifiers.values() if m.target_field == "healing_reduction")

    settle(lambda a: act(table, mid, "Weak Pulse Probe", a, target_id=RIGHT))
    foe = reload(combat, mid).state.actors[RIGHT]
    # fight's probe numbers are PB 4 and key modifier 3; the Temp HP scope rides in the stored value.
    assert reductions(foe) == ["next:minus:7:temp_hp"]
    settle(lambda a: act(table, mid, "Standing Probe", a, target_id=RIGHT))
    settle(lambda a: act(table, mid, "Next-Healing Probe", a, target_id=RIGHT))
    foe = reload(combat, mid).state.actors[RIGHT]
    assert reductions(foe) == ["minus:4", "next:minus:4", "next:minus:7:temp_hp"]
    settle(lambda a: act(table, mid, "Temp Probe", a, target_id=RIGHT))
    foe = reload(combat, mid).state.actors[RIGHT]
    # Only the Weak Pulse row cuts (and is spent by) this grant: 20 - 7 = 13, not 20 - 4 - 7 - 4.
    assert foe.temporary_hp == 13
    assert reductions(foe) == ["minus:4", "next:minus:4"]
    hp_before_hurt = foe.current_hp
    settle(lambda a: act(table, mid, "Hurt Probe", a, target_id=RIGHT))
    foe = reload(combat, mid).state.actors[RIGHT]
    assert foe.current_hp == hp_before_hurt - 87  # 100 Force: 13 absorbed by Temp HP, 87 to Hit Points
    settle(lambda a: act(table, mid, "Heal Probe", a, target_id=RIGHT))
    foe = reload(combat, mid).state.actors[RIGHT]
    # Both healing-only rows still cut this healing (20 - 4 standing - 4 next-only = 12 gained);
    # the next-only row is spent by it, the standing row remains.
    assert foe.current_hp == hp_before_hurt - 75
    assert reductions(foe) == ["minus:4"]
    assert combat._load_session(mid).verify()["status"] == "PASS"


# ---------------------------------------------------------------- rider retypes (RIDERRET15)
# One probe per retyped row group: the real rows from the generated authority run through
# run_effects in a duel, so a bespoke type creeping back fails here (it would only rider).
_R15_STANDARD = "condition:typed.state.warleader_standard"
_R15_WARLEADER = ("tianxia.talent.warleader.standards#shieldbrothers", "tianxia.talent.warleader.standards#courier_s_dash",
                  "tianxia.talent.warleader.layered_orders_tactical_mastery#marked_objective", "tianxia.talent.warleader.core_shouts_morale_miracles#legion_unending")


def _r15_mechanics():
    return json.loads(MOVE_AUTHORITY.read_text())["mechanics"]


def _r15_rows(mechanics, mechanic_id, kind):
    return _named_c_rows(mechanics, mechanic_id, kind)


def _probe_r15_shieldbrothers_standard_state():
    mechanics = _r15_mechanics()
    for mid in _R15_WARLEADER:
        assert not _r15_rows(mechanics, mid, "warleader_standard"), mid
    mech = mechanics["tianxia.talent.warleader.standards#shieldbrothers"]
    assert "+2 AC" in mech["effects"][0]["evidence"]  # Bible 78_warleader.md:43
    engine = duel([])
    ctx, me, _foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    typed_executor.run_effects(ctx, mech["effects"])
    assert any(c.condition_id == _R15_STANDARD for c in me.conditions.values())


def _probe_r15_focusing_cry_gains_martial_focus():
    mechanics = _r15_mechanics()
    rows = _r15_rows(mechanics, "tianxia.talent.warleader.focusing_cry_shout_expend_focus", "gain_resource")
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


def test_relation_link_records_a_symmetric_two_creature_link():
    # FORMN2 (ENGPREP1 section 6): a relation_link row writes the durable two-creature
    # record on EACH partner (never in Relations side state), and the pure readers
    # answer from those records alone.
    from combat import relation_link

    engine = duel([], ally_mids=[])
    ctx, me, foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    ally = engine.state.actors[ALLY]
    typed_executor.run_effects(ctx, [{
        "type": "relation_link", "name": "jester_foil", "partners": "actor_target",
        "duration": {"kind": "minutes", "amount": 1},
        "payload": {"proposition": "Strike the Fool"}}])
    for holder, other in ((me, foe), (foe, me)):
        held = [c for c in holder.conditions.values()
                if c.condition_id == "condition:typed.relation_link.jester_foil"]
        assert len(held) == 1
        assert held[0].data["partner_id"] == other.entity_id
        assert held[0].data["link"] == "jester_foil"
        assert held[0].data["proposition"] == "Strike the Fool"
        assert held[0].expires_on  # the printed duration resolves; never fight-long by accident
    assert relation_link.linked(engine, me, foe, "jester_foil")
    assert relation_link.linked(engine, foe, me, "jester_foil")
    assert relation_link.linked(engine, me, foe)
    assert not relation_link.linked(engine, me, foe, "lightning_link")
    assert relation_link.partner(engine, me, "jester_foil") is foe
    assert relation_link.partner(engine, foe, "jester_foil") is me
    assert relation_link.partner(engine, me, "lightning_link") is None

    pair_ctx = typed_executor.Context(engine, me, ctx.action, None, ctx.typed, [foe, ally], foe, {})
    typed_executor.run_effects(pair_ctx, [{
        "type": "relation_link", "name": "lightning_link", "partners": "two_targets",
        "duration": "until_start_of_your_next_turn"}])
    assert relation_link.linked(engine, foe, ally, "lightning_link")
    assert relation_link.partner(engine, ally, "lightning_link") is foe
    assert not relation_link.linked(engine, me, foe, "lightning_link")
    held = [c for c in foe.conditions.values()
            if c.condition_id == "condition:typed.relation_link.lightning_link"]
    assert held and held[0].expires_on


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
    breathing = _r15_rows(mechanics, "tianxia.talent.qiweaving.foundation_weave_arts#regulated_breathing", "repeat_save")
    assert len(breathing) == 1 and breathing[0]["conditions"] == ["turbulent"] and breathing[0]["count"] == 1
    steal = _r15_rows(mechanics, "tianxia.talent.scoundrel.sovereign_heists#steal_ongoing_technique", "contest_against")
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
_DUETRT_SHOUTS = ("tianxia.talent.warleader.core_shouts_morale_miracles#darklands_cry", "tianxia.talent.warleader.call_attention_shout",
                  "tianxia.talent.warleader.frightful_roar_shout_expend_focus", "tianxia.talent.warleader.core_shouts_morale_miracles#thunder_banner_cry",
                  "tianxia.talent.warleader.rallying_speech_harangue_rousing_claxon_shouts_expend_focus_1_sr_per_ally#rallying_speech", "tianxia.talent.warleader.rallying_speech_harangue_rousing_claxon_shouts_expend_focus_1_sr_per_ally#rousing_claxon",
                  "tianxia.talent.warleader.focusing_cry_shout_expend_focus", "tianxia.talent.warleader.rallying_speech_harangue_rousing_claxon_shouts_expend_focus_1_sr_per_ally#harangue")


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
    mid = "tianxia.talent.warleader.standards#fortifying_phalanx"
    assert not _r15_rows(mechanics, mid, "warleader_standard")
    mech = mechanics[mid]
    assert [row["type"] for row in mech["effects"]] == ["state"]
    evidence = mech["effects"][0]["evidence"]
    assert evidence  # the row names its printed clause; the public mirror scrambles long prose
    # The field-key prefix and "+2" survive the public prose scramble; the
    # Constitution wording after them does not (Bible 78_warleader.md:45).
    assert evidence.startswith("Set the Standard:") and "+2" in evidence
    if "saving" in evidence:  # readable (private) copy: pin the printed wording itself
        assert "Constitution" in evidence  # Bible 78_warleader.md:45
    bible = (ROOT / "authority/bible/02_aspects_of_the_dao/78_warleader.md").read_text().splitlines()
    assert "Con saves" in next(line for line in bible if "Fortifying Phalanx" in line)
    engine = duel([])
    ctx, me, _foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    typed_executor.run_effects(ctx, mech["effects"])
    assert any(c.condition_id == _R15_STANDARD for c in me.conditions.values())


def _probe_duetrt_frightful_roar_frightens_on_a_failed_save():
    mechanics = _r15_mechanics()
    mid = "tianxia.talent.warleader.frightful_roar_shout_expend_focus"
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


def _probe_duetrt_call_attention_rows_from_the_bible():
    # CALLATTN1 (Bible 78_warleader.md:52): "Allies gain Stealth Advantage and the first foe
    # attacking an ally instead of you has Disadvantage." The old auto-fail-the-shouter and
    # see-or-hear clauses are not in the pinned Bible and carry no row; the first-attack
    # Disadvantage is the ordinary incoming-attack row with shared_next_attack, delivered to
    # the affected allies (never the shouter) and spent by the first attack on the ally below.
    # Spending one grant for every recipient is covered by the synthetic SHAREDNEXT1 probe
    # (test_shared_next_attack_grant_is_spent_for_every_recipient_by_the_first_attack); this
    # probe runs this record's real generated rows with its one ally.
    from tests.h1_support import ALLY, attack

    mechanics = _r15_mechanics()
    mid = "tianxia.talent.warleader.call_attention_shout"
    bible = (ROOT / "authority/bible/02_aspects_of_the_dao/78_warleader.md").read_text().splitlines()
    assert "Allies gain Stealth Advantage" in next(line for line in bible if "Call Attention" in line)
    assert not _r15_rows(mechanics, mid, "warleader_call_attention")
    mech = mechanics[mid]
    assert [row["type"] for row in mech["effects"]] == ["advantage", "disadvantage"]
    stealth, first_attack = mech["effects"]
    assert stealth["roll_target"] == {"kind": "check", "checks": ["Stealth"],
                                      "preview": {"kind": "check", "group": "dexterity (stealth) checks"}}
    assert first_attack["roll_target"]["kind"] == "incoming_attack"
    assert first_attack["shared_next_attack"] is True
    assert first_attack["expires_on"] == "START_OF_SOURCE_NEXT_TURN"

    def shout(engine):
        me = engine.state.actors[ME]
        ally = engine.state.actors[ALLY]
        ally.position = Position(x=5, y=6)
        action = next(a for a in engine.action_catalog.values() if a.owner_id == ME)
        typed = {"effects": mech["effects"], "riders": [], "duration": mech["duration"],
                 "area": mech["area"], "numbers": {"pb": 4, "cl": 10, "save_dc": 16, "attack_bonus": 5}}
        ctx = typed_executor.Context(engine, me, action, None, typed, [me, ally], None, {})
        typed_executor.run_effects(ctx, mech["effects"])
        return me, ally

    def grants(actor):
        return [m for m in actor.modifiers.values() if m.target_field == "incoming_attack_mode"]

    def stealth_advantage(actor):
        return any((rule.get("check_mode") or {}).get("Stealth") == "ADVANTAGE"
                   for rule in typed_executor.condition_rules(actor))

    engine = duel([], ally_mids=[], seed="CALLATTN1")
    me, ally = shout(engine)
    foe = engine.state.actors[FOE]
    assert stealth_advantage(ally) and not stealth_advantage(me)
    assert len(grants(ally)) == 1 and grants(me) == []
    grant = grants(ally)[0]
    assert grant.applies_to == "NEXT_ATTACK" and grant.value == "DISADVANTAGE" and grant.application_id
    assert str(engine._attack_mode(foe, ally)) == "DISADVANTAGE"

    mark = len(engine.events)
    attack(engine, FOE, ALLY)
    rolled = [e for e in engine.events[mark:] if e.event_type == "ATTACK_ROLLED"]
    assert rolled and rolled[0].payload.get("mode") == "DISADVANTAGE"
    assert grants(ally) == []

    mark = len(engine.events)
    attack(engine, FOE, ALLY)
    rolled = [e for e in engine.events[mark:] if e.event_type == "ATTACK_ROLLED"]
    assert rolled and all(e.payload.get("mode") == "NORMAL" for e in rolled)

    engine = duel([], ally_mids=[], seed="CALLATTN1-EXPIRY")
    _me, ally = shout(engine)
    assert grants(ally)
    engine._expire_for_checkpoint("START_OF_TURN", ME)
    assert grants(ally) == []


DUETRT_WARLEADER_PROBES = (
    ("fierce_shout_holds_next_damage_record", _probe_duetrt_fierce_shout_holds_next_damage_record),
    ("fortifying_phalanx_sets_only_the_state", _probe_duetrt_fortifying_phalanx_sets_only_the_state),
    ("frightful_roar_frightens_on_a_failed_save", _probe_duetrt_frightful_roar_frightens_on_a_failed_save),
    ("shout_markers_are_gone", _probe_duetrt_shout_markers_are_gone),
    ("call_attention_rows_from_the_bible", _probe_duetrt_call_attention_rows_from_the_bible),
)


@pytest.mark.parametrize("case,probe", DUETRT_WARLEADER_PROBES, ids=[case for case, _ in DUETRT_WARLEADER_PROBES])
def test_duetrt_warleader_rows_behave(case, probe):
    probe()


# ---------------------------------------------------------------- RETYPE107 axes retypes
# Cast Axe and Deep Bite named dead add-on kinds (axes_turning_cast,
# axes_deep_bite_extend) that no live engine code handles since STRIPALL.
# Both now ride existing general kinds typed to the pinned Bible
# (05_axes.md:41-46 Cast Axe; 05_axes.md:92-94 Deep Bite). The real generated
# rows run through run_effects in a duel, so a dead kind creeping back (it
# would only rider) or a wrong expiry fails here.


def _probe_retype107_cast_axe_rows_from_the_bible():
    mechanics = _r15_mechanics()
    assert not _r15_rows(mechanics, "TAL_AXES_CAST_AXE", "axes_turning_cast")
    options = {row["label"]: row["effects"][0]["on_hit"]
               for row in mechanics["TAL_AXES_CAST_AXE"]["options"]}
    assert set(options) == {"Lodge", "Shock Cast", "Halt Cast"}  # Bible 05_axes.md:44-46
    lodge = options["Lodge"][0]
    assert lodge["type"] == "mark" and lodge["mark"] == "Bite" \
        and lodge["duration"] == {"kind": "until_start_of_next_turn"}
    shock = options["Shock Cast"][0]
    assert shock["type"] == "reaction_denied" \
        and shock["expires_on"] == "START_OF_TARGET_NEXT_TURN"  # Bible: "until the start of its next turn"
    halt = options["Halt Cast"][0]
    assert halt["type"] == "speed" and halt["flat"] == -10 \
        and halt["expires_on"] == "START_OF_TARGET_NEXT_TURN"  # Bible: Speed drops by 10 feet
    engine = duel([])
    ctx, _me, foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    typed_executor.run_effects(ctx, [shock, halt])
    assert any(c.condition_id == "condition:typed.reaction_denied" for c in foe.conditions.values())
    assert [m.value for m in _named_c_modifiers(foe, "speed_ft")] == [-10]


def _probe_retype107_deep_bite_extends_bite_to_one_minute():
    mechanics = _r15_mechanics()
    assert not _r15_rows(mechanics, "tianxia.talent.axes.deep_bite_execution_mark_bite_execution", "axes_deep_bite_extend")
    modifier = mechanics["tianxia.talent.axes.deep_bite_execution_mark_bite_execution#deep_bite"]["modifier"]
    assert modifier["targets"] == ["Hewing Strike: Bite", "Cast Axe: Lodge"]
    effects = modifier["effects"]
    assert [row["type"] for row in effects] == ["mark"] \
        and effects[0]["mark"] == "Bite" and effects[0]["duration"] == {"kind": "one_minute"}  # Bible 05_axes.md:94
    engine = duel([])
    ctx, me, foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    bite = next(row for row in mechanics["TAL_AXES_HEWING_STRIKE"]["options"]
                if row["label"] == "Bite")["effects"][0]["on_hit"][0]
    mark_id = typed_executor.mark_condition_id("Bite", me.entity_id)
    typed_executor.run_effects(ctx, [bite])
    placed = [c for c in foe.conditions.values() if c.condition_id == mark_id]
    assert len(placed) == 1 and typed_executor.bears_mark(foe, me.entity_id, "Bite")
    base_expiry = placed[0].expires_on
    typed_executor.run_effects(ctx, effects)
    extended = [c for c in foe.conditions.values() if c.condition_id == mark_id]
    assert len(extended) == 1 and typed_executor.bears_mark(foe, me.entity_id, "Bite")
    assert extended[0].expires_on == typed_executor.clock_expiry(engine, "one_minute")
    assert extended[0].expires_on != base_expiry


RETYPE107_PROBES = (
    ("cast_axe_rows_from_the_bible", _probe_retype107_cast_axe_rows_from_the_bible),
    ("deep_bite_extends_bite_to_one_minute", _probe_retype107_deep_bite_extends_bite_to_one_minute),
)


@pytest.mark.parametrize("case,probe", RETYPE107_PROBES, ids=[case for case, _ in RETYPE107_PROBES])
def test_retype107_axes_rows_behave(case, probe):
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


_BELL_RINGING = "tianxia.talent.iron_fist.bell_ringing_body_shot_meridian"
_COUNTER_PALM = "tianxia.talent.iron_fist.counter_palm_reaction_expend_focus"  # the real Counter Palm strike's source id (its mechanic id)
_PILEDRIVER = "tianxia.talent.wrestling.piledriver_expend_focus_on_unarmed_attack_vs_grappled_foe"
_RAGING_BULL = "tianxia.talent.retribution.counter_talents_apply_1_to_a_prepared_counterstrike#raging_bull"
_POWERFUL_COUNTER = "tianxia.talent.retribution.counter_talents_apply_1_to_a_prepared_counterstrike#powerful_counter"
_HAYMAKER = "tianxia.talent.retribution.counter_talents_apply_1_to_a_prepared_counterstrike#haymaker"
_INTENSE_CONDITIONING = "TAL_RETRIBUTION_INTENSE_CONDITIONING"


def _bell_probe_engine(source_id: str, *, opened: bool, pick: str | None = None):
    # The real Bell-Ringing record compiled the real way: compile_blocks derives the Counter Palm
    # passive from the talent's one modifier set (also_on_event_cause), menu row included.
    import copy

    from combat.effect_eligibility import pick as menu_pick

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
    # The menu catalog reads menu rows from the action catalog (combat/effect_eligibility.catalog); a passive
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


# DUETRT-iron-fist: Sweeping Kick retyped from dead iron_* rows to an on_event condition_gained
# declaration (cause unarmed.shove_prone). Printed rules text: Sweeping Kick deals Bludgeoning
# damage equal to your Iron Fist ability modifier, minimum 1, and standing costs +10 feet if the
# target was already Opened.
_SWEEPING = "tianxia.talent.iron_fist.form_talents_apply_1_form_per_unarmed_strike#sweeping_kick"


def _duetrt_install(engine, actor, mechanic_id, mechanic):
    import copy

    # The public mirror scrambles long authority prose, format placeholders included in older
    # exports, and extra_targets formats its choice_prompt with str.format: a scrambled
    # "{first}" raised KeyError there (pubgate DUETRT-iron-fist). The prompt's wording is not
    # the behaviour under test (the calling tests assert structure on the real rows), so the
    # installed copy carries a plain synthetic prompt with no placeholders.
    mechanic = copy.deepcopy(mechanic)

    def _plain_prompt(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "choice_prompt" and isinstance(value, str):
                    node[key] = "DUETRT probe: choose the other creature"
                else:
                    _plain_prompt(value)
        elif isinstance(node, list):
            for value in node:
                _plain_prompt(value)

    _plain_prompt(mechanic)
    rows = typed_reactions.compile_blocks([mechanic_id], pb=2, key_mod=0, saves={}, resource_ids={},
                                          mechanics={mechanic_id: mechanic})["passives"]
    assert rows, mechanic_id
    engine.typed_passive_rows[actor.entity_id] = rows
    engine.typed_actor_ids.add(actor.entity_id)
    return rows


def _duetrt_arena(seed):
    engine = Gate2Engine(ROOT, match_seed=seed)
    actor = engine.state.actors[engine.state.current_actor_id]
    others = [row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id]
    actor.team_id = "heroes"
    for other in others:
        other.team_id = "foes"
        other.position = Position(x=20, y=20, z=0)
    return engine, actor, others


def test_duetrt_sweeping_kick_damage_minimum_and_opened_standing_burden():
    mechanics = _named_c_mechanics()
    assert "iron_sweeping_kick" not in [row.get("type") for row in _move_rows(_SWEEPING)]
    damage_row = next(row for row in _move_rows(_SWEEPING) if row.get("type") == "damage")
    assert damage_row["formula"] == "text:your key ability modifier, minimum 1"
    assert damage_row["damage_types"] == ["bludgeoning"]
    burden_row = next(row for row in _move_rows(_SWEEPING) if row.get("type") == "standing_burden")
    assert burden_row["extra_ft"] == 10 and burden_row["duration"] == "until_end_of_next_turn"
    # The formula itself: the key modifier, floored at the printed minimum 1.
    for key_mod, want in ((3, 3), (0, 1), (-2, 1)):
        engine = Gate2Engine(ROOT, match_seed=f"DUETRT-SWEEP-{key_mod}")
        actor = engine.state.actors[engine.state.current_actor_id]
        foe = next(row for row in engine.state.actors.values()
                   if row.active and row.entity_id != actor.entity_id)
        ctx = _on_event_context(engine, actor, "action:typed.hero.sweeping", [foe])
        ctx.typed["numbers"] = {"key_mod": key_mod, "pb": 2, "save_dc": 30}
        before = foe.current_hp + foe.temporary_hp
        typed_executor.block_damage(ctx, damage_row)
        assert before - (foe.current_hp + foe.temporary_hp) == want, key_mod
    # The trigger: Prone from the Shove: Prone option only; the burden only if already Opened.
    for opened, want_burden in ((False, False), (True, True)):
        engine, actor, others = _duetrt_arena("DUETRT-SWEEP-EVENT")
        foe = others[0]
        foe.position = Position(x=1, y=0, z=0)
        _duetrt_install(engine, actor, _SWEEPING, mechanics[_SWEEPING])
        if opened:
            engine._apply_condition(foe, typed_executor.mark_condition_id("Opened", actor.entity_id),
                                    "test", actor.entity_id, expires_on="UNTIL_REMOVED")
        typed_executor.block_condition(
            _on_event_context(engine, actor, "action:typed.hero.unarmed.natural", [foe]), PRONE)
        assert not _on_event_fired(engine, _SWEEPING)  # Prone from anything but Shove: Prone
        engine._remove_condition(foe, "condition:typed.prone", "test")
        before = foe.current_hp + foe.temporary_hp
        typed_executor.block_condition(
            _on_event_context(engine, actor, "action:typed.hero.unarmed.shove_prone", [foe]), PRONE)
        assert len(_on_event_fired(engine, _SWEEPING)) == 1
        assert foe.current_hp + foe.temporary_hp < before  # minimum-1 damage (probe key_mod 0)
        burden = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.standing_burden"]
        assert bool(burden) is want_burden, opened
        if burden:
            assert burden[0].data["extra_ft"] == 10


# RETYPE16 (attack_delivery): Crackling Arrow's dead arc/arc_damage plug-in rows become the general
# extra_targets block, and Dancing Display's empty Paired Strike modifier becomes reaction_denied.
# Printed rules text: Crackling Arrow "choose one creature within 5 feet of the target. That creature
# takes lightning damage equal to your Proficiency Bonus" after consuming a Charge on a hit;
# Dancing Display "your movement does not provoke Opportunity Attacks from that creature for the
# rest of the current turn". The rows are read from the built authority and run through the live
# blocks, so a dropped or mistyped retype fails here.
def test_retype16_crackling_arrow_spends_charge_and_arcs_pb_lightning_to_second_creature():
    rows = _move_rows("tianxia.talent.lightning.crackling_arrow_charged_needle_0_cp_or_1_charge#crackling_arrow")
    assert not any(row.get("type") in ("arc", "arc_damage") for row in rows)
    if_row = next(row for row in rows if row.get("type") == "if_marked" and row.get("mark") == "Charged")
    extra = next(row for row in if_row["effects"] if row.get("type") == "extra_targets")
    assert extra["count"] == 1 and extra["within_ft_of_first"] == 5 and extra["range_from_user"] is False
    # RETYPE16F1: the printed CL 11 widening is typed data (within_ft_of_first_by_cl), not a rider,
    # and the choice prompt names the triggering attack and the creature it hit.
    assert extra["within_ft_of_first_by_cl"] == [[11, 20, 15]]
    assert "{action}" in extra["choice_prompt"] and "{first}" in extra["choice_prompt"]
    assert extra["effects"][0]["formula"] == "pb" and extra["effects"][0]["damage_types"] == ["lightning"]

    def run(charged, cl=10, second_x=2):
        engine, actor, others = _duetrt_arena("RETYPE16-CRACKLING")
        foe, second = others[0], others[1]
        actor.position = Position(x=0, y=0, z=0)
        foe.position = Position(x=1, y=0, z=0)
        second.position = Position(x=second_x, y=0, z=0)
        if charged:
            engine._apply_condition(foe, typed_executor.mark_condition_id("Charged", actor.entity_id),
                                    "test", actor.entity_id, expires_on="UNTIL_REMOVED")
        ctx = _on_event_context(engine, actor, "action:typed.hero.crackling", [foe])
        ctx.typed["numbers"] = {"pb": 3, "save_dc": 15, "cl": cl}
        before = (foe.current_hp + foe.temporary_hp, second.current_hp + second.temporary_hp)
        typed_executor.run_effects(ctx, [if_row])
        after = (foe.current_hp + foe.temporary_hp, second.current_hp + second.temporary_hp)
        return engine, actor, foe, before, after

    # Charged hit: the Charge is spent, the target takes the extra 1d8 lightning (at least 1), and
    # the creature within 5 feet of it takes exactly the Proficiency Bonus (3 here) as lightning.
    engine, actor, foe, before, after = run(charged=True)
    assert not typed_executor.bears_mark(foe, actor.entity_id, "Charged")
    assert before[0] - after[0] >= 1
    assert before[1] - after[1] == 3
    # Uncharged hit: the whole clause is gated on the Charge, so nothing lands on either creature.
    _, _, _, before, after = run(charged=False)
    assert before == after

    # CL 11 widening (Bible: "within 5 feet (15 feet at CL 11)"): a second creature 10 feet from the
    # target is inside the arc at CL 11 but outside it at CL 10, so only the CL 11 run damages it.
    # Positions are grid squares (5 feet each): target x=1, second x=3 is 2 squares = 10 feet.
    _, _, _, before, after = run(charged=True, cl=11, second_x=3)
    assert before[1] - after[1] == 3
    _, _, _, before, after = run(charged=True, cl=10, second_x=3)
    assert before[1] - after[1] == 0


def test_retype16_dancing_display_stops_opportunity_attacks_from_hit_creature_until_turn_end():
    row = next(r for r in _move_rows("tianxia.talent.dual_wielding.pair_talents_modify_or_replace_paired_strike#dancing_display") if r.get("type") == "reaction_denied")
    assert row.get("expires_on") == "END_OF_CURRENT_TURN"
    # block_reaction_denied routes on the row's evidence wording; the public copy scrambles that long
    # sentence (corkboard #8930). The printed clause ("prevents Opportunity Attacks from that target
    # for the rest of your turn") carries no "against you", so the denial is global, not only against
    # the mover. Where the shipped evidence is readable it must say Opportunity Attacks and omit
    # "against you", and the probe always runs the same trigger phrase in short plain words, as
    # _space_between_blades_row does above, so the shipped row's routing is pinned either way.
    if re.search(r"opportunity attacks?", row.get("evidence") or "", re.I):
        assert "against you" not in row["evidence"]
    row = {**row, "evidence": "cannot make Opportunity Attacks"}
    engine = _move_engine()
    mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    engine.state.actors[AN].position = Position(x=15, y=15)
    typed_executor.run_effects(_move_context(engine, mover, target), [row])
    stops = [c for c in target.conditions.values() if c.condition_id == typed_executor.NO_OPPORTUNITY]
    assert len(stops) == 1
    assert stops[0].expires_on == "END_OF_CURRENT_TURN"
    assert (stops[0].data or {}).get("against") is None


def test_retype132_meridian_lock_body_locked_only_when_already_opened():
    # RETYPE132: printed Meridian Lock (tianxia.talent.iron_fist.meridian_lock_meridian_prereq_meridian_sealing_palm): on a failed save against
    # Meridian-Sealing Palm, Body-Locked (the target's Speed becomes 0 until the start of your
    # next turn, and it has Disadvantage on Dexterity saving throws) applies only when the
    # creature was already Opened. The dead iron_fist_rider row is gone; the two-seals menu
    # count stays a rider because no form changes that menu's count.
    import copy

    mechanics = _named_c_mechanics()
    assert "iron_fist_rider" not in [row.get("type") for row in _move_rows("tianxia.talent.iron_fist.meridian_lock_meridian_prereq_meridian_sealing_palm")]
    wrapper = mechanics["tianxia.talent.iron_fist.meridian_lock_meridian_prereq_meridian_sealing_palm"]["modifier"]["effects"][0]
    assert wrapper["type"] == "if_marked" and wrapper["mark"] == "Opened"
    speed = next(row for row in wrapper["effects"] if row["type"] == "speed")
    assert speed["becomes"] == 0 and speed["duration"] == "until_start_of_next_turn"
    disadvantage = next(row for row in wrapper["effects"] if row["type"] == "disadvantage")
    assert disadvantage["ability"] == "dex" and disadvantage["duration"] == "until_start_of_next_turn"

    def run(opened):
        engine, actor, others = _duetrt_arena(f"RETYPE132-MERIDIAN-{'OPENED' if opened else 'PLAIN'}")
        foe = others[0]
        if opened:
            engine._apply_condition(foe, typed_executor.mark_condition_id("Opened", actor.entity_id),
                                    "test", actor.entity_id, expires_on="UNTIL_REMOVED")
        before = engine._effective_speed(foe)
        typed_executor.run_effects(
            _on_event_context(engine, actor, "action:typed.test.meridian_lock", [foe]),
            [copy.deepcopy(wrapper)])
        return engine, foe, before

    engine, foe, _ = run(True)
    assert engine._effective_speed(foe) == 0
    grants = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.save_against"]
    assert len(grants) == 1
    rule = grants[0].data["rule"]["save_against"]
    assert rule["mode"] == "DISADVANTAGE" and rule["abilities"] == ["DEX"]
    engine, foe, before = run(False)
    assert before > 0
    assert engine._effective_speed(foe) == before
    assert not [c for c in foe.conditions.values() if c.condition_id == "condition:typed.save_against"]


# DUETRT-flowing-riverF1: both first-round retypes are STOPPED and reverted to main.
# Flowing Yield as an ac_bonus triggering_attack row made the compiled Flowing
# Response attack-only (factory_compiler drops that effect, and its now-empty
# row, on any non-attack trigger), losing the printed control triggers. Current
# Between Steps wired to motion disengage_hex marks the first creature whose
# reach is left instead of the player's choice, and cannot correct it. Existing
# data cannot express either faithfully: no generic kind scopes Yield Against
# Control to within-reach Strength/Dexterity saves against being moved, knocked
# Prone, Grappled or Restrained (the "save" hook runs after the roll, and a
# technique_targets advantage row cannot scope by the incoming save's ability or
# consequence), none grants the post-success 5-foot step plus Response talent,
# and none asks the Disengage choice or grants Between Steps' post-miss step.
# Printed rules text: Flowing Response trigger: "a creature within your reach
# attempts to Grapple or Shove you; or when a creature within your reach forces
# you to make a Strength or Dexterity saving throw to avoid being moved, knocked
# Prone, Grappled, or Restrained"; Current Between Steps: "choose one creature
# whose reach you leave during that movement".
_FLOWING_YIELD = "TAL_FLOWING_RIVER_FLOWING_RESPONSE"
_BETWEEN_STEPS = "TAL_FLOWING_RIVER_CURRENT_BETWEEN_STEPS"


def _duetrt_flowing_sheet(talents):
    return {
        "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation",
                     "key_ability": "INT"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 14, "modifier": 2}
                          for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14},
            "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
            "technique_save_dc": 15, "technique_attack_bonus": 7},
        "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.flowing_river"],
                                "learned_talent_record_ids": talents},
    }


def test_duetrt_flowing_response_row_preserved_at_table_level(tmp_path):
    # Compilation: exactly the row main compiles, still carrying the dead-kind
    # declaration the STOPPED verdict restores -- not the attack-only ac_bonus
    # retype, which factory_compiler would drop (with its row) off-attack.
    bundle = compile_character(_duetrt_flowing_sheet([_FLOWING_YIELD]), actor_id="probe:flowing")
    rows = [row for row in bundle["typed_reactions"] if row.get("feature_id") == _FLOWING_YIELD]
    assert [row.get("kind") for row in rows] == ["attacked"], rows
    assert [effect.get("type") for effect in rows[0].get("effects") or []] == ["flowing_yield_attack"]
    # Table level: the row really compiles into a fight and really prompts on a
    # melee attack (the sd44 sight probes pin the sight gate; this pins that the
    # preserved row, not a retype, is the one the table offers).
    from tests.hunt15_support import LEFT, RIGHT, act, fight, reload, turn

    combat, table, mid = fight(tmp_path, [_FLOWING_YIELD])
    turn(table, mid, RIGHT)
    result = act(table, mid, ".weapon.bi_shou")
    assert result["status"] == "REACTION_REQUIRED"
    assert result["reaction"]["reaction"] == "Flowing Response"
    engine = reload(combat, mid)
    table_rows = [row for row in engine.typed_reaction_rows[LEFT]
                  if row.get("feature_id") == _FLOWING_YIELD]
    assert [row.get("kind") for row in table_rows] == ["attacked"]
    assert [effect.get("type") for effect in table_rows[0].get("effects") or []] == ["flowing_yield_attack"]


def test_duetrt_between_steps_never_marks_a_creature_without_a_choice():
    # Compilation: Current Between Steps compiles to no motion row at all, so
    # nothing can silently mark the first creature whose reach is left (the
    # printed choice) or spend a next-attack Disadvantage nobody chose. The
    # disengage_hex wiring returning, in any row for this talent, fails here.
    bundle = compile_character(_duetrt_flowing_sheet([_BETWEEN_STEPS]), actor_id="probe:between")
    rows = [row for row in bundle["typed_passives"] if row.get("feature_id") == _BETWEEN_STEPS]
    assert rows == [], rows
    assert not [row for row in bundle["typed_passives"] if row.get("kind") == "disengage_hex"]
    # And through the motion seam itself: a Disengaging mover who knows the
    # talent (rows installed exactly as compiled) marks nobody on leaving reach.
    from combat import motion

    engine, actor, others = _duetrt_arena("DUETRT-BETWEEN-F1")
    foe = others[0]
    actor.position = Position(x=1, y=0, z=0)
    foe.position = Position(x=0, y=0, z=0)
    engine.typed_passive_rows[actor.entity_id] = bundle["typed_passives"]
    engine.typed_actor_ids.add(actor.entity_id)
    actor.turn_flags["disengaged"] = True
    motion.leaving_reach(engine, actor, actor.position, Position(x=4, y=0, z=0))
    assert not [c for c in foe.conditions.values() if c.condition_id == motion.HEX]


_EMPTY_BANK = "tianxia.talent.flowing_river.ten_thousand_edges_find_no_center_empty_bank_evasion"


def test_empty_bank_evasion_scales_damage_by_dex_save_outcome_only():
    # Bible 27_flowing_river.md:96 (CL 10+): "Empty Bank Evasion (Expend Focus on Dexterity
    # save): Take 0 damage on a success (and shift 10 ft freely) or half damage on a failure."
    # OLDDATAODFORM1: the damage scaling is the general save_damage_scale effect on the
    # existing generic save row; the free shift stays manual (rider on the record).
    import copy

    empty_bank = _EMPTY_BANK + "#empty_bank_evasion"
    bundle = compile_character(_duetrt_flowing_sheet([empty_bank]), actor_id="probe:empty-bank")
    rows = [row for row in bundle["typed_reactions"] if row.get("feature_id") == empty_bank]
    assert [row.get("kind") for row in rows] == ["save"], rows
    scale = rows[0]["effects"][0]
    assert scale["type"] == "save_damage_scale" and scale["ability"] == "dex"
    assert scale["on_success"] == "none" and scale["on_failure"] == "half"
    assert rows[0]["costs"] == [{"resource_id": "resource:core.martial_focus", "amount": 1}]
    assert rows[0].get("free") and rows[0].get("optional")
    damage = {"type": "damage", "flat": 20, "damage_types": ["fire"], "applies_to": "target"}

    def run(*, ability="dex", save_bonus=30, attack=False, damage_at_stake=True):
        engine, actor, others = _duetrt_arena(f"EMPTY-BANK-{ability}-{save_bonus}-{attack}-{damage_at_stake}")
        foe = others[0]
        actor.position = Position(x=0, y=0, z=0)
        foe.position = Position(x=1, y=0, z=0)
        engine.typed_reaction_rows[foe.entity_id] = copy.deepcopy(rows)
        engine.typed_actor_ids.add(foe.entity_id)
        foe.resource_maximums = {**foe.resource_maximums, "resource:core.martial_focus": 1}
        foe.resources = {**foe.resources, "resource:core.martial_focus": 1}
        before = foe.current_hp + foe.temporary_hp
        ctx = _on_event_context(engine, actor, "action:typed.hero.empty_bank_probe", [foe])
        ctx.typed["numbers"] = {"cl": 10, "pb": 4, "save_dc": 15, "attack_bonus": 40, "key_mod": 0}
        if attack:
            ctx.typed["weapon"] = {"damage": {"count": 1, "sides": 6, "modifier": 0}, "damage_type": "FIRE"}
            typed_executor.block_attack(ctx, {"type": "attack", "count": 1,
                                              "on_hit": [copy.deepcopy(damage)]})
        else:
            foe.saving_throws[ability.upper()] = save_bonus
            fail_rows = [copy.deepcopy(damage), copy.deepcopy(PRONE)] if damage_at_stake else [copy.deepcopy(PRONE)]
            success_rows = [{"type": "half_damage"}] if damage_at_stake else []
            typed_executor.block_save(ctx, {"type": "save", "ability": ability,
                                            "on_fail": fail_rows,
                                            "on_success": success_rows})
        taken = before - (foe.current_hp + foe.temporary_hp)
        fired = [e for e in engine.events if e.event_type == "REACTION_RESOLVED"
                 and e.source_definition_id == empty_bank]
        return foe, taken, fired

    # Success: the effect's own half-on-success is replaced by no damage at all; Focus is spent.
    foe, taken, fired = run(save_bonus=30)
    assert taken == 0 and len(fired) == 1
    assert foe.resources["resource:core.martial_focus"] == 0 and foe.reaction_available
    # Failure: half the damage, and the branch's other consequence (Prone) still lands.
    foe, taken, fired = run(save_bonus=-30)
    assert taken == 10 and len(fired) == 1
    assert foe.resources["resource:core.martial_focus"] == 0
    assert any(c.condition_id == "condition:typed.prone" for c in foe.conditions.values())
    # Negative controls: another save ability, and an attack roll instead of a Dexterity
    # save, never trigger the form and never spend the Focus.
    foe, taken, fired = run(ability="wis", save_bonus=-30)
    assert taken == 20 and not fired and foe.resources["resource:core.martial_focus"] == 1
    foe, taken, fired = run(attack=True)
    assert not fired and foe.resources["resource:core.martial_focus"] == 1
    # Finding 2 negative control: a failed Dexterity save with no immediate damage at
    # stake must not reach the generic fallback loop either -- the Focus stays unspent
    # and no REACTION_RESOLVED is logged for the talent (OLDDATAODFORM1F1).
    foe, taken, fired = run(save_bonus=-30, damage_at_stake=False)
    assert taken == 0 and not fired and foe.resources["resource:core.martial_focus"] == 1
    assert any(c.condition_id == "condition:typed.prone" for c in foe.conditions.values())


# RETYPE222 STOPPED: Pursuit Without Distance
# (tianxia.tradition.spirit.echo_step_disciple.feature.pursuit_without_distance,
# Bible 03_spirit_awakening_traditions.md:5948-5985) stays parked for Karpal.
# No existing general kind expresses its printed clauses faithfully: Pursuit
# Mark conversion on damage (2 Resonance, one at a time, for the scene) has
# no damage-dealt conversion seam (a hit-only modifier would miss non-hit
# damage and has no "meaningful hostile" gate); Follow the Vanishing Point
# needs recorded Echo Positions, a spiritual step ending within 10 feet of
# the destination (a data rider_step or move_without_provoking offers any
# destination up to Speed), and a Cultivation Check against the movement's
# Source Rule (aspect_check has no source-rule DC); Cut the Retreat needs an
# Echo-leaving trigger plus a mid-move stop after 5 feet; Soul Splitting --
# Second Stance needs a Soul Fragment. The row is preserved exactly as on
# main; this pin fails if a later retype drops those printed constraints,
# drops the row, or revives the stripped echo_step_disciple add-on (no
# general echo_follow handler may appear without that retype).
_PURSUIT_WITHOUT_DISTANCE = \
    "tianxia.tradition.spirit.echo_step_disciple.feature.pursuit_without_distance"


def test_retype222_pursuit_without_distance_stays_parked_for_karpal():
    import copy

    from combat import effect_kinds

    mechanic = _named_c_mechanics()[_PURSUIT_WITHOUT_DISTANCE]
    assert mechanic["coverage"] == "CORE_WITH_RIDERS"
    assert mechanic["activation"]["economy"] == "reaction"
    trigger = mechanic["activation"].get("trigger") or ""
    if "Pursuit Mark" in trigger:  # readable private copy; the public mirror scrambles it
        assert "moves at least 15 feet" in trigger
    assert mechanic["cost"] == [[{"resource": "resonance", "amount": 4}]]
    assert mechanic.get("modifier") is None
    assert not mechanic.get("options")
    rows = _move_rows(_PURSUIT_WITHOUT_DISTANCE)
    assert [row.get("type") for row in rows] == ["echo_follow"]
    assert rows[0].get("applies_to") == "self"
    assert "echo_follow" not in typed_executor.BLOCKS
    assert "echo_follow" not in effect_kinds.EFFECTS
    riders = mechanic.get("riders") or []
    assert len(riders) == 4 and all(isinstance(text, str) and text for text in riders)
    if any("Cut the Retreat" in text for text in riders):
        assert any("higher-Source-CL" in text for text in riders)
        assert any("Soul Splitting" in text for text in riders)
    # In play the preserved row moves and damages nobody: the unknown kind
    # falls back to a GM rider (typed_executor.block_rider), exactly as main.
    engine = _move_engine()
    mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    engine.state.actors[AN].position = Position(x=15, y=15)
    before_position = (mover.position.x, mover.position.y, mover.position.z)
    before_hp = target.current_hp
    events_before = len(engine.events)
    typed_executor.run_effects(_move_context(engine, mover, target), [copy.deepcopy(rows[0])])
    assert (mover.position.x, mover.position.y, mover.position.z) == before_position
    assert target.current_hp == before_hp
    assert any(event.event_type == "GM_RIDER" for event in engine.events[events_before:])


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


def test_dizzying_combination_failed_save_halves_each_speed_until_repeat_success():
    # RETYPE6: Printed "Failed Save: Each of the target's Speeds is halved for
    # 1 minute" plus the end-of-turn repeat was a GM rider over an empty
    # on_fail. It is now the general speed-halved modifier (no movement_mode,
    # so every Speed halves) inside a rider_repeat_group anchored by the
    # dizzying_combination condition's end-of-turn Dexterity repeat.
    import copy

    mechanics = _named_c_mechanics()
    modifier = mechanics["tianxia.talent.dual_wielding.pair_talents_modify_or_replace_paired_strike#dizzying_combination"]["modifier"]
    assert modifier["targets"] == ["Paired Strike"] and modifier["when"] == "hit"
    assert modifier["limit"] == "once_per_turn" and modifier["group"] == "Pair"
    save = modifier["effects"][0]
    assert save["ability"] == "dex"
    group = save["on_fail"][0]
    assert group["type"] == "rider_repeat_group" and group["duration"] == "one_minute"
    speed = next(row for row in group["effects"] if row.get("type") == "speed")
    assert speed["halved"] is True and speed["duration"] == "one_minute"
    assert "movement_mode" not in speed
    anchor = next(row for row in group["effects"] if row.get("type") == "condition")
    assert anchor["condition"] == "dizzying_combination"
    assert anchor["repeat_save"] == {"ability": "DEX", "when": "end"}
    engine = Gate2Engine(ROOT, match_seed="RETYPE6-DIZZYING")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.hero.dizzying", [foe])
    foe.saving_throws["DEX"] = -20
    typed_executor.block_save(ctx, copy.deepcopy(save))
    assert any(m.target_field == "speed_halved" for m in foe.modifiers.values())
    anchors = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.dizzying_combination"]
    assert len(anchors) == 1 and anchors[0].data["repeat_save"]["ability"] == "DEX"
    assert anchors[0].data["repeat_save"]["when"] == "end"
    # A successful repeat removes the anchor; the group ledger then removes
    # the Speed modifier it carried (save_context.repeat_ended).
    from combat import save_context

    foe.conditions.pop(anchors[0].instance_id)
    save_context.repeat_ended(engine, foe)
    assert not any(m.target_field == "speed_halved" for m in foe.modifiers.values())
    assert not any(c.condition_id.startswith("condition:typed.rider_repeat_group.") for c in foe.conditions.values())


def test_engpush255_sky_nailing_arrow_failed_and_successful_saves():
    # ENGPUSH255: Sky-Nailing Arrow's printed failed save ("For 1 minute: The
    # target's Fly Speed becomes 0... It cannot willingly teleport. Its Speed
    # is reduced by 10 feet... repeats the Strength saving throw at the end of
    # each turn, ending the Sky Nail on a success") was a horizontal
    # forced_movement 60 plus two unkeyed speed rows in the model typing,
    # pushing the target away from the archer instead of grounding its flight.
    # It is now the general rows: fly-keyed speed to 0 and walk Speed -10 and
    # cannot_willingly_teleport inside a rider_repeat_group anchored by that
    # condition's end-of-turn Strength repeat, and a successful save carries
    # fly-keyed Fly Speed -20 plus cannot_willingly_teleport until the start
    # of your next turn. The 60-foot descent, Incorporeal and Formation-route
    # bars, the targetable Sky Nail Anchor with its removal check, and the
    # Nail to the Earth pin stay GM riders (no existing generic form).
    import copy

    mechanic = _named_c_mechanics()[
        "tianxia.subpath.qi.star_piercing_greatbow_cultivator.feature.sky_nailing_arrow"]
    assert mechanic["typing_status"] == "reviewed_final"
    assert mechanic["coverage"] == "CORE_WITH_RIDERS"
    assert mechanic["cost"][0][0]["resource"] == "qi" and mechanic["cost"][0][0]["amount"] == 2
    assert mechanic["use_limit"] == "once_per_turn"
    save = mechanic["effects"][0]
    assert save["type"] == "save" and save["ability"] == "str"
    group = save["on_fail"][0]
    assert group["type"] == "rider_repeat_group" and group["duration"] == "one_minute"
    fly_zero = next(row for row in group["effects"]
                    if row.get("type") == "speed" and row.get("movement_mode") == "fly")
    assert fly_zero["flat"] == -999 and fly_zero["duration"] == "one_minute"
    walk_slow = next(row for row in group["effects"]
                     if row.get("type") == "speed" and "movement_mode" not in row)
    assert walk_slow["flat"] == -10 and walk_slow["duration"] == "one_minute"
    anchor = next(row for row in group["effects"] if row.get("type") == "condition")
    assert anchor["condition"] == "cannot_willingly_teleport"
    assert anchor["repeat_save"] == {"ability": "STR", "when": "end"}
    fly_cut = next(row for row in save["on_success"] if row.get("type") == "speed")
    assert fly_cut["movement_mode"] == "fly" and fly_cut["flat"] == -20
    assert fly_cut["duration"] == "until_start_of_next_turn"
    held = next(row for row in save["on_success"] if row.get("type") == "condition")
    assert held["condition"] == "cannot_willingly_teleport"
    assert held["duration"] == "until_start_of_next_turn"
    from combat.status_text import printed_rules

    printed = printed_rules()[mechanic["mechanic_id"]]
    assert "60 feet" in printed and "Incorporeal" in printed
    assert "Anchor" in printed and "Nail to the Earth" in printed

    # Failed save in play: both speed modifiers and the willing-teleport
    # condition land, and the group ledger records them for the repeat.
    engine = Gate2Engine(ROOT, match_seed="ENGPUSH255-NAIL-FAIL")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.hero.sky_nailing", [foe])
    foe.saving_throws["STR"] = -20
    typed_executor.block_save(ctx, copy.deepcopy(save))
    speeds = {(m.movement_mode, m.value) for m in foe.modifiers.values() if m.target_field == "speed_ft"}
    assert ("fly", -999) in speeds and (None, -10) in speeds
    anchors = [c for c in foe.conditions.values()
               if c.condition_id == "condition:typed.cannot_willingly_teleport"]
    assert len(anchors) == 1 and anchors[0].data["repeat_save"]["ability"] == "STR"
    assert anchors[0].data["repeat_save"]["when"] == "end"
    assert any(c.condition_id.startswith("condition:typed.rider_repeat_group.")
               for c in foe.conditions.values())
    assert typed_executor.teleport_blocked(foe) is True
    # A successful end-of-turn repeat removes the anchor; the group ledger
    # then removes the speed modifiers and the teleport bar with it.
    from combat import save_context

    foe.conditions.pop(anchors[0].instance_id)
    save_context.repeat_ended(engine, foe)
    speeds_after = {(m.movement_mode, m.value) for m in foe.modifiers.values()
                    if m.target_field == "speed_ft"}
    assert ("fly", -999) not in speeds_after and (None, -10) not in speeds_after
    assert not any(c.condition_id.startswith("condition:typed.rider_repeat_group.")
                   for c in foe.conditions.values())
    assert typed_executor.teleport_blocked(foe) is False

    # Successful save in play: only the fly-keyed -20 and the teleport bar
    # until your next turn; no fly-to-zero and no walk penalty.
    engine = Gate2Engine(ROOT, match_seed="ENGPUSH255-NAIL-SAVE")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.hero.sky_nailing", [foe])
    foe.saving_throws["STR"] = 30
    typed_executor.block_save(ctx, copy.deepcopy(save))
    speeds = {(m.movement_mode, m.value) for m in foe.modifiers.values() if m.target_field == "speed_ft"}
    assert ("fly", -20) in speeds and ("fly", -999) not in speeds and (None, -10) not in speeds
    assert any(c.condition_id == "condition:typed.cannot_willingly_teleport"
               for c in foe.conditions.values())
    assert typed_executor.teleport_blocked(foe) is True


def test_short_saber_infighting_shove_only_lands_within_five_feet():
    # RETYPE6: Printed "hit a creature within 5 feet ... you may make a shove
    # attempt" gated the modifier save on a GM-confirmed distance. The save
    # now sits inside the general if_adjacent row; the qualifying-weapon
    # confirmation stays a rider (no typed weapon-name gate exists).
    import copy

    mechanics = _named_c_mechanics()
    modifier = mechanics["tianxia.talent.sabers.short_saber_infighting_entry"]["modifier"]
    wrapper = modifier["effects"][0]
    assert wrapper["type"] == "if_adjacent"
    save = wrapper["effects"][0]
    assert save["type"] == "save" and save["ability"] == "STR_OR_DEX"
    mark = save["on_fail"][0]
    assert mark["type"] == "mark" and mark["mark"] == "Guard Pressured"
    # Adjacent and the shove save fails: Guard Pressured lands.
    engine = Gate2Engine(ROOT, match_seed="RETYPE6-SABER-NEAR")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.hero.short_saber", [foe])
    actor.position, foe.position = Position(x=0, y=0, z=0), Position(x=1, y=0, z=0)
    foe.saving_throws["STR"] = -20
    foe.saving_throws["DEX"] = -20
    typed_executor.if_adjacent(ctx, copy.deepcopy(wrapper))
    assert any("guard_pressured" in c.condition_id for c in foe.conditions.values())
    # Beyond 5 feet the same failed save never happens: no mark.
    engine = Gate2Engine(ROOT, match_seed="RETYPE6-SABER-FAR")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.hero.short_saber", [foe])
    actor.position, foe.position = Position(x=0, y=0, z=0), Position(x=20, y=20, z=0)
    foe.saving_throws["STR"] = -20
    foe.saving_throws["DEX"] = -20
    typed_executor.if_adjacent(ctx, copy.deepcopy(wrapper))
    assert not any("guard_pressured" in c.condition_id for c in foe.conditions.values())


def test_retype155_stolen_rhythm_save_spends_string_and_applies_chosen_effects():
    # RETYPE155 + RETYPE155F1: Bible 03_spirit_awakening_traditions.md:3750-3772 Stolen
    # Rhythm was the bespoke string_rhythm type, which has no engine handler and fell
    # back to a GM rider line, so none of its printed effects ran. The first retype
    # gated the save with if_marked, but that is not the printed Requirement
    # (activation.requirement is read by no code) and it returns silently, so in a
    # normal fight the action was offered, charged 3 Resonance and the Bonus Action,
    # and resolved nothing. The Requirement now lives where the engine enforces it
    # (target.requires_mark, as Gate of No Return): with no String the action is not
    # offered on that creature at all. A failed Wisdom save spends one String and
    # chooses two effects; a success chooses one and keeps the String. The Help and
    # movement-mode choices stay rider options (no general kind on main); Catch the
    # Beat stays a rider, and Strings are placed by hand (Threaded Step is a rider),
    # which the row's Requirement rider says where a player picks the action.
    import copy

    mechanics = _named_c_mechanics()
    row = mechanics["tianxia.tradition.spirit.soulstring_dancer.feature.stolen_rhythm"]
    assert row["typing_status"] == "reviewed_final"
    assert row["target"] == {"requires_mark": "Choreography String"}
    save = row["effects"][0]
    assert save["type"] == "save" and save["ability"] == "wis"
    assert not any(r.get("type") == "if_marked" for r in _named_c_walk(row))
    spend = next(r for r in save["on_fail"] if r["type"] == "spend_mark")
    assert spend["mark"] == "Choreography String"
    fail_choice = next(r for r in save["on_fail"] if r["type"] == "choose_effects")
    ok_choice = next(r for r in save["on_success"] if r["type"] == "choose_effects")
    assert fail_choice["count"] == 2 and ok_choice["count"] == 1
    labels = [o["label"] for o in fail_choice["options"]]
    assert labels == [o["label"] for o in ok_choice["options"]] and len(labels) == 6
    # Each printed option names one engine effect type (the Help-Advantage and movement-mode
    # options are GM riders). Asserting the type before dispatch keeps this test on the row:
    # if a kind were renamed here, the engine would fall back to a rider line instead of running
    # the effect, and the earlier duel assertions (Speed / no Reactions) would go silent.
    expected_types = ["speed", "reaction_denied", "disadvantage", "rider", "standing_burden", "rider"]
    assert [o["effects"][0]["type"] for o in fail_choice["options"]] == expected_types
    assert [o["effects"][0]["type"] for o in ok_choice["options"]] == expected_types

    mid = "tianxia.tradition.spirit.soulstring_dancer.feature.stolen_rhythm"
    string_id = typed_executor.mark_condition_id("Choreography String", ME)

    def offered_on(engine):
        ids = {a.source_definition_id for a in engine.action_catalog.values()
               if ((a.parameters or {}).get("typed") or {}).get("source") == mid}
        assert ids
        return ids, [c for c in engine.legal_candidates()
                     if c.source_definition_id in ids and FOE in (c.target_ids or ())]

    def fresh_engine(seed):
        engine = duel([mid], seed=seed)
        me = engine.state.actors[ME]
        # The duel sheet's Qi chassis carries no Resonance pool; the printed cost is 3 Resonance.
        me.resource_maximums["resource:core.resonance"] = 99
        me.resources["resource:core.resonance"] = 10
        return engine

    # No String on the foe: the engine's own target gate (target_requires_condition,
    # compiled from target.requires_mark) refuses the action, so it is not offered and
    # cannot be paid for. Planting the String before candidate selection offers it.
    engine = fresh_engine("RETYPE155-GATE")
    me = engine.state.actors[ME]
    ids, candidates = offered_on(engine)
    assert not candidates
    assert all(engine.action_catalog[i].parameters["target_requires_condition"] == string_id for i in ids)
    foe = engine.state.actors[FOE]
    _plant_condition(engine, foe, string_id, ME)
    # Failed save (WIS -30 against DC 16): the String is spent, 3 Resonance is paid,
    # and the unanswered choice defaults to the first two printed effects (Speed -10,
    # no Reactions), as in the RETYPE-CHOOSE row.
    foe.saving_throws["WIS"] = -30
    _, candidates = offered_on(engine)
    assert candidates
    engine.execute_intent(_intent(candidates[0]))
    assert not _held(foe, string_id)
    assert me.resources["resource:core.resonance"] == 7
    assert any(m.target_field == "speed_ft" and m.value == -10 for m in foe.modifiers.values())
    assert _held(foe, "condition:typed.reaction_denied")
    # Successful save (WIS +30): the String stays, 3 Resonance is still paid, and one
    # effect (Speed -10) lands.
    engine = fresh_engine("RETYPE155-OK")
    foe = engine.state.actors[FOE]
    _plant_condition(engine, foe, string_id, ME)
    foe.saving_throws["WIS"] = 30
    _, candidates = offered_on(engine)
    assert candidates
    engine.execute_intent(_intent(candidates[0]))
    assert _held(foe, string_id)
    assert engine.state.actors[ME].resources["resource:core.resonance"] == 7
    assert any(m.target_field == "speed_ft" and m.value == -10 for m in foe.modifiers.values())
    assert not _held(foe, "condition:typed.reaction_denied")
    # The two typed choices the default menu does not reach run from their own rows.
    engine = Gate2Engine(ROOT, match_seed="RETYPE155-OPTS")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(r for r in engine.state.actors.values() if r.active and r.entity_id != actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.hero.stolen_rhythm", [foe])
    by_label = {o["label"]: o["effects"][0] for o in fail_choice["options"]}
    typed_executor.block_advantage(
        ctx, copy.deepcopy(by_label["Disadvantage on the next weapon attack"]))
    assert any(m.target_field == "attack_mode" and str(m.value) == "DISADVANTAGE"
               for m in foe.modifiers.values())
    typed_executor.run_effects(
        ctx, [copy.deepcopy(by_label[
            "Must spend 5 additional feet of movement to stand from Prone or change elevation"])])
    burden = _held(foe, "condition:typed.standing_burden")
    assert burden and burden[0].data["extra_ft"] == 5 and burden[0].data["elevation_extra_ft"] == 5


def test_spirit_weighted_projectile_snipe_options_are_typed_and_land():
    # RETYPE139: Spirit-Weighted Projectile's printed choice sat in a model_v2
    # row whose speed and Concentration rows were top-level effects under an
    # empty modifier, so no Snipe Shot variant ever carried them, and the
    # lodged and cannot-benefit-from-Invisible clauses were riders only. The
    # row is now the general Snipe modifier (expend Martial Focus, on hit
    # choose one) with each option on its dispatched kind.
    import copy

    mechanics = _named_c_mechanics()
    mechanic = mechanics["tianxia.talent.sniper.qi_line_sight_supernatural_trajectories#spirit_weighted_projectile"]
    assert mechanic["typing_status"] == "reviewed_final"
    modifier = mechanic["modifier"]
    assert modifier["targets"] == ["Snipe Shot"] and modifier["when"] == "hit"
    assert modifier.get("martial_focus") is True and modifier["group"] == "Snipe"
    options = {row["label"]: row["effects"] for row in modifier["options"]}
    assert set(options) == {
        "Projectile Lodged", "Speed Reduced by 10 Feet",
        "Cannot Benefit From Invisibility", "Concentration Disadvantage",
    }
    lodged = options["Projectile Lodged"][0]
    assert lodged["type"] == "state" and lodged["duration"] == "until_removed"
    speed = options["Speed Reduced by 10 Feet"][0]
    assert speed["type"] == "speed" and speed["flat"] == -10
    assert speed["duration"] == "until_end_of_your_next_turn"
    anti_invisible = options["Cannot Benefit From Invisibility"][0]
    assert anti_invisible["type"] == "rider"
    concentration = options["Concentration Disadvantage"][0]
    assert concentration["type"] == "disadvantage"
    assert concentration["roll_target"]["kind"] == "concentration"
    assert concentration["roll_target"]["next"] is True
    assert concentration["expires_on"] == "START_OF_SOURCE_NEXT_TURN"
    # The counts-as-magical clause has no dispatched form and stays a GM rider.
    line = roll_clause("02_aspects_of_the_dao/64_sniper.md", "Spirit-Weighted Projectile")
    assert "Counts as magical" in line
    engine = Gate2Engine(ROOT, match_seed="RETYPE139-SPIRIT-WEIGHTED")
    actor = engine.state.actors[engine.state.current_actor_id]
    foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.hero.spirit_weighted", [foe])
    typed_executor.block_speed(ctx, copy.deepcopy(speed))
    assert any(m.target_field == "speed_ft" and m.value == -10 for m in foe.modifiers.values())
    typed_executor.block_advantage(ctx, copy.deepcopy(concentration))
    held = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.concentration_mode"]
    assert len(held) == 1 and held[0].data["rule"] == {"concentration_mode": "DISADVANTAGE", "next": True}
    typed_executor.state(ctx, copy.deepcopy(lodged))
    lodged_rows = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.state.lodged_projectile"]
    assert len(lodged_rows) == 1 and lodged_rows[0].expires_on == "UNTIL_REMOVED"
    typed_executor.block_rider(ctx, copy.deepcopy(anti_invisible))
    assert any(
        event.event_type == "GM_RIDER"
        and str(event.payload.get("rider") or "").endswith(
            "authority/bible/02_aspects_of_the_dao/64_sniper.md:65")
        for event in engine.events
    )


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
    # Riders are present and carry the GM boundary on every copy ("(GM" survives the public
    # mirror's prose scramble); the exact plain-wording phrases pin only where readable.
    # The (GM) boundary and no-internal-ids checks below hold on either copy.
    assert haymaker and conditioning
    assert "(GM" in haymaker and "(GM" in conditioning
    assert all("(GM" in rider for rider in mechanics[_HAYMAKER]["riders"])
    assert all("(GM" in rider for rider in mechanics[_INTENSE_CONDITIONING]["riders"])
    if "GM calls these repeat saves" in haymaker:
        assert "speaks audibly" in haymaker and "GM calls these repeat saves" in haymaker
        assert "repeats the Charisma saving throw" in conditioning and "GM calls these repeat saves" in conditioning
    if "speaks audibly" in haymaker or "saving throw" in haymaker:  # readable (private) copy
        assert "speaks audibly" in haymaker and "GM calls these repeat saves" in haymaker
    if "saving throw" in conditioning:  # readable (private) copy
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


def test_poison_domain_area_is_lightly_obscured_in_its_compiled_zone_spec():
    # Bible tianxia.talent.poison.poison_domain_court_of_the_thousand_toxins_cl_10: "Enemies treat the area as
    # lightly obscured by toxic vapor, incense, dust, or spiritual venom."
    # The zone effect states obscured light as data; the rider keeps only the
    # enemy-only scope the compiled area does not carry.
    bundle = compile_character(sheet(["tianxia.talent.poison.poison_domain_court_of_the_thousand_toxins_cl_10"]), actor_id=ME)
    rows = [row for row in bundle["action_catalog"]
            if str(row.get("display_name") or "").startswith("Poison Domain")]
    assert rows, [row.get("display_name") for row in bundle["action_catalog"]]
    spec = rows[0]["parameters"]["typed"].get("zone_spec") or {}
    assert spec.get("obscured") == "light"
    assert (spec.get("visual") or {}).get("obscured") == "light"


def test_listen_through_tension_headers_are_typed_fields_not_riders():
    # Bible authority/bible/02_aspects_of_the_dao/73_thread.md:30: "Listen
    # Through Tension (Bonus Action, 0 CP): Sense vibration through any
    # active Thread Line ... or gain Advantage ... until end of next turn."
    # The admitted record's header Cost/Range lines restated the typed
    # cost [] and range text; the generated authority must carry the
    # headers as fields, keep the typed Advantage benefit, and not carry
    # header restatements as riders. The senses_information clauses are
    # not asserted here: they stay GM riders pending a line-scoped form.
    mechanics = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"]
    record = mechanics["THREAD_BASE_LISTEN_THROUGH_TENSION"]
    assert record["activation"]["economy"] == "bonus_action"
    assert record["cost"] == []
    assert record["range"] == {"kind": "special", "feet": None, "text": "One active Thread Line you maintain."}
    riders = record.get("riders") or []
    assert not [r for r in riders if r.lower().startswith(("range:", "cost:"))], riders
    advantage = [e for e in record["effects"] if e.get("type") == "advantage"]
    assert len(advantage) == 1
    assert advantage[0]["roll_target"]["checks"] == ["Perception", "Insight", "Survival"]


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
                          ("tianxia.talent.fire.white_hot_focus_overheat_talent", "tianxia.talent.fire")):
        hold_roll_record(engine, holder, {"roll": "save", "mode": "DISADVANTAGE", "consume": "next",
                                          "scope": {"source": scope}}, source=source)
    got = roll_modifiers(engine, holder, "save", "tianxia.path.spirit_awakening.feature.mind_spike")
    assert [row["mode"] for row in got] == ["DISADVANTAGE"]
    remaining = [c for c in holder.conditions.values() if c.condition_id == ROLL_RECORD]
    assert len(remaining) == 1 and remaining[0].source_definition_id == "tianxia.talent.fire.white_hot_focus_overheat_talent"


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
        tmp_path, ["tianxia.talent.stars.cold_star_mantle_bonus_action_30_ft_conc_1_min_2_cp"], primary="Stamina", foe_ac=1,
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
    # Locate by structure, not evidence prose: the public copy scrambles the
    # evidence sentence, and this mechanic carries exactly one roll_modifier row.
    roll_rows = [row for row in _authority_effect_rows(
        "tianxia.subpath.qi.nine_arts_transcendent_cultivator.feature.art_rotation")
        if row.get("type") == "roll_modifier"]
    assert len(roll_rows) == 1
    row = roll_rows[0]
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


def _authority_effect_rows(mechanic_id, data=None):
    """Every typed effect row of one mechanic in the built authority (ATKRET3 parked rows)."""
    if data is None:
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


# RETYPE21 parked rows (proficiency_acquisition): build-time proficiency, expertise and
# learning choices, one out-of-combat prep, and one talent-sharing grant. No existing
# engine kind carries them: general_skill_expertise is fixed-skill Expertise only
# (compile_expertise reads top-level rows), there is no proficiency compiler and no
# learn-a-talent effect, and Advisory Researcher's temporary talent grant has no hook
# (combat/rules/feature_status.d/eye.json). Each row pins the parked state so a retype
# lands only with the form it needs: (mechanic, Bible book, printed needle, effect types).
RETYPE21_PARKED = (
    ("ATHLETICS_BASE_ATHLETIC_TRAINING", "02_aspects_of_the_dao/04_athletics.md",
     "Gain proficiency in **Athletics or Acrobatics**", ()),
    ("AIR_BASE_WIND_HAND_TRAINING", "02_aspects_of_the_dao/01_air.md",
     "When you learn Way of Air, gain proficiency in", ()),
    ("TAL_THE_HIDDEN_EYE_SKILL_AFFINITY_STEALTH", "02_aspects_of_the_dao/34_the_hidden_eye.md",
     "Gain **Stealth** proficiency", ()),
    ("TAL_FATE_THREEFOLD_LEDGER", "02_aspects_of_the_dao/24_fate.md",
     "Learn **1 additional Fate Method**", ()),
    ("tianxia.talent.earth.patient_roadmaker_buried_trace_1_min_out_of_combat", "02_aspects_of_the_dao/22_earth.md",
     "Patient Roadmaker & Buried Trace (1 min out of combat)", ("disadvantage", "advantage")),
    ("TAL_THE_HIDDEN_EYE_EXPERT_SCOUT", "02_aspects_of_the_dao/34_the_hidden_eye.md",
     "Gain **Expertise** in Investigation, Perception, Stealth, or Survival", ()),
    ("TAL_VERDANT_GROWTH_FARMER_S_PATIENT_HAND", "02_aspects_of_the_dao/76_verdant_growth.md",
     "gain proficiency (or Expertise) in Survival, Nature, Medicine", ()),
)


@lru_cache(maxsize=1)
def _retype21_authority():
    # One parse of the 11 MB authority shared by the eight rows below.
    return json.loads((ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("mechanic_id,book,needle,effect_types", RETYPE21_PARKED,
                         ids=[row[0] for row in RETYPE21_PARKED])
def test_retype21_proficiency_rows_stay_parked_until_a_form_exists(mechanic_id, book, needle, effect_types):
    roll_clause(book, needle)
    # The legacy parameter id predates the repeatable authority key for the same Bible row.
    if mechanic_id == "TAL_THE_HIDDEN_EYE_EXPERT_SCOUT":
        lookup_id = "tianxia.talent.the_hidden_eye.expert_scout_repeatable"
    else:
        lookup_id = mechanic_id
    # The type tuple has no general_skill_expertise row: printed proficiency is not the fixed-skill
    # Expertise kind that compile_expertise would apply at 2 x Proficiency Bonus.
    data = _retype21_authority()
    rows = _authority_effect_rows(lookup_id, data)
    assert tuple(row["type"] for row in rows) == effect_types, mechanic_id
    mechanic = data["mechanics"][lookup_id]
    assert mechanic["coverage"] != "FULL", mechanic_id
    rules_text = json.loads((ROOT / "authority" / "typed_mechanics" / "rules_text.json")
                            .read_text(encoding="utf-8"))
    printed = rules_text[lookup_id]
    assert printed.startswith("###")
    readable_marker = {
        "AIR_BASE_WIND_HAND_TRAINING": "You also learn",
        "ATHLETICS_BASE_ATHLETIC_TRAINING": "if proficient in both",
        "TAL_FATE_THREEFOLD_LEDGER": "may be taken twice",
        "TAL_THE_HIDDEN_EYE_EXPERT_SCOUT": "must already be proficient",
        "TAL_THE_HIDDEN_EYE_SKILL_AFFINITY_STEALTH": "if already proficient",
    }.get(mechanic_id, needle)
    if readable_marker in printed:  # readable (private) copy
        assert needle in printed, mechanic_id
    if mechanic_id == "tianxia.talent.earth.patient_roadmaker_buried_trace_1_min_out_of_combat":
        # Its typed check modes stay as built (the 1-minute choice happens out of combat).
        by_type = {row["type"]: row for row in rows}
        assert by_type["disadvantage"]["roll_target"]["checks"] == ["Survival"]
        assert sorted(by_type["advantage"]["roll_target"]["checks"]) == ["Investigation", "Survival"]


def _probe_patron_overwhelm_parked(tmp_path):
    # Parked (ATKRET3F1): the row rides the technique via _attach(when="use"), which appends it after
    # the technique's own save, so a consume:"next" record would land on a later save. It stays an
    # attack_modifier until a pre-save placement exists.
    line = roll_clause("03_paths_and_subpaths/02_qi_cultivation_subpaths.md",
                       "Subtract `1d4` from the first saving throw made against the technique")
    assert "Overwhelm" in line
    rows = _authority_effect_rows("tianxia.subpath.qi.shugenja.feature.patron_spirit_s_favor")
    assert not [row for row in rows if row.get("type") == "roll_modifier"]
    # The one parked attack_modifier, found by shape: the public mirror scrambles the long
    # evidence/"on" prose, so wording filters cannot run there; the Bible line above pins
    # the printed clause and the dice/applies_to shape pins the row.
    found = [row for row in rows if row.get("type") == "attack_modifier"]
    assert len(found) == 1
    row = found[0]
    # "on" is prose the public copy scrambles; roll_target carries the same pin.
    assert row["applies_to"] == "target" and row["roll_target"] == {"kind": "save"}
    assert row["on"]
    if "saving throw" in row["on"]:  # readable (private) copy: pin the printed scope
        assert row["on"] == "the first saving throw made against the technique"
    assert row["dice"] == {"count": 1, "count_formula": None, "sides": 4, "bonus": None, "bonus_formula": None}


def _probe_court_alchemy_check_parked(tmp_path):
    # Parked (ATKRET3F1): no production checkpoint reads "check" roll records (only save, attack and
    # damage call roll_modifiers), so a roll_modifier row would be inert held data behind a pill.
    line = roll_clause("02_aspects_of_the_dao/02_alchemy.md", "Your Alchemy Checks gain `+2`",
                       after="Court of the Three-Legged Cauldron")
    assert "Alchemy Checks" in line
    rows = _authority_effect_rows("tianxia.talent.alchemy.court_of_the_three_legged_cauldron_alchemy_domain")
    assert not [row for row in rows if row.get("type") == "roll_modifier"]
    # Found by shape (the one attack_modifier): the public mirror scrambles
    # the evidence/"on" prose; the Bible line above pins the printed clause.
    found = [row for row in rows if row.get("type") == "attack_modifier"]
    assert len(found) == 1
    row = found[0]
    assert row["flat"] == 2 and row["applies_to"] == "self"
    assert row["on"]
    if "Alchemy Checks" in row["on"]:  # readable (private) copy: pin the printed scope
        assert row["on"] == "Alchemy Checks"


def _probe_gravity_sense_check_parked(tmp_path):
    # Parked (ATKRET3F1): same missing "check" checkpoint as Court, and the passive row has no
    # activation that applies it. The +2 stays printed as a rider until a check checkpoint exists.
    line = roll_clause("02_aspects_of_the_dao/31_gravity.md", "`+2` on Gravity Cultivation Checks")
    assert "Gravity Sense" in line
    rows = _authority_effect_rows("tianxia.talent.gravity.field_arts#gravity_sense")
    assert not [row for row in rows if row.get("type") == "roll_modifier"]
    # Found by shape (the one attack_modifier): the long evidence sentence scrambles on the
    # public mirror; the Bible line above pins the printed clause. Locate by structure,
    # not evidence prose.
    found = [row for row in rows if row.get("type") == "attack_modifier"]
    assert len(found) == 1
    assert found[0]["flat"] == 2 and found[0]["applies_to"] == "self"
    # No readable-copy evidence pin: the Bible line above pins the printed
    # clause, and quoting the evidence sentence here kept this file private.


def _probe_thread_the_weapon_parked(tmp_path):
    # Parked (ATKRET3F1): the reaction resolves after the triggering attack roll, so a
    # consume:"next" attack record misses that attack and penalizes the foe's next one instead.
    # It stays an attack_modifier until the reaction can apply at the pre-roll checkpoint.
    line = roll_clause("02_aspects_of_the_dao/53_puppetry.md", "reduce attack roll by `PB`")
    assert "Thread the Weapon" in line
    rows = _authority_effect_rows("tianxia.talent.puppetry.control_grapple_swarms#thread_the_weapon")
    assert not [row for row in rows if row.get("type") == "roll_modifier"]
    # Found by shape (formula pb at flat 0; the other attack_modifier is flat -1): the
    # evidence sentence scrambles on the public mirror; the Bible line above pins the clause.
    # Locate by structure, not evidence prose: the PB-scaled attack_modifier.
    found = [row for row in rows if row.get("type") == "attack_modifier"
             and row.get("formula") == "pb" and row.get("flat") == 0]
    assert len(found) == 1
    row = found[0]
    assert row["flat"] == 0 and row["formula"] == "pb" and row["applies_to"] == "attacker"
    if "Proficiency" in str(row.get("evidence")):  # readable (private) copy: pin the wording
        assert str(row.get("evidence")) == "reduce the attack roll by your Proficiency Bonus"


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
        row = _printed_row("tianxia.talent.fate.court_of_the_heavenly_ledger_fate_domain", type="roll_modifier", roll=roll)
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
    row = _printed_row("tianxia.talent.fate.court_of_the_heavenly_ledger_fate_domain", type="roll_modifier", amount="-1d4")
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
        row = _printed_row("tianxia.talent.glass.palace_lens_array_break_the_proud_weapon_ten_angle_refraction_testimony", type="roll_modifier", applies_to=applies_to)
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
    row = _printed_row("tianxia.talent.ice.world_fang_icefall_palace_walls_frozen_trajectory#frozen_trajectory_seal", type="roll_modifier", applies_to="attacker")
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


def _probe_grounding_breath(tmp_path):
    # Pins the typed data row only (amount, categories, once gate). No passive
    # route holds this record yet (parent_route_unproven in test_automation_truth),
    # so the engine half below proves the general held-record mechanics, not an
    # end-to-end grant to a player.
    row = _printed_row("tianxia.talent.lightning.grounding_breath_reaction_0_cp", type="roll_modifier", roll="save")
    assert row["applies_to"] == "self" and row["amount"] == "pb" and row["consume"] == "held"
    assert row["once_per_turn"] == "grounding_breath"
    assert row["against"] == ["damage:lightning", "damage:thunder", "paralyzed", "prone"]
    if "Proficiency Bonus" in str(row.get("evidence")):  # readable (private) copy: pin the wording
        assert "saving throw" in str(row["evidence"])
    engine = duel([])
    holder = engine.state.actors[ME]
    hold_roll_record(engine, holder, _printed_roll_record(row), source="test:grounding")
    # A save the talent does not name leaves the record held and the once gate unspent.
    assert roll_modifiers(engine, holder, "save", against={"charmed"}) == []
    got = roll_modifiers(engine, holder, "save", against={"damage:lightning"})
    assert [held["amount"] for held in got] == [holder.proficiency_bonus]
    # Once until the start of the holder's next turn: held, but spent this turn.
    assert roll_modifiers(engine, holder, "save", against={"damage:thunder"}) == []
    holder.turn_flags.clear()
    got = roll_modifiers(engine, holder, "save", against={"prone"})
    assert [held["amount"] for held in got] == [holder.proficiency_bonus]
    # The record itself is held, never spent by a roll.
    assert [c for c in holder.conditions.values() if c.condition_id == ROLL_RECORD]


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
    ("Grounding Breath", _probe_grounding_breath),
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


# ---------------------------------------------------------------- dynamic chooser (F9): chooser-field rows
# One row per choose_from case: who decides (chooser: target) and options read from the affected creature's
# live state. RATCHET1 fold of test_dynamic_chooser.py; keyed by ability id, no quoted printed rules text.
SMOKE_OF_RETURNING_BREATH = "tianxia.talent.alchemy.restorative_energy_treacherous_pills_uncommon_recipes#smoke_of_returning_breath"
SMOKE_ACTION = "Field Formula: Medicinal Smoke"
PRONE_OPTION = "stand_from_prone"
ADVANTAGE_OPTION = "advantage_next_con_save"
SMOKE_STATIC_OPTIONS = {PRONE_OPTION, ADVANTAGE_OPTION}


def _chooser_engine():
    engine = duel(SMOKE_OF_RETURNING_BREATH, ally_mids=SMOKE_OF_RETURNING_BREATH)
    engine.state.actors[ALLY].maximum_hp = engine.state.actors[ALLY].current_hp = 300
    return engine


def _chooser_answers(engine, pick):
    asked = []

    def provider(request):
        asked.append(request)
        options = list(request["legal_option_ids"])
        chosen = pick(options) if callable(pick) else options[:1]
        return ReactionDecision(checkpoint=request["checkpoint"], reactor_id=request["reactor_id"],
                                reaction_source_id=request["reaction_source_id"],
                                selection="DECLINE" if chosen is None else "USE",
                                option_ids=tuple(chosen or ())), None

    engine.set_reaction_provider(provider)
    return asked


def _chooser_context(engine, target):
    me = engine.state.actors[ME]
    action = next((row for row in engine.action_catalog.values()
                   if row.owner_id == me.entity_id and row.display_name == SMOKE_ACTION), None)
    assert action is not None, f"{SMOKE_ACTION!r} is not in the action catalog for ME"
    intent = ActionIntent(intent_id="i-smoke", decision_id="d-smoke", candidate_id="c-smoke",
                          state_version=engine.state.state_version, actor_id=me.entity_id,
                          target_ids=(target.entity_id,))
    return typed_executor.Context(engine, me, action, intent,
                                  {"source": action.source_definition_id, "numbers": {"pb": 4, "cl": 10}},
                                  [target], target, {})


def _smoke_effect_row():
    """The Smoke choice as the engine runs it: the row compiled onto Medicinal Smoke itself (not the raw mechanic)."""
    engine = _chooser_engine()
    me = engine.state.actors[ME]
    action = next(row for row in engine.action_catalog.values()
                  if row.owner_id == me.entity_id and row.display_name == SMOKE_ACTION)
    rows = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "choose_effects" and node.get("name") == "Smoke of Returning Breath":
                rows.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(action.parameters)
    assert len(rows) == 1, f"Medicinal Smoke must carry exactly one compiled Smoke choice, found {len(rows)}"
    return rows[0]


def _probe_smoke_target_chooses_and_removes_one():
    engine = _chooser_engine()
    ally = engine.state.actors[ALLY]
    engine._apply_condition(ally, "condition:typed.blinded", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    engine._apply_condition(ally, "condition:typed.deafened", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    asked = _chooser_answers(engine, lambda options: [next(o for o in options if o not in SMOKE_STATIC_OPTIONS)])
    typed_executor.run_effects(_chooser_context(engine, ally), [dict(_smoke_effect_row())])

    (choice,) = asked
    assert choice["reactor_id"] == ALLY, "the creature the smoke lands on chooses, not the caster"
    remaining = [c.condition_id for c in ally.conditions.values()
                 if c.condition_id in ("condition:typed.blinded", "condition:typed.deafened")]
    assert len(remaining) == 1, remaining


def _probe_two_conditions_offer_two_options_and_only_chosen_ends():
    engine = _chooser_engine()
    ally = engine.state.actors[ALLY]
    engine._apply_condition(ally, "condition:typed.blinded", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    engine._apply_condition(ally, "condition:typed.deafened", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    before = {c.instance_id: c.condition_id for c in ally.conditions.values()}
    asked = _chooser_answers(engine, lambda options: [[o for o in options if o not in SMOKE_STATIC_OPTIONS][0]])
    typed_executor.run_effects(_chooser_context(engine, ally), [dict(_smoke_effect_row())])

    offered = [o for o in asked[0]["legal_option_ids"] if o not in SMOKE_STATIC_OPTIONS]
    assert PRONE_OPTION not in asked[0]["legal_option_ids"], "stand is not offered when the target is not prone"
    assert len(offered) == 2
    held = {c.instance_id for c in ally.conditions.values()}
    assert before[offered[0]] not in {before[i] for i in held}
    assert before[offered[1]] in {before[i] for i in held}


def _probe_static_options_are_unchanged():
    engine = _chooser_engine()
    ally = engine.state.actors[ALLY]
    engine._apply_condition(ally, "condition:typed.blinded", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    asked = _chooser_answers(engine, lambda options: [options[1]])
    row = {"type": "choose_effects", "applies_to": "target", "count": 1,
           "options": [
               {"label": "quiet", "display_label": "Quiet", "effects": [{"type": "condition", "condition": "silenced", "applies_to": "target"}]},
               {"label": "down", "display_label": "Down", "effects": [{"type": "condition", "condition": "prone", "applies_to": "target"}]},
           ]}
    typed_executor.run_effects(_chooser_context(engine, ally), [row])

    assert asked[0]["legal_option_ids"] == ["quiet", "down"], "static options are not mixed with live state"
    held = {c.condition_id for c in ally.conditions.values()}
    assert "condition:typed.prone" in held and "condition:typed.silenced" not in held
    assert "condition:typed.blinded" in held


def _probe_stand_from_prone_offered_only_when_prone_and_ends_prone():
    engine = _chooser_engine()
    ally = engine.state.actors[ALLY]
    engine._apply_condition(ally, "condition:typed.prone", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    engine._apply_condition(ally, "condition:typed.deafened", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    asked = _chooser_answers(engine, lambda options: [PRONE_OPTION])
    typed_executor.run_effects(_chooser_context(engine, ally), [dict(_smoke_effect_row())])

    assert PRONE_OPTION in asked[0]["legal_option_ids"]
    held = {c.condition_id for c in ally.conditions.values()}
    assert "condition:typed.prone" not in held and "condition:typed.deafened" in held


def _probe_advantage_next_con_save_is_granted():
    engine = _chooser_engine()
    ally = engine.state.actors[ALLY]
    asked = _chooser_answers(engine, lambda options: [ADVANTAGE_OPTION])
    typed_executor.run_effects(_chooser_context(engine, ally), [dict(_smoke_effect_row())])

    assert asked[0]["legal_option_ids"] == [ADVANTAGE_OPTION], "with nothing to end, only the Advantage choice remains"
    (grant,) = [c for c in ally.conditions.values() if c.condition_id == "condition:typed.save_against"]
    assert grant.expires_on == "START_OF_SOURCE_NEXT_TURN"
    rule = (grant.data.get("rule") or {}).get("save_against") or {}
    assert rule["mode"] == "ADVANTAGE" and rule["abilities"] == ["CON"] and rule["next"] is True


def _probe_target_may_decline_and_nothing_changes():
    engine = _chooser_engine()
    ally = engine.state.actors[ALLY]
    engine._apply_condition(ally, "condition:typed.blinded", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    asked = _chooser_answers(engine, lambda options: None)
    typed_executor.run_effects(_chooser_context(engine, ally), [dict(_smoke_effect_row())])

    (choice,) = asked
    assert choice["reactor_id"] == ALLY
    held = {c.condition_id for c in ally.conditions.values()}
    assert held == {"condition:typed.blinded"}, held


def _probe_downed_target_is_not_asked():
    engine = _chooser_engine()
    ally = engine.state.actors[ALLY]
    ally.current_hp = 0
    engine._apply_condition(ally, "condition:typed.blinded", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    asked = _chooser_answers(engine, lambda options: options[:1])
    typed_executor.run_effects(_chooser_context(engine, ally), [dict(_smoke_effect_row())])

    assert asked == [], "a down creature cannot be asked to choose"
    held = {c.condition_id for c in ally.conditions.values()}
    assert held == {"condition:typed.blinded"}


DYNAMIC_CHOOSER_ROWS = (
    ("smoke target chooses and one live condition ends", _probe_smoke_target_chooses_and_removes_one),
    ("two live conditions offer two options and only the chosen ends",
     _probe_two_conditions_offer_two_options_and_only_chosen_ends),
    ("static options stay unchanged", _probe_static_options_are_unchanged),
    ("stand from prone offered only when prone and ends prone",
     _probe_stand_from_prone_offered_only_when_prone_and_ends_prone),
    ("advantage on the next Constitution save is granted", _probe_advantage_next_con_save_is_granted),
    ("target may decline and nothing changes", _probe_target_may_decline_and_nothing_changes),
    ("downed target is not asked", _probe_downed_target_is_not_asked),
)


@pytest.mark.parametrize("case,probe", DYNAMIC_CHOOSER_ROWS,
                         ids=[case for case, _ in DYNAMIC_CHOOSER_ROWS])
def test_dynamic_chooser_rows(case, probe):
    probe()


def test_state_applies_to_target_and_default_user(tmp_path):
    """applies_to rows: Heat Pressure lands on the hostile target until its next turn; no applies_to lands on the user."""
    from pathlib import Path as _Path

    from combat import typed_executor as states
    from tests.hunt14_support import ME, FOE, act as hact, fight as hfight, reload as hreload

    root = _Path(__file__).resolve().parents[1]
    magma = (root / "authority" / "bible" / "02_aspects_of_the_dao" / "45_magma.md").read_text(encoding="utf-8").splitlines()
    assert "suffers Heat Pressure until the start of its next turn" in magma[70]
    heat = "condition:typed.state.heat_pressure"
    seen = "condition:typed.state.auspice_seen"

    def carries(engine, actor_id, condition_id):
        return any(condition.condition_id == condition_id for condition in engine.state.actors[actor_id].conditions.values())

    def instances(engine, actor_id, condition_id):
        return {iid for iid, condition in engine.state.actors[actor_id].conditions.items() if condition.condition_id == condition_id}

    _, table, mid = hfight(tmp_path / "mantle", mantle=True, seed=7)
    hact(table, mid, "tianxia.talent.magma.volcanic_control_siege_arts#furnace_mantle")
    for _ in range(20):
        if carries(hreload(tmp_path / "mantle", mid), FOE, heat):
            break
        hact(table, mid, "end")
    else:
        raise AssertionError("Furnace Mantle never applied Heat Pressure to the hostile creature")

    loaded = hreload(tmp_path / "mantle", mid)
    assert carries(loaded, FOE, heat)
    assert not carries(loaded, ME, heat), "the user must not carry the target's Heat Pressure"

    # if_state reads the same subject: the nested rows run against the target that holds the state.
    me, foe = loaded.state.actors[ME], loaded.state.actors[FOE]
    source = next(iter(loaded.action_catalog.values())).source_definition_id
    ctx = states.context(loaded, me, source, [foe])
    states.if_state(ctx, {"type": "if_state", "names": ["heat_pressure"], "applies_to": "target",
                          "effects": [{"type": "state", "name": "auspice_seen", "applies_to": "target"}]})
    assert carries(loaded, FOE, seen)
    assert not carries(loaded, ME, seen)

    # The printed turn edge: gone at the start of the target's next turn, not at the applier's.
    first = instances(loaded, FOE, heat)
    assert first
    hact(table, mid, "end")
    assert instances(hreload(tmp_path / "mantle", mid), FOE, heat) & first, "swept at the applier's turn start, not the holder's next turn"
    for _ in range(20):
        if not (instances(hreload(tmp_path / "mantle", mid), FOE, heat) & first):
            break
        hact(table, mid, "end")
    else:
        raise AssertionError("Heat Pressure outlived the start of the target's next turn")

    # A state row without applies_to still lands on the user.
    _, _, mid2 = hfight(tmp_path / "default", mantle=True, seed=7)
    loaded2 = hreload(tmp_path / "default", mid2)
    me2 = loaded2.state.actors[ME]
    source2 = next(iter(loaded2.action_catalog.values())).source_definition_id
    ctx2 = states.context(loaded2, me2, source2, [])
    states.state(ctx2, {"type": "state", "name": "self_check", "duration": "one_minute"})
    assert carries(loaded2, ME, "condition:typed.state.self_check")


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
    from combat import effect_eligibility as menus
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
    record = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"]["tianxia.talent.alchemy.poison_pill_recipe_volatile"]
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


# ---------------------------------------------------------------- RETYPE124 rows
# Data probes on the generated authority, like _probe_speed_halved above: each pins the exact
# fields the compiler and executor read for one Bible clause retyped in RETYPE124.
def _retype124_record(mechanic_id):
    return json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"][mechanic_id]


def _probe_retype124_rotting_one_minute(tmp_path):
    record = _retype124_record("tianxia.talent.alchemy.poison_pill_recipe_volatile")
    options = {option["label"]: option for option in record["options"]}
    on_fail = options["Rotting Pill"]["effects"][0]["on_fail"]
    row, = [row for row in on_fail if row.get("type") == "healing_reduction"]
    assert row.get("duration") == "one_minute", row
    # The evidence is the cited Bible clause (02_alchemy.md:96): a turn-lifetime phrase in
    # evidence text would override the counted one-minute duration in effect_expiry.
    assert "02_aspects_of_the_dao/02_alchemy.md:96" in row.get("evidence", ""), row
    assert "next turn" not in row.get("evidence", ""), row


def _probe_retype124_court_start_save(tmp_path):
    record = _retype124_record("tianxia.talent.earth.earth_domain_court_of_bearing_ground_earth_domain")
    zone, = [row for row in record["effects"] if row.get("type") == "zone"]
    assert zone.get("difficult") == "hostile", zone
    trigger, = zone["triggers"]
    assert trigger["on"] == ["start"] and trigger["who"] == "hostile", trigger
    save, = trigger["effects"]
    assert save["type"] == "save" and save["ability"] == "str", save
    damage, = [row for row in save["on_fail"] if row.get("type") == "damage"]
    assert damage["dice"] == {"count": 3, "sides": 8}, damage
    assert damage["damage_types"] == ["bludgeoning"], damage
    assert any(row.get("type") == "mark" and row.get("mark") == "Burden Mark" for row in save["on_fail"]), save["on_fail"]
    assert any(row.get("type") == "condition" and row.get("condition") == "no_dash" for row in save["on_fail"]), save["on_fail"]
    assert any(row.get("type") == "half_damage" for row in save["on_success"]), save["on_success"]
    assert any(row.get("type") == "ac_bonus" and row.get("flat") == 1 and row.get("applies_to") == "ally"
               for row in record["effects"]), record["effects"]
    # The stripped Earth Response group modifier and its spend_mark row are gone: responses are GM-run.
    assert not record.get("modifier"), record.get("modifier")
    assert not [row for row in record["effects"] if row.get("type") == "spend_mark"], record["effects"]


def _probe_retype124_sow_living_claim_zone(tmp_path):
    record = _retype124_record("TAL_VERDANT_GROWTH_SOW_LIVING_CLAIM")
    assert record["range"] == {"kind": "feet", "feet": 30}, record["range"]
    assert record["area"]["shape"] == "cube" and record["area"]["size_ft"] == 5, record["area"]
    assert record["area"].get("placed") is True, record["area"]
    zone, = record["effects"]
    assert zone["type"] == "zone" and zone.get("duration") == "one_minute", zone
    assert "02_aspects_of_the_dao/76_verdant_growth.md:36" in zone.get("evidence", ""), zone


RETYPE124_ROWS = (
    ("rotting_no_heal_one_minute", _probe_retype124_rotting_one_minute),
    ("court_start_save", _probe_retype124_court_start_save),
    ("sow_living_claim_zone", _probe_retype124_sow_living_claim_zone),
)


@pytest.mark.parametrize("case,probe", RETYPE124_ROWS, ids=[case for case, _ in RETYPE124_ROWS])
def test_retype124_rows_behave(case, probe, tmp_path):
    probe(tmp_path)


def _probe_effect_choices_ally(tmp_path):
    # The choice is inert unless the action carries a target: choose_effects returns early on ctx.target is None.
    from tests.worker2_support import ALLY, candidate, fixture, settle

    combat, table, mid = fixture(tmp_path, ["tianxia.talent.music.rallying_song_bonus_action_1_cp_or_expend_focus"])
    cast = candidate(combat, mid, "Rallying Song", target=ALLY)
    prompts = settle(table, mid, cast.candidate_id)
    assert any(p["context"]["reaction_source_id"].startswith("choice:needle.effect_choices") for p in prompts), prompts


CHOICE_EFFECT_ROWS = (
    ("effect_choices ally", _probe_effect_choices_ally),
)


@pytest.mark.parametrize("field,probe", CHOICE_EFFECT_ROWS, ids=[field for field, _ in CHOICE_EFFECT_ROWS])
def test_choice_effect_field(field, probe, tmp_path):
    probe(tmp_path)


# ---------------------------------------------------------------- Unbody recipients (TARGETSEL1F4)
# Unbody the False Vessel: a save against a creature-kind limit (only_kind, combat/ext/creature_kinds.py). Driven
# through a real table save (the service fixture), so the menu offers the Summon and withholds the bystander, and
# committing the save damages only the Summon.
UNBODY = "tianxia.talent.unmaking.sovereign_ruin_arts#unbody_the_false_vessel"
UNBODY_REVIEWED = ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"


def _probe_unbody_save_recipients(tmp_path):
    roll_clause("02_aspects_of_the_dao/75_unmaking.md", "Target 1 summon, puppet, clone")
    effect = json.loads(UNBODY_REVIEWED.read_text(encoding="utf-8"))["mechanics"][UNBODY]["effects"][0]
    assert "target_select" not in effect
    assert "summon" in effect["only_kind"]

    def prepare(bundles):
        _owner, foe, _second = bundles
        foe["actor_template"]["creature_types"] = ["Summon"]
        foe.pop("bundle_sha256", None)
        foe["bundle_sha256"] = canonical_sha256(foe)

    _combat, table, mid, _send, commit = R.fixture(tmp_path, [UNBODY], bundle_transform=prepare)
    before = R.reload(tmp_path, mid)
    menu = table.state(mid)["menu"]
    offered = {target for group in menu["actions"] if "Unbody the False Vessel" in group["label"]
               for option in group["options"] for target in option.get("target_ids", [])}
    assert R.FOE in offered
    assert R.SECOND not in offered
    assert commit(R.candidate(table, mid, "Unbody the False Vessel", target=R.FOE))["status"] == "COMMITTED"
    after = R.reload(tmp_path, mid)
    assert after.state.actors[R.FOE].current_hp < before.state.actors[R.FOE].current_hp
    assert after.state.actors[R.SECOND].current_hp == before.state.actors[R.SECOND].current_hp


UNBODY_SERVANT = "tianxia.talent.death.corpse_servant_corpse_command"  # arrives at the start of the fight, owned by the character that has it


def _probe_failed_target_sustainer_takes_ruin(tmp_path):
    # Unmaking (02_aspects_of_the_dao/75_unmaking.md): a creature that sustains the failed target within 120 ft takes
    # Ruin damage (Proficiency Bonus d10). FOE's Corpse Servant is a real summon in the saved fight; OWNER's Unbody on
    # it fails the DC 50 save, so FOE (the summon's owner, who sustains it) takes Ruin as Force (damage_type FORCE).
    _combat, table, mid, _send, commit = R.fixture(tmp_path, [UNBODY], foe_talents=[UNBODY_SERVANT])
    engine = _combat._load_session(mid).engine
    servants = [a for a in engine.state.actors.values() if a.summon is not None and a.owner_id == R.FOE and a.active]
    assert servants, "FOE's Corpse Servant must be a present summon in the saved fight"
    servant = servants[0]
    foe_before = engine.state.actors[R.FOE].current_hp

    assert commit(R.candidate(table, mid, "Unbody the False Vessel", target=servant.entity_id))["status"] == "COMMITTED"

    after = _combat._load_session(mid).engine
    ruin = [e for e in after.events if e.event_type == "DAMAGE_COMMITTED" and R.FOE in e.target_ids
            and str(e.payload.get("damage_type", "")).upper() == "FORCE"]
    assert ruin, "the sustainer takes Ruin damage (Force) when the target fails the save"
    assert after.state.actors[R.FOE].current_hp < foe_before


UNBODY_RECIPIENT_ROWS = (
    ("summon recipient", _probe_unbody_save_recipients),
    ("failed target sustainer takes Ruin", _probe_failed_target_sustainer_takes_ruin),
)


@pytest.mark.parametrize("field,probe", UNBODY_RECIPIENT_ROWS, ids=[field for field, _ in UNBODY_RECIPIENT_ROWS])
def test_unbody_save_recipient(field, probe, tmp_path):
    probe(tmp_path)


def test_undead_summon_matches_summon_kind_but_plain_undead_does_not():
    # Grave Formation prints "Undead" (combat/rules/summons.json); the summon record is what makes it a summon.
    from combat.creature_types import matches

    engine = duel([], ally_mids=[])
    plain = engine.state.actors[FOE].model_copy(update={"creature_types": ("Undead",)})
    summoned = plain.model_copy(update={"summon": {"group": "grave_formation"}})
    assert matches(summoned, ["summon"]) is True
    assert matches(summoned, ["undead"]) is True
    assert matches(plain, ["summon"]) is False


def test_unlabelled_summon_still_matches_summon_kind():
    from combat.creature_types import matches

    engine = duel([], ally_mids=[])
    bare = engine.state.actors[FOE].model_copy(update={"summon": {"group": "bare"}})
    assert matches(bare, ["summon"]) is True
    assert matches(engine.state.actors[FOE], ["summon"]) is False

# ------------------------------------------------- repeat-save rows (SECONDPASS1F6)
# The six repeat-save row checks SECONDPASS1F4 folded into the archived seam file,
# moved here by SECONDPASS1F6 (lead review: a test in reference/addons/tests runs
# nowhere). They call the live repeat_save handler with a real Context/engine.
EFFECT_FRIGHTENED = {"type": "repeat_save", "conditions": ["frightened"], "count": "pb"}
ADVANTAGE_ON_POISON = {"type": "advantage", "roll_target": {"kind": "save", "next": True, "against": ["poisoned"]}}
REPEAT_POISON = {"type": "repeat_save", "applies_to": "self", "conditions": ["poisoned"], "count": "1"}


def _rows(node, kind):
    if isinstance(node, dict):
        if node.get("type") == kind:
            yield node
        for value in node.values():
            yield from _rows(value, kind)
    elif isinstance(node, list):
        for value in node:
            yield from _rows(value, kind)


def _row(mechanic_id):
    return next(_rows(sweep._mechanics()[mechanic_id], "repeat_save"))


def _poisoned(engine, dc):
    """A Poisoned condition on the caster that remembers the save it came from (as a real effect does)."""
    me = engine.state.actors[sweep.ME]
    engine._apply_condition(me, "condition:typed.poisoned", "test:poison", sweep.AN, expires_on="UNTIL_REMOVED",
                            data={"origin_save": {"ability": "CON", "dc": dc}})
    return me, next(i for i, c in me.conditions.items() if c.condition_id == "condition:typed.poisoned")


def _ally_frightened(engine, dc):
    """AN joins ME's team and bears a Frightened that remembers its save (as a real effect does)."""
    ally = engine.state.actors[sweep.AN]
    ally.team_id = engine.state.actors[sweep.ME].team_id
    engine._apply_condition(ally, "condition:typed.frightened", "test:fright", sweep.ME, expires_on="UNTIL_REMOVED",
                            data={"origin_save": {"ability": "WIS", "dc": dc}})
    return ally


def _repeat_from(engine, effect, *, target, zone):
    """Run one repeat_save as an ability aimed at target, or as a zone trigger on target when zone is True."""
    me = engine.state.actors[sweep.ME]
    action = next(iter(engine.action_catalog.values()))
    cache = {"_delayed_zone": object()} if zone else {}
    ctx = typed_executor.Context(engine, me, action, None, {"numbers": {"pb": 4, "save_dc": 10}, "effects": [effect]}, [target], target, cache)
    before = len(engine.events)
    repeat_saves.repeat_save(ctx, effect)
    return [e for e in engine.events[before:] if e.event_type == "SAVE_ROLLED"]


def _action(*effects):
    return SimpleNamespace(display_name="Test ability", range_ft=30, parameters={"typed": {"effects": list(effects)}})


def test_antidote_pill_repeats_one_poisoned_save_and_ends_it_on_success():
    effect = _row("tianxia.talent.alchemy.antidote_pill_calming_heart_pill_common_bonus_action#antidote_pill")
    assert effect["conditions"] == ["poisoned"]
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT))
    me, iid = _poisoned(engine, -100)  # a DC no die can miss
    assert len(_repeat_from(engine, effect, target=me, zone=False)) == 1  # repeated exactly once
    assert iid not in me.conditions


def test_antidote_pill_failed_repeat_keeps_the_condition():
    effect = _row("tianxia.talent.alchemy.antidote_pill_calming_heart_pill_common_bonus_action#antidote_pill")
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT))
    me, iid = _poisoned(engine, 1000)  # a DC no die can reach
    assert len(_repeat_from(engine, effect, target=me, zone=False)) == 1
    assert iid in me.conditions


def test_antidote_art_menu_retypes_the_five_treatment_options():
    mechanic = sweep._mechanics()["tianxia.talent.poison.antidote_art_1_cp_on_appraise_the_venom"]
    assert mechanic["coverage"] == "CORE_WITH_RIDERS" and mechanic["effects"] == []
    assert mechanic["modifier"]["extra_cp"] == 1  # "you may spend 1 CP and choose one"
    options = {option["label"]: [effect["type"] for effect in option["effects"]]
               for option in mechanic["modifier"]["options"]}
    assert options == {"End Poisoned": ["remove_condition"],
                       "Repeat Save vs Toxin": ["repeat_save"],
                       "Remove Dose Mark": ["spend_mark"],
                       "Neutralize Poison Dose": ["remove_object_affliction"],
                       "Advantage vs Poison": ["advantage"]}


def test_antidote_art_repeat_save_option_ends_one_poisoned_save_on_success():
    effect = _row("tianxia.talent.poison.antidote_art_1_cp_on_appraise_the_venom")
    assert effect["conditions"] == ["poisoned"]
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT))
    me, iid = _poisoned(engine, -100)  # a DC no die can miss
    assert len(_repeat_from(engine, effect, target=me, zone=False)) == 1  # repeated exactly once
    assert iid not in me.conditions


def test_field_formula_repeat_save_is_rolled_with_advantage():
    effect = _row("ALCHEMY_BASE_FIELD_FORMULA")
    # RETYPE12 (02_alchemy.md Field Formula, Medicinal Smoke): the repeat is
    # against the Poisoned condition only, not Disease as well.
    assert effect["advantage"] is True and effect["conditions"] == ["poisoned"]
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT))
    me, _ = _poisoned(engine, -100)
    rolls = _repeat_from(engine, effect, target=me, zone=False)
    assert len(rolls) == 1 and rolls[0].payload.get("mode") == "ADVANTAGE"


def _retype12_engine(talent_id, aspect_id):
    """A Gate4 fight for one compiled character owning talent_id (test_guard's pattern)."""
    sheet = {**SHEET, "aspects_and_talents": {"aspect_record_ids": [aspect_id],
                                              "learned_talent_record_ids": [talent_id]}}
    bundle = compile_character(sheet, actor_id="actor:factory.guard")
    engine = Gate4ControllerEngine(ROOT, match_seed="RETYPE12", typed_bundles=(bundle,),
                                   roster_setup={"primary_actor_ids": ["actor:factory.guard", AN],
                                                 "team_by_actor": {"actor:factory.guard": "team:a", AN: "team:b"},
                                                 "starting_positions": {"actor:factory.guard": {"x": 3, "y": 6},
                                                                        AN: {"x": 14, "y": 6}}})
    return engine, bundle, engine.state.actors["actor:factory.guard"]


def test_retype12_low_river_standing_costs_five_feet():
    # RETYPE12 Low River Stance (27_flowing_river.md:56): standing from Prone
    # costs 5 feet through the general standing_cost trait.
    from combat import posture

    _engine, bundle, me = _retype12_engine("TAL_FLOWING_RIVER_LOW_RIVER_STANCE", "tianxia.aspect.flowing_river")
    assert any(row.get("kind") == "standing_cost" and row.get("cost_ft") == 5
               for row in bundle["typed_passives"]
               if row.get("feature_id") == "TAL_FLOWING_RIVER_LOW_RIVER_STANCE")
    _engine._apply_condition(me, "condition:typed.prone", "action:typed.test", me.entity_id,
                             expires_on="UNTIL_REMOVED", data={})
    assert posture.standing_cost(_engine, me) == 5


def test_retype12_demon_skin_essence_only_when_damage_reaches_zero():
    # RETYPE12 Demon-Skin Reinforcement (14_daemonic_cultivation.md:65-66):
    # reducing the damage to 0 grants 1 Devoured Essence; any other reduction
    # does not (the general only_if_zero gate in combat/typed_reactions.py).
    # The row only compiles because its reviewed classification types the
    # trigger as damaged with no requires_resource: the printed sentence's
    # "while Demon Seed is active" names no resource pool, so the sentence
    # classifier dropped the row entirely (RETYPE12F1).
    engine, bundle, me = _retype12_engine("tianxia.talent.daemonic_cultivation.demon_skin_reinforcement_mutant_seed",
                                          "tianxia.aspect.daemonic_cultivation")
    row = next(r for r in bundle["typed_reactions"]
               if r.get("feature_id") == "tianxia.talent.daemonic_cultivation.demon_skin_reinforcement_mutant_seed")
    # 1 pending damage always reaches 0 (the 1d10 + key-mod reduction is at least 1).
    reduced, rest = typed_reactions._generic_damage_reduction(engine, me, row, 1, me)
    assert reduced == 0
    assert any(e.get("type") == "gain_resource" and e.get("only_if_zero") for e in rest)
    # 100 pending damage never reaches 0 (the reduction is at most 1d10 + key mod).
    reduced, rest = typed_reactions._generic_damage_reduction(engine, me, row, 100, me)
    assert reduced > 0
    assert not any(e.get("type") == "gain_resource" for e in rest)


def test_retype12_ingrain_heavy_pulse_dash_ban_ends_with_targets_next_turn():
    # RETYPE12 Ingrain the Toxin, Heavy Pulse (50_poison.md:45): the Dash ban
    # lasts only for the target's next turn, not the rest of the fight.
    from combat import effect_endings

    mechanic = sweep._mechanics()["POISON_BASE_INGRAIN_THE_TOXIN"]
    heavy = next(o for o in mechanic["options"] if o.get("label") == "Heavy Pulse")
    no_dash = next(e for eff in heavy["effects"] for e in (eff.get("on_fail") or [])
                   if e.get("condition") == "no_dash")
    assert no_dash.get("duration") == "until_end_of_next_turn"
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT))
    me = engine.state.actors[sweep.ME]
    foe = engine.state.actors[AN]
    action = next(iter(engine.action_catalog.values()))
    ctx = typed_executor.Context(engine, me, action, None,
                                 {"numbers": {"pb": 4, "save_dc": 10}, "effects": [no_dash]}, [foe], foe, {})
    typed_executor.run_effects(ctx, [no_dash])

    def held():
        return [c for c in foe.conditions.values() if c.condition_id == "condition:typed.no_dash"]

    # Cross-creature application names the target's next turn exactly, not one spelling.
    assert [c.expires_on for c in held()] == [
        effect_endings.token("end", foe.entity_id, foe.turns_started + 1)]
    effect_endings.turn_ended(engine, foe)  # the end of the target's current turn
    assert held()  # the ban runs through the target's next turn
    foe.turns_started += 1  # the target's next turn has begun
    effect_endings.turn_ended(engine, foe)
    assert not held()  # and ends with it


def test_retype12_dreamer_rest_grants_ward_save_advantage():
    # RETYPE12 Dreamer's Rest, Dream Ward (02_qi_cultivation_subpaths.md Dreamer's
    # Rest): Advantage on saves against Charmed and Frightened causes (and
    # Illusion and Dream causes), through the general save_advantage defense.
    from combat import pressure

    engine, _bundle, me = _retype12_engine(
        "tianxia.subpath.qi.dream_qi_cultivator.feature.dreamer_s_rest", "tianxia.aspect.dreams")
    assert pressure.save_advantage(engine, me, "WIS", {"frightened"})
    assert pressure.save_advantage(engine, me, "CHA", {"charmed"})
    assert pressure.save_advantage(engine, me, "INT", {"illusion"})
    assert pressure.save_advantage(engine, me, "WIS", {"dream"})
    assert not pressure.save_advantage(engine, me, "CON", {"poisoned"})


def test_repeat_save_aimed_at_caster_repeats_for_an_ally_in_range():
    """Bell-style ally repeat: the caster aims at self but a close frightened ally in range is the real subject."""
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT))  # AN starts close to ME
    _ally_frightened(engine, -100)
    assert len(_repeat_from(engine, EFFECT_FRIGHTENED, target=engine.state.actors[sweep.ME], zone=False)) == 1


def test_zone_repeat_never_reaches_an_ally_the_area_did_not_choose():
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT), foe_at=(40, 40))  # AN far outside the area
    ally = _ally_frightened(engine, -100)
    assert _repeat_from(engine, EFFECT_FRIGHTENED, target=engine.state.actors[sweep.ME], zone=True) == []
    assert any(c.condition_id.endswith("frightened") for c in ally.conditions.values())  # untouched
    assert len(_repeat_from(engine, EFFECT_FRIGHTENED, target=ally, zone=True)) == 1  # the creature the area chose


def test_an_action_with_other_effects_stays_offered_when_nothing_can_repeat():
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT))
    me = engine.state.actors[sweep.ME]
    candidate = SimpleNamespace(target_ids=(sweep.ME,))  # nothing poisoned
    assert repeat_saves.bell_candidate(engine, me, candidate, _action(ADVANTAGE_ON_POISON, REPEAT_POISON)) is None
    assert repeat_saves.bell_candidate(engine, me, candidate, _action(REPEAT_POISON)) is False


def test_bronco_buster_repeats_its_charisma_save_at_turn_start():
    # ENGPUSH169: printed "At the start of each turn, it repeats the saving throw"
    # (07_beastmastery.md:91; admitted text tianxia.talent.beastmastery.bronco_buster_rider_coercive). The
    # failed-save mount condition carries the general repeat_save at start: it
    # rolls at the start of the holder's turn, not at its end, and ends on a success.
    import copy

    save_row = next(r for r in _move_rows("tianxia.talent.beastmastery.bronco_buster_rider_coercive") if r.get("type") == "save")
    assert save_row["on_fail"][0]["repeat_save"] == {"ability": "CHA", "when": "start"}
    typed = {"effects": [copy.deepcopy(save_row)], "numbers": {"save_dc": 30, "pb": 2},
             "duration": {"kind": "instant"}}
    engine, actor, target = _run_typed(typed, "ENGPUSH169-BRONCO")
    held = _held(target, "condition:typed.charmed")
    assert len(held) == 1 and held[0].data["repeat_save"] == {"ability": "CHA", "when": "start", "dc": 30}
    target.saving_throws["CHA"] = 100
    mark = len(engine.events)
    engine._expire_for_checkpoint("END_OF_TURN", target.entity_id)
    assert _held(target, "condition:typed.charmed")
    assert not [e for e in engine.events[mark:] if e.event_type == "SAVE_ROLLED"
                and e.actor_id == target.entity_id and e.payload.get("dc") == 30]
    engine._expire_for_checkpoint("START_OF_TURN", target.entity_id)
    assert not _held(target, "condition:typed.charmed")
    assert any(e.event_type == "SAVE_ROLLED" and e.actor_id == target.entity_id
               and e.payload.get("dc") == 30 for e in engine.events[mark:])


def test_target_reaction_prone_ally_stands_spending_reaction():
    # ACTAS1: "the target may use its Reaction to do one of the following" (Physician's Step form):
    # the prone ally is asked, stands at no movement cost, and its Reaction is spent; with no
    # Reaction left a second identical row does nothing, even once it is prone again.
    import copy

    engine = Gate2Engine(ROOT, match_seed="ACTAS1-TARGET-REACTION")
    actor = engine.state.actors[engine.state.current_actor_id]
    ally = next(r for r in engine.state.actors.values() if r.active and r.entity_id != actor.entity_id)
    actor.team_id = ally.team_id = "heroes"
    actor.position, ally.position = Position(x=0, y=0, z=0), Position(x=1, y=0, z=0)
    actor.reaction_available = ally.reaction_available = True
    _plant_condition(engine, ally, "condition:typed.prone", actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.test.target_reaction", [ally])
    row = {"type": "target_reaction", "options": [
        {"label": "stand", "display_label": "Stand from Prone", "when": "prone",
         "effects": [{"type": "stand_up"}]}]}
    movement_before = ally.movement_remaining_ft
    typed_executor.run_effects(ctx, [copy.deepcopy(row)])
    assert not _held(ally, "condition:typed.prone")
    stood = [e for e in engine.events if e.event_type == "STOOD_UP" and e.actor_id == ally.entity_id]
    assert len(stood) == 1 and ally.entity_id in (stood[0].target_ids or ())
    assert ally.reaction_available is False and actor.reaction_available is True
    assert ally.movement_remaining_ft == movement_before
    _plant_condition(engine, ally, "condition:typed.prone", actor.entity_id)
    typed_executor.run_effects(ctx, [copy.deepcopy(row)])
    assert _held(ally, "condition:typed.prone")
    assert len([e for e in engine.events if e.event_type == "STOOD_UP" and e.actor_id == ally.entity_id]) == 1


def test_target_reaction_misspelt_when_crashes_instead_of_hiding_the_option():
    # ACTAS2F6 (Wang refusal on 788e7baf99): a misspelt when word in our own authority data
    # must crash loudly, never silently hide the option from the player.
    engine = Gate2Engine(ROOT, match_seed="ACTAS2F6-WHEN")
    actor = engine.state.actors[engine.state.current_actor_id]
    ally = next(r for r in engine.state.actors.values() if r.active and r.entity_id != actor.entity_id)
    actor.team_id = ally.team_id = "heroes"
    actor.position, ally.position = Position(x=0, y=0, z=0), Position(x=1, y=0, z=0)
    ally.reaction_available = True
    _plant_condition(engine, ally, "condition:typed.prone", actor.entity_id)
    ctx = _on_event_context(engine, actor, "action:typed.test.target_reaction", [ally])
    row = {"type": "target_reaction", "options": [
        {"label": "stand", "when": "prnoe", "effects": [{"type": "stand_up"}]}]}
    with pytest.raises(KeyError):
        typed_executor.run_effects(ctx, [row])


def test_target_reaction_row_without_options_or_effects_crashes():
    # ACTAS2F6 (Wang refusal on 788e7baf99): every target_reaction row has options and every
    # option has effects; a row missing either is our own broken data and must crash.
    engine = Gate2Engine(ROOT, match_seed="ACTAS2F6-OPTIONS")
    actor = engine.state.actors[engine.state.current_actor_id]
    ally = next(r for r in engine.state.actors.values() if r.active and r.entity_id != actor.entity_id)
    actor.team_id = ally.team_id = "heroes"
    actor.position, ally.position = Position(x=0, y=0, z=0), Position(x=1, y=0, z=0)
    ally.reaction_available = True
    ctx = _on_event_context(engine, actor, "action:typed.test.target_reaction", [ally])
    with pytest.raises(KeyError):
        typed_executor.run_effects(ctx, [{"type": "target_reaction"}])
    with pytest.raises(KeyError):
        typed_executor.run_effects(ctx, [{"type": "target_reaction", "options": [
            {"label": "stand", "display_label": "Stand from Prone"}]}])


def _actas2_probe_engine(seed):
    """A Gate2 fight arranged for the life-adrenaline Reaction probes below.

    The user stands at (5, 6), its ally at (5, 5) and one enemy at (6, 5); the
    remaining fighters park far away inside the 20x14 court (the transaction
    asserts every footprint is in bounds, so an off-court square would roll
    the whole probe back). Returns (engine, user, ally, enemy).
    """
    engine = Gate2Engine(ROOT, match_seed=seed)
    user = engine.state.actors[engine.state.current_actor_id]
    others = [r for r in engine.state.actors.values() if r.active and r.entity_id != user.entity_id]
    ally, enemy = others[0], others[1]
    user.team_id = ally.team_id = "heroes"
    enemy.team_id = "foes"
    for extra, (x, y) in zip(others[2:], ((17, 0), (14, 0))):
        extra.team_id = "foes"
        extra.position = Position(x=x, y=y, z=0)
    user.position, ally.position, enemy.position = Position(x=5, y=6), Position(x=5, y=5), Position(x=6, y=5)
    user.reaction_available = ally.reaction_available = enemy.reaction_available = True
    return engine, user, ally, enemy


def _run_actas2_probe(engine, user, ally, row, phase, reactions=()):
    """Execute the user's one-option target_reaction probe aimed at the ally."""
    # A NONE-economy row is a turn intent only when it declares free_primary
    # (combat/primary_intents.allows_primary); without it the engine denies the
    # row as PARENT_OPTION and legal_candidates offers no candidate to execute.
    engine.action_catalog["action:typed.test.actas2"] = ActionDefinition(
        source_definition_id="action:typed.test.actas2", display_name="Adrenaline probe",
        owner_id=user.entity_id, economy=EconomyKind.NONE, resolution_kind="TYPED",
        target_kind="ALLY_OR_SELF", range_ft=60,
        parameters={"free_primary": True,
                    "typed": {"effects": [row], "numbers": {}, "duration": {"kind": "instant"}}})
    if "action:typed.test.actas2" not in user.action_ids:
        user.action_ids = (*user.action_ids, "action:typed.test.actas2")
    offered = [c for c in engine.legal_candidates()
               if c.source_definition_id == "action:typed.test.actas2" and ally.entity_id in (c.target_ids or ())]
    assert offered, "probe action was not offered for the ally"
    candidate = offered[0]
    engine.execute_intent(ActionIntent(
        intent_id=f"test:actas2-{phase}", decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id, state_version=candidate.state_version,
        actor_id=candidate.actor_id, target_ids=candidate.target_ids,
        destination=candidate.destination, reaction_decisions=reactions))


def test_target_reaction_granted_weapon_attack():
    # ACTAS2: life adrenaline's "make one weapon attack" Reaction option. The ally picks
    # "attack": one weapon attack by the ally against the enemy in reach, and only the
    # ally's Reaction is spent.
    engine, user, ally, enemy = _actas2_probe_engine("ACTAS2-GRANTED-ATTACK-MOVE")
    # A factory-shaped weapon identity, drawn: grip-managed catalogs only offer weapons with a
    # ".weapon." identity that readiness holds drawn, exactly as a real Draw leaves them.
    # Only the sword is drawn, so it is the ally's one readied weapon under either policy.
    sword = ActionDefinition(
        source_definition_id="action:typed.test.weapon.sword", display_name="Test sword attack",
        owner_id=ally.entity_id, economy=EconomyKind.ACTION, resolution_kind="TYPED",
        target_kind="HOSTILE_ENTITY", range_ft=5, reach_ft=5,
        parameters={"typed": {
            "effects": [{"type": "attack", "attack_kind": "weapon", "count": 1, "on_hit": []}],
            "numbers": {"attack_bonus": 30},
            "weapon": {"damage": {"count": 1, "sides": 6, "modifier": 0}, "damage_type": "SLASHING"},
            "duration": {"kind": "instant"}, "mundane": True, "proficient": True,
            "source": "action:typed.test.weapon.sword"}})
    engine.action_catalog[sword.source_definition_id] = sword
    ally.action_ids = (*ally.action_ids, sword.source_definition_id)
    ally.equipment_readiness = {key: 0 for key, action in engine.action_catalog.items()
                                if action.owner_id == ally.entity_id and ".weapon." in key}
    ally.equipment_readiness[sword.source_definition_id] = 1
    _run_actas2_probe(engine, user, ally,
                      {"type": "target_reaction", "options": [
                          {"label": "attack", "display_label": "Make one weapon attack", "when": "weapon_target",
                           "effects": [{"type": "granted_weapon_attack"}]}]},
                      "attack")
    rolls = [e for e in engine.events if e.event_type == "ATTACK_ROLLED" and e.actor_id == ally.entity_id]
    assert ally.reaction_available is False and user.reaction_available is True
    assert len(rolls) == 1 and enemy.entity_id in (rolls[0].target_ids or ())


def test_target_reaction_granted_plain_move():
    # ACTAS2: life adrenaline's "move up to its Speed" Reaction option, as a plain walk
    # (exempt_from "nobody"): the ally walks away without spending its own movement, and
    # the enemy it leaves can still make its opportunity attack.
    from combat.gate2_engine import SYSTEM_OPPORTUNITY
    from combat.gate2_runtime_models import ReactionDecision

    engine, user, ally, enemy = _actas2_probe_engine("ACTAS2-GRANTED-ATTACK-MOVE")
    # One step of Speed: every offered destination is a neighbouring square. The asked
    # step is the first offered route (cheapest, then lowest square), the diagonal to
    # (4, 4), which leaves the enemy's 5-foot reach, so its opportunity attack is the
    # one decision to answer.
    ally.speed_ft = 5
    assert engine._effective_speed(ally) > 0
    movement_before = ally.movement_remaining_ft
    before = len(engine.events)
    _run_actas2_probe(engine, user, ally,
                      {"type": "target_reaction", "options": [
                          {"label": "move", "display_label": "Move up to your Speed", "when": "can_move",
                           "effects": [{"type": "move_without_provoking", "distance_ft": "speed", "exempt_from": "nobody"}]}]},
                      "move", reactions=(ReactionDecision(
                          checkpoint="LEAVE_REACH", reactor_id=enemy.entity_id,
                          reaction_source_id=SYSTEM_OPPORTUNITY, selection="USE"),))
    assert ally.reaction_available is False
    assert (ally.position.x, ally.position.y) != (5, 5)
    assert ally.movement_remaining_ft == movement_before
    assert any(e.event_type == "REACTION_RESOLVED" and e.source_definition_id == SYSTEM_OPPORTUNITY
               and e.actor_id == enemy.entity_id for e in engine.events[before:])
    assert enemy.reaction_available is False


def test_escape_option_attempt_advantage_rolls_with_advantage_and_spends_record():
    # ACTAS1 Edit B: a row carrying advantage leaves the assistance record first, so the try
    # rolls with Advantage, the log says so, and attempt spends the record after the roll.
    engine = Gate2Engine(ROOT, match_seed="ACTAS1-ADVANTAGE-ESCAPE")
    held = engine.state.actors[engine.state.current_actor_id]
    _plant_condition(engine, held, "condition:typed.test_hold", held.entity_id)
    grip_id = "test-plant:condition:typed.test_hold"
    record_id = "test-plant:condition:typed.escape_option"
    held.conditions[record_id] = ConditionInstance(
        instance_id=record_id, condition_id="condition:typed.escape_option",
        source_definition_id="action:typed.test", source_actor_id=held.entity_id,
        target_id=held.entity_id, applied_sequence=engine.state.event_sequence,
        expires_on="UNTIL_REMOVED",
        data={"guards": [grip_id], "kind": "check", "abilities": ["STR"], "skill": "",
              "dc": 10, "name": "Test hold", "label": "Test hold"})
    ctx = _on_event_context(engine, held, "action:typed.test.escape_advantage", [held])
    typed_executor.run_effects(ctx, [{"type": "escape_option_attempt", "advantage": True}])
    checks = [e for e in engine.events if e.event_type == "CHECK_ROLLED"]
    assert checks and checks[-1].payload["actor"]["mode"] == "ADVANTAGE"
    assert not _held(held, "condition:typed.escape_assistance")
    assert any("Advantage on this escape check" in (e.payload.get("log") or "")
               for e in engine.events if e.event_type == "PASSIVE_TRIGGERED")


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
    from combat.paid_relocation import reaction_teleport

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
    from combat.paid_relocation import destinations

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


def _printed_mechanic(mechanic_id: str) -> dict:
    """One generated mechanic dict (mechanic-level fields such as min_cl live here, not on effect rows)."""
    return json.loads(CONDITION_AUTHORITY.read_text(encoding="utf-8"))["mechanics"][mechanic_id]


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


def _probe_arm_strike(mechanic_id: str):
    """Arm Strike (Bible 49_the_piercing_needle.md:49): Str or Con save (target's
    choice) or drop a held weapon/focus. RETYPE17 typed the legacy -2 limb
    penalty as an ongoing condition; the Bible switch (OLDDATAODRC21) supersedes
    that row, so this record ships no ongoing needle_arm_strike effect (the
    condition rule and general penalty readers stay as engine data)."""
    mechanic = json.loads(CONDITION_AUTHORITY.read_text(encoding="utf-8"))["mechanics"][mechanic_id]
    assert "needle_arm_strike" not in json.dumps(mechanic.get("effects"))
    row = _printed_row(mechanic_id, type="save", ability="STR_OR_CON")
    assert row.get("on_success") == []
    on_fail = row.get("on_fail") or []
    assert len(on_fail) == 1 and on_fail[0].get("type") == "condition" and on_fail[0].get("condition") == "disarmed"

    def _run(seed, save_bonus):
        engine, _actor_id = _engine_with({"effects": [row], "numbers": {"pb": 4}, "duration": {"kind": "instant"}}, seed)
        candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
        target = engine.state.actors[candidate.target_ids[0]]
        target.saving_throws["STR"] = save_bonus
        target.saving_throws["CON"] = save_bonus
        engine.execute_intent(_intent(candidate))
        return target

    assert _condition_held(_run("COND-ARM-STRIKE-FAIL", -100), "condition:typed.disarmed") is not None
    assert _condition_held(_run("COND-ARM-STRIKE-SAVED", 100), "condition:typed.disarmed") is None


PRINTED_CONDITION_ROWS = (
    ("tianxia.talent.jester.mocking_heaven_s_decree_the_whole_court_laughs_ten_thousand_masks#ten_thousand_masks_procession", _probe_flustered),
    ("tianxia.talent.dreams.half_waking_haze_1_cp", _probe_drowsy),
    ("tianxia.talent.athletics.dizzying_tumble_sudden_flank_motion#dizzying_tumble", _probe_dizzying_tumble_immunity),
    ("tianxia.talent.the_piercing_needle.exploit_talents_apply_1_exploit_per_fatal_thrust#arm_strike", _probe_arm_strike),
)


@pytest.mark.parametrize("mechanic_id,probe", PRINTED_CONDITION_ROWS, ids=[m for m, _ in PRINTED_CONDITION_ROWS])
def test_printed_condition_row(mechanic_id, probe):
    probe(mechanic_id)


def _probe_dream_seed_options():
    # Bible 19_dreams.md:29-33: a willing or sleeping target takes the Seed automatically (1 hour);
    # an awake unwilling target saves (Wisdom) or takes the Seed and becomes Drowsy until your next turn.
    mechanic = _retype_mechanic("DREAMS_BASE_DREAM_SEED")
    options = {row["label"]: row for row in mechanic["options"]}
    _engine, actor_id, target, _ = _typed_condition_run(
        options["Willing or Sleeping Target"]["effects"][0], "ODRC34-SEED-WILLING")
    assert typed_executor.bears_mark(target, actor_id, "Dream Seed")
    save = options["Awake Unwilling Target"]["effects"][0]
    _engine, actor_id, target, _ = _typed_condition_run(save, "ODRC34-SEED-FAIL", save_bonus=-100)
    assert typed_executor.bears_mark(target, actor_id, "Dream Seed")
    assert _condition_held(target, "condition:typed.drowsy") is not None
    _engine, actor_id, target, _ = _typed_condition_run(save, "ODRC34-SEED-SAVE", save_bonus=100)
    assert not typed_executor.bears_mark(target, actor_id, "Dream Seed")
    assert _condition_held(target, "condition:typed.drowsy") is None


def _probe_dream_sleep_branches():
    # Bible 19_dreams.md:70-74: a failed Wisdom save falls into Dream Sleep; a success takes 3d8
    # Psychic damage and becomes Drowsy instead.
    save = _retype_mechanic("tianxia.talent.dreams.sleep_slumber")["effects"][0]
    engine, _actor_id, target, _ = _typed_condition_run(save, "ODRC34-SLEEP-SAVE", save_bonus=100)
    committed = [e for e in engine.events
                 if e.event_type == "DAMAGE_COMMITTED" and target.entity_id in (e.target_ids or ())]
    assert committed and sum(int(e.payload.get("hp_damage") or 0) for e in committed) > 0
    assert _condition_held(target, "condition:typed.drowsy") is not None
    assert _condition_held(target, "condition:typed.dream_sleep") is None
    _engine, _actor_id, target, _ = _typed_condition_run(save, "ODRC34-SLEEP-FAIL", save_bonus=-100)
    assert _condition_held(target, "condition:typed.dream_sleep") is not None


def _probe_meridian_ruin_shock_branches():
    # Bible 75_unmaking.md:78: on hit, a Con save or until the end of its next turn the target cannot
    # regain CP, rolls Concentration at Disadvantage, and loses Reactions (no Reactions even on a save).
    effects = _retype_mechanic("tianxia.talent.unmaking.foundation_ruin_anti_structure_arts#meridian_ruin_shock")["modifier"]["effects"]
    for bonus, expect_no_cp_regain in ((-100, True), (100, False)):
        engine = duel([])
        ctx, _me, foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
        foe.saving_throws["CON"] = bonus
        typed_executor.run_effects(ctx, effects)
        assert _condition_held(foe, "condition:typed.reaction_denied") is not None
        assert any(rule.get("no_cp_regain") for rule in typed_executor.condition_rules(foe)) == expect_no_cp_regain


ODRC34_PROBES = (
    ("dream_seed_options", _probe_dream_seed_options),
    ("dream_sleep_save_branches", _probe_dream_sleep_branches),
    ("meridian_ruin_shock_branches", _probe_meridian_ruin_shock_branches),
)


@pytest.mark.parametrize("case,probe", ODRC34_PROBES, ids=[case for case, _ in ODRC34_PROBES])
def test_odrc34_dreams_unmaking_rows_behave(case, probe):
    probe()

# RETYPE100: rows retyped to general engine kinds from the printed Bible (objects_materials
# ledger job). Each probe reads the real row from the generated authority and pins the printed
# rule it now carries; where a row needs no combat setup beyond _typed_condition_run, it also
# runs in play. A dead add-on kind creeping back fails here.
def _retype_mechanic(mechanic_id: str) -> dict:
    return json.loads(CONDITION_AUTHORITY.read_text(encoding="utf-8"))["mechanics"][mechanic_id]


def _probe_retype_eruption_strike():
    # Bible 45_magma.md: "Add +3d8 Fire or Bludgeoning (+4d8 CL 10), knock the target 10 feet
    # away, and leave Molten Terrain under its feet" -- no saving throw and no menu.
    modifier = _retype_mechanic("tianxia.talent.magma.volcanic_control_siege_arts#eruption_strike")["modifier"]
    assert modifier["options"] == []
    damage = next(row for row in modifier["effects"] if row["type"] == "damage")
    assert damage["dice"] == {"count": 3, "sides": 8}
    assert damage["dice_by_cl"] == [[1, 9, 3, 8], [10, 20, 4, 8]]
    push = next(row for row in modifier["effects"] if row["type"] == "forced_movement")
    assert (push["distance_ft"], push["direction"]) == (10, "away")
    patch = next(row for row in modifier["effects"] if row["type"] == "terrain_patch")
    engine, _actor_id, _target, _ = _typed_condition_run(patch, "RETYPE-ERUPTION")
    assert any(zone.trigger_profile.get("terrain") == ["molten terrain"] for zone in engine.state.zones.values())


def _probe_retype_snatch_and_scatter():
    # Bible 47_monkey_style.md: "Force a Str save or disarm one held weapon/focus and flick it
    # 15 feet away (or catch it in your own free hand)." The old Monkey Link add-on row is gone.
    mechanic = _retype_mechanic("tianxia.talent.monkey_style.snatch_and_scatter_finish_1_stamina_cp")
    assert mechanic["options"] == []
    assert "monkey_link_reaction" not in json.dumps(mechanic)
    save = next(row for row in mechanic["modifier"]["effects"] if row["type"] == "save")
    assert save["ability"] == "str"
    assert save["on_fail"][0]["condition"] == "disarmed"


def _probe_retype_weapon_shot():
    # Bible 64_sniper.md: "Str/Dex save (Advantage if two-handed) or target drops 1 held
    # weapon/item". The save is the target's own choice, not the engine's better-ability pick.
    save = next(row for row in _retype_mechanic("tianxia.talent.sniper.snipe_talents_apply_1_to_a_snipe_shot#weapon_shot")["modifier"]["effects"] if row["type"] == "save")
    assert save["ability"] == "STR_OR_DEX"
    assert save["target_choice"] is True


def _probe_retype_sight_beyond_sight():
    # Bible 34_the_hidden_eye.md: "Tremorsense (15 ft Mortal, 30 ft Foundation, 45 ft Core,
    # 60 ft Nascent)" -- the realms are the builder's CL bands.
    mechanic = _retype_mechanic("tianxia.talent.the_hidden_eye.sight_beyond_sight_bonus_action_until_start_of_next_turn")
    printed = [[1, 4, 15], [5, 9, 30], [10, 14, 45], [15, 20, 60]]
    senses_rows = [row for option in mechanic["options"] for row in option["effects"] if row["type"] == "gain_sense"]
    assert len(senses_rows) == 2
    assert all(row["range_by_cl"] == printed for row in senses_rows)


RETYPE100_ROWS = (
    ("eruption strike", _probe_retype_eruption_strike),
    ("snatch and scatter", _probe_retype_snatch_and_scatter),
    ("weapon shot", _probe_retype_weapon_shot),
    ("sight beyond sight", _probe_retype_sight_beyond_sight),
)


@pytest.mark.parametrize("case,probe", RETYPE100_ROWS, ids=[case for case, _ in RETYPE100_ROWS])
def test_retype100_rows_do_what_the_bible_prints(case, probe):
    probe()


# --- Merged from tests/test_fencing.py ---
# The Piercing Needle's base kit (owner 2026-09-28, "automate every aspect"): Feint, Exploits and Disarming Technique.
# combat/factory_compiler.py, combat/typed_executor.py apply_exploit.
_FENCING_ME = "actor:factory.needle"
TALENTS = ["TAL_FENCING_FEINT", "tianxia.talent.the_piercing_needle.exploit_talents_apply_1_exploit_per_fatal_thrust#chest_strike"]


def _bundle():
    sheet = {**SHEET, "equipment": [{"starting_kit": KIT}],
             "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.the_piercing_needle"], "learned_talent_record_ids": TALENTS}}
    return compile_character(sheet, actor_id=_FENCING_ME)


def test_the_kit_compiles_without_a_free_advantage_on_every_attack():
    bundle = _bundle()
    names = [row["display_name"] for row in bundle["action_catalog"]]
    assert "Feint" in names and "Exploit: Chest Strike" in names
    assert not [name for name in names if name.endswith("+ Feint")]
    assert any(name.endswith("attack: Disarm") for name in names)  # Disarming Technique on a melee weapon
    assert "Chest Strike" not in bundle["diagnostics"]["skipped"]["passive"]


# --- Merged from tests/test_fixed_damage_roll.py ---
# Fixed Unarmed Strike damage is journalled without inventing a die.
def test_unarmed_fixed_damage_is_not_sent_to_dice_tray(tmp_path, monkeypatch):
    combat, table, mid = _unarmed_fight(tmp_path)
    strike = _hunt12_candidate(combat, mid, lambda c: c.display_name == "Unarmed Strike" and c.target_ids == (_FIX12_FOE,))
    hit_dice(monkeypatch)
    assert send(combat, table, mid, strike)["status"] == "COMMITTED"
    engine = combat._load_session(mid).engine
    event = next(e for e in engine.events if e.event_type == "DAMAGE_ROLLED"
                 and e.source_definition_id == strike.source_definition_id)
    roll = event.payload
    assert roll["total"] == 5
    assert roll["dice"] == []
    assert roll["expression"] == "5+0"
    rows = format_history_feed([event.model_dump(mode="json")], [roll], pre_state=None,
                               post_state={"actors": {}}, actor_names={_FIX12_ME: "Fighter", _FIX12_FOE: "Foe"},
                               definition_names={strike.source_definition_id: "Unarmed Strike"})
    assert "Unarmed Strike damage" in rows[0]["summary"]
    assert "5+0" in rows[0]["summary"] and "1d2" not in rows[0]["summary"]
    assert dice_rows([roll], {}, {}) == []

    attack = next(e.payload for e in engine.events if e.event_type == "ATTACK_ROLLED"
                  and e.source_definition_id == strike.source_definition_id)
    (row,) = dice_rows([attack], {}, {})
    assert row["groups"] and row["groups"][0]["sides"] == 20


# --- Merged from tests/test_l9_stagger_cost_pairs.py ---
# Staggering Blow's persisted pair cost must survive the table prompt and reload.
FEATURE = "tianxia.subpath.body.drunken_fist.feature.staggering_blow"
IDS = [f"actor:factory.h40-{name}" for name in ("brawler", "ally", "target", "foe")]


def test_staggering_blow_pair_cost_prompts_commits_and_replays(tmp_path):
    docs = [sheet([FEATURE, "TAL_IRON_FIST_IRON_FIST_TRAINING"], cl=17, dc=50, score=50, primary="Stamina")]
    docs.extend(sheet([], cl=17) for _ in range(3))
    docs[0]["identity"]["path"] = "Body Refining"
    docs[0]["ability_scores_and_statistics"]["technique_attack_bonus"] = 100
    for index, doc in enumerate(docs):
        doc["identity"]["display_name"] = ["Brawler", "Ally", "Target", "Foe"][index]
        doc["ability_scores_and_statistics"]["hit_points"]["maximum"] = 500
        folder = tmp_path / "portable_characters" / IDS[index].removeprefix("actor:factory.")
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(doc))

    bundles = [compile_character(doc, actor_id=actor_id,
                reaction_plan={"ask": True} if index == 0 else None)
               for index, (actor_id, doc) in enumerate(zip(IDS, docs))]
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    match_id = combat._finish_factory_match(
        bundles, IDS, {actor_id: "team:a" if index < 2 else "team:b" for index, actor_id in enumerate(IDS)},
        dict(zip(IDS, [{"x": 3, "y": 6}, {"x": 3, "y": 8}, {"x": 4, "y": 6}, {"x": 5, "y": 8}])),
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"], IDS[:2], IDS[2:],
        control_modes={actor_id: "MANUAL" for actor_id in IDS}, match_seed="L9-STAGGER-PAIR",
        display_name="Staggering Blow pair cost", maximum_rounds=3)["match_id"]

    def send(candidate_id, answers=()):
        state = table.state(match_id)
        menu = state["menu"]
        return table.act(match_id, candidate_id, menu["decision_id"], menu["state_version"],
                         state["last_sequence"], list(answers))

    while table.state(match_id)["menu"]["actor_id"] != IDS[0]:
        assert send(table.state(match_id)["menu"]["end_turn"])["status"] == "COMMITTED"

    state = table.state(match_id)
    engine = combat._load_session(match_id).engine
    row = next(row for row in engine.typed_passive_rows[IDS[0]] if row.get("feature_id") == FEATURE)
    assert row["costs"] == [["resource:core.stamina", 1]]
    group, option = next((group, option) for group in state["menu"]["actions"] for option in group["options"]
                         if IDS[2] in option["target_ids"] and group["label"] == "Unarmed Strike (Iron Fist)")
    candidate_id = option["candidate_id"]
    before = engine.state.model_dump(mode="json")
    prompt_result = send(candidate_id)
    assert prompt_result["status"] == "REACTION_REQUIRED", prompt_result
    prompt = prompt_result["reaction"]
    assert "Staggering Blow" in prompt["reaction"]
    assert "1 Stamina" in prompt["cost"]
    assert combat._load_session(match_id).engine.state.model_dump(mode="json") == before

    assert send(candidate_id, [{**prompt["context"], "selection": "DECLINE"}])["status"] == "COMMITTED"
    fresh = CombatService(ROOT, tmp_path)._load_session(match_id)
    assert fresh.verify()["status"] == "PASS"
    assert fresh.mechanical.replay()["status"] == "PASS"


# --- Merged from tests/test_mainred1_modifier_refresh.py ---
# Refresh policy must not erase independently owned modifiers or their expiry owner.
@pytest.mark.parametrize("shared", [False, True])
@pytest.mark.parametrize("shared_cache", [False, True])
def test_owned_modifier_refresh_scope_keeps_latest_expiry_owner(shared, shared_cache):
    engine = duel("HUNGER_BASE_TASTE_THE_QI")
    first, second = engine.state.actors[ME], engine.state.actors[FOE]
    action = next(a for a in engine.action_catalog.values() if a.owner_id == ME and a.parameters.get("typed"))
    effect = {"type": "ac_bonus", "flat": -1, "applies_to": "target", "source_owned": True,
              "duration": {"kind": "until_start_of_next_turn"}}
    if shared:
        effect["refresh_scope"] = "any"
    cache = {}
    for actor in (first, second):
        ctx = typed_executor.Context(engine, actor, action.model_copy(update={"owner_id": actor.entity_id}), None,
                         action.parameters["typed"], [second], second, cache if shared_cache else {})
        typed_executor.run_effects(ctx.with_source("test:mainred1.shared_penalty"), [effect])
    modifiers = [m for m in second.modifiers.values() if m.source_definition_id == "test:mainred1.shared_penalty"]
    assert len(modifiers) == (1 if shared else 2)
    assert {m.source_actor_id for m in modifiers} == ({FOE} if shared else {ME, FOE})
    assert all(m.expires_on == "START_OF_SOURCE_NEXT_TURN" for m in modifiers)


# --- Merged from tests/test_r22_needle_modifier.py ---
# Needle Flick adds its printed Metal modifier once, including critical hits.
PLAYER, _R22_FOE = 'actor:factory.needle-player', 'actor:factory.needle-foe'


@pytest.mark.parametrize('cl,count', [(1, 1), (5, 2), (15, 4)])
@pytest.mark.parametrize('score,modifier', [(8, -1), (18, 4)])
@pytest.mark.parametrize('critical', [False, True])
def test_needle_modifier_once_after_table_commit_reload(tmp_path, monkeypatch, cl, count, score, modifier, critical):
    original = Gate4ControllerEngine._resolve_attack_spec

    def hit(engine, *args, **kwargs):
        script(engine, [20 if critical else 19, *([1] * 40)])
        return original(engine, *args, **kwargs)

    monkeypatch.setattr(Gate4ControllerEngine, '_resolve_attack_spec', hit)
    attacker = sheet(['TAL_METAL_NEEDLE_FLICK'], cl=cl, key='INT', score=score)
    # A different Path key proves that this is the compiled key modifier,
    # rather than a fixed +2 or a second contribution from another ability.
    for ability in attacker['ability_scores_and_statistics']['abilities']:
        if ability['ability'] != 'INT':
            ability.update(score=12, modifier=1)
    bundles = [compile_character(attacker, actor_id=PLAYER),
               compile_character(sheet([]), actor_id=_R22_FOE)]
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, [PLAYER, _R22_FOE], {PLAYER: 'team:factory', _R22_FOE: 'team:opponents'},
        {PLAYER: {'x': 3, 'y': 6}, _R22_FOE: {'x': 6, 'y': 6}},
        combat.factory_arenas(include_retired=True)['battlefield:factory_pillar_arena'], [PLAYER], [_R22_FOE],
        control_modes={PLAYER: 'MANUAL', _R22_FOE: 'MANUAL'}, match_seed='R22-Needle',
        display_name='Needle modifier regression', maximum_rounds=20)['match_id']
    while table.state(mid)['menu']['actor_id'] != PLAYER:
        assert _lock2_act(table, mid, 'end')['status'] == 'COMMITTED'
    state = table.state(mid)
    session = combat._load_session(mid)
    hp = session.engine.state.actors[_R22_FOE].current_hp
    candidate = next(c for c in session.engine.legal_candidates()
                     if c.display_name == 'Needle Flick' and c.target_ids == (_R22_FOE,))
    assert table.act(mid, candidate.candidate_id, state['menu']['decision_id'], state['menu']['state_version'],
                     state['last_sequence'], [])['status'] == 'COMMITTED'
    fresh = CombatService(ROOT, tmp_path)
    boundary = fresh.history(mid)['boundaries'][-1]
    rolls = [e['payload'] for e in boundary['events'] if e['event_type'] == 'DAMAGE_ROLLED']
    dice_count = count * (2 if critical else 1)
    assert [roll['expression'] for roll in rolls] == [f'{dice_count}d8{modifier:+d}']
    reloaded = fresh._load_session(mid).engine.state
    # Owning Metal also grants Sharpen: one separate PB damage packet. Keep it
    # in the HP assertion so fixing Needle's modifier cannot erase that rider.
    pb = attacker['identity']['proficiency_bonus']
    assert reloaded.actors[_R22_FOE].current_hp == hp - dice_count - modifier - pb


# --- Merged from tests/test_r24_perception_integration.py ---
# Round 24 fog and targeting share viewer-specific exposure after table reload.
def test_exposed_invisible_target_is_seen_by_its_owner_after_commit_and_reload(tmp_path):
    def expose(bundles):
        # Deliver synthetic condition rows through a real owned table action;
        # this isolates perception from damage rolls and separate talent costs.
        action = next(a for a in bundles[0]["action_catalog"] if a["display_name"] == "Seed-Thorn Strike")
        action["parameters"]["typed"]["effects"] = [
            {"type": "condition", "condition": "invisible", "applies_to": "target", "expires_on": "UNTIL_REMOVED"},
            {"type": "exposed", "applies_to": "target", "benefits": "invisible", "against": "you", "expires_on": "UNTIL_REMOVED"},
        ]
        bundles[0].pop("bundle_sha256", None)
        bundles[0]["bundle_sha256"] = canonical_sha256(bundles[0])

    combat, table, mid, _, commit = R.fixture(tmp_path, ["TAL_VERDANT_GROWTH_SEED_THORN_STRIKE"],
        positions={R.OWNER: {"x": 3, "y": 6}, R.FOE: {"x": 4, "y": 6}}, bundle_transform=expose)
    commit(R.candidate(table, mid, "Seed-Thorn Strike", R.FOE))
    for current in (table, TabletopService(CombatService(combat.source_root, tmp_path), tmp_path)):
        engine = current.combat._load_session(mid).engine
        owner, target = engine.state.actors[R.OWNER], engine.state.actors[R.FOE]
        assert any(c.condition_id == "condition:typed.invisible" for c in target.conditions.values())
        before = canonical_sha256(engine.state.model_dump(mode="json"))
        assert target_knowledge.can_see(engine, owner, target)
        assert senses.sees_hidden(engine, owner, target)
        assert R.FOE in current.state(mid, fog=True)["fog_perception"][R.OWNER]["creatures"]
        assert canonical_sha256(engine.state.model_dump(mode="json")) == before
    assert combat._load_session(mid).mechanical.replay()["status"] == "PASS"


# --- Merged from tests/test_typedcoll1_beast_scripture_natural.py ---
# Overlapping acquisition sources must not duplicate Beast Scripture reach actions.
IRON = "tianxia.path.body_refining.feature.iron_fist"
BEAST = "tianxia.subpath.body.hundred_beast_scripture.feature.beast_scripture_initiate"


def test_beast_scripture_overlapping_acquisitions_register_once():
    character = sheet([IRON, BEAST], cl=6)
    # Portable sheets can report the same feature through earned and source grants.
    character["path_and_subpath"]["source_granted_subpath_feature_record_ids"] = [BEAST]
    character["path_and_subpath"]["earned_feature_occurrences"] = [{"feature_id": BEAST}]
    bundle = compile_character(character, actor_id=ME)
    actions = bundle["action_catalog"]
    ids = [action["source_definition_id"] for action in actions]
    assert len(ids) == len(set(ids))
    fist = [action for action in actions if action["source_definition_id"].endswith(".natural.iron_fist")]
    reach = [action for action in actions if action["source_definition_id"].endswith(
        ".natural.iron_fist.reach_5.beast_scripture_initiate")]
    assert len(fist) == 1 and fist[0]["range_ft"] == 5
    assert len(reach) == 1 and reach[0]["range_ft"] == 10
    Gate4ControllerEngine(
        ROOT, match_seed="typedcoll1", typed_bundles=(bundle,),
        roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                      "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 4, "y": 6}}},
    )


# --- Merged from tests/test_writer_lock_failed_entry.py ---
# A failed lock entry must release the OS lock before the caller retries.
@pytest.mark.parametrize("failure", ["stale_diagnostic"])
def test_failed_writer_lock_entry_does_not_keep_the_match_locked(tmp_path, monkeypatch, failure):
    # The lock metadata write itself carries no fsync (PERFG3: it only
    # diagnoses a stale lock file, the OS flock is the authority), so the
    # remaining entry-failure mode is the stale-lock diagnostic write.
    path = tmp_path / "match" / ".writer.lock"
    path.parent.mkdir()
    if failure == "stale_diagnostic":
        path.write_text('{"pid":123,"match_id":"match:retry"}\n', encoding="utf-8")
    retained = gate3_storage.LocalMatchWriterLock(path, "match:retry", diagnostic_dir=path.parent / "Diagnostics")

    def io_failure(*args, **kwargs):
        raise OSError("injected lock metadata I/O failure")

    with monkeypatch.context() as patch:
        patch.setattr(gate3_storage, "atomic_write_bytes", io_failure)
        with pytest.raises(OSError, match="injected lock metadata I/O failure") as caught:
            with retained:
                pytest.fail("entry must not succeed when lock metadata cannot be saved")

    # Keep both the failed context and its traceback alive. Release must be
    # deterministic, not depend on garbage collection of an exception object.
    assert caught.value.__traceback__ is not None
    try:
        with gate3_storage.LocalMatchWriterLock(path, "match:retry"):
            assert path.is_file()
        assert retained._handle is None
        assert path.read_bytes() == b""
    finally:
        if retained._handle is not None:
            retained.__exit__(None, None, None)


def test_delete_respects_writer_and_retained_store(tmp_path):
    combat = CombatService(ROOT, tmp_path)
    session = combat.persistence.create_match(match_seed="DELETE-OWNERSHIP-PROBE", maximum_rounds=3)
    combat._read_metadata(session.match_id, session)
    table = TabletopService(combat, tmp_path)
    seats = SeatRunner.__new__(SeatRunner)
    seats.table = table

    with session.store.writer_lock():
        with pytest.raises(TabletopError) as error:
            table.delete_match(session.match_id)
        assert error.value.code == "TABLETOP_BUSY"
        assert session.store.match_dir.is_dir()
        assert session.store.genesis_path.is_file()
        assert session.store.match_lock_path.is_file()
        with pytest.raises(CombatGate1Error) as metadata_error:
            combat._write_metadata(session.match_id, {"match_id": session.match_id})
        assert metadata_error.value.diagnostic.code == "MATCH_STORAGE_LOCKED"
        with pytest.raises(CombatGate1Error) as seat_error:
            seats._write_playback(session.match_id, True)
        assert seat_error.value.diagnostic.code == "MATCH_STORAGE_LOCKED"

    table.delete_match(session.match_id)
    assert not session.store.match_dir.exists()
    with pytest.raises(FileNotFoundError):
        with session.store.writer_lock():
            pass
    with pytest.raises(FileNotFoundError):
        with session.mechanical.command_boundary():
            pass
    with pytest.raises(FileNotFoundError):
        session.mechanical.export()
    with pytest.raises(FileNotFoundError):
        seats._write_playback(session.match_id, True)
    assert not session.store.match_dir.exists()

    with pytest.raises(CombatServiceError) as error:
        combat._read_metadata(session.match_id, session)
    assert error.value.diagnostic.code == "COMBAT_MATCH_NOT_FOUND"
    with pytest.raises(CombatServiceError) as error:
        combat._write_metadata(session.match_id, {"match_id": session.match_id})
    assert error.value.diagnostic.code == "COMBAT_MATCH_NOT_FOUND"
    assert not session.store.match_dir.exists()


def test_table_and_seat_writes_after_delete_are_not_found_and_leave_no_folder(tmp_path):
    # A table action or seat pause after delete must not re-create the folder through its lock file.
    combat = CombatService(ROOT, tmp_path)
    session = combat.persistence.create_match(match_seed="DELETE-TABLE-PROBE", maximum_rounds=3)
    table = TabletopService(combat, tmp_path)
    seats = SeatRunner.__new__(SeatRunner)
    seats.table = table
    table.delete_match(session.match_id)
    assert not session.store.match_dir.exists()

    with pytest.raises(TabletopError) as act_error:
        table.act(session.match_id, "candidate", "decision", 1, 0)
    assert act_error.value.code == "TABLETOP_MATCH_NOT_FOUND"
    with pytest.raises(TabletopError) as cancel_error:
        table.cancel_placement(session.match_id, "candidate", "decision", 1)
    assert cancel_error.value.code == "TABLETOP_MATCH_NOT_FOUND"
    with pytest.raises(TabletopError) as pause_error:
        seats.set_paused(session.match_id, True)
    assert pause_error.value.code == "TABLETOP_MATCH_NOT_FOUND"
    assert not session.store.match_dir.exists()


def test_body_resonance_strike_resonance_is_not_typed_unconditionally():
    # Body Resonance Strike (sound): "If the target is wearing armor, carrying a shield,
    # holding a weapon, or is a construct, apply Resonance until the start of your next turn."
    # No general equipped/armed gate exists for a mark row (the armour helpers
    # wears_body_armor/wielding_a_shield are not typed gates), so the row stays the gated
    # rider it was on main; typing it as a plain mark would apply Resonance to unarmored,
    # unarmed non-construct targets. NEEDS-SYSTEM: a general equipped/armed or
    # construct-kind gate on effect rows.
    mechanic = json.loads(CONDITION_AUTHORITY.read_text(encoding="utf-8"))["mechanics"][
        "tianxia.talent.sound.body_resonance_strike_body_refining_or_gm_approval_1_stamina_cp_on_melee_unarmed_hit"]
    rows = []

    def walk(node):
        if isinstance(node, dict):
            rows.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(mechanic)
    assert not [row for row in rows if row.get("type") == "mark" and row.get("mark") == "Resonance"]
    gated = [row for row in rows if row.get("type") == "sound_equipped_resonance"]
    # Structural identity of the gated rider (its evidence prose is scrambled in the
    # public export, so pin applies_to/duration/origin instead of the wording).
    assert gated and gated[0]["applies_to"] == "target"
    assert gated[0]["duration"] == {"kind": "until_start_of_your_next_turn"}
    assert gated[0]["origin"] == "reviewed_final" and gated[0]["evidence"]


def test_oni_form_printed_2d6_registers_as_once_per_turn_on_hit():
    # Oni Form (CL14): "Once per turn when you hit with an unarmed strike, deal an
    # additional 2d6 Necrotic damage instead of Oni Mask's 1d6."
    row = _printed_row("tianxia.subpath.body.oni_blood.feature.oni_form", type="extra_damage")
    assert row["dice"]["count"] == 2 and row["dice"]["sides"] == 6
    assert row["damage_types"] == ["necrotic"] and row["deferred"] is True
    on_hit = row["on_hit_bonus"]
    assert on_hit["trigger"] == "hit" and on_hit["limit"] == "once_per_turn"
    engine, actor_id = _engine_with(
        {"effects": [row], "numbers": {"pb": 4}, "duration": {"kind": "minutes", "amount": 1}}, "ONI-FORM-2D6")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    actor = engine.state.actors[actor_id]
    registered = [m for m in actor.modifiers.values() if m.target_field == "typed_on_hit"]
    # The registered value carries this row's evidence text, which is scrambled in the
    # public export; pin it to the row itself (whitespace-normalised, as registered)
    # instead of quoting the prose. Dice/type/trigger/limit are pinned above.
    evidence = " ".join(str(row.get("evidence") or "").split())
    assert registered and evidence and registered[0].value.endswith(evidence)


def test_burning_brand_ongoing_tick_is_the_printed_dice_not_generic_burn():
    # Burning Brand: "It takes 1d8 Fire damage at the start of each turn (2d8 at CL 17)".
    # The generic Tianxia Burn condition commits Proficiency Bonus damage, so the fail
    # branch carries its own turn-start damage in an ongoing row instead.
    from combat.save_context import ongoing_turn_start

    row = _printed_row("tianxia.subpath.body.jigoku.feature.flame_fist", type="ongoing", condition="burning")
    engine, _, target, _ = _typed_condition_run(row, "BURNING-BRAND")
    condition = _condition_held(target, "condition:typed.burning")
    assert condition is not None
    assert "burn" not in condition.data
    tick = condition.data["ongoing_effects"]
    assert len(tick) == 1 and tick[0]["type"] == "damage"
    assert tick[0]["dice"]["count"] == 1 and tick[0]["dice"]["sides"] == 8
    assert tick[0]["damage_types"] == ["fire"]
    assert tick[0]["dice_by_cl"] == [[1, 16, 1, 8], [17, 20, 2, 8]]
    hp_before = target.current_hp
    ongoing_turn_start(engine, target)
    assert hp_before - target.current_hp >= 1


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
    flight = _printed_row("tianxia.talent.death.death_sovereign_incarnation_sovereign_form", type="general_flight")
    assert flight["speed_ft"] == 40 and flight["hover"] is True and flight["applies_to"] == "self"
    modifier = _rr7_mechanic("tianxia.talent.death.death_sovereign_incarnation_sovereign_form")["modifier"]
    assert modifier["targets"] == ["Withering Hand"]
    withering = modifier["effects"][0]
    assert withering["type"] == "damage" and withering["dice"]["count"] == 6 and withering["dice"]["sides"] == 10
    assert withering["damage_types"] == ["necrotic"]
    free_use_state = _printed_row("tianxia.talent.death.death_sovereign_incarnation_sovereign_form", type="state")
    assert free_use_state["name"] == "death_sovereign_incarnation"
    assert free_use_state["free_use"][0]["of"] == ["Withering Hand"] and free_use_state["free_use"][0]["once"] == "turn"
    assert not any("without using an Action" in rider
                   for rider in _rr7_mechanic("tianxia.talent.death.death_sovereign_incarnation_sovereign_form").get("riders") or [])

    suppress = _printed_row("tianxia.talent.disease.purging_breath_action_touch_1_cp", type="end_effect")
    assert suppress["conditions"] == ["sickened"] and suppress["on_success"] == "suppress"
    assert suppress["until"] == "actor_start"

    listen = _printed_row("tianxia.talent.earth.tremor_listening_palm_bonus_action", type="gain_sense")
    assert listen["sense"] == "tremorsense" and listen["range_by_cl"] == [[1, 9, 30], [10, 40, 60]]

    lens = _rr7_mechanic("tianxia.talent.glass.lens_of_the_honest_crack_bonus_action_60_ft")
    assert [row["type"] for row in lens["effects"]] == ["mark", "on_event"]
    assert lens["effects"][0]["mark"] == "Glass Lens"
    watcher = lens["effects"][1]
    assert watcher["event"] == "creature_acted" and watcher["watcher"] == "marked" and watcher["mark"] == "Glass Lens"
    assert watcher["effects"][0]["mark"] == "Faultline Mark"

    frost = _printed_row("tianxia.talent.ice.frost_sheathed_guard_bonus_action_30_ft_1_min_1_cp", type="temp_hp")
    assert frost["formula"] == "pb+key" and frost["applies_to"] == "target"

    sting = _printed_row("TAL_ILLUSION_PHANTOM_STING", type="save", ability="wis")
    assert sting["on_fail"][0]["type"] == "mark" and sting["on_fail"][0]["mark"] == "False Premise"

    writ = _printed_row("tianxia.talent.ink.world_as_canvas_heaven_sealing_writ_grand_scriptures#heaven_sealing_writ", type="menu")
    assert writ["id"] == "ink_edict_function" and len(writ["options"]) == 8
    assert "Invisibility" in writ["options"] and "Teleportation" in writ["options"]

    for mechanic_id, dice in (("tianxia.talent.karma.chain_of_consequence_trial_of_the_ledger_judgment_writ#chain_of_consequence", None),
                              ("tianxia.talent.karma.heavenly_retribution_ten_thousand_debts_return_to_source#ten_thousand_debts_return_to_source", (4, 10))):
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


# RETYPE20: the Qi ASI-or-Insight feature is the same build choice the Body Refining
# sibling already records: no fight effect, no riders; the build menu is its own
# creation choice.
# Printed (rules_text, tianxia.path.qi_cultivation.feature.ability_score_improvement_
# or_cultivation_insight): "At CL4, CL8, CL12, CL16, and CL19, choose one of the
# following" -- the normal increase, or a Cultivation Insight with its listed +1.
def test_retype20_qi_asi_is_typed_as_the_build_choice_it_is():
    mechanic = _rr7_mechanic(
        "tianxia.path.qi_cultivation.feature.ability_score_improvement_or_cultivation_insight")
    assert mechanic["typing_status"] == "reviewed_final"
    assert mechanic["coverage"] == "FULL"
    assert mechanic["effects"] == [] and mechanic["riders"] == []


# ENGPUSH228: One Grapple per Hand or Body Part is a passive definition, not a fight
# action of its own: the printed one-per-hand core ("One hand may maintain one
# grapple"; "Whatever part maintains the grapple cannot be used for another
# purpose") is the native physical-grapple allocator's job (posture
# record_grappling_part / hide_grapple_without_part, carry occupancy), proved in
# play by test_choice_eligibility_rows.test_grapple_pick_needs_a_free_hand. The
# feature-permitted parts list stays the only rider: no general eligible-part
# supplier exists on main for posture._eligible_parts beyond the two hands.
def test_engpush228_one_grapple_per_hand_is_typed_as_the_native_allocator_with_parts_parked():
    mechanic = _rr7_mechanic("WRESTLING_BASE_ONE_GRAPPLE_PER_HAND_OR_BODY_PART")
    assert mechanic["typing_status"] == "reviewed_final"
    assert mechanic["coverage"] == "CORE_WITH_RIDERS"
    assert mechanic["effects"] == []
    assert len(mechanic["riders"]) == 1
    assert "tail" in mechanic["riders"][0] and "maw" in mechanic["riders"][0]


# RETYPE20: Keep the Measure's dead music_measure row (in no dispatch table) is the
# general state block. Printed (rules_text, MUSIC_BASE_KEEP_THE_MEASURE): "Begin a
# Music performance using one legal method", "Duration: 1 minute", "the performance
# ends early if you become Incapacitated", and no automatic benefit of its own.
def test_retype20_keep_the_measure_runs_as_the_general_state():
    mechanic = _rr7_mechanic("MUSIC_BASE_KEEP_THE_MEASURE")
    assert "music_measure" not in [row.get("type") for row in mechanic["effects"]]
    row = mechanic["effects"][0]
    assert row["type"] == "state" and row["name"] == "keep_the_measure"
    assert row["duration"] == "one_minute" and row["ends_if_incapacitated"] is True
    assert row["applies_to"] == "self"
    assert mechanic["duration"] == {"kind": "minutes", "amount": 1, "concentration": True}
    assert mechanic["activation"]["economy"] == "bonus_action"

    numbers = {"pb": 6, "key_mod": 4, "save_dc": 15, "cl": 5}
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RETYPE20-MEASURE")
    assert _condition_held(actor, "condition:typed.state.keep_the_measure") is None
    _rr7_run(engine, actor, action, typed, row, None)
    held = _condition_held(actor, "condition:typed.state.keep_the_measure")
    assert held is not None and held.data["ends_if_incapacitated"] is True
    assert _condition_held(foe, "condition:typed.state.keep_the_measure") is None


# ENGPUSH196: Trampling Line's only riders were the census labels "choose one"
# (branch_labels) and "Use Trampling Line once per turn" (duration_or_cadence).
# Both are already typed fields: the four labelled modifier options below and
# modifier.limit once_per_turn, so the reviewed row carries no riders. Printed
# (rules_text, tianxia.talent.beastmastery.trampling_line_shared_saddle_rhythm_rider): "When your mount succeeds on
# Overrun, choose one: push the target 10 feet; knock the target Prone; deal
# Bludgeoning damage equal to your Proficiency Bonus; allow the mount to move
# 10 additional feet. Use Trampling Line once per turn."
def test_engpush196_trampling_line_options_and_limit_are_the_general_forms():
    mechanic = _rr7_mechanic(
        "tianxia.talent.beastmastery.trampling_line_shared_saddle_rhythm_rider#trampling_line")
    assert mechanic["typing_status"] == "reviewed_final"
    assert mechanic["coverage"] == "FULL"
    assert mechanic["riders"] == []
    modifier = mechanic["modifier"]
    assert modifier["targets"] == ["Overrun"] and modifier["when"] == "success"
    assert modifier["limit"] == "once_per_turn"
    options = modifier["options"]
    assert [option["label"] for option in options] == [
        "Push 10 Feet", "Knock Prone", "Proficiency Bonus Damage", "Mount Moves 10 Feet"]
    assert [option["effects"][0]["type"] for option in options] == [
        "forced_movement", "condition", "damage", "movement"]
    assert options[0]["effects"][0]["distance_ft"] == 10
    assert options[0]["effects"][0]["direction"] == "away"
    assert options[1]["effects"][0]["condition"] == "prone"
    assert options[2]["effects"][0]["formula"] == "pb"
    assert options[2]["effects"][0]["damage_types"] == ["bludgeoning"]
    assert options[3]["effects"][0]["distance_ft"] == 10
    # One choose-one menu, stored once: the record's own effects stay empty so
    # the four benefits cannot be read as "every option at once" (ENGPUSH196F1).
    assert mechanic["effects"] == []

    # In play the general damage and condition rows land on the target.
    numbers = {"pb": 6, "key_mod": 4, "save_dc": 15, "cl": 5}
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "ENGPUSH196-TRAMPLING")
    _rr7_run(engine, actor, action, typed, options[2]["effects"][0], foe)
    assert foe.current_hp == 494
    _rr7_run(engine, actor, action, typed, options[1]["effects"][0], foe)
    assert _condition_held(foe, "condition:typed.prone") is not None


def test_riderret7_retyped_row_blocks_do_what_the_printed_clause_says():
    from combat import senses

    numbers = {"pb": 6, "key_mod": 4, "save_dc": 15, "cl": 5}

    # Death-Sovereign Incarnation: Fly Speed 40 feet and Hover for 1 minute; walking Speed is unchanged.
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-FLY")
    walking_before = engine._effective_speed(actor)
    _rr7_run(engine, actor, action, typed, _printed_row("tianxia.talent.death.death_sovereign_incarnation_sovereign_form", type="general_flight"), None)
    flight = _condition_held(actor, "condition:typed.general_flight")
    assert flight is not None and flight.data["fly_speed_ft"] == 40 and flight.data["flight_hover"] == 1
    assert engine._effective_speed(actor) == walking_before

    # The Withering Hand damage row deals its printed 6d10 Necrotic when it lands on a target.
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-WITHERING")
    damage = _rr7_mechanic("tianxia.talent.death.death_sovereign_incarnation_sovereign_form")["modifier"]["effects"][0]
    _rr7_run(engine, actor, action, typed, damage, foe)
    assert 6 <= 500 - foe.current_hp <= 60

    # Death-Sovereign Incarnation: the state row starts the shared free-use grant for Withering Hand.
    from combat import turn_uses

    # The funding choice id is persisted in saved fights (reaction_source_id);
    # the pre-move literal must survive module renames (ENGINLIVE12F1, moved
    # here from the main-deleted test_menuspeed3i_review.py in ENGINLIVE12F2).
    assert turn_uses.CHOICE == 'choice:free_uses.funding'

    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-FREEUSE")
    _rr7_run(engine, actor, action, typed, _printed_row("tianxia.talent.death.death_sovereign_incarnation_sovereign_form", type="state"), None)
    assert typed_executor.active(engine, actor, "death_sovereign_incarnation") is not None
    declared = [row for row in turn_uses.declarations(
        {"owned_ids": ["tianxia.talent.death.death_sovereign_incarnation_sovereign_form"], "actions": [],
         "mechanics": {"tianxia.talent.death.death_sovereign_incarnation_sovereign_form": _rr7_mechanic("tianxia.talent.death.death_sovereign_incarnation_sovereign_form")}})
        if row.get("state") == "death_sovereign_incarnation"]
    assert len(declared) == 1 and declared[0]["of"] == ["Withering Hand"] and declared[0]["once"] == "turn"

    # Purging Breath: Sickened is suppressed (not ended) until the start of your next turn.
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-PURGE")
    engine._apply_condition(foe, "condition:typed.sickened", "test:setup", actor.entity_id, expires_on="UNTIL_REMOVED")
    assert _condition_held(foe, "condition:typed.sickened") is not None
    _rr7_run(engine, actor, action, typed, _printed_row("tianxia.talent.disease.purging_breath_action_touch_1_cp", type="end_effect"), foe)
    assert _condition_held(foe, "condition:typed.sickened") is None
    assert _condition_held(foe, "condition:typed.suppressed.sickened") is not None

    # Tremor-Listening Palm: tremorsense 30 feet below CL 10, 60 feet at CL 10.
    for cl, feet in ((5, 30), (10, 60)):
        engine, actor, foe, _, action, typed = _rr7_engine({**numbers, "cl": cl}, f"RIDERRET7-LISTEN-{cl}")
        listen_typed = {**typed, "duration": {"kind": "until_start_of_next_turn"}}
        _rr7_run(engine, actor, action, listen_typed, _printed_row("tianxia.talent.earth.tremor_listening_palm_bonus_action", type="gain_sense"), None)
        assert senses.of(engine, actor)["tremorsense"]["range_ft"] == feet

    # Frost-Sheathed Guard: Temporary HP equal to Proficiency Bonus + key modifier.
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-FROST")
    _rr7_run(engine, actor, action, typed, _printed_row("tianxia.talent.ice.frost_sheathed_guard_bonus_action_30_ft_1_min_1_cp", type="temp_hp"), foe)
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
    chain_save = _printed_row("tianxia.talent.karma.chain_of_consequence_trial_of_the_ledger_judgment_writ#chain_of_consequence", type="save", ability="cha")
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-CHAIN")
    foe.saving_throws["CHA"] = 100
    _rr7_run(engine, actor, action, typed, chain_save, foe)
    assert foe.current_hp == 490  # PB 6 + key modifier 4 Psychic damage
    assert _condition_held(foe, "condition:typed.reaction_denied") is not None

    ten_save = _printed_row("tianxia.talent.karma.heavenly_retribution_ten_thousand_debts_return_to_source#ten_thousand_debts_return_to_source", type="save", ability="cha")
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RIDERRET7-TEN")
    foe.saving_throws["CHA"] = 100
    _rr7_run(engine, actor, action, typed, ten_save, foe)
    assert 4 <= 500 - foe.current_hp <= 40  # 4d10 Psychic damage
    assert _condition_held(foe, "condition:typed.reaction_denied") is not None


def test_retype111_roll_mode_rows_do_what_the_printed_clause_says():
    # RETYPE111 (roll_modes_bonuses pattern): four rows retyped from GM rider text to
    # existing engine kinds. Magma Armor's checks half becomes a scoped check_against
    # row beside its save row; Venom Furnace's disease half joins its save_advantage
    # passive as the sickened tag; Ruinous Interruption becomes the seal_burying_palm
    # failed_save modifier shape; Spirit-Lock Array's transport lock becomes the
    # formation_spirit_locked condition on its existing failed_save modifier.
    numbers = {"pb": 6, "key_mod": 4, "save_dc": 15, "cl": 5}

    # Magma Armor (Bible 45_magma.md): "Advantage on checks and saving throws against
    # forced movement and Prone" for the Concentration duration. The saves half was
    # already a save_against row; the checks half is the check_against row.
    mechanic = _rr7_mechanic("tianxia.talent.magma.lava_burst_magma_armor#magma_armor")
    assert mechanic["coverage"] == "FULL" and not mechanic.get("riders")
    row = next(r for r in mechanic["effects"] if r["type"] == "check_against")
    assert (row["against"], row["mode"], row["applies_to"]) == (["forced_movement", "prone"], "ADVANTAGE", "self")
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RETYPE111-MAGMA")
    typed = {**typed, "source": "tianxia.talent.magma.lava_burst_magma_armor",
             "duration": {"kind": "minutes", "amount": 1, "concentration": True}}
    _rr7_run(engine, actor, action, typed, row, None)
    assert _condition_held(actor, "condition:typed.check_against") is not None
    assert typed_executor.check_modes(actor, "STR", "Athletics", engine=engine, hazards=("forced_movement",)) == {"ADVANTAGE"}
    assert typed_executor.check_modes(actor, "DEX", "Acrobatics", engine=engine, hazards=("prone",)) == {"ADVANTAGE"}
    assert typed_executor.check_modes(actor, "STR", "Athletics", engine=engine, hazards=("grappled",)) == set()
    assert typed_executor.check_modes(actor, "WIS", "Perception", engine=engine) == set()

    # Venom Furnace (Body Compendium, Hundred-Venom Body CL3): "Advantage on saving
    # throws against Poisoned and disease." Poisoned was typed; disease rides the
    # same passive as the sickened tag (the game's disease condition), narrower
    # token-only infection saves stay named in the row's remaining rider.
    mechanic_id = "tianxia.subpath.body.hundred_venom_body.feature.venom_furnace"
    mechanic = _rr7_mechanic(mechanic_id)
    row = next(r for r in mechanic["effects"] if r.get("kind") == "save_advantage")
    assert row["against"] == ["poisoned", "sickened"]
    from combat import path_numbers

    info = {"owned_ids": [mechanic_id], "mechanics": {mechanic_id: mechanic}, "pb": 6,
            "numbers": {"cl": 3, "save_dc": 15}, "passives": [], "actions": []}
    path_numbers.compile_passives(info)
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RETYPE111-VENOM")
    engine.typed_passive_rows[actor.entity_id] = info["passives"]
    ctx = SimpleNamespace(engine=engine)
    assert path_numbers.save_mode(ctx, actor, "CON", {"sickened"}) == {"bonus": 0, "modes": ["ADVANTAGE"]}
    assert path_numbers.save_mode(ctx, actor, "CON", {"poisoned"}) == {"bonus": 0, "modes": ["ADVANTAGE"]}
    assert path_numbers.save_mode(ctx, actor, "CON", {"frightened"}) is None

    # Ruinous Interruption (Bible 17_destruction.md): "A creature that fails its
    # saving throw against Staggering Break cannot take Reactions until the start of
    # your next turn. If the creature is Concentrating, it also has Disadvantage on
    # the Concentration saving throw caused by the blast's damage."
    mechanic = _rr7_mechanic("tianxia.talent.destruction.blast_type_refinements#ruinous_interruption")
    assert mechanic["coverage"] == "FULL" and mechanic["effects"] == []
    modifier = mechanic["modifier"]
    assert modifier["targets"] == ["Staggering Break"] and modifier["when"] == "failed_save"
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RETYPE111-RUIN")
    for row in modifier["effects"]:
        _rr7_run(engine, actor, action, typed, row, foe)
    assert _condition_held(foe, "condition:typed.reaction_denied") is not None
    mode = _condition_held(foe, "condition:typed.concentration_mode")
    assert mode is not None and mode.data["rule"] == {"concentration_mode": "DISADVANTAGE", "next": True}

    # Spirit-Lock Array (Bible 29_formations.md): a creature that fails a save
    # against the Sealing Gate Pattern Pulse "also cannot be ... magically
    # transported, or moved by a teleportation effect until the start of your next
    # turn" -- the formation_spirit_locked condition (native no_teleport). Willing
    # summoning, dismissal, banishment and possession stay named in the rider.
    mechanic = _rr7_mechanic("tianxia.talent.formations.sovereign_pulse_array_within_array_formation_maze#spirit_lock_array")
    assert mechanic["riders"] and "summoning" in mechanic["riders"][0]
    row = next(r for r in mechanic["modifier"]["effects"] if r["type"] == "condition")
    assert row["condition"] == "formation_spirit_locked"
    engine, actor, foe, _, action, typed = _rr7_engine(numbers, "RETYPE111-SPIRIT")
    _rr7_run(engine, actor, action, typed, row, foe)
    assert _condition_held(foe, "condition:typed.formation_spirit_locked") is not None
    assert typed_executor.teleport_blocked(foe)


def test_riderret7_glass_lens_first_act_places_a_faultline_mark_only_on_the_lensed_creature():
    mechanic_id = "tianxia.talent.glass.lens_of_the_honest_crack_bonus_action_60_ft"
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
    from combat import effect_eligibility as menus

    engine, actor, foe, _, action, typed = _rr7_engine({"pb": 6}, "RIDERRET7-INK")
    menu = _printed_row("tianxia.talent.ink.world_as_canvas_heaven_sealing_writ_grand_scriptures#heaven_sealing_writ", type="menu")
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


# RETYPE93: the senses_information ledger rows retyped to existing engine fields.
def test_retype93_headsmans_red_line_modifier_reaches_only_axe_attacks():
    from combat.factory_compiler import _scope_filter_hits

    modifier = _rr7_mechanic("tianxia.talent.axes.headsman_s_red_line_execution_authority_cl_5_prereq_headsman_s_calm")["modifier"]
    assert modifier["scope"] == "attack_or_aspect_technique"
    assert modifier["scope_filter"] == {"weapon_groups": ["axe"]}
    weapon = {"damage": {"count": 1, "sides": 6}}
    built = {"axe": {"typed": {"weapon": weapon, "source": "fu", "effects": [{"type": "attack"}]}, "mechanic": {}},
             "sword": {"typed": {"weapon": weapon, "source": "jian", "effects": [{"type": "attack"}]}, "mechanic": {}}}
    assert _scope_filter_hits(modifier["scope_filter"], built) == ["axe"]
    assert modifier["precondition"] == "When you hit a Bloodied creature with an axe attack"
    gate = modifier["effects"][0]
    assert gate["type"] == "if_bloodied" and gate["effects"][0]["type"] == "save"
    numbers = {"pb": 6, "key_mod": 4, "save_dc": 15, "cl": 5}
    for seed, hp, rolled in (("RETYPE93-BLOODIED-FULL", 500, 0), ("RETYPE93-BLOODIED", 250, 1)):
        engine, actor, foe, _, action, typed = _rr7_engine(numbers, seed)
        foe.current_hp = hp
        foe.saving_throws["WIS"] = -100
        before = sum(e.event_type == "SAVE_ROLLED" for e in engine.events)
        _rr7_run(engine, actor, action, typed, gate, foe)
        assert sum(e.event_type == "SAVE_ROLLED" for e in engine.events) - before == rolled


def test_retype93_false_obstruction_speech_augment_silences_creatures_inside():
    from combat import speech

    mechanic = _rr7_mechanic("tianxia.talent.illusion.false_obstruction_action_60_ft_10_ft_cube_conc_1_min_1_cp")
    option = next(row for row in mechanic["options"] if row["label"].startswith("Muffled and speech prevented"))
    assert next(row for row in option["effects"] if row["type"] == "spend_resource")["flat"] == 2
    zone = next(row for row in option["effects"] if row["type"] == "zone")
    inside = next(row for row in zone["inside"] if row["id"] == "false_obstruction_speech")
    assert inside["rule"] == {"silenced": True}

    engine, actor, foe, _, action, typed = _rr7_engine({"pb": 6, "key_mod": 4, "save_dc": 15, "cl": 5}, "RETYPE93-SPEECH")
    assert not speech.silenced(foe)
    spec = {**zone, "shape": "cube", "size_ft": 10,
            "duration": {"kind": "minutes", "amount": 1, "concentration": True}}
    _rr7_run(engine, actor, action, typed, {**zone, "zone_spec": spec}, foe)
    assert speech.silenced(foe)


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
    # The built authority ships on the public mirror; the lane file does not.
    mechanics = json.loads(
        (ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())["mechanics"]
    trigger = mechanics["tianxia.talent.metal.control_magnetism_resonance_arts#ore_root_snare"]["effects"][0]["triggers"][0]
    assert trigger["first_each_round"] is True
    assert [row["type"] for row in trigger["effects"]] == ["save"]
    assert "first_zone_subject" not in json.dumps(mechanics["tianxia.talent.metal.control_magnetism_resonance_arts#ore_root_snare"])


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
    hide = {"effects": [{"type": "hide", "evidence": "Hide as part of this Reaction if you end Heavily Obscured or behind Total Cover and otherwise meet the 2024 Hide requirements."}],
            "numbers": {"pb": 4}, "duration": {"kind": "instant"}}
    _, actor, _ = _run_synthetic13(hide, "RIDER13-HIDE", self_target=True)
    assert _condition_held(actor, "condition:typed.hidden") is None


def test_the_creature_it_lands_on_chooses_to_abandon_or_resolve_then_suffer():
    # ULTIMATUM1 (Reductio ad Absurdum shape, synthetic rows): when the reaction lands on the
    # technique's user, the user chooses. Abandon returns the technique's printed Qi cost and
    # the technique never lands; Resolve lets it land, then the user takes the onward rows.
    # The provider answers for the caster with the scenario's pick and for anyone else with the
    # other option, so the outcome only follows the caster's answer when the caster is asked.
    # Both fighters are compiled characters on the Gate4 engine: the caster's hand-added action
    # sits on a compiled owner (test_mmx108_teleport_map_pick's AI-step fight), the reactor's
    # rows are replaced after construction (test_reaction_effects_r6), explicit squares and the
    # caster explicitly put on turn (test_auto77_fire), and the provider answers only this
    # choice (test_auto77_fire's provider shape).
    from combat.gate2_runtime_models import ModifierInstance, ReactionDecision
    from combat.gate4_engine import Gate4ControllerEngine
    from tests.test_reaction_effects_r6 import REACTOR, SHEET

    def run(seed, caster_answer, qi_start=10, discount=0):
        caster_bundle = compile_character(sheet([], cl=10, dc=15), actor_id=ME)
        bundle = compile_character(SHEET, actor_id=REACTOR, typed_authority={"mechanics": {}})
        engine = Gate4ControllerEngine(ROOT, match_seed=seed, typed_bundles=(caster_bundle, bundle),
            roster_setup={"primary_actor_ids": [REACTOR, ME], "team_by_actor": {REACTOR: "team:a", ME: "team:b"},
                          "starting_positions": {REACTOR: {"x": 5, "y": 6}, ME: {"x": 9, "y": 6}}})
        caster = engine.state.actors[ME]
        reactor = engine.state.actors[REACTOR]
        qi = "resource:core.qi"
        caster.resources[qi] = qi_start
        caster.resource_maximums[qi] = 10
        if discount:
            # A live temporary cost reduction (combat/cost_reductions.py): the
            # technique lists 3 Qi but the table spends 3 less this discount.
            caster.modifiers["test:qi-discount"] = ModifierInstance(
                modifier_id="test:qi-discount", source_definition_id="test:discount",
                source_actor_id=ME, target_id=ME, target_field=f"cost_reduction:{qi}",
                operation="ADD", value=discount, applies_to="ALWAYS")
        row = {"block": "generic", "feature_id": "TEST_ULTIMATUM", "name": "Test Ultimatum",
               "kind": "technique_used", "costs": [], "range_ft": 60,
               "numbers": {"pb": 4, "cl": 10, "key_mod": 2, "attack_bonus": 40, "save_dc": 15},
               "effects": [{"type": "choose_effects", "chooser": "target", "name": "Test Ultimatum",
                            "count": 1, "result": "must answer", "options": [
                                {"label": "Resolve it, then be Flustered", "effects": [
                                    {"type": "pending_technique_result", "after": [
                                        {"type": "condition", "condition": "flustered", "applies_to": "target",
                                         "duration": "until_end_of_next_turn"},
                                        {"type": "damage", "flat": 4, "damage_types": ["psychic"],
                                         "applies_to": "target"}]}]},
                                {"label": "Abandon the technique", "effects": [
                                    {"type": "pending_technique_result", "cancel": True, "refund": True}]}]}]}
        engine.typed_reaction_rows[REACTOR] = [row]
        action = ActionDefinition(source_definition_id="action:typed.ultimatum", display_name="Costly Technique",
                                  owner_id=ME, economy=EconomyKind.ACTION, resolution_kind="TYPED",
                                  target_kind="HOSTILE_ENTITY", range_ft=500, costs=((qi, 3),),
                                  parameters={"typed": {
                                      "effects": [{"type": "damage", "dice": {"count": 1, "sides": 6},
                                                   "damage_types": ["force"], "applies_to": "target"}],
                                      "numbers": {"pb": 4, "save_dc": 15, "cl": 10},
                                      "duration": {"kind": "instant"}, "weapon": None, "riders": []}})
        engine.action_catalog[action.source_definition_id] = action
        caster.action_ids = (*caster.action_ids, action.source_definition_id)
        engine.state.current_slot_index = engine.state.initiative_order.index(ME)
        engine.state.current_actor_id = ME
        engine._system_start_turn()
        reactor.reaction_available = True
        other = ("Abandon the technique" if caster_answer == "Resolve it, then be Flustered"
                 else "Resolve it, then be Flustered")

        def provider(request):
            # Same answer shape as the PENDELSE1 sibling below: the pending
            # technique's consent checkpoint and the reaction's own consent
            # come before the effect_choices question this test stages.
            source = str(request.get("reaction_source_id") or "")
            if "pending_technique_consent" in source:
                return ReactionDecision(checkpoint=request["checkpoint"], reactor_id=request["reactor_id"],
                                        reaction_source_id=source, selection="USE",
                                        option_ids=("answer",)), None
            if source.startswith("reaction:typed."):
                return ReactionDecision(checkpoint=request["checkpoint"], reactor_id=request["reactor_id"],
                                        reaction_source_id=source, selection="USE"), None
            if source.endswith("effect_choices"):
                label = caster_answer if request["reactor_id"] == ME else other
                return ReactionDecision(checkpoint=request["checkpoint"], reactor_id=request["reactor_id"],
                                        reaction_source_id=source, selection="USE",
                                        option_ids=(label,)), None
            return None, None

        engine.set_reaction_provider(provider)
        candidate = next(c for c in engine.legal_candidates()
                         if c.source_definition_id == action.source_definition_id
                         and c.target_ids == (REACTOR,))
        engine.execute_intent(_intent(candidate))
        return engine, caster, reactor

    _, caster, reactor = run("ULTIMATUM1-ABANDON", "Abandon the technique")
    assert caster.resources["resource:core.qi"] == 10  # the printed cost came back
    assert reactor.current_hp == reactor.maximum_hp  # the technique never landed
    assert _condition_held(caster, "condition:typed.flustered") is None

    _, caster, reactor = run("ULTIMATUM1-RESOLVE", "Resolve it, then be Flustered")
    assert caster.resources["resource:core.qi"] == 7  # paid, not refunded
    assert reactor.current_hp < reactor.maximum_hp  # the technique landed
    assert _condition_held(caster, "condition:typed.flustered") is not None  # then Flustered ...
    assert caster.current_hp < caster.maximum_hp  # ... and the onward damage

    # Discounted abandon: the technique lists 3 Qi, the live reduction takes 2 off, so
    # the caster paid 1 (4 -> 3) and abandoning returns that 1, not the listed 3 (-> 6).
    _, caster, reactor = run("ULTIMATUM1-ABANDON-DISCOUNTED", "Abandon the technique",
                             qi_start=4, discount=2)
    assert caster.resources["resource:core.qi"] == 4  # only what was paid came back
    assert reactor.current_hp == reactor.maximum_hp  # the technique never landed


def test_pending_technique_otherwise_denies_reactions_only_without_an_attack_roll():
    # PENDELSE1 (Smother the Breath shape, synthetic rows): a failed save gives the pending
    # technique Disadvantage on its triggering d20 Test; only when the technique never rolls
    # an attack does the "otherwise" row (no Reactions) land, when the technique finishes.
    # The technique carries no typed weapon: a weapon attack never opens the technique-start
    # reaction window (typed_executor.resolve_typed), so the pending row could never land.
    # Both fighters are compiled characters on the Gate4 engine, exactly as the test above
    # (test_the_creature_it_lands_on_chooses_to_abandon_or_resolve_then_suffer): the caster's
    # hand-added action sits on a compiled owner, the reactor's rows are replaced after
    # construction, explicit squares, the caster explicitly put on turn, and the provider
    # answers only this reaction. Gate2Engine has no set_reaction_provider (Gate4 only).
    from combat.gate2_runtime_models import ReactionDecision
    from combat.gate4_engine import Gate4ControllerEngine
    from tests.test_reaction_effects_r6 import REACTOR, SHEET

    def run(seed, technique_effects):
        caster_bundle = compile_character(sheet([], cl=10, dc=15), actor_id=ME)
        bundle = compile_character(SHEET, actor_id=REACTOR, typed_authority={"mechanics": {}})
        engine = Gate4ControllerEngine(ROOT, match_seed=seed, typed_bundles=(caster_bundle, bundle),
            roster_setup={"primary_actor_ids": [REACTOR, ME], "team_by_actor": {REACTOR: "team:a", ME: "team:b"},
                          "starting_positions": {REACTOR: {"x": 5, "y": 6}, ME: {"x": 9, "y": 6}}})
        caster = engine.state.actors[ME]
        reactor = engine.state.actors[REACTOR]
        caster.saving_throws["CON"] = -30  # the reaction's Constitution save always fails
        row = {"block": "generic", "feature_id": "TEST_PENDELSE", "name": "Test Smother",
               "kind": "technique_used", "costs": [], "range_ft": 60,
               "numbers": {"pb": 4, "cl": 10, "save_dc": 30},
               "effects": [{"type": "save", "ability": "con", "on_fail": [
                   {"type": "pending_technique_result", "attack_mode": "DISADVANTAGE",
                    "otherwise": [{"type": "condition", "applies_to": "target",
                                    "condition": "reaction_denied",
                                    "expires_on": "START_OF_TARGET_NEXT_TURN"}]}]}]}
        engine.typed_reaction_rows[REACTOR] = [row]
        action = ActionDefinition(source_definition_id="action:typed.pendelse", display_name="Pending Technique",
                                  owner_id=ME, economy=EconomyKind.ACTION, resolution_kind="TYPED",
                                  target_kind="HOSTILE_ENTITY", range_ft=500,
                                  parameters={"typed": {
                                      "effects": technique_effects,
                                      "numbers": {"pb": 4, "save_dc": 15, "cl": 10, "attack_bonus": 30},
                                      "weapon": None,
                                      "duration": {"kind": "instant"}, "riders": []}})
        engine.action_catalog[action.source_definition_id] = action
        caster.action_ids = (*caster.action_ids, action.source_definition_id)
        engine.state.current_slot_index = engine.state.initiative_order.index(ME)
        engine.state.current_actor_id = ME
        engine._system_start_turn()
        reactor.reaction_available = True

        def provider(request):
            # Spend the Reaction when asked: the pending-technique consent checkpoint
            # comes before the reaction's own save, and an unanswered ask declines it.
            source = str(request.get("reaction_source_id") or "")
            if "pending_technique_consent" in source:
                return ReactionDecision(checkpoint=request["checkpoint"], reactor_id=request["reactor_id"],
                                        reaction_source_id=source, selection="USE",
                                        option_ids=("answer",)), None
            if source.startswith("reaction:typed."):
                return ReactionDecision(checkpoint=request["checkpoint"], reactor_id=request["reactor_id"],
                                        reaction_source_id=source, selection="USE"), None
            return None, None

        engine.set_reaction_provider(provider)
        candidate = next(c for c in engine.legal_candidates()
                         if c.source_definition_id == action.source_definition_id
                         and c.target_ids == (reactor.entity_id,))
        # Scripted dice (tests.h1_support.script, as at test_attack_consumption_phase above):
        # every die is 15, so the Constitution save fails (15 - 30 < DC 30), the Disadvantage
        # attack rolls (15, 15) and hits at +30 without a natural-1 flake, and damage lands.
        from tests.h1_support import script
        script(engine, [15] * 100)
        engine.execute_intent(_intent(candidate))
        return engine, caster, reactor

    engine, caster, reactor = run("PENDELSE1-ATTACK", [{"type": "attack", "attack_kind": "saber", "count": 1,
                                                        "on_hit": [{"type": "damage", "weapon_damage": True}]}])
    assert any(e.event_type.startswith("ATTACK") for e in engine.events
               if e.source_definition_id == "action:typed.pendelse")  # the attack roll read the mode
    rolled = [e for e in engine.events if e.event_type == "ATTACK_ROLLED"
              and e.source_definition_id == "action:typed.pendelse"]
    assert rolled and rolled[-1].payload.get("mode") == "DISADVANTAGE"  # the pending mode shaped the roll
    assert [r.mode for r in engine.rolls
            if str(r.reason).startswith("ATTACK:action:typed.pendelse:")] == ["DISADVANTAGE"]
    assert reactor.current_hp < reactor.maximum_hp  # the technique landed
    assert _condition_held(caster, "condition:typed.reaction_denied") is None  # no "otherwise" row

    engine, caster, reactor = run("PENDELSE1-NOROLL", [{"type": "damage", "dice": {"count": 1, "sides": 6},
                                                        "damage_types": ["force"], "applies_to": "target"}])
    assert reactor.current_hp < reactor.maximum_hp  # the technique still resolved
    assert _condition_held(caster, "condition:typed.reaction_denied") is not None  # "otherwise" landed


def _types13(node):
    if isinstance(node, dict):
        yield node.get("type")
        for value in node.values():
            yield from _types13(value)
    elif isinstance(node, list):
        for value in node:
            yield from _types13(value)


def _lane13_mechanics():
    # The built authority ships on the public mirror; the individual lane
    # files do not (riders_lane9.json measured missing). Every mechanic
    # these sections read is in the built authority under the same id.
    return json.loads(
        (ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())["mechanics"]


def test_retyped_rider13_data_rows():
    lane9 = _lane13_mechanics()
    if lane9 is not None:
        jester = lane9["tianxia.talent.jester.heroic_buffs_masks_court_hermit_step#dongfang_shuo_s_court_hermit_step"]
        assert [row["type"] for row in jester["effects"]] == ["jester_passage_move", "hide"]
        premise = lane9["tianxia.talent.illusion.the_one_false_premise_beneath_heaven_supreme_narrative_illusion"]
        assert "illusion_two_responses" not in _types13(premise)
        choice = premise["effects"][0]["on_fail"][0]
        assert choice["type"] == "choose_effects" and choice["count"] == 2
        assert [o["label"] for o in choice["options"]] == ["False Opening", "Wrong Angle", "Lost Timing", "Wasted Step"]
        wasted = choice["options"][3]["effects"][0]
        assert wasted["type"] == "speed" and wasted["duration"] == "until_end_of_next_turn"

    selfally = _lane13_mechanics()
    if selfally is not None:
        bell = selfally["tianxia.subpath.body.iron_shirt.feature.bell_strike"]
        assert "path_results" not in _types13(bell)
        assert bell["effects"][0]["on_hit"][0]["type"] == "choose_effects"

    shi = _lane13_mechanics()
    if shi is not None:
        palm = shi["tianxia.tradition.spirit.last_inch_palm.feature.palm_across_emptiness"]
        assert "handspan_draw" not in _types13(palm)
        assert "handspan_protected_save" in _types13(palm)
        assert not any("protected by bodily" in r for r in palm["riders"])
        # ENGPUSH263: Grip-Severing Point's branches live in its Touch the Point modifier
        # (the builder's synthesized stub save carried none), with no unconditional
        # advantage/disadvantage rows and no Pressure Point mark on a failed save.
        grip = shi["tianxia.talent.pressure_points.grip_severing_point"]
        assert grip["modifier"]["targets"] == ["Touch the Point"]
        grip_save = grip["modifier"]["effects"][0]
        assert grip_save["type"] == "save" and grip_save["ability"] == "con"
        assert [row["type"] for row in grip_save["on_fail"]] == ["condition"]
        assert grip_save["on_fail"][0]["condition"] == "disarmed"
        assert [row["type"] for row in grip_save["on_success"]] == ["disadvantage"]
        assert grip_save["on_success"][0]["roll_target"]["kind"] == "attack"
        assert grip["effects"] == []
        assert any("two or more hands" in r for r in grip["riders"])
        built_grip = json.loads(MOVE_AUTHORITY.read_text())["mechanics"][
            "tianxia.talent.pressure_points.grip_severing_point"]
        built_save = built_grip["modifier"]["effects"][0]
        assert built_save["on_fail"] and built_save["on_success"]

    metal = _lane13_mechanics()
    if metal is not None:
        fan = metal["tianxia.talent.metal.iron_bone_internal_method_hundred_needles_fan"]
        assert "metal_fan" not in _types13(fan)
        assert fan["effects"][0]["type"] == "save" and fan["effects"][0]["ability"] == "dex"
        assert "metal_fan_scrap" in _types13(fan)
        assert not any("actual metal needles" in r for r in fan["riders"])

    spear56 = _lane13_mechanics()
    if spear56 is not None:
        one_line = spear56["tianxia.talent.spear.core_piercing_supremacy#one_line_cannot_be_crossed"]
        assert "attach_spear_weapon" not in _types13(one_line)
        assert one_line["weapon_delivery"] == {"kind": "melee", "family": "spear", "special_attack": False}

    second = _lane13_mechanics()
    if second is not None:
        assert "attach_spear_weapon" not in _types13(second["tianxia.talent.spear.charges_nets_spear_light#flowers_in_the_storm"])
        assert second["tianxia.talent.spear.charges_nets_spear_light#flowers_in_the_storm"]["weapon_delivery"] == {"kind": "melee", "family": "spear", "special_attack": False}
        assert "attach_spear_weapon" not in _types13(second["tianxia.talent.spear.core_piercing_supremacy#meteor_net_spear_art"])

    speech = _lane13_mechanics()
    if speech is not None:
        heartbeat = speech["tianxia.talent.pressure_points.the_point_between_heartbeats"]
        save = heartbeat["effects"][0]
        assert [r.get("type") for r in save["on_success"]] == ["reaction_denied", "speed", "disadvantage", "advantage"]
        assert any(r.get("type") == "pp_heartbeat_opening" and r.get("damage") is True for r in save["on_fail"])


def test_celestial_disc_sweep_rolls_one_modifier_and_asks_damage_type_in_play(monkeypatch):
    """OLDDATAODRC4F1 (Bible 62_shield.md:93): a failed Dex save takes 6d8 + ability
    modifier (the modifier counted once, not twice), a success takes half, and the
    owner is asked Bludgeoning-or-Force instead of the engine silently picking."""
    save_row = _lane13_mechanics()["tianxia.talent.shield.core_shield_mastery#celestial_disc_sweep"]["options"][0]["effects"][0]
    asked = []

    def owner_pick(ctx, effect, kinds, targets):
        asked.append(list(kinds))
        return "FORCE"

    monkeypatch.setattr(typed_executor, "owner_damage_type", owner_pick)

    def run(save_dc: int, seed: str):
        typed = {"source": "action:typed.test", "effects": [save_row],
                 "numbers": {"pb": 4, "cl": 12, "key_mod": 4, "save_dc": save_dc},
                 "duration": {"kind": "instant"}}
        engine, actor_id = _engine_with(typed, seed)
        candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
        target = engine.state.actors[candidate.target_ids[0]]
        target.maximum_hp = 500
        target.current_hp = 500
        bonus = 20 if save_dc < 10 else -5
        target.dexterity_score = 30 if save_dc < 10 else 1
        target.saving_throws = {**target.saving_throws, "DEX": bonus, "dex": bonus}
        before_hp = target.current_hp + target.temporary_hp
        before_pos = target.position
        engine.execute_intent(_intent(candidate))
        return engine, target, before_hp - (target.current_hp + target.temporary_hp), before_pos

    engine, target, dealt, before_pos = run(30, "SWEEP-FIX")
    rolled = [e for e in engine.events if e.source_definition_id == "action:typed.test" and e.event_type == "DAMAGE_ROLLED"]
    assert len(rolled) == 1 and rolled[0].payload["expression"].startswith("6d8")
    dice = rolled[0].payload["dice"]
    assert len(dice) == 6 and rolled[0].payload["total"] - sum(dice) == 4  # the modifier, once
    assert dealt > 0
    assert asked and all(kinds == ["BLUDGEONING", "FORCE"] for kinds in asked)
    committed = [e for e in engine.events if e.event_type == "DAMAGE_COMMITTED" and e.source_definition_id == "action:typed.test"]
    assert committed and committed[0].payload["damage_type"] == "FORCE"
    assert any(c.condition_id == "condition:typed.prone" for c in target.conditions.values()) or target.position != before_pos

    engine, target, dealt, _ = run(1, "SWEEP-FIX-HALF")
    rolled = [e for e in engine.events if e.source_definition_id == "action:typed.test" and e.event_type == "DAMAGE_ROLLED"]
    assert len(rolled) == 1 and abs(2 * dealt - rolled[0].payload["total"]) <= 1  # half on a success
    assert not any(c.condition_id == "condition:typed.prone" for c in target.conditions.values())


def test_heaven_rebuking_bash_push_and_damage_scale_at_cl17_in_play():
    """OLDDATAODRC4F1 (Bible 62_shield.md:98-99): below CL 17 the extra push is 15 feet
    and the extra damage 2d8; at CL 17+ they are 30 feet and 4d8."""
    mechanic = _lane13_mechanics()["tianxia.talent.shield.heaven_rebuking_bash_counter_cl_10_prereq_smashing_counter_projected_shield_face"]
    push_row = mechanic["modifier"]["options"][0]["effects"][0]
    damage_row = mechanic["modifier"]["options"][1]["effects"][0]
    for cl, feet in ((16, 15), (17, 30)):
        engine = _move_engine()
        pusher, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
        pusher.position = Position(x=5, y=5)
        target.position = Position(x=6, y=5)
        engine.state.actors[AN].position = Position(x=15, y=15)
        ctx = _move_context(engine, pusher, target)
        ctx.typed["numbers"] = {"cl": cl, "pb": 4, "key_mod": 4}
        typed_executor.run_effects(ctx, [push_row])
        assert (target.position.x, target.position.y) == (6 + feet // 5, 5), cl
    for cl, dice in ((16, "2d8"), (17, "4d8")):
        engine = _move_engine()
        pusher, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
        ctx = _on_event_context(engine, pusher, "test.bash.damage", [target])
        ctx.typed["numbers"] = {"cl": cl, "pb": 4, "key_mod": 4}
        typed_executor.block_damage(ctx, damage_row)
        rolled = [e for e in engine.events if e.event_type == "DAMAGE_ROLLED"]
        assert rolled and rolled[-1].payload["expression"].startswith(dice), cl


def test_cover_ally_ac_bonus_scales_at_cl11_in_play():
    """OLDDATAODRC4F1 (Bible 62_shield.md:31,46): Cover Ally grants the Active Defense
    AC increase, +3 from CL 11, at both amount readers (the triggering-reaction
    amount and the executor's ac_bonus block)."""
    row = _lane13_mechanics()["TAL_SHIELD_COVER_ALLY"]["effects"][0]
    engine, _, reactor = _reactor("COVER-ALLY", [])
    for cl, want in ((10, 2), (11, 3)):
        amount = typed_reactions._ac_amount(engine, reactor, {"feature_id": "test.cover", "numbers": {"cl": cl}}, row)
        assert amount == want, cl
    for cl, want in ((10, 2), (11, 3)):
        engine = _move_engine()
        giver, ally = engine.state.actors[MOVE_MOVER], engine.state.actors[AN]
        ctx = _move_context(engine, giver, ally)
        ctx.typed["numbers"] = {"cl": cl}
        before = engine._ac_modifier(ally)
        typed_executor.run_effects(ctx, [row])
        assert engine._ac_modifier(ally) - before == want, cl


def test_retyped_jester_end_scene_rows():
    # DUETRT-jester: Set the Scene ends after a Punchline (Bible
    # JESTER_BASE_SET_THE_SCENE: "one fulfilled Proposition allows one
    # Punchline; after you deliver a Punchline, Set the Scene ends"). The
    # retired jester_end_scene effect dropped every Foil mark its Jester had
    # placed; the rows now spend the Foil mark of each Proposition the talent
    # answers (its trigger reading's requires_mark) through general spend_mark.
    # Court-Hermit Step's Hide likewise reads as the general hide block, so no
    # reviewed row in either file still names jester_hide_after.
    lane9 = _lane13_mechanics()
    menus = _lane13_mechanics()
    for records in (lane9, menus):
        if records is None:  # withheld from the public mirror: skip only this file's checks
            continue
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
        "tianxia.talent.jester.reductio_ad_absurdum_painted_wall_no_shade_punchlines#reductio_ad_absurdum": ["Foil: Show Your Hand"],
        "tianxia.talent.jester.punchlines_prop_counters#thrown_slipper_rebuke": ["Foil: Ignore the Fool", "Foil: Show Your Hand"],
        "tianxia.talent.jester.punchlines_prop_counters#borrowed_gesture": ["Foil: Show Your Hand", "Foil: Ignore the Fool"],
        "tianxia.talent.jester.heroic_buffs_masks_court_hermit_step#honest_consequence": ["Foil: Ignore the Fool", "Foil: Show Your Hand"],
    }
    if lane9 is not None:
        for mechanic_id, marks in expected.items():
            assert foil_spends(lane9[mechanic_id]) == marks, mechanic_id
    expected_menus = {
        "tianxia.talent.jester.punchline_talents_reaction_on_fulfilled_proposition#excellent_idea": ["Foil: Show Your Hand"],
        "tianxia.talent.jester.punchline_talents_reaction_on_fulfilled_proposition#honored_guest": ["Foil: Come Closer"],
        "tianxia.talent.jester.punchline_talents_reaction_on_fulfilled_proposition#applaud_the_master": ["Foil: Ignore the Fool"],
        "tianxia.talent.jester.heroic_buffs_masks_court_hermit_step#the_audience_chooses_the_hero": ["Foil: Ignore the Fool"],
        "tianxia.talent.jester.punchlines_prop_counters#absurd_agreement": ["Foil: Show Your Hand"],
    }
    if menus is not None:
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
    # reduce its remaining movement by 5 feet" (rules text of tianxia.talent.chains.grappling_chain_chain_counter_lash#chain_counter).
    row = _printed_row("tianxia.talent.chains.grappling_chain_chain_counter_lash#chain_counter", type="choose_effects")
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
    row = _printed_row("tianxia.talent.alchemy.restorative_energy_treacherous_pills_uncommon_recipes#pill_of_restoration", type="remove_condition", condition="poisoned")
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


def _probe_qi_sensing_range(_mechanic_id):
    # Bible (01_cultivators_handbook/05_qi_cultivation.md:51-54, Analyze Qi): printed
    # "Range: 30 feet" (rules text of tianxia.path.qi_cultivation.feature.qi_sensing),
    # retyped from a rider to the range field the compiler reads (_reach_feet/_target_kind).
    # The passive 30-foot sense itself stays in combat/rules/senses.json (see
    # tests/test_auto_docket.py); the Analyze reveal stays a rider, so coverage stays
    # RIDERS_ONLY and no effect row is claimed.
    from combat.factory_compiler import _reach_feet, _target_kind

    mechanic = json.loads(CONDITION_AUTHORITY.read_text(encoding="utf-8"))["mechanics"][
        "tianxia.path.qi_cultivation.feature.qi_sensing"]
    assert mechanic.get("range") == {"kind": "feet", "feet": 30}
    assert "Range: 30 feet" not in (mechanic.get("riders") or [])
    assert _reach_feet(mechanic["range"]) == (30, None)
    assert _target_kind(mechanic) == ("ALLY_OR_SELF", 30)
    assert mechanic.get("coverage") == "RIDERS_ONLY"


def _probe_qi_armor_header_cost(_mechanic_id):
    # Bible (05_qi_cultivation.md:69-73, Qi Armor): Reaction on a ranged hit,
    # Cost 2 Qi (1 Qi from CL10), +5 AC until the start of your next turn. The
    # header cost is typed data (cost field + hit_ac block), not a rider
    # restatement; the CL10 drop stays in feature_blocks cost_from_cl.
    qi_armor = "tianxia.path.qi_cultivation.feature.qi_armor"
    record = json.loads(CONDITION_AUTHORITY.read_text(encoding="utf-8"))["mechanics"][qi_armor]
    assert record["typing_status"] == "reviewed_final"
    assert record["activation"]["economy"] == "reaction"
    assert {(part.get("resource"), part.get("amount"))
            for alternative in record.get("cost") or []
            for part in alternative if isinstance(part, dict)} == {("qi", 2)}
    assert "Cost: 2 Qi" not in record["riders"]
    assert "At CL10, Qi Armor costs 1 Qi." in record["riders"]
    bonus = _printed_row(qi_armor, type="ac_bonus")
    assert bonus["applies_to"] == "self" and bonus["flat"] == 5
    from combat.factory_compiler import RESOURCE_IDS
    from combat.typed_reactions import compile_blocks

    for cl, cost in ((5, 2), (10, 1)):
        blocks = compile_blocks([qi_armor], pb=3, key_mod=0, saves={}, resource_ids=RESOURCE_IDS, cl=cl)
        [row] = [row for row in blocks["reactions"] if row["feature_id"] == qi_armor]
        assert row["block"] == "hit_ac" and row["cost"] == cost and row["ac"] == 5 and row["ranged_only"] is True


RETYPED_RIDER_ROWS = (
    ("tianxia.path.qi_cultivation.feature.qi_sensing", _probe_qi_sensing_range),
    ("tianxia.path.qi_cultivation.feature.qi_armor", _probe_qi_armor_header_cost),
    ("tianxia.talent.chains.grappling_chain_chain_counter_lash#chain_counter", _probe_chain_counter),
    ("tianxia.talent.alchemy.restorative_energy_treacherous_pills_uncommon_recipes#pill_of_restoration", _probe_pill_of_restoration),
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
        {"type": "target_cover_ignored", "applies_to": "target", "by_aspect": "tianxia.aspect.stars",
         "duration": "until_start_of_your_next_turn"}]}],
        "numbers": {"pb": 2}, "duration": {"kind": "instant"}}

    def plant(engine, actor, target):
        _plant_condition(engine, target,
                         typed_executor.mark_condition_id("Stellar Mark", actor.entity_id), actor.entity_id)
    _, _, target = _run_typed(typed, "RETYPE-COVER-MARKED", plant=plant)
    held = _held(target, "condition:typed.target_cover_ignored")
    assert held and held[0].data.get("by_aspect") == "tianxia.aspect.stars"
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


def test_a_held_defense_row_is_a_reduction_row_on_its_bearer():
    """held_defense holds a flat reduction on the subject; typed_reactions reads it as a defense row."""
    from combat import roll_modifiers

    row = {"type": "held_defense", "amount": "pb", "once_per_round": True, "applies_to": "target"}
    engine, actor_id = _engine_with({**PALM, "effects": [row]}, "HELD-DEFENSE")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    bearer = next(actor for actor in engine.state.actors.values()
                  if any(held.condition_id == roll_modifiers.DEFENSE_RECORD for held in actor.conditions.values()))
    pb = int(getattr(engine.state.actors[actor_id], "proficiency_bonus", 0) or 2)
    assert roll_modifiers.held_defenses(engine, bearer, "FIRE") == [
        {"kind": "reduction", "amount": pb, "damage_types": ["FIRE"], "once_per_round": True,
         "feature_id": "action:typed.test"}]


def test_a_damage_reduction_row_holds_a_standing_reduction_on_its_user():
    """Form N7: a plain (non-reaction) damage_reduction row holds a reduction on its user through
    the held_defense condition; typed_reactions subtracts it in defend(), damage types scope it,
    several held reductions stack instead of replacing each other, and a once-per-round row
    (after or before Resistance) clocks out through defend()'s defense_round_used flag."""
    from combat import roll_modifiers

    def run(effects, seed):
        typed = {"effects": effects, "numbers": {"pb": 2}, "duration": {"kind": "instant"}}
        engine, actor_id = _engine_with(typed, seed)
        candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
        engine.execute_intent(_intent(candidate))
        actor = engine.state.actors[actor_id]
        foe = next(a for a in engine.state.actors.values() if a.entity_id != actor_id)
        return engine, actor, foe

    def defended(engine, actor, foe, kind, amount=10):
        found = typed_reactions._defenses(engine, actor, kind, "action:typed.test", foe.entity_id)
        base = max(0, amount - found["pre_reduction"])
        if found["resist"]:
            base //= 2
        if found["vulnerable"]:
            base *= 2
        return found, max(0, base - found["reduction"])

    row = {"type": "damage_reduction", "applies_to": "self", "duration": "until_end_of_your_next_turn",
           "flat": 1, "formula": "pb", "damage_types": ["fire"], "before_resistance": False,
           "once_per_round": True}
    engine, actor, foe = run([row], "DAMAGE-REDUCTION")
    held = _held(actor, roll_modifiers.DEFENSE_RECORD)
    assert len(held) == 1 and held[0].data["amount"] == 3 and held[0].data["damage_types"] == ["FIRE"]
    assert held[0].data["before_resistance"] is False and held[0].data["once_per_round"] is True
    assert held[0].data["label"] == "Incoming Fire damage reduced by 3"
    assert roll_modifiers.held_defenses(engine, actor, "FIRE") == [
        {"kind": "reduction", "amount": 3, "damage_types": ["FIRE"], "once_per_round": True,
         "feature_id": "action:typed.test"}]
    assert roll_modifiers.held_defenses(engine, actor, "COLD") == []
    found, expected = defended(engine, actor, foe, "fire")
    assert found["reduction_sources"].get("action:typed.test") == 3 and found["reduction"] >= 3
    assert "action:typed.test" in found["per_round"]
    assert typed_reactions.defend(engine, actor, 10, "fire", "action:typed.test", foe.entity_id) == expected
    # Once per round: defend() stamped the clock, so the standing reduction is spent this round.
    spent, _ = defended(engine, actor, foe, "fire")
    assert spent["reduction_sources"].get("action:typed.test") is None

    # Before Resistance, once per round: the row lands in the pre-resistance bucket for every
    # type, and defend() still stamps its clock when only that reduction applied.
    row = {**row, "flat": 4, "formula": "none", "damage_types": [], "before_resistance": True}
    engine, actor, foe = run([row], "DAMAGE-REDUCTION-BEFORE")
    assert roll_modifiers.held_defenses(engine, actor, "COLD") == [
        {"kind": "reduction_before_resistance", "amount": 4, "damage_types": ["COLD"],
         "once_per_round": True, "feature_id": "action:typed.test"}]
    found, expected = defended(engine, actor, foe, "cold")
    assert found["pre_reduction_sources"].get("action:typed.test") == 4 and found["pre_reduction"] >= 4
    assert "action:typed.test" in found["per_round"]
    assert typed_reactions.defend(engine, actor, 10, "cold", "action:typed.test", foe.entity_id) == expected
    spent, _ = defended(engine, actor, foe, "cold")
    assert spent["pre_reduction_sources"].get("action:typed.test") is None

    # Two standing reductions coexist: a Fire-only 3 and an all-types 2 both answer Fire damage
    # (neither replaces the other), and only the all-types one answers Cold.
    fire3 = {"type": "damage_reduction", "applies_to": "self", "duration": "until_end_of_your_next_turn",
             "flat": 3, "formula": "none", "damage_types": ["fire"], "before_resistance": False,
             "once_per_round": False}
    all2 = {**fire3, "flat": 2, "damage_types": []}
    engine, actor, foe = run([fire3, all2], "DAMAGE-REDUCTION-STACK")
    assert len(_held(actor, roll_modifiers.DEFENSE_RECORD)) == 2
    assert sorted(d["amount"] for d in roll_modifiers.held_defenses(engine, actor, "FIRE")) == [2, 3]
    assert [d["amount"] for d in roll_modifiers.held_defenses(engine, actor, "COLD")] == [2]
    found, _ = defended(engine, actor, foe, "fire")
    assert found["reduction_sources"].get("action:typed.test") == 5


def test_a_chosen_weapon_row_ties_its_roll_records_to_one_weapon(monkeypatch):
    """chosen_weapon holds its roll_modifier rows for one weapon, and such a record answers only that weapon."""
    from types import SimpleNamespace
    from combat import roll_modifiers

    monkeypatch.setattr("combat.weapon_delivery.available_weapons",
                        lambda engine, actor, *args, **kwargs: {"weapon:probe": SimpleNamespace(display_name="Probe", parameters={})})
    row = {"type": "chosen_weapon", "effects": [
        {"type": "roll_modifier", "roll": "attack", "amount": -2, "consume": "held", "applies_to": "target"}]}
    engine, actor_id = _engine_with({**PALM, "effects": [row]}, "CHOSEN-WEAPON")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    bearer = next(actor for actor in engine.state.actors.values()
                  if any(held.condition_id == roll_modifiers.ROLL_RECORD for held in actor.conditions.values()))
    assert bearer.entity_id != actor_id

    def asked(weapon):
        return [answer["amount"] for answer in roll_modifiers.roll_modifiers(engine, bearer, "attack", "action:other", weapon=weapon)]

    assert asked("weapon:probe") == [-2]
    assert asked("weapon:other") == [] and asked(None) == []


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


def test_force_impact_carries_the_pressure_anchor_origin_row_and_thirty_feet_from_it():
    # ENGPUSH57: printed Impact ("Choose yourself or one Pressure Anchor you
    # can perceive within 60 feet as the origin"--"within 30 feet of that
    # origin", no Total Cover from the origin) was typed as a dead
    # force_geometry row no engine code reads, so no remote origin was ever
    # offered and the 90-foot header let the attack reach 90 feet from the
    # caster. It now carries the same origin_choice row Shockwave uses
    # (mark Pressure Anchor, reach 60), and its range is the printed 30 feet,
    # measured from the active origin (combat/action_geometry).
    mechanics = _named_c_mechanics()
    record = mechanics["TAL_FORCE_IMPACT"]
    assert record["range"] == {"kind": "feet", "feet": 30}
    origins = [row for row in record["effects"] if row.get("type") == "origin_choice"]
    assert len(origins) == 1 and origins[0]["mark"] == "Pressure Anchor" and origins[0]["reach_ft"] == 60
    kinds = [row.get("type") for row in _named_c_walk(record)]
    assert "force_geometry" not in kinds and "force_incarnation_push" not in kinds
    bundle = compile_character(sheet(["TAL_FORCE_IMPACT"]), actor_id=ME)
    rows = [row for row in bundle["action_catalog"] if str(row.get("display_name") or "").startswith("Impact")]
    assert rows, [row.get("display_name") for row in bundle["action_catalog"]]
    compiled_kinds = [row.get("type") for row in _named_c_walk(rows[0]["parameters"]["typed"])]
    assert "origin_choice" in compiled_kinds


def test_a_centred_push_runs_away_from_the_active_origin_not_the_caster():
    # ENGPUSH57: a centred push with no area centre (a targeted attack) is
    # measured from the activation's effect origin, so a push printed as
    # "away from the origin" keeps that direction when the origin is a
    # remote Pressure Anchor instead of the caster's own square.
    import copy

    from combat import action_geometry

    save = {"type": "save", "ability": "str", "dc": "technique_save_dc",
            "on_fail": [{"type": "forced_movement", "applies_to": "target", "distance_ft": 5,
                         "direction": "away_center", "evidence": "push 5 feet directly away from the origin"}],
            "on_success": []}
    placed = []
    for seed, record in (("ENGPUSH57-PUSH-SELF", None),
                         ("ENGPUSH57-PUSH-ORIGIN", {"id": "anchor", "position": {"x": 5, "y": 0, "z": 0}})):
        engine = Gate2Engine(ROOT, match_seed=seed)
        actor = engine.state.actors[engine.state.current_actor_id]
        foe = next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)
        for other in engine.state.actors.values():
            if other.entity_id not in (actor.entity_id, foe.entity_id):
                other.position = Position(x=20, y=20, z=0)
        actor.position, foe.position = Position(x=0, y=0, z=0), Position(x=4, y=0, z=0)
        foe.saving_throws["STR"] = -20
        ctx = _on_event_context(engine, actor, "action:typed.hero.impact_probe", [foe])
        if record is None:
            typed_executor.block_save(ctx, copy.deepcopy(save))
        else:
            with action_geometry.activate(engine, actor, "action:typed.hero.impact_probe", record):
                typed_executor.block_save(ctx, copy.deepcopy(save))
        placed.append(foe.position.x)
    # From the caster the foe is pushed east; from the anchor at x=5 (east of
    # the foe) the same centred push runs west, away from that origin.
    assert placed == [5, 3]


def test_weapon_guard_rider_keeps_only_the_grip_and_proficient_weapon_clauses():
    # ENGPUSH57: printed "If this causes the attack to miss, you may shift 5
    # feet or change grip on your weapon" was carried whole as a rider beside
    # the typed movement row, so the table both granted the shift and told
    # the GM to resolve it by hand. The shift is that row (only_if_miss,
    # combat/typed_reactions); the rider keeps only change-grip and the
    # proficient-legal-weapon confirmation, which have no typed form.
    mechanics = _named_c_mechanics()
    record = mechanics["tianxia.talent.weapons.weapon_guard_reaction_when_hit_in_melee"]
    assert [row["flat"] for row in record["effects"] if row.get("type") == "ac_bonus"] == [2]
    movement = [row for row in record["effects"] if row.get("type") == "movement"]
    assert len(movement) == 1 and movement[0]["distance_ft"] == 5 and movement[0]["only_if_miss"] is True
    line = roll_clause("02_aspects_of_the_dao/81_weapons.md", "Weapon Guard")
    assert "change grip" in line and "shift 5 ft" in line
    assert "proficient legal weapon" in record["activation"]["trigger"]


# ---------------------------------------------------------------- DUETRT-ice retypes
# Bible (rules_text.json): Crystallize Path creates 2/3/4/5 five-foot Lattice Spaces by CL and a
# creature moving at least 10 feet across its lattice may gain a Fracture Mark; Ice Coffin and
# Thousand-Facet Prison restrain with a Strength repeat save at each turn end; Bitter Edge coats
# one weapon or strike for 1 minute, once on the wielder's turns dealing extra Cold or Piercing
# damage equal to Proficiency Bonus; World-Fang Icefall's area is difficult terrain for hostile
# creatures, and a hostile creature's first 10-foot move offers the free Shatter Space response.


def _duetrt_ice_zone_spec(mid, display_name):
    bundle = compile_character(sheet([mid]), actor_id=ME)
    rows = [row for row in bundle["action_catalog"] if row.get("display_name") == display_name]
    assert rows, [row.get("display_name") for row in bundle["action_catalog"]]
    return rows[0]["parameters"]["typed"].get("zone_spec") or {}, rows[0]


def test_duetrt_ice_crystallize_path_makes_cl_sized_lattice_zone_with_move_mark():
    mechanics = _named_c_mechanics()
    assert not _named_c_rows(mechanics, "ICE_BASE_CRYSTALLIZE_PATH", "lattice_spaces")
    spec, row = _duetrt_ice_zone_spec("ICE_BASE_CRYSTALLIZE_PATH", "Crystallize Path")
    assert spec.get("shape") == "cube" and spec.get("size_ft") == 5
    cl = int((row["parameters"]["typed"].get("numbers") or {}).get("cl") or 1)
    want = next(n for lo, hi, n in ((1, 4, 2), (5, 10, 3), (11, 16, 4), (17, 20, 5)) if lo <= cl <= hi)
    assert spec.get("blocks") == want
    through = spec.get("move_through") or {}
    assert through.get("min_ft") == 10 and through.get("who") == "hostile"
    assert [e.get("type") for e in through.get("effects") or []] == ["mark"]


def test_duetrt_ice_icefall_zone_is_difficult_for_hostile_creatures():
    mechanics = _named_c_mechanics()
    assert not _named_c_rows(mechanics, "tianxia.talent.ice.world_fang_icefall_palace_walls_frozen_trajectory", "icefall_lattice")
    spec, _row = _duetrt_ice_zone_spec("tianxia.talent.ice.world_fang_icefall_palace_walls_frozen_trajectory", "World-Fang Icefall")
    assert spec.get("difficult") == "hostile"
    through = spec.get("move_through") or {}
    assert (through.get("min_ft"), through.get("inclusive"), through.get("who")) == (10, True, "hostile")
    assert [row.get("type") for row in through.get("effects") or []] == ["state"]
    assert through["effects"][0]["name"] == "icefall_free_shatter"
    declared = [row for row in _named_c_rows(mechanics, "tianxia.talent.ice.world_fang_icefall_palace_walls_frozen_trajectory", "state") if row.get("declares_only")]
    assert declared and declared[0]["free_use"] == [
        {"of": ["Shatter Space"], "once": "round", "costless": True, "keep_economy": True}]


def test_engpush117_court_of_bearing_ground_zone_is_difficult_and_marks_on_ten_foot_move():
    # Court of Bearing Ground (rules_text): hostile creatures treat the nonmagical
    # ground in the 30-foot emanation as difficult terrain, and a hostile creature
    # that willingly moves at least 10 feet while touching the area gains a Burden Mark.
    spec, _row = _duetrt_ice_zone_spec(
        "tianxia.talent.earth.earth_domain_court_of_bearing_ground_earth_domain", "Earth Domain: Court of Bearing Ground")
    assert spec.get("difficult") == "hostile"
    through = spec.get("move_through") or {}
    assert (through.get("min_ft"), through.get("inclusive"), through.get("who")) == (10, True, "hostile")
    assert [row.get("type") for row in through.get("effects") or []] == ["mark"]
    assert through["effects"][0]["mark"] == "Burden Mark"


def test_duetrt_ice_coffins_restrained_with_repeat_strength_save():
    mechanics = _named_c_mechanics()
    for mid in ("tianxia.talent.ice.shatter_bloom_ice_coffin", "tianxia.talent.ice.thousand_facet_prison_crystal_weather_script_diamond_rime_body"):
        assert not _named_c_rows(mechanics, mid, "ice_coffin"), mid
        restrained = [r for r in _named_c_rows(mechanics, mid, "condition") if r.get("condition") == "restrained"]
        assert len(restrained) == 1 and restrained[0]["repeat_save"] == {"ability": "STR", "when": "end"}, mid
    engine = duel([])
    ctx, _me, foe = _named_c_ctx(engine, {"kind": "instant", "amount": None, "concentration": False})
    save = mechanics["tianxia.talent.ice.shatter_bloom_ice_coffin"]["effects"][0]
    typed_executor.run_effects(ctx, save["on_fail"][:1])
    held = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.restrained"]
    assert held and (held[0].data or {}).get("repeat_save", {}).get("ability") == "STR"


def test_duetrt_ice_bitter_edge_coats_one_weapon_for_once_per_turn_extra_damage(monkeypatch):
    mechanics = _named_c_mechanics()
    mid = "tianxia.talent.ice.bitter_edge_bonus_action_touch_1_min_1_cp"
    assert not _named_c_rows(mechanics, mid, "ice_bitter_edge")
    mech = mechanics[mid]
    assert mech.get("modifier") is None
    coat = mech["effects"][0]
    assert coat["type"] == "chosen_weapon"
    extra = coat["effects"][0]
    assert extra["type"] == "extra_damage" and extra["deferred"] is True
    assert extra["formula"] == "pb" and extra["damage_types"] == ["cold", "piercing"]
    assert extra["on_hit_bonus"]["trigger"] == "hit" and extra["on_hit_bonus"]["limit"] == "once_per_turn"
    mark_gate = extra["effects"][0]
    assert mark_gate["type"] == "if_target_state" and mark_gate["in_my_zone"] is True
    assert [(row.get("type"), row.get("mark")) for row in _named_c_walk(mark_gate["effects"]) if row.get("type")] == [("mark", "Fracture Mark")]
    monkeypatch.setattr("combat.weapon_delivery.available_weapons",
                        lambda engine, actor, *args, **kwargs: {"weapon:probe": SimpleNamespace(display_name="Probe", parameters={})})
    typed = {"effects": mech["effects"], "numbers": {"pb": 2, "cl": 5, "save_dc": 14}, "duration": mech["duration"]}
    engine, actor_id = _engine_with(typed, "DUETRT-ICE-BITTER")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    engine.execute_intent(_intent(candidate))
    bearer = engine.state.actors[candidate.target_ids[0]] if candidate.target_ids else engine.state.actors[actor_id]
    records = [m for m in bearer.modifiers.values() if m.target_field == "typed_on_hit"]
    assert records and "weapon:probe" in records[0].value


def test_extra_damage_runs_the_nested_rows_of_the_same_hit():
    """An extra_damage on-hit bonus carries the further consequence of that same hit (Bitter Edge's Fracture
    Mark on a target standing in the user's Lattice): the nested rows run in the bonus context, once per hit."""
    from combat.gate2_runtime_models import ZoneState

    evidence = "Probe bonus"
    typed = {
        "effects": [{
            "type": "extra_damage", "applies_to": "target", "flat": 1, "damage_types": ["cold"], "deferred": True,
            "on_hit_bonus": {"trigger": "hit", "limit": None, "bound": False, "named": False,
                             "clause": "", "attach_to_attack": True},
            "effects": [{"type": "if_target_state", "in_my_zone": True, "effects": [
                {"type": "mark", "mark": "Fracture Mark", "applies_to": "target",
                 "duration": {"kind": "until_removed"}}]}],
            "evidence": evidence}],
        "numbers": {"pb": 2, "cl": 5}, "duration": {"kind": "minutes", "amount": 1}}
    for inside in (True, False):
        engine, actor_id = _engine_with(typed, f"ICE1-BONUS-{inside}")
        me = engine.state.actors[actor_id]
        foe = next(actor for actor in engine.state.actors.values() if actor.entity_id != actor_id)
        if inside:
            engine.state.zones["zone:test:ice1"] = ZoneState(
                zone_id="zone:test:ice1", source_definition_id="action:typed.test", owner_id=actor_id,
                center=foe.position, radius_cells=2, affected_cells=engine.grid.cells_in_radius(foe.position, 2),
                concentration_link=False, created_round=engine.state.round_number,
                trigger_profile={"shape": "sphere", "size_ft": 10})
        engine._add_modifier(me, "action:typed.test", "typed_on_hit", "ADD", f"|{evidence}", "SELF", expires_on=None)
        action = engine.action_catalog["action:typed.test"]
        ctx = typed_executor.Context(engine, me, action, None, typed, [foe], foe, {})
        typed_executor._on_hit_bonuses(ctx, foe, {"attack_kind": "weapon"}, "COLD")
        assert typed_executor.bears_mark(foe, actor_id, "Fracture Mark") is inside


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
    row = _life_end_row("tianxia.talent.life.purification_mastery_resuscitation#mind_cooling_pulse")
    assert row["conditions"] == ["charmed", "frightened", "stunned", "unconscious"]
    assert row["choose_instance"] is True
    engine, ctx, me, foe = _life_ctx()
    _life_plant(engine, foe, me, ("charmed", "frightened"))
    typed_executor.run_effects(ctx, [row])
    held = {c.condition_id for c in foe.conditions.values()}
    # "remove one effect causing one of the following conditions": exactly one of the two ends.
    assert len({"condition:typed.charmed", "condition:typed.frightened"} & held) == 1


def test_retyped_life_meridian_unbinding_ends_petrified_and_reaction_lock():
    row = _life_end_row("tianxia.talent.life.purification_mastery_resuscitation#meridian_unbinding")
    assert row["conditions"] == ["petrified", "reaction_denied"] and row["categories"] == ["speed"]
    for name in ("petrified", "reaction_denied"):
        engine, ctx, me, foe = _life_ctx()
        _life_plant(engine, foe, me, (name,))
        typed_executor.run_effects(ctx, [row])
        assert not _held(foe, f"condition:typed.{name}")


def test_retyped_life_deep_root_ends_all_base_conditions_only():
    row = _life_end_row("tianxia.talent.life.deep_root_restoration_golden_marrow_meridian_repair#deep_root_restoration")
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


# ENGPUSH369: Silence-Breaking Note (rules_text.json,
# tianxia.talent.music.choruses_echoes_counter_harmonies#silence_breaking_note): "Choose one Silence effect,
# sound-suppressing technique, spiritual muting effect, or hostile
# rhythm-canceling effect within range. Make a Music Check against the opposing
# effect's Cultivation Save DC. ... If no opposing DC exists, use DC 15. At
# CL 15+, add your Proficiency Bonus twice to this check." The general
# end_effect row ends one hostile Silenced, Deafened or Speech-Knot effect on a
# successful Music Check (choose_instance is the printed "choose one"); Speech
# Damaged stays, per the row's rider.
def test_retyped_silence_breaking_note_ends_one_speech_or_hearing_effect():
    row = _printed_row("tianxia.talent.music.choruses_echoes_counter_harmonies#silence_breaking_note", type="end_effect")
    assert row["conditions"] == ["silenced", "deafened", "speech_knot"]
    assert row["choose_instance"] is True and row["on_success"] == "end"
    assert row["check"] == {"name": "Music Check", "default_dc": 15, "double_pb_from_cl": 15}
    for name in ("silenced", "deafened", "speech_knot"):
        engine, ctx, me, foe = _life_ctx()
        # Force the Music Check: _named_c_ctx gives pb 4 / cl 10 / no key_mod, so d20+4 vs DC 15
        # would pass or fail on the duel seed; key_mod 20 makes even a rolled 1 succeed (review ENGPUSH369R 1).
        ctx.typed["numbers"]["key_mod"] = 20
        _life_plant(engine, foe, me, (name, "speech_damaged"))
        typed_executor.run_effects(ctx, [row])
        assert not _held(foe, f"condition:typed.{name}")
        assert _held(foe, "condition:typed.speech_damaged")
    # "Choose one": two listed effects on the creature, exactly one ends.
    engine, ctx, me, foe = _life_ctx()
    ctx.typed["numbers"]["key_mod"] = 20  # forced Music Check success, as above
    _life_plant(engine, foe, me, ("silenced", "deafened"))
    typed_executor.run_effects(ctx, [row])
    held = {c.condition_id for c in foe.conditions.values()}
    assert len({"condition:typed.silenced", "condition:typed.deafened"} & held) == 1


# ---------------------------------------------------------------- RETYPE11: Spirit Awakening subpath rows as build choices
# Bible (06_spirit_awakening.md, "CL 3 — Spirit Awakening Tradition"): "Choose one Spirit Awakening
# Tradition (Subpath) you have access to. Gain features at CL 3, 6, 10, 14, and 18." The printed
# classification table, one-progression rule and no-automatic-Aspect rule ride with that build choice:
# creation offers it through build_subpath_choice_menu and table level-up requires exactly one legal
# Subpath per offered Path (combat/table_levelup.py prepare), each Tradition record carrying its own
# access category and its CL 3/6/10/14/18 feature progression. Both mechanic ids for this text are
# therefore reviewed as passive build choices with no fight effect and no fight rider.


def test_retype11_spirit_subpath_rows_are_reviewed_build_choices_with_no_fight_rider():
    mechanics = _named_c_mechanics()
    for mechanic_id in (
        "tianxia.path.spirit_awakening.feature.spirit_awakening_subpath",
        "tianxia.path.spirit_awakening.feature.subpath_feature",
    ):
        row = mechanics[mechanic_id]
        assert row["typing_status"] == "reviewed_final", mechanic_id
        assert row["coverage"] == "FULL", mechanic_id
        assert row["effects"] == [] and row["riders"] == [], mechanic_id
        assert row["activation"]["economy"] == "passive", mechanic_id


def test_retype11_spirit_traditions_carry_the_printed_cl3_choice_and_feature_levels():
    from combat.table_levelup import source

    records = source().subpath_catalog("tianxia.path.spirit_awakening")["records"]
    assert records, "Spirit Awakening has no Tradition records to choose from at CL3"
    for record in records:
        assert record["minimum_cl"] == 3, record["canonical_id"]
        assert {row["granted_at_cl"] for row in record["feature_progression"]} == {3, 6, 10, 14, 18}, record["canonical_id"]
        assert record["access"]["canonical_category"], record["canonical_id"]


# ---------------------------------------------------------------- RETYPE176: Unspoken Intention Made Visible
# Bible (03_spirit_awakening_traditions.md, "CL6 — Unspoken Intention Made Visible"): Reaction,
# 2 Resonance, when a hostile creature bearing your Resonance Mark begins its turn within 60
# feet; Wisdom save; successful save learns the intended category and imposes one ordinary
# Spiritual Pressure effect until the start of its next turn; failed save chooses an Intent and
# Contradiction punishes an incompatible act. RETYPE176 types the save and the successful-save
# Spiritual Pressure (the Domain Pressure menu shape); the Intent choice and Contradiction stay
# GM riders because no declared-Intent form exists on main.


def test_retype176_unspoken_intention_success_branch_is_typed_save_with_spiritual_pressure():
    mechanic_id = "tianxia.tradition.spirit.plain_truth_fist.feature.unspoken_intention_made_visible"
    mechanics = _named_c_mechanics()
    row = mechanics[mechanic_id]
    assert row["typing_status"] == "reviewed_final", mechanic_id
    assert row["coverage"] == "CORE_WITH_RIDERS", mechanic_id
    assert row["activation"]["economy"] == "reaction", mechanic_id
    assert row["activation"]["trigger_events"] == [
        {"kind": "creature_turn_start", "range_ft": 60, "requires_mark": "Resonance Mark"}], mechanic_id
    assert row["cost"] == [[{"resource": "resonance", "amount": 2, "amount_formula": None}]], mechanic_id
    assert _named_c_rows(mechanics, mechanic_id, "spirit_tradition") == [], mechanic_id
    saves = _named_c_rows(mechanics, mechanic_id, "save")
    assert len(saves) == 1 and saves[0]["ability"] == "wis" and saves[0]["dc"] == "technique_save_dc", mechanic_id
    assert saves[0]["on_fail"] == [], mechanic_id
    menus = _named_c_rows(mechanics, mechanic_id, "menu")
    assert len(menus) == 1 and menus[0]["id"] == "spiritual_pressure", mechanic_id
    assert menus[0]["options"] == ["Heavy Soul", "Stilled Intent", "Shaken Purpose", "Repelled Heart"], mechanic_id
    for kind in ("speed", "reaction_denied", "disadvantage", "held_at_distance"):
        options = _named_c_rows(mechanics, mechanic_id, kind)
        assert len(options) == 1 and options[0]["menu"] == "spiritual_pressure" and options[0]["option"], (mechanic_id, kind)
    rules_text = json.loads((ROOT / "authority" / "typed_mechanics" / "rules_text.json")
                            .read_text(encoding="utf-8"))
    printed = rules_text[mechanic_id]
    assert printed.startswith("### CL6")
    if "Spiritual Pressure" in printed:  # readable (private) copy
        assert "Contradiction" in printed and "3d8" in printed and "Psychic" in printed, mechanic_id


# ---------------------------------------------------------------- SDMERGE37 folds
# Former small files folded into this keeper (census MERGE-INTO, RATCHET1: no new test
# file): one probe row per former test, by id, bodies and assertions preserved from
# test_auto32_dark, test_beast_echo_generation (live inert test only; its dead
# confirmed_scope_hit helper had no caller) and test_b3f2_regressions. Former
# parametrize cases loop over tmp_path subfolders inside the probe (the pulse-of-fear
# precedent above). test_auto2_fire_r1, test_auto2_yin and test_auto32_second_pass are
# restored whole (SDMERGE37F1): their folded rows were red on main because the behaviours
# they assert lived in STRIPALL add-ons now under reference/ (fire_aspect, yin_marks,
# dark_riders), so those tests stay as accepted debt in their own files.
# test_auto60_guardian (stripped guardian_chassis behaviours) and test_barrage_hits
# (Gate4 harness) are kept, not folded: see the SDMERGE37 report.
def _probe_sd37_night_flight(tmp_path):
    from combat.flight import profile
    from combat.typed_executor import active
    from combat.gate5_service import CombatService
    from tests.worker2_support import ROOT as W2_ROOT, OWNER, fixture, candidate, act

    TALENT = 'TAL_DARK_ONE_WITH_THE_NIGHT'
    base = tmp_path
    for owned in (True, False):
        tmp_path = base / f"owned-{owned}"
        combat, table, mid = fixture(tmp_path, [TALENT] if owned else [], seed='AUTO32', owner_speed=45)
        if owned:
            cast = candidate(combat, mid, 'One With The Night')
            assert act(table, mid, cast.candidate_id)['status'] == 'COMMITTED'
        loaded = CombatService(W2_ROOT, tmp_path)._load_session(mid)
        actor = loaded.engine.state.actors[OWNER]
        assert loaded.engine._effective_speed(actor) == 45
        assert profile(loaded.engine, actor).speed_ft == (30 if owned else 0)
        assert profile(loaded.engine, actor).hover == owned
        if owned:
            state = active(loaded.engine, actor, 'one_with_the_night')
            assert state.expires_on == 'CONCENTRATION_END'
            assert actor.concentration.source_definition_id == state.source_definition_id
            start = actor.position
            move = next(c for c in loaded.engine.legal_candidates() if c.destination and c.destination.z == 1
                        and (c.destination.x, c.destination.y) == (start.x, start.y))
            assert act(table, mid, move.candidate_id)['status'] == 'COMMITTED'
            loaded = CombatService(W2_ROOT, tmp_path)._load_session(mid)
            actor = loaded.engine.state.actors[OWNER]
            assert actor.position.z == 1
            assert profile(loaded.engine, actor).hover
        assert loaded.mechanical.replay()['status'] == 'PASS'


def _probe_sd37_beast_echo_inert(tmp_path):
    from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, reload, sealed_native_attack

    FEATURE = "foundation.beast_echo_marrow_v0_2A"
    GENERATE = FEATURE + ".generate_pack_echo"

    def setup(root, *, label="Humanoid", nearby=False, owned=True):
        mids = [GENERATE] if owned else []
        document = sheet(mids)
        if owned:
            document["foundation"] = {"foundation_id": "beast_echo_marrow_v0_2A",
                "stage": "Awakened", "resource": {"name": "Pack Echo",
                    "resource_id": "foundation.resource.beast_echo_marrow_v0_2A", "current": 0, "maximum": 1}}
        bundle = compile_character(document, actor_id=OWNER)
        foe = sheet([])
        foe["identity"]["creature_types"] = [label]
        foe["ability_scores_and_statistics"]["hit_points"]["maximum"] = 600
        foe["ability_scores_and_statistics"]["armor_class"]["base_value"] = 1

        def prepare(bundles):
            sealed_native_attack(bundles[0], "Control hit", attack_bonus=100, attacks=3,
                                 count=1, sides=2, modifier=0)

        return fixture(root, [], owner_bundle=bundle, foe_sheet=foe,
            bundle_transform=prepare, seed="REDOBEAST1-GENERATE", ask=False,
            positions={OWNER: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6},
                       ALLY: {"x": 4, "y": 7} if nearby else {"x": 18, "y": 12}})

    def gains(engine):
        return [e for e in engine.events if e.event_type == "RESOURCE_GAINED"
                and e.source_definition_id == "passive:" + GENERATE]

    def hit(combat, table, mid, name="Control hit"):
        settle(table, mid, candidate(combat, mid, name, target=FOE).candidate_id)

    rows = [
        ("Humanoid", False, True), ("Demon", False, True),
        ("Beast-aspected", False, False), ("Humanoid", True, True),
        # Printed trigger lists beast-aspected/predator/monstrosity/spirit/demon beast, not plain Beast.
        ("Beast", False, True),
    ]
    for index, (label, nearby, owned) in enumerate(rows):
        root = tmp_path / f"case{index}-{label}-{nearby}-{owned}"
        combat, table, mid = setup(root, label=label, nearby=nearby, owned=owned)
        hit(combat, table, mid)
        assert not gains(reload(root, mid))


def _probe_sd37_replace_save(tmp_path):
    import copy
    from combat.factory_compiler import _attach, _replacement_summary

    for wrapper in ('delivery_once', 'conditional_delivery'):
        damage = {'type': 'damage', 'flat': 7, 'damage_types': ['force']}
        mark = {'type': 'mark', 'mark': 'Test mark'}
        save = {'type': 'save', 'ability': 'con', 'on_fail': [mark], 'on_success': []}
        base = [{'type': 'attack', 'on_hit': [damage, {'type': wrapper, 'effects': [save]}]}]
        before = copy.deepcopy(base)
        changed = _attach(base, [copy.deepcopy(mark)], 'replace_save')
        assert base == before
        assert changed[0]['on_hit'] == [damage, {'type': wrapper, 'effects': [mark]}]
        summary = _replacement_summary(base, changed, 'replace_save')
        assert summary['reliable'] == [mark] and save in summary['removed']


def _probe_sd37_forge_zone_payload(tmp_path):
    import copy
    from combat.forged import payload

    save = {'type': 'save', 'ability': 'con', 'on_fail': [{'type': 'damage', 'flat': 7}],
            'on_success': [{'type': 'half_damage'}]}
    source = {'effects': [{'type': 'zone', 'triggers': [
        {'event': 'entry', 'effects': [save]}, {'event': 'turn_start', 'effects': [save]}]}]}
    before = copy.deepcopy(source)
    assert payload(source) == {'effects': save['on_fail'], 'ability': 'CON', 'half': True, 'own': []}
    assert source == before
    source['effects'][0]['triggers'][1]['effects'] = [{'type': 'condition', 'condition': 'prone'}]
    assert payload(source)['effects'] == []  # Distinct effects need an explicit choice.


SDMERGE37_ROWS = (
    ("night_flight_commit_reload", _probe_sd37_night_flight),
    ("beast_echo_nonqualifying_inert", _probe_sd37_beast_echo_inert),
    ("replace_save_preserves_damage", _probe_sd37_replace_save),
    ("forge_repeated_zone_payload", _probe_sd37_forge_zone_payload),
)


@pytest.mark.parametrize("field,probe", SDMERGE37_ROWS, ids=[field for field, _ in SDMERGE37_ROWS])
def test_sdmerge37_row(field, probe, tmp_path):
    probe(tmp_path)


# ---------------------------------------------------------------- SDMERGE42 folded probes
# One probe per donor file folded into this table (test cut, COVMAP: one table per
# typed field, never per ability). Each probe keeps its donor assertions at the
# donor's level (compile_character, a real table fight, or formula_value over the
# generated authority). Signature probe(tmp_path, monkeypatch), as ROLL_MODIFIER_ROWS.
# tests/test_fixed_damage_roll.py stays its own file (SDMERGE42F1): its table-fight
# probe (tests.test_unarmed_strike_options.fight + hunt12 hit_dice) is green standalone
# on main but red inside this module (host rt-own on 3adc758991, BRANCH-ONLY), so the
# fold was dropped rather than weakened.
def _probe_sdmerge42_beastmastery_training(tmp_path, monkeypatch):
    # Folded from tests/test_beastmastery_training_1.py: learning the Beastmastery
    # aspect grants proficiency in Wisdom (Animal Handling) without stacking on
    # proficiency or downgrading Trainer expertise. The donor's unused
    # Gate4/service harness asserted nothing and is not carried over.
    import copy

    from combat import table_advance
    from combat.factory_compiler import TYPED_AUTHORITY, compile_character
    from tests.auto_support import SHEET

    actor_id = "actor:factory.docket"
    aspect = "tianxia.aspect.beastmastery"
    trainer = "tianxia.talent.beastmastery.trainer"
    skill = "Animal Handling"
    mechanics = json.loads(TYPED_AUTHORITY.read_bytes())["mechanics"]

    def bm_sheet(talents=(), skills=()):
        value = copy.deepcopy({**SHEET, "aspects_and_talents": {
            "aspect_record_ids": [], "learned_talent_record_ids": list(talents)}})
        value["identity"]["cultivation_level"] = 17
        stats = value["ability_scores_and_statistics"]
        stats["primary_resource"]["maximum"] = 50
        stats["skills"] = copy.deepcopy(list(skills))
        return value

    def learned(value):
        return table_advance.apply(value, {"aspects": [{"id": aspect}]}, mechanics)

    plain = bm_sheet([], [{"skill": skill, "bonus": 3, "proficiency_multiplier": 0}])
    bundle = compile_character(plain, actor_id=actor_id)
    assert bundle["skills"][skill] == 3 and bundle["skill_proficiency"][skill] == 0
    # No row is invented for a character who never learned the Aspect.
    empty = compile_character(bm_sheet([]), actor_id=actor_id)
    assert skill not in (empty.get("skills") or {})

    already = learned(bm_sheet([], [{"skill": skill, "bonus": 5, "proficiency_multiplier": 1}]))
    bundle = compile_character(already, actor_id=actor_id)
    assert bundle["skills"][skill] == 5 and bundle["skill_proficiency"][skill] == 1
    # Trainer's printed Expertise is rank 2 and must survive.
    expert = learned(bm_sheet([trainer], [{"skill": skill, "bonus": 3, "proficiency_multiplier": 0}]))
    ranked = compile_character(expert, actor_id=actor_id)
    assert ranked["skills"][skill] == 11 and ranked["skill_proficiency"][skill] == 2


def _probe_sdmerge42_damage_priority(tmp_path, monkeypatch):
    # Folded from tests/test_damage_priority_regression.py: a paid damage response
    # declared during attack priority resolves and the earlier guard still fires.
    from tests.cw2_service_support import add_action, seal
    from tests.worker2_support import OWNER, FOE, candidate, fixture, reload, settle, turn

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


def _probe_sdmerge42_fencing(tmp_path, monkeypatch):
    # Folded from tests/test_fencing.py: the Piercing Needle kit compiles with
    # Feint and Exploit actions, no free "+ Feint" on every attack, a Disarm
    # attack, and no Chest Strike left in the skipped passives.
    from tests.auto_support import SHEET
    from tests.test_carry import KIT

    fencing_sheet = {**SHEET, "equipment": [{"starting_kit": KIT}],
                     "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.the_piercing_needle"],
                                             "learned_talent_record_ids": ["TAL_FENCING_FEINT", "tianxia.talent.the_piercing_needle.exploit_talents_apply_1_exploit_per_fatal_thrust#chest_strike"]}}
    bundle = compile_character(fencing_sheet, actor_id="actor:factory.needle")
    names = [row["display_name"] for row in bundle["action_catalog"]]
    assert "Feint" in names and "Exploit: Chest Strike" in names
    assert not [name for name in names if name.endswith("+ Feint")]
    assert any(name.endswith("attack: Disarm") for name in names)  # Disarming Technique on a melee weapon
    assert "Chest Strike" not in bundle["diagnostics"]["skipped"]["passive"]


def _probe_sdmerge42_formula_multiplier_rows(tmp_path, monkeypatch):
    # Folded from tests/test_formula_multiplier_rows.py: each printed multiplied
    # amount is stated in the one formula formula_value resolves, with no ad-hoc
    # amount flags. The pinned-Bible cross-check runs only when the Bible ships.
    from combat.factory_compiler import TYPED_AUTHORITY
    from combat.typed_amounts import formula_value, text_formula

    rows = [
        ("foundation.heaven_tyrant_body_v0_2D.tyrant_blood_surge",
         "04_methods_and_foundations/02_foundations_rules_and_catalog.md", "**Tyrant Blood Surge:**", "2*pb+key"),
        ("foundation.golden_mandate_seal_v0_2B.golden_seal_bearing",
         "04_methods_and_foundations/02_foundations_rules_and_catalog.md", "**Golden Seal Bearing:**", "pb+key"),
        ("foundation.heaven_tyrant_body_v0_2D.perfected_heaven_tyrant_blood_declaration",
         "04_methods_and_foundations/02_foundations_rules_and_catalog.md", "**Perfected: Heaven Tyrant Blood Declaration:**", "cl+key"),
        ("tianxia.talent.daemonic_cultivation.heaven_spiting_recovery_hunger",
         "02_aspects_of_the_dao/14_daemonic_cultivation.md", "### Heaven-Spiting Recovery", "2*pb"),
    ]
    ad_hoc_flags = {"pb_multiplier", "perfected", "double_formula"}
    temp_hp_re = re.compile(r"temporary Hit Points equal to\s+(.+?)\.(?:\s|$)", re.I)
    gain_temp_hp_re = re.compile(r"gain\s+(.+?)\s+Temp HP\b", re.I)
    mechanics = json.loads(Path(TYPED_AUTHORITY).read_text(encoding="utf-8"))["mechanics"]

    def pb_of(cl):
        return 2 + max(0, cl - 1) // 4

    def effects_of(node):
        for row in node or []:
            if isinstance(row, dict):
                yield row
                for field in ("effects", "on_hit", "on_miss", "on_fail", "on_success"):
                    yield from effects_of(row.get(field))

    def amount_effect(mechanic_id):
        assert mechanic_id in mechanics, f"{mechanic_id} is not in the generated typed authority"
        for effect in effects_of(mechanics[mechanic_id].get("effects")):
            if effect.get("type") in {"temp_hp", "foundation_combat_state"} and effect.get("formula") not in (None, "none"):
                return effect
        raise AssertionError(f"{mechanic_id} states no amount formula")

    def bible_amount(relative_path, marker, numbers):
        lines = (BIBLE / relative_path).read_text(encoding="utf-8").splitlines()
        start = next(index for index, row in enumerate(lines) if marker in row)
        for row in lines[start:start + 8]:
            match = temp_hp_re.search(row) or gain_temp_hp_re.search(row)
            if match:
                phrase = match.group(1).replace("*", "").replace("`", "")
                value, _rest = text_formula(re.sub(r"\btimes\b", "×", phrase), numbers)
                assert value is not None, f"the Bible phrase {phrase!r} states no amount"
                return value
        raise AssertionError(f"no printed amount near {marker!r}")

    for mechanic_id, bible_path, marker, printed in rows:
        amount = amount_effect(mechanic_id)
        for effect in effects_of(mechanics[mechanic_id].get("effects")):
            assert not (ad_hoc_flags & set(effect)), effect
        for cl in (5, 17):
            numbers = {"cl": cl, "pb": pb_of(cl), "key_mod": 4}
            applied, _notice = formula_value(amount["formula"], numbers)
            expected, _notice = formula_value(printed, numbers)
            assert applied == expected
            if (BIBLE / "PIN.txt").is_file() and (BIBLE / bible_path).is_file():
                assert applied == bible_amount(bible_path, marker, numbers)


SDMERGE42_ROWS = (
    ("beastmastery_training_proficiency", _probe_sdmerge42_beastmastery_training),
    ("damage_priority_paid_response", _probe_sdmerge42_damage_priority),
    ("fencing_kit_compiles", _probe_sdmerge42_fencing),
    ("formula_multiplier_rows", _probe_sdmerge42_formula_multiplier_rows),
)


@pytest.mark.parametrize("case,probe", SDMERGE42_ROWS, ids=[case for case, _ in SDMERGE42_ROWS])
def test_sdmerge42_folded_row(case, probe, tmp_path, monkeypatch):
    probe(tmp_path, monkeypatch)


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
        document['aspects_and_talents']['cultivation_insight_record_ids'] = ['insight.body-as-center']
    return compile_character(document, actor_id=OWNER, reaction_plan={'ask': True})


def _probe_body_as_center_without_insight(tmp_path):
    # A fighter without the Body as Center Insight gets no centered variants.
    bundle = _owner_bundle_sd36(['tianxia.talent.gravity.crushing_field_gravity_well_weight_of_the_mountain_field_arts', 'tianxia.talent.gravity.crushing_field_gravity_well_weight_of_the_mountain_field_arts',
                                 'TAL_GRAVITY_FLIGHT_SUPPRESSION',
                                 'tianxia.talent.gravity.field_arts#gravitic_pull'], insight=False)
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


def test_rolling_ashfall_moves_an_ashfall_area_on_the_table(tmp_path):
    """Rolling Ashfall's move_typed_area row runs through the table and re-publishes the moved area.

    Regression for EXTFOLD-kindsF1: gate2_engine.move_typed_area still imported the deleted
    tabik_dark module (folded into effect_kinds by EXTFOLD-kinds), so choosing the destination
    raised ImportError and the area never moved. No test reached move_typed_area, which is how
    it slipped through.
    """
    from combat.gate5_service import CombatService
    from tests.menu_identity import candidate_by_source
    from tests.placement_support import square_candidate
    from tests.r1i_service_support import fixture, OWNER, FOE, SECOND
    from tests.h1_support import ROOT

    combat, table, match_id, _send, commit = fixture(
        tmp_path, ["ASH_BASE_ASHFALL", "tianxia.talent.ash.rolling_ashfall_ashfall_augment"], owner_cl=20,
        positions={OWNER: {"x": 2, "y": 6}, FOE: {"x": 4, "y": 4}, SECOND: {"x": 17, "y": 12}},
        seed="EXTFOLD-KINDS-ROLLING-ASHFALL",
    )
    commit(square_candidate(table, match_id, "Ashfall", (4, 6)))
    engine = combat._load_session(match_id).engine
    (zone,) = [z for z in engine.state.zones.values() if z.owner_id == OWNER and z.active]
    laid_at = (zone.center.x, zone.center.y)

    def publications():
        return sum(1 for e in engine.events if e.event_type == "ZONE_CREATED"
                   and (e.payload.get("zone") or {}).get("zone_id") == zone.zone_id)

    assert publications() == 1
    commit(candidate_by_source(combat, match_id, "tianxia.talent.ash.rolling_ashfall_ashfall_augment"))
    engine = combat._load_session(match_id).engine
    zone = engine.state.zones[zone.zone_id]
    moved = (zone.center.x, zone.center.y)
    assert moved != laid_at, "Rolling Ashfall must move the Ashfall area to the chosen square"
    assert publications() == 2, "moving the area must re-publish it so a saved fight replays the same area"

    fresh = CombatService(ROOT, tmp_path)._load_session(match_id)
    assert fresh.verify()["status"] == "PASS"
    assert fresh.mechanical.replay()["status"] == "PASS"
    (saved,) = [z for z in fresh.engine.state.zones.values() if z.zone_id == zone.zone_id]
    assert (saved.center.x, saved.center.y) == moved


# ---------------------------------------------------------------- target selector rows (TARGETSEL1)
# The one selector (combat/target_selection.py) on real engine actors: printed filters and counts as data.


def _selector_ctx(engine, actor, targets=(), target=None, pb=3):
    action = next(iter(engine.action_catalog.values()))
    return typed_executor.Context(engine, actor, action, None, {"numbers": {"pb": pb}}, list(targets), target, {})


def test_selector_who_ally_offers_no_enemy():
    from combat.target_selection import select_targets

    engine = duel([], ally_mids=[])
    me, ally, foe = engine.state.actors[ME], engine.state.actors[ALLY], engine.state.actors[FOE]
    picked = select_targets(_selector_ctx(engine, me), {"who": "ally"}, [foe, ally, me])
    assert [other.entity_id for other in picked] == [ALLY, ME]


def test_selector_requires_mark_offers_only_creatures_the_user_marked():
    from combat.target_selection import select_targets

    engine = duel([], ally_mids=[])
    me, ally, foe = engine.state.actors[ME], engine.state.actors[ALLY], engine.state.actors[FOE]
    engine._apply_condition(ally, typed_executor.mark_condition_id("Resonance Mark", ME), "test:mark", ME, expires_on="UNTIL_REMOVED")
    picked = select_targets(_selector_ctx(engine, me), {"requires_mark": "Resonance Mark"}, [foe, ally])
    assert [other.entity_id for other in picked] == [ALLY]


def test_selector_requires_condition_matches_the_condition_id_only():
    from combat.target_selection import select_targets

    engine = duel([], ally_mids=[])
    me, ally, foe = engine.state.actors[ME], engine.state.actors[ALLY], engine.state.actors[FOE]
    engine._apply_condition(ally, "condition:typed.grappled", "test:grapple", ME, expires_on="UNTIL_REMOVED")
    picked = select_targets(_selector_ctx(engine, me), {"requires_condition": "grappled"}, [foe, ally])
    assert [other.entity_id for other in picked] == [ALLY]
    assert select_targets(_selector_ctx(engine, me), {"requires_condition": "Grappled Creature"}, [foe, ally]) == []


def test_selector_within_ft_with_no_anchor_offers_nothing():
    # With no aimed creature there is no distance to measure, so "within N feet of it" must offer nothing.
    from combat.target_selection import select_targets

    engine = duel([], ally_mids=[])
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    assert select_targets(_selector_ctx(engine, me), {"within_ft": 10}, [foe]) == []


def test_selector_count_pb_and_double_pb_cap_the_pick():
    from combat.target_selection import select_targets

    engine = duel([], ally_mids=[])
    me, ally, foe = engine.state.actors[ME], engine.state.actors[ALLY], engine.state.actors[FOE]
    assert select_targets(_selector_ctx(engine, me, pb=2), {"count": "pb"}, [foe, ally, me]) == [foe, ally]
    assert select_targets(_selector_ctx(engine, me, pb=2), {"count": "double_pb"}, [foe, ally, me]) == [foe, ally, me]


def test_selector_count_number_caps_the_pick():
    from combat.target_selection import select_targets

    engine = duel([], ally_mids=[])
    me, ally, foe = engine.state.actors[ME], engine.state.actors[ALLY], engine.state.actors[FOE]
    assert select_targets(_selector_ctx(engine, me), {"who": "any", "count": 2}, [foe, ally, me]) == [foe, ally]


def test_selector_paid_count_spends_the_printed_cost_for_each_extra_taken():
    # Hundred-Line Weaving: a base target free, +1 CP per extra (the real Qi pool, not a literal "cp" key).
    from combat.target_selection import select_targets, spend_extras

    engine = duel([], ally_mids=[])
    me, ally, foe = engine.state.actors[ME], engine.state.actors[ALLY], engine.state.actors[FOE]
    me.resources["resource:core.qi"] = 1
    spec = {"count": {"paid": {"resource": "resource:core.qi", "per_extra": 1, "maximum": 2, "base": 1}}}
    ctx = _selector_ctx(engine, me)
    picked = select_targets(ctx, spec, [foe, ally, me])
    assert [other.entity_id for other in picked] == [FOE, ALLY]
    assert spend_extras(ctx, spec, len(picked)) == 1
    assert me.resources["resource:core.qi"] == 0


def test_selector_paid_count_spends_nothing_when_no_extra_is_taken():
    from combat.target_selection import select_targets, spend_extras

    engine = duel([], ally_mids=[])
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    me.resources["resource:core.qi"] = 3
    spec = {"count": {"paid": {"resource": "resource:core.qi", "per_extra": 1, "maximum": 3, "base": 1}}}
    ctx = _selector_ctx(engine, me)
    picked = select_targets(ctx, spec, [foe])
    assert spend_extras(ctx, spec, len(picked)) == 0
    assert me.resources["resource:core.qi"] == 3


def test_selector_with_no_selector_keys_offers_exactly_the_list():
    from combat.target_selection import has_spec, select_targets

    engine = duel([], ally_mids=[])
    me, ally, foe = engine.state.actors[ME], engine.state.actors[ALLY], engine.state.actors[FOE]
    candidates = [foe, ally]
    assert not has_spec({})
    assert not has_spec({"effects": [], "applies_to": "target"})
    assert select_targets(_selector_ctx(engine, me), {}, candidates) == candidates


_MP_ME = "actor:factory.moveperm"


def _mp_mechanic(mechanic_id):
    return json.loads(CONDITION_AUTHORITY.read_text(encoding="utf-8"))["mechanics"][mechanic_id]


def _mp_bundle(pair, *, cl=10):
    from tests.test_zones import SHEET

    talent, aspect = pair
    sheet = {**SHEET, "identity": {**SHEET["identity"], "cultivation_level": cl}, "equipment": [],
             "aspects_and_talents": {"aspect_record_ids": [aspect], "learned_talent_record_ids": [talent]}}
    return compile_character(sheet, actor_id=_MP_ME)


def _mp_engine(bundle):
    from combat.gate4_engine import Gate4ControllerEngine

    engine = Gate4ControllerEngine(ROOT, match_seed="MOVEPERM", typed_bundles=(bundle,),
                                   roster_setup={"primary_actor_ids": [_MP_ME, AN], "team_by_actor": {_MP_ME: "team:a", AN: "team:b"},
                                                 "starting_positions": {_MP_ME: {"x": 3, "y": 6}, AN: {"x": 9, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(_MP_ME)
    engine.state.current_actor_id = _MP_ME
    engine._system_start_turn()
    return engine


def _probe_deep_root_stance(mechanic_id, monkeypatch):
    from combat import typed_reactions

    engine = _mp_engine(_mp_bundle((mechanic_id, "tianxia.aspect.earth"), cl=10))
    me = engine.state.actors[_MP_ME]
    (candidate,) = [c for c in engine.legal_candidates() if c.display_name == "Deep Root Stance"]
    engine.execute_intent(ActionIntent(intent_id="i", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=_MP_ME, target_ids=candidate.target_ids))
    assert typed_reactions.on_forced_movement(engine, me, None, 15) == 10
    engine._expire_for_checkpoint("START_OF_TURN", _MP_ME)
    assert typed_reactions.on_forced_movement(engine, me, None, 15) == 15


def _probe_bundle_forced_movement(mechanic_id, monkeypatch):
    from combat import source_compilation

    engine = Gate2Engine(ROOT, match_seed="MOVEPERM-BUNDLE")
    actor = engine.state.actors[engine.state.current_actor_id]
    engine.typed_passive_rows[actor.entity_id] = [
        {"feature_id": mechanic_id, "block": "passive_trait", "kind": "forced_movement_reduction", "distance_ft": 10}]
    assert source_compilation.forced_distance(engine, actor, None, 15) == 10


def _probe_plain_creature_moves_as_today(mechanic_id, monkeypatch):
    from combat import flight, motion, source_compilation

    engine = Gate2Engine(ROOT, match_seed="MOVEPERM-PLAIN")
    actor = engine.state.actors[engine.state.current_actor_id]
    assert source_compilation.forced_distance(engine, actor, None, 15) is None
    assert motion.ignores_difficult(engine, actor) is False
    assert flight.profile(engine, actor).speed_ft == actor.fly_speed_ft


def _probe_mobile_barrage(mechanic_id, monkeypatch):
    from types import SimpleNamespace

    from combat import granted_movement

    rows = _mp_mechanic(mechanic_id)["modifier"]["effects"]
    row = next(r for r in rows if r.get("type") == "move_without_provoking")
    assert (row["distance_ft"], row["exempt_from"], row["optional"]) == (15, "creatures_hit", True)
    assert granted_movement.has_step(SimpleNamespace(typed={"effects": [row]})) is True

    engine = _mp_engine(_mp_bundle(("tianxia.talent.earth.deep_root_stance_body_bonus_action", "tianxia.aspect.earth")))
    me, foe = engine.state.actors[_MP_ME], engine.state.actors[AN]
    foe.position = Position(x=4, y=6)
    foe.reaction_available = True
    intent = ActionIntent(intent_id="i", decision_id="d", candidate_id="c", state_version=engine.state.state_version,
                          actor_id=_MP_ME, target_ids=(AN,))
    moves = granted_movement.candidates(engine, me, row["distance_ft"], intent, "test:mobile_barrage")
    short = granted_movement.candidates(engine, me, row["distance_ft"] - 5, intent, "test:mobile_barrage")
    assert any(m.movement_cost_ft == row["distance_ft"] for m in moves.values())
    assert not any(m.movement_cost_ft == row["distance_ft"] for m in short.values())
    leaving = (me.position, Position(x=2, y=6))
    assert AN in engine.opportunity_eligible(me, *leaving)
    assert AN not in engine.opportunity_eligible(me, *leaving, ignore_oa_from=(AN,))

    from combat import needle

    asked = {}

    def _decline(*args, **kwargs):
        asked.update(kwargs)
        return []

    monkeypatch.setattr(needle, "ask_movement", _decline)
    step_ctx = SimpleNamespace(
        engine=engine, actor=me, intent=intent, source="test:mobile_barrage",
        action=SimpleNamespace(display_name="Mobile Barrage"),
        target=foe, targets=[foe], damage_cache={granted_movement.HIT_KEY: [AN]},
        rider=lambda _text: None)
    granted_movement.move_without_provoking(step_ctx, row)
    assert asked["target_id"] == AN
    assert foe.display_name in asked["prompt"]


def _probe_mountain_felling_axe_body(mechanic_id, monkeypatch):
    from types import SimpleNamespace

    from combat import attack_reach as reach_bonus

    rows = _mp_mechanic(mechanic_id)["effects"]
    reach = next(r for r in rows if r.get("type") == "path_passive" and r.get("kind") == "reach_bonus")
    assert (reach["feet"], reach["state"], reach["attacks"]) == (10, "mountain_felling_axe_body", {"group": "axe"})
    actor = SimpleNamespace(entity_id=_MP_ME, conditions={"held": SimpleNamespace(condition_id="condition:typed.state.mountain_felling_axe_body")})
    assert reach_bonus.applies(None, actor, {"state": "mountain_felling_axe_body"}) is True

    base = ActionDefinition(source_definition_id="test:axe", display_name="Test axe", owner_id=_MP_ME,
                            economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="ANY_CREATURE",
                            range_ft=5, parameters={"typed": {"effects": [{"type": "attack", "attack_kind": "melee"}]}})
    rule = {**reach, "base": base.source_definition_id, "menu_variant": False}
    variant = base.model_copy(update={"source_definition_id": "test:axe.reach", "range_ft": 15,
                                      "parameters": {**base.parameters, reach_bonus.MARK: rule}})
    engine = SimpleNamespace(action_catalog={base.source_definition_id: base, variant.source_definition_id: variant},
                             state=SimpleNamespace(current_actor_id=_MP_ME, state_version=0, event_sequence=0))
    assert reach_bonus.current_reach(engine, actor, variant) == 15
    actor.conditions.clear()
    assert reach_bonus.current_reach(engine, actor, variant) == 5


def _probe_thread_net_flight(mechanic_id, monkeypatch):
    from combat import flight

    engine = Gate2Engine(ROOT, match_seed="MOVEPERM-FLY")
    actor = engine.state.actors[engine.state.current_actor_id]
    actor.fly_speed_ft = 30
    assert flight.profile(engine, actor).speed_ft == 30
    engine._apply_condition(actor, mechanic_id, "test:net", actor.entity_id,
                            expires_on="START_OF_SOURCE_NEXT_TURN", data={"fly_speed_reduction_ft": 20})
    assert flight.profile(engine, actor).speed_ft == 10


MOVEPERM1_ROWS = (
    ("tianxia.talent.earth.deep_root_stance_body_bonus_action", _probe_deep_root_stance),
    ("test:bundle", _probe_bundle_forced_movement),
    ("test:plain", _probe_plain_creature_moves_as_today),
    ("tianxia.talent.barrage.blowback_barrage_mobile_barrage_blitz", _probe_mobile_barrage),
    ("tianxia.talent.axes.mountain_felling_axe_body_sovereign_incarnation", _probe_mountain_felling_axe_body),
    ("condition:typed.thread_net_flight", _probe_thread_net_flight),
)


@pytest.mark.parametrize("mechanic_id,probe", MOVEPERM1_ROWS, ids=[m for m, _ in MOVEPERM1_ROWS])
def test_moveperm1_row(mechanic_id, probe, monkeypatch):
    probe(mechanic_id, monkeypatch)


# ---------------------------------------------------------------- SDMERGE44 folded probes
# Folded from test_foundation_hp_tier.py, test_hunt15_sight.py,
# test_hunt15_soul_gaze_geometry.py and test_hunt26_exploit.py
# (SDMERGE44 test cut). Probe bodies keep the source assertions; unused
# source helpers are dropped. Every probe takes (tmp_path, monkeypatch,
# request) plus its row parameters.
# SDMERGE44F2 restored test_hunt12_sword.py as a standalone file: its
# four folded rows were red on the tip (BRANCH-ONLY) though the identical
# assertions are green standalone on main, so the fold was not equivalent.
# SDMERGE44F1 restored test_greater_invisibility_targets.py,
# test_h212_mantle_fix1.py, test_hunt10_spend.py, test_hunt13_hymn.py and
# test_hunt18_neutral_target.py as standalone files: their folded rows were
# red on the tip (BRANCH-ONLY) from state carried by this shared module, so
# the table form cannot express them equivalently here.

from functools import partial as _sd44_partial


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


def _sd44_probe_sight_unseen(tmp_path, monkeypatch, request, ai):
    # The legacy=True variant recreated a pre-sight sealed row and pinned
    # _legacy_sight's runtime prose recovery; OD8c deletes that recovery
    # (old saves start fresh), so only the fresh compiled row is checked here.
    from combat import senses
    from tests.hunt15_support import LEFT, RIGHT, act, action_sender, fight, reload, turn

    response = "TAL_FLOWING_RIVER_FLOWING_RESPONSE"
    combat, table, mid = fight(tmp_path, [response], effects=[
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
    assert row.get("requires_sight") is True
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
            f"sight unseen attacker ai={ai}",
            _sd44_partial(_sd44_probe_sight_unseen, ai=ai),
        )
        for ai in (False, True)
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


def test_retype95_objects_materials_rows_carry_their_data():
    # RETYPE95 (objects_materials): the shield option rides the general
    # break_guard row; Starbolt's object sentence is carried by its attack's
    # object_target. Rows are found by id and shape, never by quoted prose.
    shield = _printed_row("tianxia.talent.axes.shield_wall_splitter_gate_splitting_blow_split#shield_wall_splitter", type="break_guard")
    assert shield["shield"] is True and shield["axe"] is True and not shield.get("next")
    splitter = _rr7_mechanic("tianxia.talent.axes.shield_wall_splitter_gate_splitting_blow_split#shield_wall_splitter")
    break_options = [o for o in splitter["modifier"]["options"]
                     if any(e.get("type") == "break_guard" for e in o.get("effects") or [])]
    assert len(break_options) == 1 and shield in break_options[0]["effects"]

    starbolt = _rr7_mechanic("STARS_BASE_STARBOLT")
    attack = _printed_row("STARS_BASE_STARBOLT", type="attack")
    assert attack["object_target"] == "any"
    riders = starbolt.get("riders") or []
    assert len(riders) == 1 and "object" not in riders[0].casefold() and "Aligned" in riders[0]


def test_retype26_heaven_splitting_gale_matches_the_printed_bible():
    # RETYPE26: tianxia.talent.air.heaven_splitting_gale_cutting_storm retyped to the printed Bible
    # (01_air.md Heaven-Splitting Gale: Fail takes 14d10 Slashing, is hurled
    # 40 feet perpendicular, knocked Prone, and cannot take Reactions until
    # the start of your next turn; Success takes half damage and is pushed
    # 15 feet; Temporary Barriers and structures take double damage). The
    # stale row dealt 8d8, pushed 30/10 feet, never knocked Prone, and left
    # the object clause to the GM. No earlier test pinned these values
    # (test_area_shapes and test_zonehover list the talent only).
    gale = json.loads(
        (ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8")
    )["mechanics"]["tianxia.talent.air.heaven_splitting_gale_cutting_storm"]
    save = gale["effects"][0]
    assert save["type"] == "save" and save["ability"] == "dex"
    fail = {row["type"]: row for row in save["on_fail"]}
    assert (fail["damage"]["dice"]["count"], fail["damage"]["dice"]["sides"]) == (14, 10)
    assert fail["damage"]["damage_types"] == ["slashing"]
    assert fail["forced_movement"]["distance_ft"] == 40
    assert fail["forced_movement"]["direction"] == "perpendicular"
    assert fail["condition"]["condition"] == "prone"
    assert fail["reaction_denied"]["duration"] == "until_start_of_next_turn"
    success = {row["type"]: row for row in save["on_success"]}
    assert "half_damage" in success
    assert success["forced_movement"]["distance_ft"] == 15
    block = typed_reactions.rules()["features"]["tianxia.talent.air.heaven_splitting_gale_cutting_storm"]
    assert block["block"] == "object_damage" and block["on"] == "technique"
    assert block["double"] is True
    assert block["double_for"] == ["structure", "temporary_barrier"]
    assert "needs_any" not in block
    # RETYPE26F1: riders print verbatim to the player in the fight log, so the
    # Gale rider must stay plain player words with no internal tags or paths,
    # and must not claim Temporary Barriers generically take double damage
    # (a magical Barrier zone keeps its own defenses).
    assert gale["riders"] == ["A magical Barrier keeps its own defenses instead."]


# ---------------------------------------------------------------- RETYPE7: Qi subpath acquisition slots
# proficiency_acquisition pattern: both printed slots ("At CL3, choose one Qi
# Cultivation Subpath ... You gain its features at CL3, CL6, CL10, CL14, and
# CL18", Bible 01_cultivators_handbook/05_qi_cultivation.md:65-67 and the
# shared path-index text) are character construction, not combat effects. The
# creation sheet asks the one choice (build_subpath_choice_menu), the
# progression index grants the features at compile time
# (combat/subpath_acquisition.py acquired_features), and materialization
# refuses a second current subpath for one path
# (CG1_MULTIPLE_SUBPATHS_FOR_ONE_PATH). Rows are read from the built
# authority, so a dropped or mistyped retype fails here, and the granted CLs
# are read from the path index so a changed progression fails here too.
RETYPE7_ROWS = (
    ("tianxia.path.qi_cultivation.feature.qi_cultivation_subpath", (3,)),
    ("tianxia.path.qi_cultivation.feature.subpath_feature", (6, 10, 14, 18)),
)


@pytest.mark.parametrize("mechanic_id,granted_cls", RETYPE7_ROWS,
                         ids=[row[0].rsplit(".", 1)[-1] for row in RETYPE7_ROWS])
def test_retype7_qi_subpath_rows_are_build_data_in_the_generated_authority(mechanic_id, granted_cls):
    mechanics = json.loads((ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json")
                           .read_text(encoding="utf-8"))["mechanics"]
    mechanic = mechanics[mechanic_id]
    assert mechanic["coverage"] == "FULL", mechanic_id
    assert mechanic["typing_status"] == "reviewed_final", mechanic_id
    assert mechanic["effects"] == [] and mechanic["riders"] == [], mechanic_id
    assert not mechanic.get("options"), mechanic_id
    notes = "\n".join(mechanic.get("notes") or [])
    assert "build_subpath_choice_menu" in notes, mechanic_id
    assert "acquired_features" in notes, mechanic_id
    assert "CG1_MULTIPLE_SUBPATHS_FOR_ONE_PATH" in notes, mechanic_id
    index = json.loads((ROOT / "non_aspect_authority" / "authority" / "qi_cultivation.path_index.p2a.json")
                       .read_text(encoding="utf-8"))
    feature = next(row for row in index["features"] if row["canonical_id"] == mechanic_id)
    assert tuple(feature["granted_at_cl"]) == granted_cls, mechanic_id


def test_crushing_collision_daze_save_and_move_or_action_restriction():
    # Bible 12_brute.md:86: the shoved foe saves (Constitution) or is Dazed
    # (no Reactions, only Move or Action) until your next turn. The save row is
    # the built authority's own Crushing Collision Daze option, executed here;
    # the restriction is then read through the real legality gates on the foe.
    from combat.action_legality import dazed_move_blocked, dazed_one_action
    from tests.h1_support import mechanics

    option = next(row for row in mechanics()["tianxia.talent.brute.crushing_collision_mighty_hurl_battlefield_bowling_rooted_stance"]["modifier"]["options"]
                  if row["label"] == "Shoved foe saves (Constitution) or is Dazed")
    save_row, = option["effects"]
    assert save_row["type"] == "save" and save_row["ability"] == "con"

    def run(con):
        engine = Gate2Engine(ROOT, match_seed="CRUSHING-DAZE")
        actor = engine.state.actors[engine.state.current_actor_id]
        foe = next(r for r in engine.state.actors.values() if r.active and r.entity_id != actor.entity_id)
        foe.saving_throws["CON"] = con
        ctx = _on_event_context(engine, actor, "action:typed.test.crushing", [foe])
        ctx.typed = {**ctx.typed, "source": "action:typed.test.crushing",
                     "numbers": {"save_dc": 15, "pb": 2, "key_mod": 0, "cl": 5}}
        typed_executor.block_save(ctx, save_row)
        return engine, foe

    engine_pass, foe_pass = run(30)
    assert not _holds(engine_pass, foe_pass.entity_id, "condition:typed.brute_dazed")
    engine, foe = run(-30)
    assert _holds(engine, foe.entity_id, "condition:typed.brute_dazed")

    move = SimpleNamespace(kind=SimpleNamespace(value="MOVE"))
    take_action = SimpleNamespace(economy=SimpleNamespace(value="ACTION"))
    bonus = SimpleNamespace(economy=SimpleNamespace(value="BONUS_ACTION"))
    # Fresh turn, unspent movement: the Action is the one allowed choice;
    # a Bonus Action is never allowed under this Daze.
    assert dazed_one_action(engine, foe, None, take_action) is None
    assert dazed_one_action(engine, foe, None, bonus) is False
    # After moving, the Action is spent with the Move.
    foe.movement_remaining_ft = 0
    assert dazed_one_action(engine, foe, None, take_action) is False
    # After taking the Action, moving is denied -- unless Dash/Disengage granted it.
    foe.movement_remaining_ft = engine._effective_speed(foe)
    foe.action_available = False
    assert dazed_move_blocked(engine, foe, move, None) is False
    foe.turn_flags["dash_used"] = True
    assert dazed_move_blocked(engine, foe, move, None) is None


# ---------------------------------------------------------------- ENGPUSH120: Extra Beastmastery Package
# branch_labels + proficiency_acquisition pattern: the printed talent
# ("Gain the Beastmastery Package (Rider or Tamer) you do not yet possess",
# Bible 02_aspects_of_the_dao/07_beastmastery.md:61) and its rules_text
# expansion ("Choose one Beastmastery Package you do not possess. Gain that
# Package.") name a package carried on the finished sheet, not a combat
# effect. The two packages are the Beastmastery base-ability records
# BEASTMASTERY_BASE_RIDER_PACKAGE and BEASTMASTERY_BASE_TAMER_PACKAGE: they
# travel as automatic aspect components, the fight compiler adds
# automatic_aspect_component_record_ids to the owned records, and
# combat/summons.py reads the Rider package from owned ids. The row is read
# from the built authority (with the printed wording read from rules_text),
# so a dropped or mistyped retype fails here.
def test_engpush120_extra_beastmastery_package_is_build_data_in_the_generated_authority():
    mechanics = json.loads((ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json")
                           .read_text(encoding="utf-8"))["mechanics"]
    mechanic = mechanics["TAL_BEASTMASTERY_EXTRA_BEASTMASTERY_PACKAGE"]
    assert mechanic["coverage"] == "FULL"
    assert mechanic["typing_status"] == "reviewed_final"
    assert mechanic["effects"] == [] and mechanic["riders"] == []
    assert not mechanic.get("options")
    # Carrier records are asserted from data, not from the row's notes
    # prose: both packages must exist as Beastmastery base abilities (the
    # kind table_advance.base_abilities grants automatically when the
    # aspect is learned). The notes text itself is documentation for the
    # batch, not behaviour, so it is not pinned here.
    for package_id in ("BEASTMASTERY_BASE_RIDER_PACKAGE", "BEASTMASTERY_BASE_TAMER_PACKAGE"):
        package = mechanics[package_id]
        assert package["kind"] == "base_ability", package_id
        assert package["aspect_id"] == "tianxia.aspect.beastmastery", package_id
    rules_text = json.loads((ROOT / "authority" / "typed_mechanics" / "rules_text.json")
                            .read_text(encoding="utf-8"))
    printed = rules_text["TAL_BEASTMASTERY_EXTRA_BEASTMASTERY_PACKAGE"]
    # Public-safe printed-wording pin: the public mirror scrambles long
    # rules prose, so quoting the whole entry as one literal kept this
    # file local (prose assertion requires private original). Heading,
    # line shape and the Bible line pin the wording on either copy; the
    # exact body sentences pin only where readable (the pattern the
    # Retribution rider case in this file uses).
    assert printed.startswith("### General Mortal Talents")
    assert len(printed.splitlines()) == 2
    if "do not yet possess" in printed:  # readable (private) copy
        assert ("- **Extra Beastmastery Package:** Gain the Beastmastery Package "
                "(**Rider** or **Tamer**) you do not yet possess.") in printed
    line = roll_clause("02_aspects_of_the_dao/07_beastmastery.md", "Extra Beastmastery Package")
    assert "Rider" in line and "Tamer" in line
    if "possess" in line:  # readable (private) copy
        assert "you do not yet possess" in line


# ---------------------------------------------------------------- RETYPE135: World as Canvas choose-three menu
# choice_and_eligibility pattern: the printed "Choose three effects when you
# create World as Canvas" (Bible 39_ink.md) is the count-three cast menu
# (combat/effect_eligibility.py run_menu, the World of Dreams form): the
# player picks three of the eight printed creations, the Binding Script zone
# row runs only when its option is picked (effect_eligibility.picked), and
# the seven creations with no placement form post a Game Master line only
# when picked. Rows are read from the built authority, so a dropped menu, a
# wrong count, or an ungated Binding zone fails here.
CANVAS_BINDING_OPTION = "Create one 20-foot-radius zone of Binding Script"


def test_retype135_world_as_canvas_is_a_choose_three_menu_with_a_gated_binding_zone():
    mechanic = _named_c_mechanics()["tianxia.talent.ink.world_as_canvas_heaven_sealing_writ_grand_scriptures#world_as_canvas"]
    assert mechanic["typing_status"] == "reviewed_final"
    assert mechanic["coverage"] == "FULL"
    assert mechanic["riders"] == []
    assert [row["type"] for row in mechanic["effects"]] == ["zone", "menu"]
    zone, menu = mechanic["effects"]
    assert zone["menu"] == "world_as_canvas" and zone["option"] == CANVAS_BINDING_OPTION
    assert zone["area"]["shape"] == "sphere" and zone["area"]["size_ft"] == 20
    assert menu["id"] == "world_as_canvas" and menu["count"] == 3 and menu["cast_only"] is True
    assert len(menu["options"]) == 8 and CANVAS_BINDING_OPTION in menu["options"]
    assert CANVAS_BINDING_OPTION in menu["default"]
    assert set(menu["gm"]) == set(menu["options"]) - {CANVAS_BINDING_OPTION}, menu["gm"]


def test_retype135_broad_skills_stays_parked_until_a_downtime_tame_form_exists():
    # tianxia.talent.beastmastery.broad_skills_wild_speaker_tamer widens the downtime Tame training to a
    # non-humanoid creature with permanent Intelligence 4 or lower (sapient
    # creatures excluded) with an Animal Handling penalty off Beasts. No
    # downtime Tame action and no Intelligence-based creature-kind field
    # exists on main (combat/rules/feature_status.d/support.json files the
    # row "outside"), so the record must not claim FULL/reviewed typing.
    mechanic = _named_c_mechanics()["tianxia.talent.beastmastery.broad_skills_wild_speaker_tamer"]
    assert mechanic["coverage"] == "RIDERS_ONLY"
    assert mechanic["typing_status"] != "reviewed_final"
    rules_text = json.loads((ROOT / "authority" / "typed_mechanics" / "rules_text.json")
                            .read_text(encoding="utf-8"))
    printed = rules_text["tianxia.talent.beastmastery.broad_skills_wild_speaker_tamer"]
    assert printed.startswith("### Broad Skills & Wild Speaker")
    if "Intelligence 4 or lower" in printed:  # readable (private) copy
        assert "Broad Skills" in printed and "Wild Speaker" in printed


def test_formation_maze_carries_typed_forms():
    # Moved unchanged from the core test_bible_entries (Karpal 12-16, 2b): formation_maze is a
    # part of the card sovereign_pulse_array_within_array_formation_maze, which waits on the step-4 split.
    maze = _rr7_mechanic("tianxia.talent.formations.sovereign_pulse_array_within_array_formation_maze#formation_maze")
    assert maze.get("cost") == [[{"resource": "cp", "amount": 2, "amount_formula": None}]], (
        "Formation Maze is a Reaction costing 2 CP"
    )
    save = next(e for e in maze["effects"] if e.get("type") == "save")
    assert [e.get("type") for e in save["on_success"]] == ["condition"], (
        "the successful-save tax is a condition, not a movement grant"
    )
    assert save["on_success"][0].get("condition") == "formation_maze_slowed"
