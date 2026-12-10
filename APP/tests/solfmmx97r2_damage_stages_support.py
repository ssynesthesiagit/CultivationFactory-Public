"""Re-homed damage-stage helpers for APP tests (REFHELPB3).

Verbatim from the donor test module moved to reference/addons/tests/;
used by test_solfmmx97r3_bonus_packets.py and
test_solfmmx97r4_counted_bonus.py. Imports nothing under reference/.
"""
import copy

from combat.factory_compiler import _attach
from combat.on_hit_data import seal_on_hit
from tests.test_typed_executor import _engine_with, _intent


def damage(amount, applies_to="target"):
    return {"type": "damage", "flat": amount, "applies_to": applies_to}


def save(failure=20, success=None):
    return {"type": "save", "ability": "dex", "on_fail": [damage(failure)],
            "on_success": [] if success is None else [damage(success)]}


def execute(effects, *, outcome="success", hit=None, kind="extra_damage", bonus=True):
    rider = {"type": kind, "applies_to": "target", "formula": "pb", "damage_label": "Test bonus"}
    seal_on_hit({"rider": rider})
    tree = _attach(copy.deepcopy(effects), [rider], "use") if bonus else copy.deepcopy(effects)
    engine, actor_id = _engine_with({"effects": tree, "numbers": {"pb": 6, "save_dc": 15,
                                                                  "attack_bonus": 100 if hit else -100}}, "SOLFMMX97R2")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    target = engine.state.actors[candidate.target_ids[0]]
    target.maximum_hp = 1000
    target.current_hp = 1000
    target.temporary_hp = 0
    engine._typed_roll_outcome = {target.entity_id: outcome}
    if hit is not None:
        engine._typed_roll_outcome[actor_id] = "success" if hit else "failure"
    before = len(engine.events)
    engine.execute_intent(_intent(candidate))
    events = engine.events[before:]
    return engine, actor_id, target.entity_id, events


def dealt(events, target):
    return sum(e.payload["hp_damage"] for e in events if e.event_type == "DAMAGE_COMMITTED"
               and target in e.target_ids)
