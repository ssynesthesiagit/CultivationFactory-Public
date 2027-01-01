"""Turns between two others: a creature whose own turn is empty acts when somebody gives it a beat.

{"type": "beat", "most": 2}   the creature has one more turn this round, at most ``most`` of them ("pb" works too), as soon as the
                              present turn is over. What it has nobody to take with (down, Incapacitated) is lost.
Condition rule ``empty_turns``: in the creature's own turn of the Initiative order it can't move or act; "no_bonus" leaves out the
Bonus Action of its beats too. Only what ``needs`` "empty_turn" can be used there.
"""
from __future__ import annotations

from typing import Any

HAD, COMING, NOW, EMPTY = "_round_beats_had", "_round_beats_coming", "_round_beat_now", "empty_turn"  # turn flags; "_round_" outlives a turn's start


def had(engine: Any, actor: Any) -> int:
    number, count = actor.turn_flags.get(HAD, (0, 0))
    return count if number == engine.state.round_number else 0


def give(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import effect_subjects

    engine, most = ctx.engine, ctx.formula(row["most"])
    for who in effect_subjects(ctx, row, harmful=False):
        count = had(engine, who) + 1
        if count > most:
            continue
        who.turn_flags[HAD] = [engine.state.round_number, count]
        who.turn_flags[COMING] = who.turn_flags.get(COMING, 0) + 1
        engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=who.entity_id, payload={
            "log": f"{who.display_name} gets a beat ({count} of {most} this round) when this turn ends."})


def follows(engine: Any) -> bool:
    """A turn has ended: whoever has a beat coming is on next, before the Initiative order goes on."""
    from .needle import incapacitated

    engine.state.actors[engine.state.current_actor_id].turn_flags.pop(NOW, None)
    for who in engine.state.actors.values():
        if coming := who.turn_flags.pop(COMING, 0):
            if not who.active or who.life_state not in (None, "CONSCIOUS") or incapacitated(who):
                continue
            who.turn_flags.update({NOW: True, COMING: coming - 1})
            engine.state.current_actor_id = who.entity_id
            return True
    return False


def opens(actor: Any) -> None:
    """Its turn starts: empty, or with what a beat allows."""
    from .typed_executor import condition_rules

    rules = [rule["empty_turns"] for rule in condition_rules(actor) if rule.get("empty_turns")]
    if rules and not actor.turn_flags.get(NOW):
        actor.turn_flags[EMPTY] = True
        actor.action_available = actor.bonus_action_available = False
        actor.movement_remaining_ft = 0
    elif "no_bonus" in rules:
        actor.bonus_action_available = False


def answers(engine: Any, who: Any, by: Any) -> bool:
    """Whether a hit by ``by`` would give this creature a turn now, for the computer: everybody can see that the drum is tied."""
    from .event_filters import _in_state
    from .typed_reactions import _once_key, _rows

    for row in _rows(engine, who.entity_id, "on_event"):
        if row.get("event") == "hit" and any(e.get("type") == "beat" for e in row["effects"]):
            key = _once_key({**row, "once_group": f"{row['once_group']}:{by.entity_id}"})
            return _in_state(engine, who, who, row["while"]) and who.turn_flags.get(key) != engine.state.round_number \
                and _in_state(engine, who, who, f"beats under {row['effects'][0]['most']}")
    return False
