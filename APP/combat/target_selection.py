"""One target selector for printed target filters and counts.

Shared by ``extra_targets`` (combat/extra_targets.py) and the save recipient
pick in typed_executor.effect_subjects (block_save). A row names a filter with
data keys instead of a per-ability effect type:

  who                 relation to the user: "hostile", "ally", "self", "servant" or "any"
                      (default "any"). The same key zone/aura recipient rules already use.
  requires_mark       a mark the user placed that the creature must bear
                      ("*" = any mark of the user's). Same key as target data.
  requires_condition  a condition id the creature must bear. Same key as grappled/restrained target rows.
  within_ft           distance in feet from the aimed target, else from the first of the targets.
                      Existing key on object and placement rows.
  within_ft_of_first  distance in feet from the already-aimed first target.
                      Existing key on extra_targets rows.
  count               maximum picked: an int, an amount formula ("pb", "double_pb",
                      "pool_spent+1", ... read by typed_amounts.formula_value), "any", or
                      {"paid": {"resource": <pool id>, "per_extra": 1,
                                "maximum": 4, "base": 1}}
                      (base targets free, then the printed cost per extra).

Creature-kind limits are not repeated here: a row types them with the existing
``only_kind``/``unless_kind`` keys (combat/creature_types.py), which the
executor already applies to each subject and to the target menu.

Absent every selector key the same list, in the same order, comes back. The
selector never reorders candidates; a caller that wants nearest-first sorts
before it. It is a rules-data seam, not a per-ability add-on: any ability can
name these keys. It never spends: a caller pays with spend_extras, after the choice.
"""
from __future__ import annotations

from typing import Any, Iterable

from .relation_models import is_foe, is_friend

SELECTOR_KEYS = frozenset({
    "who", "needs_target", "requires_mark", "requires_condition", "within_ft", "within_ft_of_first", "count",
})


def has_spec(spec: dict[str, Any]) -> bool:
    """Whether a data mapping names at least one selector key."""
    return any(key in spec for key in SELECTOR_KEYS)


def _matches_relation(engine: Any, actor: Any, other: Any, who: str) -> bool:
    if who == "any":
        return True
    if who == "self":
        return other is actor or other.entity_id == actor.entity_id
    if who == "ally":
        return is_friend(engine, actor, other)
    if who == "servant":  # a creature the user summoned
        return (other.summon or {}).get("owner") == actor.entity_id
    if who == "hostile":
        return is_foe(engine, actor, other)
    raise ValueError(f"unknown who: {who!r}")


def _bears_mark(actor: Any, other: Any, mark: str) -> bool:
    from .typed_executor import bears_mark
    return bears_mark(other, actor.entity_id, mark)


def _named(value: str, name: str) -> bool:
    """Exact name, or a dotted id ending in it (``condition:typed.grappled`` names ``grappled``). Never a substring."""
    return value == name or value.endswith("." + name)


def _bears_condition(other: Any, wanted: str) -> bool:
    name = wanted.lower()
    return any(_named(condition.condition_id.lower(), name) for condition in other.conditions.values())


def _distance(ctx: Any, anchor: Any, other: Any) -> float:
    return float(ctx.engine._distance_actor_to_actor(anchor, other))


def _anchor(ctx: Any) -> Any:
    return ctx.target or next(iter(ctx.targets), None)


def _paid(spec: dict[str, Any]) -> dict[str, Any] | None:
    if "count" not in spec or not isinstance(spec["count"], dict):
        return None
    return spec["count"]["paid"] if "paid" in spec["count"] else None


def _paid_amount(ctx: Any, paid: dict[str, Any]) -> tuple[str, int, int, int]:
    """(resource, per_extra, maximum, base) of a paid count. Every key is printed; none is defaulted. The maximum may be a formula ("pb-1")."""
    from .typed_amounts import formula_value

    return paid["resource"], int(paid["per_extra"]), formula_value(paid["maximum"], ctx.numbers)[0], int(paid["base"])


def target_count(ctx: Any, spec: dict[str, Any]) -> int | None:
    """The maximum number of targets ``spec`` allows, or None for no limit.

    A ``held_in_`` count reads the live amount stored by the actor.
    A paid count allows its printed ``base`` free targets plus as many extras
    as the user can afford. It never spends: :func:`spend_extras` pays for the
    targets actually taken, after the choice.
    """
    if "count" not in spec:
        return None
    value = spec["count"]
    if isinstance(value, dict):
        resource, per_extra, maximum, base = _paid_amount(ctx, value["paid"])
        held = int(ctx.actor.resources.get(resource, 0))
        affordable = (held // per_extra) if per_extra else maximum
        return base + min(maximum, affordable)
    if value == "any":
        return None
    if isinstance(value, int):
        return int(value)
    if value.startswith("held_in_"):
        return ctx.formula(value)
    # Any other string is an amount formula read by the one amount evaluator damage uses
    # (typed_amounts.formula_value over the row's numbers, plus "speed"), so counts can read
    # pool_spent and PB exactly as a damage amount does; "pb"/"double_pb" resolve there too.
    from .typed_amounts import formula_value

    numbers = {**(ctx.numbers or {}), "speed": ctx.engine._effective_speed(ctx.actor)}
    return int(formula_value(str(value), numbers)[0] or 0)


def spend_extras(ctx: Any, spec: dict[str, Any], taken: int) -> int:
    """Spend the printed cost of a paid count for the extras actually taken.

    ``taken`` is how many targets the user really got (or picked); the free
    ``base`` ones cost nothing. Returns the amount spent. A spec without a
    paid count spends nothing.
    """
    paid = _paid(spec)
    if paid is None:
        return 0
    resource, per_extra, maximum, base = _paid_amount(ctx, paid)
    extras = min(maximum, max(0, int(taken) - base))
    if not per_extra or extras <= 0:
        return 0
    amount = per_extra * extras
    ctx.engine._spend_resource(ctx.actor, resource, amount, ctx.source)
    return amount


def select_targets(ctx: Any, spec: dict[str, Any], candidates: Iterable[Any]) -> list[Any]:
    """Filter and count ``candidates`` from the selector keys in ``spec``.

    Pure: it reads the candidates and the actors, and spends nothing. A spec with
    no selector keys returns ``candidates`` unchanged, so an un-retyped row
    behaves exactly as before.
    """
    ordered = list(candidates)
    if not has_spec(spec):
        return ordered
    from .event_filters import _in_state

    actor = ctx.actor
    first = _anchor(ctx)
    who = spec.get("who", "any")
    mark = spec.get("requires_mark")
    condition = spec.get("requires_condition")
    within = spec.get("within_ft")
    near_first = spec.get("within_ft_of_first")
    picked: list[Any] = []
    for other in ordered:
        if not _matches_relation(ctx.engine, actor, other, who):
            continue
        if spec.get("needs_target") and not _in_state(ctx.engine, actor, other, spec["needs_target"]):
            continue
        if mark is not None and not _bears_mark(actor, other, mark):
            continue
        if condition is not None and not _bears_condition(other, condition):
            continue
        if within is not None and (first is None or _distance(ctx, first, other) > float(within)):
            continue
        if near_first is not None and (first is None or other is first or _distance(ctx, first, other) > float(near_first)):
            continue
        picked.append(other)
    limit = target_count(ctx, spec)
    return picked if limit is None else picked[:limit]
