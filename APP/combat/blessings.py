"""What a blessing lets its bearer do: a button on the creature that holds it, not on whoever gave it.

The ability that gives the blessing carries a row for each button:

  {"type": "bearer_action", "state": <the blessing's own state>, "name": "Release ...", "effects": [...],
   "release": true          it is the bearer's Reaction and ends the blessing before the effects run,
   "economy": "bonus_action"  what else it costs, when it is not a Release,
   "target": "ally", "range_ft": 30   an ally it is aimed at (default: the bearer itself),
   "alone_ft": 5            only while no other creature is that near,
   "needs": "inside <area>" a state (combat/event_filters.py) the bearer must be in}

The effects run as the bearer's, with the numbers of whoever gave the blessing ("applies_to": "owner" is that giver). A Release that changes a d20 is a rule of
combat/d20_rewrite.py instead ("release"); one that answers an event is an "on_event" line whose effect is
{"type": "release", "state": ..., "effects": [...]}, landing on the bearer.
"""
from __future__ import annotations

import json
from typing import Any

PREFIX = "system:blessing."


def held(bearer: Any, state: str, giver: str | None = None) -> Any | None:
    return next((row for row in bearer.conditions.values() if row.condition_id.endswith("." + state)
                 and giver in (None, row.source_actor_id)), None)


def end(engine: Any, bearer: Any, row: Any) -> None:
    """The blessing's Release: the bearer's Reaction, and the whole blessing ends."""
    from .concentration import end_recipient

    bearer.reaction_available = False
    end_recipient(engine, engine.state.actors[row.source_actor_id], row.source_definition_id, bearer, "RELEASED",
                  applied_sequence=row.applied_sequence)


def install(engine: Any) -> None:
    """One shared button for each row, offered to whoever bears its blessing (:func:`offered`); the same row under several
    options of one ability is one button."""
    made = set()
    for action in list(engine.action_catalog.values()):
        typed = (action.parameters or {}).get("typed") or {}
        for index, row in enumerate(typed.get("effects") or []):
            if not isinstance(row, dict) or row.get("type") != "bearer_action" or action.owner_id == "*":
                continue
            if (same := (action.owner_id, json.dumps(row, sort_keys=True))) in made:
                continue
            made.add(same)
            key = f"{PREFIX}{action.source_definition_id}.{index}"
            effects = [{**row, "type": "release"}] if row.get("release") else row["effects"]
            own = {name: value for name, value in typed.items() if name != "zone_spec"}
            engine.action_catalog[key] = action.model_copy(update={
                "source_definition_id": key, "display_name": row["name"], "owner_id": "*", "costs": (),
                "economy": "NONE" if row.get("release") else row["economy"].upper(),
                "target_kind": "ALLY_OR_SELF" if row.get("target") else "SELF", "range_ft": row.get("range_ft") or 0,
                "parameters": {"typed": {**own, "giver": action.owner_id, "area": None, "effects": effects,
                                         "duration": {"kind": "instant"}, "riders": []},
                               "blessing": {**row, "giver": action.owner_id}, "expected_damage": 0, "player_only": True, "free_primary": True,
                               "description": "Your Reaction: end the blessing for this effect." if row.get("release") else ""}})


def _usable(engine: Any, bearer: Any, row: dict[str, Any]) -> bool:
    from .event_filters import _in_state
    from .typed_reactions import _can_react

    if held(bearer, row["state"], row["giver"]) is None or row.get("release") and not _can_react(engine, bearer):
        return False
    if row.get("needs") and not _in_state(engine, engine.state.actors[row["giver"]], bearer, row["needs"]):
        return False
    return not row.get("alone_ft") or not any(
        other.active and other is not bearer and engine._distance_actor_to_actor(bearer, other) <= row["alone_ft"]
        for other in engine.state.actors.values())


def offered(engine: Any, actor: Any) -> list[str]:
    return [key for key, action in engine.action_catalog.items()
            if key.startswith(PREFIX) and _usable(engine, actor, action.parameters["blessing"])]


def release(ctx: Any, row: dict[str, Any]) -> None:
    """End the blessing as its bearer's Reaction, then run the Release's own effects."""
    from .typed_executor import run_effects

    pressed = ctx.action is not None and ctx.action.source_definition_id.startswith(PREFIX)
    bearer = ctx.actor if pressed else ctx.target
    blessing = held(bearer, row["state"])
    if blessing is None or not bearer.reaction_available:
        return
    end(ctx.engine, bearer, blessing)
    run_effects(ctx, row["effects"])
    bearer.reaction_available = False  # ending a condition that denied Reactions does not give this one back
