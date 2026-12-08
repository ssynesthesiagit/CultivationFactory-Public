"""One event seam for non-Reaction "when X happens" rules (EVENTSEAM1, owner 2026-12-08).

combat/typed_reactions.compile_blocks turns every owned mechanic's typed 'on_event' effect
into a passive row; combat/typed_reactions.on_event matches one engine event against those rows
(event name, watcher, mark, condition, range, once limit) and runs their existing effects through
the typed executor without spending a Reaction. combat/typed_executor.block_spend_mark emits the
'spend_mark' event after the mark is gone. Built like tests/test_marks.py.
"""

from pathlib import Path

from combat import typed_executor, typed_reactions
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import ActionDefinition, EconomyKind
from combat.typed_numbers import authority_mechanics

ROOT = Path(__file__).resolve().parents[1]

FALLING_LEAF = "TAL_IRON_FIST_FALLING_LEAF_SWEEP"
RADIANT_RIVALRY = "tianxia.talent.beauty.radiant_rivalry"
BURDEN_MARK_ADEPT = "insight.burden-mark-adept"


def _engine(seed: str):
    engine = Gate2Engine(ROOT, match_seed=seed)
    return engine, engine.state.actors[engine.state.current_actor_id]


def _other(engine, actor):
    return next(row for row in engine.state.actors.values() if row.active and row.entity_id != actor.entity_id)


def _rows(mechanic_id: str) -> list[dict]:
    mechanic = authority_mechanics()[mechanic_id]
    return typed_reactions.compile_blocks([mechanic_id], pb=2, key_mod=0, saves={}, resource_ids={},
                                          mechanics={mechanic_id: mechanic})["passives"]


def _install(engine, actor, mechanic_id: str) -> list[dict]:
    rows = _rows(mechanic_id)
    engine.typed_passive_rows[actor.entity_id] = rows
    engine.typed_actor_ids.add(actor.entity_id)
    return rows


def _fired(engine, feature_id: str) -> list:
    return [event for event in engine.events
            if event.event_type == "PASSIVE_TRIGGERED" and event.source_definition_id == feature_id
            and event.payload.get("on_event")]


def test_falling_leaf_sweep_fires_on_prone_and_not_on_another_condition():
    engine, actor = _engine("EVENTSEAM-FALLING-LEAF")
    rows = _install(engine, actor, FALLING_LEAF)
    assert any(row.get("event") == "condition_gained" and row.get("condition") == "prone" for row in rows)
    foe = _other(engine, actor)
    typed_reactions.on_event(engine, {"kind": "condition_gained", "actor": actor, "subject": foe, "condition": "prone"})
    assert _fired(engine, FALLING_LEAF)
    engine.events.clear()
    typed_reactions.on_event(engine, {"kind": "condition_gained", "actor": actor, "subject": foe, "condition": "grappled"})
    assert not _fired(engine, FALLING_LEAF)


def test_radiant_rivalry_fires_for_a_marked_foe_save_and_grants_its_mark():
    engine, actor = _engine("EVENTSEAM-RADIANT-RIVALRY")
    _install(engine, actor, RADIANT_RIVALRY)
    foe = _other(engine, actor)
    engine._apply_condition(foe, typed_executor.mark_condition_id("Beauty Mark", actor.entity_id), "test", actor.entity_id)
    typed_reactions.on_event(engine, {"kind": "creature_save_succeeded", "actor": foe, "subject": foe})
    assert _fired(engine, RADIANT_RIVALRY)
    assert any(condition.condition_id == typed_executor.mark_condition_id("Rivalry Mark", actor.entity_id)
               for condition in actor.conditions.values())
    engine.events.clear()
    typed_reactions.on_event(engine, {"kind": "creature_save_failed", "actor": foe, "subject": foe})
    assert not _fired(engine, RADIANT_RIVALRY)


def test_burden_mark_adept_holds_its_once_per_round_limit():
    engine, actor = _engine("EVENTSEAM-BURDEN-MARK")
    _install(engine, actor, BURDEN_MARK_ADEPT)
    foe = _other(engine, actor)
    event = {"kind": "spend_mark", "actor": actor, "subject": foe, "mark": "Burden Mark"}
    typed_reactions.on_event(engine, event)
    assert len(_fired(engine, BURDEN_MARK_ADEPT)) == 1
    typed_reactions.on_event(engine, event)
    assert len(_fired(engine, BURDEN_MARK_ADEPT)) == 1  # the printed once per round
    engine.state.round_number += 1
    typed_reactions.on_event(engine, event)
    assert len(_fired(engine, BURDEN_MARK_ADEPT)) == 2


def test_block_spend_mark_emits_the_spend_event():
    engine, actor = _engine("EVENTSEAM-SPEND-MARK")
    _install(engine, actor, BURDEN_MARK_ADEPT)
    foe = _other(engine, actor)
    action = ActionDefinition(source_definition_id="action:typed.on_event_test", display_name="On-event test",
                              owner_id=actor.entity_id, economy=EconomyKind.ACTION, resolution_kind="TYPED",
                              target_kind="HOSTILE_ENTITY", range_ft=500,
                              parameters={"typed": {"effects": [], "numbers": {}, "duration": {"kind": "instant"}}})
    engine.action_catalog[action.source_definition_id] = action
    ctx = typed_executor.Context(engine, actor, action, None, action.parameters["typed"], [foe], foe)
    typed_executor.block_mark(ctx, {"type": "mark", "mark": "Burden Mark", "applies_to": "target"})
    assert typed_executor.bears_mark(foe, actor.entity_id, "Burden Mark")
    typed_executor.block_spend_mark(ctx, {"type": "spend_mark", "mark": "Burden Mark", "applies_to": "target"})
    assert _fired(engine, BURDEN_MARK_ADEPT)


def test_a_character_without_the_row_is_unchanged():
    engine, actor = _engine("EVENTSEAM-NO-ROW")
    before_flags = dict(actor.turn_flags)
    before_events = len(engine.events)
    typed_reactions.on_event(engine, {"kind": "spend_mark", "actor": actor, "subject": _other(engine, actor), "mark": "Burden Mark"})
    assert len(engine.events) == before_events
    assert actor.turn_flags == before_flags
