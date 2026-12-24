"""An ability its user does not know: a technique it saw and may repeat, or a talent it holds for one use.

``take_ability`` (an effect): the technique being answered can be used once by whoever answered it, with the numbers of the
ability that took it and at no further cost, while the row lasts. Not a Secret Inheritance, a Domain, or a Reaction.

``imprint`` (a field of a record: the effects each use adds): when the fight starts the owner picks one finished talent it does
not know, of an Aspect it knows, and may use it once.
"""
from __future__ import annotations

import copy
from typing import Any

PREFIX = "system:borrowed."
HELD = "condition:typed.borrowed_ability"
_OWN_LIMITS = ("requires_condition", "needs", "needs_target", "blocked_by_turn_flag", "target_requires_state")


def _repeatable(action: Any) -> bool:
    from .observer_information import is_secret_inheritance

    parameters = action.parameters or {}
    typed = parameters.get("typed") or {}
    zones = [row.get("shape_spec") or {} for row in typed.get("effects") or [] if row.get("type") == "zone"]
    return bool(typed.get("effects") and typed.get("aspect")) and not parameters.get("basic") and action.economy != "REACTION" \
        and not is_secret_inheritance(action) and not any("domain" in str(spec.get("name") or "").lower() for spec in zones)


def take_ability(ctx: Any, eff: dict[str, Any]) -> None:
    from .typed_executor import run_effects

    action = ctx.engine._typed_pending_technique["context"].action
    if _repeatable(action):
        run_effects(ctx, [{"type": "condition", "condition": "borrowed_ability", "applies_to": "self", "duration": eff["duration"], "condition_data": {
            "label": f"{action.display_name}: you may use it once", "ability": action.source_definition_id}}])


def install(engine: Any) -> None:
    """For each creature that can take an ability, its own copy of every technique the others have (:func:`offered`)."""
    from .factory_compiler import _every_row

    actions = list(engine.action_catalog.values())
    takers = {action.owner_id: action.parameters["typed"]["numbers"] for action in actions
              if any(row.get("type") == "take_ability" for row in _every_row(((action.parameters or {}).get("typed") or {}).get("effects")))}
    for owner, rows in getattr(engine, "typed_reaction_rows", {}).items():
        takers.update({owner: row["numbers"] for row in rows if any(e.get("type") == "take_ability" for e in _every_row(row.get("effects")))})
    for owner, numbers in takers.items():
        for action in actions:
            if action.owner_id in (owner, "*") or not _repeatable(action):
                continue
            key = f"{PREFIX}{owner}.{action.source_definition_id}"
            typed = {**action.parameters["typed"], "numbers": numbers, "use_limit": None}
            typed["effects"] = [{"type": "remove_condition", "applies_to": "self", "condition": "borrowed_ability"}, *typed["effects"]]
            engine.action_catalog[key] = action.model_copy(update={
                "source_definition_id": key, "owner_id": owner, "costs": (), "display_name": f"{action.display_name} (reproduced)",
                "parameters": {**{name: value for name, value in action.parameters.items() if name not in _OWN_LIMITS}, "typed": typed}})


def offered(engine: Any, actor: Any) -> list[str]:
    return [f"{PREFIX}{actor.entity_id}.{held.data['ability']}" for held in actor.conditions.values() if held.condition_id == HELD]


def with_imprints(ids: list[str], mechanics: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """The owned records with each ``imprint`` filled in: a button for every talent it may hold, there while that one is picked."""
    from .factory_compiler import _every_row

    keys = [key for key in ids if (mechanics.get(key) or {}).get("imprint")]
    if not keys:
        return ids, mechanics
    known = {(mechanics.get(key) or {}).get("aspect_id") for key in ids} - {None}
    added, mechanics = [], dict(mechanics)
    for key in keys:
        menu: dict[str, list[dict[str, Any]]] = {}
        for talent, record in list(mechanics.items()):
            if talent in ids or "::" in talent or record.get("kind") != "talent" or record.get("aspect_id") not in known or record["coverage"] != "FULL" \
                    or (record.get("activation") or {}).get("economy") not in ("action", "bonus_action") or record.get("split_into") \
                    or record["activation"].get("requires_state") or any(record.get(part) for part in ("upgrades", "modifier", "answers", "while_active", "state")) \
                    or "secret" in f"{record['name']} {record.get('tags')}".lower() \
                    or not (record.get("effects") or record.get("options")) or any(row.get("type") == "on_event" for row in _every_row(record)):
                continue
            state = f"imprint_{len(added)}"
            spent = [{"type": "remove_condition", "applies_to": "self", "condition": "state." + state}, *mechanics[key]["imprint"]]
            copied = {**copy.deepcopy(record), "name": f"{record['name']} (imprinted)", "use_limit": None, "granted_with": None}
            copied["activation"]["requires_state"] = state
            if copied.get("options"):
                copied["options"] = [{**option, "effects": [*spent, *(option.get("effects") or [])]} for option in copied["options"]]
            copied["effects"] = [*spent, *(copied.get("effects") or [])]
            added.append(f"{key}::{talent}")
            mechanics[added[-1]] = copied
            menu.setdefault(record["aspect_id"].rpartition(".")[2].replace("_", " ").title(), []).append(
                {"label": record["name"], "effects": [{"type": "state", "name": state, "applies_to": "self", "duration": "until_removed",
                                                        "label": f"Imprinted: {record['name']}"}]})
        pick = {"type": "choose_effects", "applies_to": "self", "count": 1}
        mechanics[key] = {**mechanics[key], "effects": [*(mechanics[key].get("effects") or []), {
            "type": "on_event", "event": "initiative", "by": "self", "effects": [
                {**pick, "name": "Imprint: which Aspect", "options": [
                    {"label": aspect, "effects": [{**pick, "name": "Imprint: which talent", "options": options}]} for aspect, options in sorted(menu.items())]}]}]}
    return [*ids, *added], mechanics
