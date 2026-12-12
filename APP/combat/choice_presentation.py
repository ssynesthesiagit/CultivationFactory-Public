"""Read-only map context for spatial choices; never changes legal options or answers.

Used by TabletopService after printed decision text is built. Both Needle's
``cell:x,y`` IDs and older plugins' ``x,y`` IDs are supported, without matching
ability names. Creature IDs use their pause positions; mixed choices retain
their text options alongside the map. A choice is spatial only when an option carries a square;
creature IDs alone never make a choice spatial, so purely creature or text choices keep their lists.
"""
from __future__ import annotations

import json
import re
from contextlib import contextmanager
from typing import Any

from .footprints import STANDARD_ACTOR_FOOTPRINT


def token_position(engine: Any, actor_id: str, actor: Any) -> dict:
    """Presentation anchor and occupied cells, without resolving/mutating authority.

    Needle snapshots this at the pause; TabletopService also uses it for legacy
    pauses. Missing footprint authority retains the engine's single-cell default.
    """
    footprint = getattr(engine, "actor_footprints", {}).get(actor_id, STANDARD_ACTOR_FOOTPRINT)
    return {"x": actor.position.x, "y": actor.position.y,
            "cells": [{"x": x, "y": y} for x, y in footprint.occupied_cells((actor.position.x, actor.position.y))]}


def option_cell(option_id: str) -> dict | None:
    """Decode established space IDs without inferring an ability's rules."""
    match = re.fullmatch(r"(?:cell:)?(-?\d+),(-?\d+)(?:,(-?\d+))?", option_id)
    return {"x": int(match[1]), "y": int(match[2]),
            **({'z': int(match[3])} if match[3] is not None else {})} if match else None


def capture_space_positions(engine: Any, options: list[str], positions: dict[str, dict] | None = None) -> str:
    """Needle's display-only snapshot: positions at the pause, before rollback.

    Serialized as a string in choice_trigger, never stored in mechanical state.
    TabletopService uses it for choices after movement within the current action.
    Explicit option positions also mark opaque option IDs as spatial.
    """
    # Only a square makes a choice spatial: a creature-only list keeps its list (see space_choice).
    if not options or not any(option_cell(option) is not None or (positions or {}).get(option) for option in options):
        return ""
    # A coordinate cannot identify a repeated route point or multiple step events.
    # Capture the exact completed event/path boundary before request rollback.
    # This is transport metadata only; old snapshots without it remain readable.
    cursors = {}
    for event in getattr(engine, "events", ()):
        if event.event_type == "MOVEMENT_COMMITTED" and event.payload.get("path"):
            cursors[event.actor_id] = {"event_sequence": event.sequence,
                                      "path_index": len(event.payload["path"]) - 1}
    return json.dumps({key: {**token_position(engine, key, actor),
                            "movement_cursor": cursors.get(key, {"event_sequence": 0, "path_index": 0})}
                       for key, actor in engine.state.actors.items() if actor.active}, sort_keys=True)


def map_pick(engine: Any, choice: dict, context: dict) -> dict | None:
    """The main-map point picker for a space choice, or None to keep the list presentation.

    The one general seam for "choose a square on the map": an engine picker answers read-only
    for the choices it owns and the table shows those squares highlighted
    on the main map, clicked instead of listed. ``choice`` already carries each option's ``cell``.
    The answer is copied onto the payload as ``choice.map_pick`` with its legal squares, so the
    client needs no ability knowledge. Nothing here decides legality or the answer: the picker is a
    presentation vote, the option ids it points at are the ones the transport already carries.

    Pickers enrich instructions/footprints for their own choices. Spatial choices
    use the map even without a picker; multi-selection uses map toggles and a
    confirmation button, retaining the native minimum and maximum.
    """
    from .ext.ash_talents import destination_map_pick
    from .placement_menu import map_pick as placement_map_pick
    from .ext.teleport_steps import map_pick as teleport_map_pick

    args = (engine, dict(choice), dict(context))
    for answer in (destination_map_pick(*args), placement_map_pick(*args), teleport_map_pick(*args)):
        if isinstance(answer, dict):
            return answer
    return None


def engine_cell(option: dict) -> dict | None:
    """The square the engine gave an option: its own cell/position/destination/area, or a square ID."""
    return (option.get("cell") or option.get('position') or option.get('destination')
            or (option.get('area') or {}).get('center') or option_cell(option["id"]))


