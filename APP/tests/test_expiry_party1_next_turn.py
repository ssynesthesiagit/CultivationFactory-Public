"""A "next turn" expiry ends at the named creature's turn start, not either party's.

SELF and TARGET names wait for the holder's turn start; SOURCE waits for the
applier's. Printed wording: "until the start of its next turn" is the affected
creature's turn, "before the start of your next turn" is the user's.
"""
from pathlib import Path

from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN, LING

ROOT = Path(__file__).resolve().parents[1]
APPLIER, HOLDER = AN, LING


def _engine(seed):
    engine = Gate2Engine(ROOT, match_seed=seed)
    engine.state.current_actor_id = APPLIER
    engine.state.current_slot_index = engine.state.initiative_order.index(APPLIER)
    actor = engine.state.actors[APPLIER]
    actor.action_available = True
    actor.bonus_action_available = True
    actor.reaction_available = True
    actor.movement_remaining_ft = actor.speed_ft
    return engine


def _start_turn(engine, actor_id):
    with engine._transaction("system:test.start", f"start-{actor_id}", actor_id):
        engine._expire_for_checkpoint("START_OF_TURN", actor_id)


def test_holder_scoped_next_turn_survives_applier_start_and_ends_at_holder_start():
    engine = _engine("EXPIRYPARTY1-HOLDER")
    holder = engine.state.actors[HOLDER]
    with engine._transaction("system:test.apply", "apply-holder", APPLIER):
        engine._apply_condition(holder, "condition:typed.party_self", "system:test.apply",
                                APPLIER, expires_on="START_OF_SELF_NEXT_TURN")
        engine._apply_condition(holder, "condition:typed.party_target", "system:test.apply",
                                APPLIER, expires_on="START_OF_TARGET_NEXT_TURN")
        engine._add_modifier(holder, "system:test.apply", "armor_class", "ADD", -1,
                             "ALL_ATTACKS", expires_on="START_OF_SELF_NEXT_TURN",
                             source_actor_id=APPLIER)

    def held():
        conditions = {row.condition_id for row in holder.conditions.values()}
        return ("condition:typed.party_self" in conditions,
                "condition:typed.party_target" in conditions,
                len(holder.modifiers) == 1)

    _start_turn(engine, APPLIER)
    assert held() == (True, True, True), "holder-scoped rows must survive the applier's turn start"

    _start_turn(engine, HOLDER)
    assert held() == (False, False, False), "holder-scoped rows end at the holder's turn start"


def test_source_scoped_next_turn_survives_holder_start_and_ends_at_applier_start():
    engine = _engine("EXPIRYPARTY1-SOURCE")
    holder = engine.state.actors[HOLDER]
    with engine._transaction("system:test.apply", "apply-source", APPLIER):
        engine._apply_condition(holder, "condition:typed.party_source", "system:test.apply",
                                APPLIER, expires_on="START_OF_SOURCE_NEXT_TURN")
        engine._add_modifier(holder, "system:test.apply", "armor_class", "ADD", -1,
                             "ALL_ATTACKS", expires_on="START_OF_SOURCE_NEXT_TURN",
                             source_actor_id=APPLIER)

    def held():
        conditions = {row.condition_id for row in holder.conditions.values()}
        return ("condition:typed.party_source" in conditions, len(holder.modifiers) == 1)

    _start_turn(engine, HOLDER)
    assert held() == (True, True), "source-scoped rows must survive the holder's turn start"

    _start_turn(engine, APPLIER)
    assert held() == (False, False), "source-scoped rows end at the applier's turn start"
