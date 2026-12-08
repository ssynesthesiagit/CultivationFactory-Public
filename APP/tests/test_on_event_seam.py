"""One event seam for non-Reaction "when X happens" rules (EVENTSEAM1, owner 2026-12-08).

combat/typed_reactions.compile_blocks turns every owned mechanic's typed 'on_event' effect
into a passive row; combat/typed_reactions.on_event matches one engine event against those rows
(event name, cause, watcher, mark, condition, range, surface, once limit) and runs their existing
effects through the typed executor without spending a Reaction. combat/typed_executor.block_spend_mark
emits the 'spend_mark' event after the mark is gone. Built like tests/test_marks.py.
"""

from pathlib import Path

from combat import typed_executor, typed_reactions
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import ActionDefinition, EconomyKind, Position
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


def _third(engine, *taken):
    return next(row for row in engine.state.actors.values()
                if row.active and all(row.entity_id != other.entity_id for other in taken))


def _rows(mechanic_id: str, numbers: dict | None = None) -> list[dict]:
    mechanic = authority_mechanics()[mechanic_id]
    return typed_reactions.compile_blocks([mechanic_id], pb=2, key_mod=0, saves={}, resource_ids={},
                                          mechanics={mechanic_id: mechanic}, character_numbers=numbers)["passives"]


def _install(engine, actor, mechanic_id: str, numbers: dict | None = None) -> list[dict]:
    rows = _rows(mechanic_id, numbers)
    engine.typed_passive_rows[actor.entity_id] = rows
    engine.typed_actor_ids.add(actor.entity_id)
    return rows


def _fired(engine, feature_id: str) -> list:
    return [event for event in engine.events
            if event.event_type == "PASSIVE_TRIGGERED" and event.source_definition_id == feature_id
            and event.payload.get("on_event")]


def _saves(engine) -> list:
    return [event for event in engine.events if event.event_type == "SAVE_ROLLED"]


def _falling_leaf(save_dc: int):
    """Install Falling Leaf Sweep with the character's numbers, then fire its Prone-Shove event.

    Returns the engine, the actor, the bystander and the event."""
    engine, actor = _engine("EVENTSEAM-FALLING-LEAF")
    rows = _install(engine, actor, FALLING_LEAF,
                    numbers={"pb": 2, "key_mod": 0, "cl": 1, "save_dc": save_dc, "attack_bonus": 0, "con_mod": 0})
    assert any(row.get("event") == "condition_gained" and row.get("condition") == "prone" for row in rows)
    actor.team_id = "heroes"
    foe = _other(engine, actor)
    bystander = _third(engine, actor, foe)
    foe.team_id = bystander.team_id = "foes"
    actor.position = Position(x=0, y=0, z=0)
    foe.position = Position(x=1, y=0, z=0)
    bystander.position = Position(x=1, y=1, z=0)
    for other in engine.state.actors.values():
        if other.entity_id not in (actor.entity_id, foe.entity_id, bystander.entity_id):
            other.position = Position(x=20, y=20, z=0)
    event = {"kind": "condition_gained", "actor": actor, "subject": foe, "condition": "prone",
             "source_id": "action:typed.hero.unarmed.shove_prone"}
    typed_reactions.on_event(engine, event)
    return engine, actor, bystander, event


def test_falling_leaf_sweep_saves_a_different_nearby_creature_only_for_the_unarmed_shove():
    engine, actor, bystander, event = _falling_leaf(21)
    assert _fired(engine, FALLING_LEAF)
    assert [row.actor_id for row in _saves(engine)] == [bystander.entity_id]  # the second creature, never the Prone one
    engine.events.clear()
    typed_reactions.on_event(engine, {**event, "source_id": "action:typed.hero.unarmed.natural"})
    assert not _fired(engine, FALLING_LEAF)  # not a Shove


def test_falling_leaf_sweep_second_save_uses_the_characters_save_dc():
    # The nested save reads the row's numbers. Two compilations 10 apart must record DCs 10 apart: a row without
    # the character's numbers would run both at the bare default 10 and record the same DC.
    low = _saves(_falling_leaf(21)[0])[0].payload["dc"]
    high = _saves(_falling_leaf(31)[0])[0].payload["dc"]
    assert high - low == 10


def _beauty_save(engine, actor, foe, source_id: str, dc: int = 10) -> None:
    """The foe makes a real typed saving throw against ``source_id`` (the executor's own save path)."""
    action = ActionDefinition(source_definition_id=source_id, display_name="Beauty save probe",
                              owner_id=actor.entity_id, economy=EconomyKind.ACTION, resolution_kind="TYPED",
                              target_kind="HOSTILE_ENTITY", range_ft=500,
                              parameters={"typed": {"effects": [], "numbers": {"pb": 2, "save_dc": dc, "key_mod": 0},
                                                    "duration": {"kind": "instant"}}})
    engine.action_catalog[source_id] = action
    ctx = typed_executor.Context(engine, actor, action, None, action.parameters["typed"], [foe], foe)
    typed_executor.block_save(ctx, {"type": "save", "ability": "dex", "on_fail": [], "on_success": []})


def test_radiant_rivalry_fires_from_a_real_save_against_a_beauty_talent():
    engine, actor = _engine("EVENTSEAM-RADIANT-RIVALRY")
    _install(engine, actor, RADIANT_RIVALRY)
    foe = _other(engine, actor)
    engine._apply_condition(foe, typed_executor.mark_condition_id("Beauty Mark", actor.entity_id),
                            "test", actor.entity_id, expires_on="UNTIL_REMOVED")
    rivalry = typed_executor.mark_condition_id("Rivalry Mark", actor.entity_id)
    beauty = "action:typed.hero.tianxia.talent.beauty.beauty_beyond_form"

    foe.saving_throws["DEX"] = -30
    _beauty_save(engine, actor, foe, beauty)  # a failed save
    assert not _fired(engine, RADIANT_RIVALRY)  # the printed trigger is a successful save

    foe.saving_throws["DEX"] = 30
    _beauty_save(engine, actor, foe, "action:typed.hero.tianxia.sphere.fire.fireball")
    assert not _fired(engine, RADIANT_RIVALRY)  # "against your Beauty talent", not any save
    assert not any(condition.condition_id == rivalry for condition in actor.conditions.values())

    _beauty_save(engine, actor, foe, beauty)
    assert len(_fired(engine, RADIANT_RIVALRY)) == 1  # once: the save emits one event, carrying its own source
    assert any(condition.condition_id == rivalry for condition in actor.conditions.values())


def test_burden_mark_adept_holds_its_surface_gate_and_once_per_round_limit():
    engine, actor = _engine("EVENTSEAM-BURDEN-MARK")
    _install(engine, actor, BURDEN_MARK_ADEPT)
    foe = _other(engine, actor)
    actor.position = Position(x=0, y=0, z=0)
    foe.position = Position(x=1, y=0, z=0)
    event = {"kind": "spend_mark", "actor": actor, "subject": foe, "mark": "Burden Mark"}
    foe.position = Position(x=1, y=0, z=1)  # not touching the same surface
    typed_reactions.on_event(engine, event)
    assert not _fired(engine, BURDEN_MARK_ADEPT)
    foe.position = Position(x=1, y=0, z=0)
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
    actor.position = Position(x=0, y=0, z=0)
    foe.position = Position(x=1, y=0, z=0)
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
