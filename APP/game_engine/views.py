"""Player-safe generation context and deterministic suggestions from one state."""

from __future__ import annotations

from .models import Actor, World
from .rules import item_available


def modifiers(actor: Actor) -> dict:
    poisoned = any(c.kind == "poisoned" for c in actor.conditions.values())
    return {
        "exhaustion": actor.exhaustion,
        "d20_modifier": -2 * actor.exhaustion,
        "speed": max(0, actor.speed - 5 * actor.exhaustion),
        "disadvantage_on": ["attack", "ability_check"] if poisoned else [],
        "hit_die_modifier": actor.con_modifier,
    }


def player_context(world: World, actor_id: str) -> dict:
    """Used for both portal display and player-facing narrative generation.

    Build allowlisted fields; never copy the GM snapshot and redact afterward.
    Freeform/search are proposals for the future controller, not executable text.
    """
    actor = world.actors[actor_id]
    scene = world.scenes[actor.scene_id]
    mechanics = modifiers(actor)
    busy = bool(actor.activity and actor.activity.status == "active")
    able = not actor.dead and actor.hp > 0
    choices = []

    def choice(label: str, kind: str, payload: dict, **extra: object) -> None:
        choices.append({"label": label, "kind": kind, "actor_id": actor_id,
                        "expected_revision": world.revision, "payload": payload, **extra})

    if busy:
        choice("End this activity", "cancel_activity", {})
    if actor.recovery_activity_id and not actor.dead:
        for key, dice in actor.hit_dice.items():
            if dice.remaining and actor.hp < actor.hp_max:
                choice(f"Recover HP with a d{dice.sides}", "spend_hit_die", {"pool_id": key})
        choice("Keep remaining Hit Dice", "finish_recovery", {})
    if able and not busy:
        if scene.rest_allowed:
            choice("Short Rest · 1 hour", "start_activity", {"kind": "short_rest"})
            if scene.cultivation_allowed and actor.cultivation_paths:
                path_ids = sorted(actor.cultivation_paths)
                choice("Cultivate · 2 hours", "start_activity", {"kind": "cultivation", "path_ids": path_ids})
                if actor.light_cultivation:
                    choice("Short Rest with cultivation · 2 hours", "start_activity",
                           {"kind": "short_rest_cultivation", "path_ids": path_ids})
            if actor.last_long_rest_at is None or world.minute >= actor.last_long_rest_at + 960:
                choice("Long Rest · at least 8 hours", "start_activity", {"kind": "long_rest"})
        for item in world.items.values():
            if item.owner_id == actor_id and item.quantity and item.kind == "healing_potion" and actor.hp < actor.hp_max:
                choice("Drink a healing potion", "drink_potion", {"item_id": item.instance_id},
                       note="2d4 + 2 HP; does not remove conditions")
            if item_available(world, actor, item.instance_id):
                choice(f"Take {item.label}", "take_item", {"item_id": item.instance_id})
        choices.append({"label": "Search your surroundings", "kind": "controller_intent",
                        "actor_id": actor_id, "expected_revision": world.revision,
                        "intent": "search", "requires_adjudication": True,
                        "ability_check": {"modifier_from_conditions": mechanics["d20_modifier"],
                                          "disadvantage": "ability_check" in mechanics["disadvantage_on"]}})
    return {
        "world_id": world.world_id, "revision": world.revision, "minute": world.minute,
        "actor": {"actor_id": actor_id, "name": actor.name, "hp": actor.hp, "hp_max": actor.hp_max,
                  "dead": actor.dead, "mechanics": mechanics,
                  "conditions": [{"kind": c.kind, "levels": c.levels} for c in actor.conditions.values()],
                  "hit_dice": {k: {"sides": d.sides, "remaining": d.remaining, "maximum": d.maximum}
                               for k, d in actor.hit_dice.items()},
                  "paths": {k: {"path": p.path, "current": p.current, "maximum": p.maximum,
                                "short_recoveries": p.short_recoveries, "cultivation_used": p.cultivation_used}
                            for k, p in actor.paths.items()},
                  "activity": ({"kind": actor.activity.kind, "status": actor.activity.status,
                                "elapsed": actor.activity.elapsed, "required_minutes": actor.activity.required_minutes}
                               if actor.activity else None)},
        "scene": {"scene_id": scene.scene_id, "title": scene.title, "facts": list(scene.public_facts)},
        "party_here": [{"actor_id": a.actor_id, "name": a.name} for a in world.actors.values()
                       if a.actor_id != actor_id and a.scene_id == actor.scene_id],
        "inventory": [{"instance_id": i.instance_id, "label": i.label, "quantity": i.quantity,
                       "equipped": i.equipped, "attuned": i.attuned}
                      for i in world.items.values() if i.owner_id == actor_id and i.quantity],
        "nearby_items": [{"instance_id": i.instance_id, "label": i.label, "quantity": i.quantity}
                         for i in world.items.values() if item_available(world, actor, i.instance_id)],
        "suggestions": choices,
        "freeform": {"requires_adjudication": True, "expected_revision": world.revision,
                     "available": True, "can_act_without_interrupting": able and not busy},
    }
