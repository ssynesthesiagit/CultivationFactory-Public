"""One target selector for printed target filters and counts (TARGETSEL1, 2026-12-08).

Shared by ``extra_targets`` (combat/ext/extra_targets.py) and the save recipient
pick in typed_executor._default_subject (block_save). A row names a filter with
data keys instead of a per-ability effect type:

  who                 relation to the user: "hostile"/"enemy", "ally",
                      "allies_and_self", "self" or "any" (default "any").
                      The same key zone/aura recipient rules already use.
  requires_mark       a mark the user placed that the creature must bear
                      ("*" = any mark of the user's). Same key as target data.
  requires_condition  a condition id or printed name the creature must bear.
                      Same key as grappled/restrained target rows.
  within_ft           distance in feet from the aimed target (else the user).
                      Existing key on object and placement rows.
  within_ft_of_first  distance in feet from the already-aimed first target.
                      Existing key on extra_targets rows.
  count               maximum picked: an int, "pb", "double_pb" (alias "twice_pb"), "any", or
                      {"paid": {"resource": "cp", "per_extra": 1,
                                "maximum": 4, "base": 1}}
                      (one target free, then the printed cost per extra).
  multi               a choose-N clause's pick count when ``count`` is absent.

Creature-kind limits are not repeated here: a row types them with the existing
``only_kind``/``unless_kind`` keys (combat/creature_types.py), which the
executor already applies to each subject and to the target menu.

Absent every selector key the same list, in the same order, comes back. The
selector never reorders candidates; a caller that wants nearest-first sorts
before it. It is a rules-data seam, not a per-ability add-on: any ability can
name these keys.
"""
from __future__ import annotations

from typing import Any, Iterable

SELECTOR_KEYS = frozenset({
    "who", "requires_mark", "requires_condition", "within_ft", "within_ft_of_first",
    "count", "multi",
})


def has_spec(spec: Any) -> bool:
    """Whether a data mapping names at least one selector key."""
    return isinstance(spec, dict) and any(key in spec for key in SELECTOR_KEYS)


def _relation(who: Any) -> str:
    text = str(who or "any").strip().lower()
    return {"enemy": "hostile", "enemies": "hostile", "allies": "ally",
            "allies_in_area": "ally", "self_only": "self"}.get(text, text)


def _matches_relation(actor: Any, other: Any, who: Any) -> bool:
    relation = _relation(who)
    if relation == "self":
        return other is actor or getattr(other, "entity_id", None) == getattr(actor, "entity_id", None)
    if relation == "ally":
        return getattr(other, "team_id", None) == getattr(actor, "team_id", None)
    if relation == "hostile":
        return getattr(other, "team_id", None) != getattr(actor, "team_id", None)
    return True


def _bears_mark(actor: Any, other: Any, mark: Any) -> bool:
    if not mark:
        return True
    from .typed_executor import bears_mark
    return bears_mark(other, actor.entity_id, str(mark))


def _named(value: str, name: str) -> bool:
    """Exact name, or a dotted id ending in it (``condition:typed.grappled`` names ``grappled``). Never a substring."""
    return value == name or value.endswith("." + name)


def _bears_condition(other: Any, wanted: Any) -> bool:
    if not wanted:
        return True
    name = str(wanted).strip().lower()
    for condition in getattr(other, "conditions", {}).values():
        condition_id = str(getattr(condition, "condition_id", "")).lower()
        if _named(condition_id, name):
            return True
        label = str(getattr(condition, "display_name", "") or getattr(condition, "name", "")).lower()
        if label and _named(label, name):
            return True
    return False


def _distance(ctx: Any, anchor: Any, other: Any) -> float | None:
    """Feet from ``anchor`` to ``other``, or None when there is no anchor or no way to measure (the caller refuses)."""
    if anchor is None:
        return None
    engine = getattr(ctx, "engine", None)
    measure = getattr(engine, "_distance_actor_to_actor", None)
    if measure is None:
        return None
    return float(measure(anchor, other))


