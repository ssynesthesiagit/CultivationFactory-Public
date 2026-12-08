"""Standing damage-dice overrides: "while this lasts, <packet>'s damage dice become X".

One general rule for every printed "becomes/instead/at least" line the table can
honour on a damage roll it makes itself (DMGREPLACE1):

    {"type": "damage_dice_override", "selector": "Ignite", "mode": "replace",
     "dice": {"count": 6, "sides": 12, "modifier": 0}, "duration": "one_minute",
     "evidence": "Ignite damage becomes 6d12"}

Fields, all data (nothing here names an ability):

* selector -- which damage packet it applies to. A name is matched against the
  packet's own identity the executor already carries (its damage_label, its
  "on" words, the action's display name before any ": Option", or the source
  id). The tokens "weapon" (a weapon-damage packet), "improvised" (an
  improvised-weapon attack) and "extra" (an extra_damage packet) name the
  packet shape; "any" (the default) is every packet the record makes.
* mode -- "replace" (default) puts the new dice in place of the old;
  "at_least" keeps the stronger of the two (a printed minimum); "increase"
  changes each die's size (from_sides -> die_size), for a printed
  "change the d6s to d8s".
* dice -- the new dice expression (count/sides, optional modifier).
* die_size / from_sides -- a die-size change, optionally only for dice
  currently of from_sides.
* damage_types -- narrow to packets of these types (absent: every type).

Where the rule is stored, and how it ends: an activated record's effect runs
through the ordinary block handler, which stores one damage_dice_override
modifier on its user with effect_expiry (the one expiry resolver). An
always-on (passive or untriggered) printed record compiles to one passive row
(typed_reactions.compile_blocks), kept in the fight's saved passive rows.
Both are plain strings and integers, so a table commit + reload restores them.

fold is the one pure function: it maps a damage packet's DiceSpec to its
replaced dice and reads only saved data (no roll, no mutation, no RNG), so a
preview sees exactly the dice the roll will use.
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterable

FIELD = "damage_dice_override"
BLOCK = "damage_dice_override"


def _dice(value: Any) -> dict[str, int] | None:
    """Normalise a typed dice field (a DiceSpec-shaped dict, or the legacy "d8" string)."""
    if isinstance(value, str):
        digits = re.sub(r"\D", "", value)
        return {"count": 1, "sides": int(digits)} if digits else None
    if not isinstance(value, dict):
        return None
    sides = int(value.get("sides") or 0)
    if sides <= 0:
        return None
    out = {"count": max(1, int(value.get("count") or 1)), "sides": sides}
    if value.get("modifier"):
        out["modifier"] = int(value["modifier"])
    return out


def payload(effect: dict[str, Any]) -> dict[str, Any] | None:
    """The saved shape of one override effect, or None when it carries no usable dice."""
    new = _dice(effect.get("dice"))
    die_size = int(effect.get("die_size") or 0) or None
    if new is None and die_size is None:
        return None
    out: dict[str, Any] = {"selector": str(effect.get("selector") or effect.get("on") or "any").strip()}
    if new:
        out["dice"] = new
    if die_size:
        out["die_size"] = die_size
    if effect.get("from_sides"):
        out["from_sides"] = int(effect["from_sides"])
    if effect.get("mode"):
        out["mode"] = str(effect["mode"])
    if effect.get("min_cl"):
        out["min_cl"] = int(effect["min_cl"])
    if effect.get("damage_types"):
        out["damage_types"] = [str(kind).upper() for kind in effect["damage_types"]]
    return out


def encode(data: dict[str, Any]) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def decode(value: Any) -> dict[str, Any] | None:
    try:
        data = json.loads(str(value))
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _walk(rows: Any) -> Iterable[dict[str, Any]]:
    for row in rows or ():
        if isinstance(row, dict):
            yield row
            for branch in ("effects", "on_hit", "on_miss", "on_fail", "on_success", "options"):
                yield from _walk(row.get(branch))


def stored(ctx: Any) -> Iterable[dict[str, Any]]:
    """Every live override for this roll: standing modifiers, passive rows, then this activation's own rows.

    The activation's own rows are read from the compiled action (the executor already
    carries them in ctx.typed) so a modifier attached to an ability applies to that
    whole use, whichever point of the effect sequence it was attached at."""
    engine, actor = getattr(ctx, "engine", None), getattr(ctx, "actor", None)
    for modifier in (getattr(actor, "modifiers", None) or {}).values():
        if getattr(modifier, "target_field", None) != FIELD or getattr(modifier, "operation", "ADD") not in ("ADD", None):
            continue
        data = decode(getattr(modifier, "value", None))
        if data:
            yield data
    for row in (getattr(engine, "typed_passive_rows", None) or {}).get(getattr(actor, "entity_id", ""), ()) or ():
        if isinstance(row, dict) and row.get("block") == BLOCK:
            yield row
    for row in _walk((getattr(ctx, "typed", None) or {}).get("effects")):
        if row.get("type") == BLOCK:
            data = payload(row)
            if data:
                yield data


def _base_name(text: Any) -> str:
    return str(text or "").split(":", 1)[0].strip().lower()


def _improvised(ctx: Any, effect: dict[str, Any]) -> bool:
    source = str(getattr(ctx, "source", "") or "").lower()
    name = str(getattr(getattr(ctx, "action", None), "display_name", "") or "").lower()
    condition = "condition:typed.improvised"
    actor = getattr(ctx, "actor", None)
    return (".improvised." in source or "improvised" in name
            or any(getattr(c, "condition_id", "") == condition for c in (getattr(actor, "conditions", None) or {}).values()))


def matches(selector: str, ctx: Any, effect: dict[str, Any], kinds: list[str]) -> bool:
    """Whether one packet is the packet the selector names (see the module docstring)."""
    token = selector.strip().lower()
    if token in ("", "any", "all", "*"):
        return True
    if token == "weapon":
        return bool(effect.get("weapon_damage"))
    if token == "improvised":
        return _improvised(ctx, effect)
    if token == "extra":
        return effect.get("type") == "extra_damage"
    names = {str(effect.get("damage_label") or "").lower(), str(effect.get("on") or "").lower(),
             _base_name(getattr(getattr(ctx, "action", None), "display_name", "")), str(getattr(ctx, "source", "") or "").lower()}
    return any(name and (token == name or name.startswith(token + ":")) for name in names)


def _apply(dice: Any, data: dict[str, Any]) -> Any:
    mode = str(data.get("mode") or "replace")
    count, sides = int(dice.count), int(dice.sides)
    new = data.get("dice") or {}
    if mode == "at_least":
        if new and count * (sides + 1) < int(new["count"]) * (int(new["sides"]) + 1):
            count, sides = int(new["count"]), int(new["sides"])
    elif mode == "increase":
        size, source = int(data.get("die_size") or 0), data.get("from_sides")
        if size and sides == int(source or sides) and size > sides:
            sides = size
    else:
        if new:
            count, sides = int(new["count"]), int(new["sides"])
        if data.get("die_size"):
            sides = int(data["die_size"])
    if (count, sides) == (dice.count, dice.sides):
        return dice
    # Only the dice change: the packet keeps its own flat modifier ("+ your key ability
    # modifier"), which the printed replacement ("6d12 + key mod") still adds.
    return dice.model_copy(update={"count": count, "sides": sides})


def fold(ctx: Any, dice: Any, effect: dict[str, Any] | None, kinds: list[str] | None = None) -> Any:
    """Map one damage packet's dice through every matching saved override (pure)."""
    if dice is None or effect is None or not hasattr(dice, "sides") or int(getattr(dice, "sides", 0)) <= 0:
        return dice
    kinds = [str(kind).upper() for kind in kinds or []]
    cl = int((getattr(ctx, "numbers", None) or {}).get("cl") or 1)
    for data in stored(ctx):
        if data.get("min_cl") and cl < int(data["min_cl"]):
            continue
        narrowed = [str(kind).upper() for kind in data.get("damage_types") or []]
        if narrowed and kinds and not set(narrowed) & set(kinds):
            continue
        if matches(str(data.get("selector") or "any"), ctx, effect, kinds):
            dice = _apply(dice, data)
    return dice
