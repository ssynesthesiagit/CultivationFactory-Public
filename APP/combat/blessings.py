"""What a blessing lets its bearer do: a button on the creature that holds it, not on whoever gave it.

The ability that gives the blessing carries a row for each button:

  {"type": "bearer_action", "state": <the blessing's own state>, "name": "Release ...", "effects": [...],
   "release": true          it is the bearer's Reaction and ends the blessing before the effects run,
   "economy": "bonus_action"  what else it costs ("no_action": nothing), when it is not a Release,
    "target": "ally", "range_ft": 30   an ally, or "enemy", it is aimed at (default: the bearer itself),
    "cp": "pb"               Cultivation Points of the bearer's own that it costs,
    "alone_ft": 5            only while no other creature is that near,
    "computer": true         the computer may press it too,
    "while_grant": true only while the blessing's own Temporary HP remain;
    "once_a_round": true     one use a round for all its bearers together;
    "needs": "inside <area>" a state (combat/event_filters.py) the bearer must be in, or a list of them; a button without "state" is
                             anyone's who fits "needs" (a neighbour of something the ability set up)}

The effects run as the bearer's, with the numbers of whoever gave the blessing ("applies_to": "owner" is that giver). A Release that changes a d20 is a rule of
combat/d20_rewrite.py instead ("release"); one that answers an event is an "on_event" line whose effect is
{"type": "release", "state": ..., "effects": [...]}, landing on the bearer.
"""
from __future__ import annotations

import itertools
import json
from . import item_charges
from .gate2_runtime_models import EconomyKind
from typing import Any

PREFIX = "system:blessing."


def held(bearer: Any, state: str, giver: str | None = None) -> Any | None:
    return next((row for row in bearer.conditions.values() if row.condition_id.endswith("." + state)
                 and giver in (None, row.source_actor_id)), None)


def end(engine: Any, bearer: Any, row: Any, *, reaction=True) -> None:
    """The blessing's Release: the bearer's Reaction, and the whole blessing ends."""
    from .concentration import end_recipient

    if reaction:
        from .reaction_spent import take
        take(engine, bearer, row.source_definition_id)
    end_recipient(engine, engine.state.actors[row.source_actor_id], row.source_definition_id, bearer, "RELEASED",
                  applied_sequence=row.applied_sequence)


def install(engine: Any) -> None:
    """One shared button for each row, offered to whoever bears its blessing (:func:`offered`); the same row under several
    options of one ability is one button."""
    from .factory_compiler import _expected_damage

    made = set()
    typed_actions = [(action, typed) for action in engine.action_catalog.values() if (typed := (action.parameters or {}).get("typed"))]
    frames = {}
    for action, typed in typed_actions:
        frames.setdefault(action.owner_id, (action, typed))
    for owner, rows in (*engine.typed_passive_rows.items(), *engine.typed_reaction_rows.items()):
        for row in rows:
            if owner in frames and any(e.get("type") == "bearer_action" for e in row.get("effects") or ()):
                action, typed = frames[owner]
                key = row["feature_id"]
                typed_actions.append((action.model_copy(update={"source_definition_id": key}),
                                      {**typed, "source": key, "effects": row["effects"], "numbers": row.get("numbers", typed["numbers"])}))
    for action, typed in typed_actions:
        for index, row in enumerate(typed.get("effects") or []):
            if not isinstance(row, dict) or row.get("type") != "bearer_action" or action.owner_id == "*":
                continue
            if (same := (action.owner_id, json.dumps(row, sort_keys=True))) in made:
                continue
            made.add(same)
            key = f"{PREFIX}{action.source_definition_id}.{index}"
            effects = [{**row, "type": "release"}] if row.get("release") else row["effects"]
            if row.get("cp"):
                effects = [{"type": "spend_resource", "applies_to": "self", "resource_id": "cp", "formula": row["cp"]}, *effects]
            own = {name: value for name, value in typed.items() if name not in ("zone_spec", "target")}
            engine.action_catalog[key] = action.model_copy(update={
                "source_definition_id": key, "display_name": row["name"], "owner_id": "*", "costs": (),
                "economy": EconomyKind.NONE if row.get("economy", "no_action") == "no_action" else EconomyKind(row["economy"].upper()),
                "target_kind": {"ally": "ALLY_OR_SELF", "enemy": "HOSTILE_ENTITY"}.get(row.get("target"), "SELF"), "range_ft": row.get("range_ft") or 0,
                "parameters": {"needs_target": row.get("needs_target"), "typed": {**own, "giver": action.owner_id, "area": None, "effects": effects,
                                         "duration": {"kind": "instant"}},
                               "blessing": {**row, "giver": action.owner_id, "key": key}, "expected_damage": _expected_damage(effects, own["numbers"]) if row.get("target") == "enemy" or row.get("computer") else 0, "player_only": not (row.get("use") or row.get("computer")), "free_primary": True,
                               "description": "Your Reaction: end the blessing for this effect." if row.get("release") and not row.get("economy") else ""}})


def _usable(engine: Any, bearer: Any, row: dict[str, Any]) -> bool:
    from .event_filters import _in_state
    from .resource_costs import of
    from .source_expressions import numbers_of
    from .typed_amounts import formula_value
    from .typed_reactions import _can_react

    if row.get("use") and not item_charges.available(engine, engine.state.actors[row["giver"]], bearer, row["use"]):
        return False
    if row.get("once_a_round") and any(event.source_definition_id == row["key"] for event in itertools.takewhile(
            lambda event: event.event_type != "ROUND_STARTED", reversed(engine.events)) if event.event_type == "INTENT_ACCEPTED"):
        return False
    state = row.get("state") and held(bearer, row["state"], row["giver"])
    if row.get("state") and not state or row.get("release") and not row.get("economy") and not _can_react(engine, bearer):
        return False
    if row.get("while_grant"):
        from .temp_hp_terms import held_grant
        grant = bearer.temporary_hp and held_grant(engine.events, bearer.entity_id)
        if not grant or grant[0] != state.source_definition_id:
            return False
    if row.get("needs") and not _in_state(engine, engine.state.actors[row["giver"]], bearer, row["needs"]):
        return False
    if row.get("cp") and not of(bearer, at_least=formula_value(row["cp"], numbers_of(engine, engine.state.actors[row["giver"]]))[0]):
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
    reaction = not row.get("economy")
    if blessing is None or reaction and not bearer.reaction_available:
        return
    end(ctx.engine, bearer, blessing, reaction=reaction)
    run_effects(ctx, row["effects"])
    if reaction:
        bearer.reaction_available = False  # ending a condition that denied Reactions does not give this one back