def space_choice(prompt: dict, context: dict, engine: Any) -> dict:
    choice = prompt.get("choice")
    if not choice or engine is None or not choice.get("options"):
        return prompt
    # A choice is spatial only when the engine marked at least one option with a square. A creature ID
    # alone never routes a list to the map: an ally or target list keeps its list dialog.
    trigger = context.get("choice_trigger") or {}
    positions = json.loads(trigger.get("space_positions") or "{}")
    space_cells = json.loads(trigger.get("space_cells") or "{}")
    stay_cell = json.loads(trigger.get("space_stay") or "{}")
    if not any(engine_cell(option) or option.get("id") in space_cells for option in choice["options"]):
        return prompt
    cells = []
    for option in choice["options"]:
        cell = space_cells.get(option["id"]) or engine_cell(option)
        target = engine.state.actors.get(option["id"])
        if cell is None and target is not None:
            cell = positions.get(option['id']) or {"x": target.position.x, "y": target.position.y, "z": target.position.z}
            cell = {key: cell[key] for key in ('x', 'y', 'z') if key in cell}
        if cell is None:
            cells.append(option)
            continue
        cells.append({**option, "cell": cell, **({"target_id": option["id"]} if target is not None else {})})
    if not any(option.get('cell') for option in cells):
        return prompt
    # Spatial answers use the main map by default. Hooks only enrich previews
    # and instructions; forgetting a presentation hook must never produce a
    # coordinate wall. Option identities and selection bounds remain native.
    pick = {**(map_pick(engine, {**choice, "options": cells}, context) or {}),
            "cells": [cell["cell"] for cell in cells if cell.get('cell')]}
    chooser_id = context.get("reactor_id")
    chooser = engine.state.actors.get(chooser_id)
    if chooser is None:
        return prompt
    tokens = []
    for key, actor in engine.state.actors.items():
        if key not in positions and (positions or not getattr(actor, "active", True)):
            continue
        position = positions.get(key) or token_position(engine, key, actor)
        anchor = {"x": position["x"], "y": position["y"]}
        # Older serialized pauses contain only anchors. Retain their legacy view.
        tokens.append({"id": key, "name": actor.display_name, "position": anchor,
                       **({"movement_cursor": position["movement_cursor"]} if "movement_cursor" in position else {}),
                       "cells": position.get("cells", [anchor])})
    grid = getattr(engine, "grid", None)
    chooser_position = positions.get(chooser_id) or {"x": chooser.position.x, "y": chooser.position.y}
    origin = {"x": chooser_position["x"], "y": chooser_position["y"]}
    stay_cell = stay_cell or origin
    if choice.get("allow_decline") and any(
            option.get("cell", {}).get("x") == stay_cell.get("x")
            and option.get("cell", {}).get("y") == stay_cell.get("y")
            for option in cells):
        pick.setdefault("cancel_label", "Stay put")
    board = {"chooser_id": chooser_id, "origin": origin,
             "tokens": tokens, "blocked": [{"x": x, "y": y} for x, y in sorted(getattr(grid, "blocked", set()))]}
    if grid is not None:
        board.update(width=grid.width, height=grid.height, square_size_ft=getattr(grid, "square_size_ft", 5))
    return {**prompt, "title": prompt["title"] if prompt["title"] == "Reaction" else f"{prompt['reaction']}: choose a space",
            "choice": {**choice, "options": cells, "space_map": board, **({"map_pick": pick} if pick else {})}}


# ------------------------------------------------------------------------------------------------ choice prompt context
# Display-only choice context shared by Needle, Footwork, Thread correction, soul-return consent and rider menus.
def initiating_actor(engine: Any, subject: Any, action: Any) -> Any:
    """The creature whose own action this is, read from the action's sealed owner.

    A hook Context carries the creature whose check is being resolved as ``actor``,
    which on the defending side of an opposed check is *not* the creature whose action
    asked for the check: the subject's roll rides another creature's action, and the
    action is the only record of who started it. Naming the subject as the acting
    creature then reports "the smith used the other creature's action on itself".

    The action's own ``owner_id`` is that provenance. It is used only when it names a
    creature present in the fight, so an action built at resolution time with no owner
    (a reaction Context's ephemeral action) still falls back to the subject.
    """
    owner_id = str(getattr(action, "owner_id", "") or "")
    owner = engine.state.actors.get(owner_id) if owner_id else None
    return owner or subject


def action_context(engine: Any, actor: Any, source_id: str, target: Any, *, action: Any = None) -> dict[str, str]:
    """Identify the actual triggering action, its actor and affected creature.

    Explicit action supports a reaction Context whose action is built at resolution
    time and absent from the sealed catalog (Drunken Style hit-rider prompts).
    Strings only; no decision, cost or event changes. Callers with a reaction
    action must pass that action rather than the outer turn's intent.
    """
    action = action if action is not None else engine.action_catalog.get(source_id)
    return {"source_definition_id": source_id,
            "action_name": str(action.display_name if action else ""),
            "action_actor_id": str(actor.entity_id if actor else ""),
            "affected_id": str(target.entity_id)}


def resource_gain_context(engine: Any, source_id: str, affected: Any) -> dict[str, str]:
    """Display provenance for a gain, including suffixed payment/upkeep sources.

    A gain scoped by its caller keeps that caller's actual action. Otherwise
    resolve the longest catalog source prefix; never guess from the outer intent.
    """
    scoped = getattr(engine, "_resource_gain_context", None)
    if scoped is not None and scoped[0] == source_id:
        return {**scoped[1], "affected_id": str(affected.entity_id)}
    action = max((a for key, a in engine.action_catalog.items()
                  if source_id == key or source_id.startswith(key + ".")),
                 key=lambda a: len(a.source_definition_id), default=None)
    actor = engine.state.actors.get(action.owner_id) if action else None
    return action_context(engine, actor, action.source_definition_id if action else source_id, affected)


@contextmanager
def resource_gain_scope(ctx: Any, source_id: str):
    """Keep nested gain provenance local to the actual action; restore on pause."""
    engine = ctx.engine
    previous = getattr(engine, "_resource_gain_context", None)
    engine._resource_gain_context = (source_id, action_context(engine, ctx.actor, ctx.action.source_definition_id, ctx.actor))
    try:
        yield
    finally:
        if previous is None:
            del engine._resource_gain_context
        else:
            engine._resource_gain_context = previous