def _anchor(ctx: Any) -> Any:
    return getattr(ctx, "target", None) or next(iter(getattr(ctx, "targets", ()) or ()), None)


def _paid(spec: Any) -> dict[str, Any] | None:
    if not isinstance(spec, dict):
        return None
    value = spec.get("count", spec.get("multi"))
    if isinstance(value, dict) and "paid" in value:
        return value.get("paid") or {}
    return None


def _paid_amount(paid: dict[str, Any]) -> tuple[str, int, int, int]:
    """(resource, per_extra, maximum, base) of a paid count."""
    return (str(paid.get("resource") or "cp"), max(0, int(paid.get("per_extra") or 1)),
            int(paid.get("maximum") or 1), max(0, int(paid.get("base", 1))))


def target_count(ctx: Any, spec: Any) -> int | None:
    """The maximum number of targets ``spec`` allows, or None for no limit.

    A paid count allows one free target (``base``, default 1) plus as many
    extras as the user can afford. It never spends: :func:`spend_extras` pays
    for the targets actually taken, after the choice.
    """
    if not isinstance(spec, dict):
        return None
    value = spec.get("count", spec.get("multi"))
    if value is None:
        return None
    numbers = getattr(ctx, "numbers", {}) or {}
    if isinstance(value, dict) and "paid" in value:
        resource, per_extra, maximum, base = _paid_amount(value.get("paid") or {})
        actor = getattr(ctx, "actor", None)
        held = int((getattr(actor, "resources", {}) or {}).get(resource, 0))
        affordable = (held // per_extra) if per_extra else maximum
        return base + min(maximum, affordable)
    if value == "any" or value == "all":
        return None
    pb = int(numbers.get("pb") or 2)
    if value == "pb":
        return pb
    if value in ("twice_pb", "double_pb"):
        return 2 * pb
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return None


def spend_extras(ctx: Any, spec: Any, taken: int) -> int:
    """Spend the printed cost of a paid count for the extras actually taken.

    ``taken`` is how many targets the user really got (or picked); the free
    ``base`` ones cost nothing. Returns the amount spent. A spec without a
    paid count spends nothing.
    """
    paid = _paid(spec)
    if not paid:
        return 0
    resource, per_extra, maximum, base = _paid_amount(paid)
    extras = min(maximum, max(0, int(taken) - base))
    if not per_extra or extras <= 0:
        return 0
    engine = getattr(ctx, "engine", None)
    spend = getattr(engine, "_spend_resource", None)
    if spend is None:
        return 0
    amount = per_extra * extras
    spend(ctx.actor, resource, amount, getattr(ctx, "source", ""))
    return amount


def select_targets(ctx: Any, spec: Any, candidates: Iterable[Any], *, spend: bool = False) -> list[Any]:
    """Filter and count ``candidates`` from the selector keys in ``spec``.

    Pure with respect to the candidate order and every field it only reads;
    with ``spend=True` a paid count pays for the extras actually returned
    (:func:`spend_extras`). A spec with no selector keys returns
    ``candidates`` unchanged, so an un-retyped row behaves exactly as before.
    """
    ordered = list(candidates)
    if not has_spec(spec):
        return ordered
    actor = getattr(ctx, "actor", None)
    first = _anchor(ctx)
    within = spec.get("within_ft")
    near_first = spec.get("within_ft_of_first")
    picked: list[Any] = []
    for other in ordered:
        if not _matches_relation(actor, other, spec.get("who")):
            continue
        if not _bears_mark(actor, other, spec.get("requires_mark")):
            continue
        if not _bears_condition(other, spec.get("requires_condition")):
            continue
        if within is not None:
            gap = _distance(ctx, first, other)
            if gap is None or gap > float(within):
                continue
        if near_first is not None:
            gap = None if first is None or other is first else _distance(ctx, first, other)
            if gap is None or gap > float(near_first):
                continue
        picked.append(other)
    limit = target_count(ctx, spec)
    chosen = picked if limit is None else picked[:limit]
    if spend:
        spend_extras(ctx, spec, len(chosen))
    return chosen
