"""Taking objects from another creature: what can be reached, choosing before the check, and where the object ends up.

``pick_object``  asks which of the target's objects the user goes for, before the check. ``count`` objects; ``worn``: worn gear is
                 in reach too; ``deft``: a strapped-on or two-handed object is no harder. A check spec with ``"picked": true``
                 (ability_checks.contest_against) has Disadvantage while a picked object is hard to take.
``take_object``  the result: each picked object (or, with nothing picked, one asked for now) goes where the user said: into a free
                 hand, or to the ground (``landing_range_ft``, default next to the user). ``weapon_only``: only a weapon in hand.
                 ``named``: only an object with this word in its name. ``by_owner``: only what it holds, and it falls at the creature's own feet.
``plant_object`` one of the user's own loose objects ends up on the target.

A creature whose weapon is only an attack on its sheet (no carried object) loses it as in a Disarm.
"""
from __future__ import annotations

from typing import Any


def reachable(engine: Any, target: Any, spec: dict[str, Any]) -> list[dict[str, Any]]:
    """The target's objects in reach, the weapon it hits hardest with first."""
    from .carry import held_possessions, possessions
    from .typed_executor import _best_weapon_action

    best = _best_weapon_action(engine, target)
    if spec.get("by_owner"):
        rows = held_possessions(engine, target)
    else:
        rows = [item for item in possessions(engine, target) if spec.get("worn") or not item.get("worn")]
    if best and not any(item.get("weapon_action") == best for item in rows):
        rows.append({"name": "Its weapon", "weapon_action": best, "object": "sheet:" + best})
    if spec.get("named"):
        rows = [item for item in rows if spec["named"] in str(item["name"]).lower()]
    if spec.get("small"):  # "one small object": no weapon, armor or shield
        rows = [item for item in rows if not item.get("weapon_action") and not item.get("worn")]
    if spec.get("weapon_only"):
        rows = [item for item in rows if item.get("weapon_action") == best] if best else []
    return sorted(rows, key=lambda item: (item.get("weapon_action") != best, not item.get("weapon_action"), str(item.get("name"))))


def _options(ctx: Any, target: Any, spec: dict[str, Any], name: str) -> list[dict[str, Any]]:
    options, seen = [], {}
    for item in reachable(ctx.engine, target, spec):
        seen[item["name"]] = number = seen.get(item["name"], 0) + 1
        label = item["name"] + (f" ({number})" if number > 1 else "")
        base = {"rider": item["object"], "_item": item}
        if item["object"].startswith("sheet:") or spec.get("by_owner"):
            options.append({**base, "label": f"{label}: knock it away", "effects": [_loss(item)]})
            continue
        move = {"type": "transfer_object", "item": item["key"], "object": item["object"], "ability": name}
        options.append({**base, "label": f"{label}: take it", "effects": [{**move, "as": "take"}]})
        options.append({**base, "label": f"{label}: let it fall",
                        "effects": [{**move, "as": "fall", "landing_range_ft": spec.get("landing_range_ft") or 5}]})
    return options


def _loss(item: dict[str, Any]) -> dict[str, Any]:
    if item.get("weapon_action"):
        return {"type": "condition", "condition": "disarmed", "applies_to": "target"}
    return {"type": "drop_object", "object": item["object"]}


def drop_object(ctx: Any, spec: dict[str, Any]) -> None:
    from .carry import drop_held_object, possessions

    for item in possessions(ctx.engine, ctx.target):
        if item["object"] == spec["object"]:
            drop_held_object(ctx.engine, ctx.target, item, source=ctx.source, by=ctx.actor)


def _choose(ctx: Any, spec: dict[str, Any], result: str) -> list[dict[str, Any]]:
    from .effect_choose_from import picked_options

    name = str(spec.get("name") or ctx.action.display_name)
    options = _options(ctx, ctx.target, spec, name)
    return picked_options(ctx, {"options": options, "count": spec.get("count") or 1, "name": name, "result": result}) if options else []


def pick_object(ctx: Any, spec: dict[str, Any]) -> None:
    from .carry import difficult_to_remove

    if ctx.target is None:
        return
    rows = _choose(ctx, spec, "carries these")
    ctx.damage_cache["_picked_objects"] = rows
    ctx.damage_cache["_picked_hard"] = not spec.get("deft") and any(difficult_to_remove(ctx.engine, row["_item"]) for row in rows)


def picked_is_hard(ctx: Any) -> bool:
    return bool(ctx.damage_cache.get("_picked_hard"))


def take_object(ctx: Any, spec: dict[str, Any]) -> None:
    from .typed_executor import run_effects

    rows = ctx.damage_cache.pop("_picked_objects", None)
    for row in _choose(ctx, spec, "can lose one of these") if rows is None else rows:
        run_effects(ctx, [dict(effect) for effect in row["effects"]])


def plant_object(ctx: Any, spec: dict[str, Any]) -> None:
    from .carry import possessions
    from .effect_choose_from import picked_options
    from .typed_executor import run_effects

    own = [item for item in possessions(ctx.engine, ctx.actor) if not item.get("worn") and not item.get("weapon_action")]
    options = [{"label": f"Plant {item['name']}", "rider": item["object"], "effects": [
        {"type": "transfer_object", "from": "thief", "as": "plant", "item": item["key"], "object": item["object"]}]} for item in own]
    if options:
        for row in picked_options(ctx, {"options": options, "allow_decline": True, "name": spec.get("name") or ctx.action.display_name,
                                        "result": "gets an object of yours instead"}):
            run_effects(ctx, row["effects"])
