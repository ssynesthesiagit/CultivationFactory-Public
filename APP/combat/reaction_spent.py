"""A creature's Reaction is spent here and nowhere else, and the fight's record keeps by what and on whom.

Each time, one REACTION_SPENT event is recorded: the actor whose Reaction it was, the ability as its source and the
creature it was used on as its target. ``auto`` says that a player's fighter used it without asking, ``lost`` that
something else took it away. The line in the feed and the sign on the fighter are both read from that event.
"""
from __future__ import annotations

from typing import Any

from . import reaction_plan
from .history_text import SYSTEM_SOURCE_NAMES
from .reaction_words import name


def take(engine: Any, actor: Any, source_id: str, on: Any = (), *, auto: bool = False, lost: bool = False) -> None:
    """Spend the Reaction, if the creature still has it."""
    if not actor.reaction_available:
        return
    actor.reaction_available = False
    engine._append_event("REACTION_SPENT", source_id, actor_id=actor.entity_id, target_ids=tuple(on),
                         payload={name: True for name, said in (("auto", auto), ("lost", lost)) if said})


def words(actor: str, source: str, on: str, payload: dict[str, Any]) -> str:
    """The line in the feed."""
    if payload.get("lost"):
        return f"{actor} lost its Reaction to {source}."
    return f"{actor} took the Reaction: {source}{f' on {on}' if on and on != actor else ''}{' (Auto)' if payload.get('auto') else ''}."


def signs(engine: Any) -> dict[str, dict[str, Any]]:
    """The sign of each fighter a player holds: {fighter: {"ready": bool, "text", "auto"?, "source_id"?, "quiet"?}}; ``quiet``: the
    abilities it is not asked about until its turn."""
    held = [actor for key in getattr(engine, "typed_ask_reactors", None) or () if (actor := engine.state.actors.get(key)) and actor.active]
    shown = {actor.entity_id: sign(engine, actor) for actor in held}
    for actor in held:
        if hushed := reaction_plan.quiet(engine, actor):
            shown[actor.entity_id]["quiet"] = list(hushed)
    return shown


def sign(engine: Any, actor: Any) -> dict[str, Any]:
    if actor.reaction_available:
        return {"ready": True}
    for event in reversed(engine.events):
        if event.event_type == "ROUND_STARTED" and event.payload.get("round", 0) < engine.state.round_number:
            break
        if event.event_type == "REACTION_SPENT" and event.actor_id == actor.entity_id:
            source = _named(engine, event.source_definition_id)
            on = next((name(engine, actor, engine.state.actors[key]) for key in event.target_ids
                       if key != actor.entity_id and key in engine.state.actors), "")
            how = f"Lost to {source}." if event.payload.get("lost") else f"{source}{f' on {on}' if on else ''}."
            return {"ready": False, "text": f"{how} Back at the start of your turn.", "source_id": event.source_definition_id,
                    **({"auto": True} if event.payload.get("auto") else {})}
    return {"ready": False, "text": "Back at the start of your turn."}


def _named(engine: Any, source_id: str) -> str:
    """The ability's name. What takes a Reaction away belongs to somebody else."""
    if action := engine.action_catalog.get(source_id):
        return action.display_name
    return SYSTEM_SOURCE_NAMES.get(source_id) or next((row["name"] for store in (engine.typed_reaction_rows, engine.typed_passive_rows) for rows in store.values() for row in rows
                 if row.get("feature_id") == source_id and row.get("name")), None) or next(
        (action.display_name for action in engine.action_catalog.values() if (action.parameters.get("typed") or {}).get("source") == source_id), "another ability")
