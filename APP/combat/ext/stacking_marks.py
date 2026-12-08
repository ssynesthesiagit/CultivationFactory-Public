"""Shared counted marks: count and lifetime live together.

A typed ``mark`` row that stacks says so in its own data: ``"stacking"`` is absent for an
ordinary mark (placement refreshes it and spending removes it whole), ``true`` for an
uncapped counted mark, or a cap (an integer or ``"PB"``) for a counted mark that keeps at
most that many. The Bible print is the source: a mark that says "Maintain up to PB" or
"gains one Token" stacks, an ordinary tag does not.

Typed placement and consumption use default-inert mark_apply/mark_consume hooks.
Real removal removes the count; refresh may add stacks and replace the deadline,
while partial spending preserves the old deadline and save/concentration data.
Legacy saves without count data read the old owner flag only while a mark exists.
"""
from __future__ import annotations
import re
from typing import Any
from .rider_support import remove_instance


def _stacking(effect: dict[str, Any]) -> Any:
    """The row's own stacking declaration: absent/False for an ordinary mark, else a cap."""
    value = effect.get("stacking")
    return None if value in (None, False, "", "none", "None", 0) else value


def _cap(ctx: Any, stacking: Any) -> int | None:
    """Resolve a stacking cap. ``true`` is uncapped; ``"PB"`` is the actor's proficiency bonus."""
    if stacking is True:
        return None
    if isinstance(stacking, str) and stacking.strip().lower() == "pb":
        return int((getattr(ctx, "numbers", None) or {}).get("pb") or getattr(ctx.actor, "proficiency_bonus", 0) or 0) or None
    try:
        return int(stacking) or None
    except (TypeError, ValueError):
        return None


def _key(name: str, subject: Any) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return f"_round_marks:{slug}:{subject.entity_id}"


def _mark_id(name: str, owner_id: str) -> str:
    from ..typed_executor import mark_condition_id
    return mark_condition_id(name, owner_id)


def _mark(owner: Any, subject: Any, name: str) -> Any | None:
    return next((c for c in subject.conditions.values() if c.condition_id == _mark_id(name, owner.entity_id)), None) if subject else None


def count(engine: Any, owner: Any, subject: Any, name: str) -> int:
    mark = _mark(owner, subject, name)
    if mark is None:
        return 0
    return max(1, int((mark.data or {}).get("count") or owner.turn_flags.get(_key(name, subject)) or 1))


def _set(engine: Any, owner: Any, subject: Any, name: str, number: int, source: str,
         *, expires: str | None = None, data: dict[str, Any] | None = None) -> None:
    old = _mark(owner, subject, name)
    lifetime = expires if expires is not None else old.expires_on if old else "UNTIL_REMOVED"
    kept = dict(data if data is not None else (old.data or {}) if old else {})
    if old is not None:
        remove_instance(engine, subject, old.instance_id, source)
    owner.turn_flags.pop(_key(name, subject), None)
    if number > 0:
        origin = source if expires is not None or old is None else old.source_definition_id
        engine._apply_condition(subject, _mark_id(name, owner.entity_id), origin, owner.entity_id, expires_on=lifetime,
                                data={**kept, "label": f"{number} {name}{'s' if number > 1 else ''} ({owner.display_name})", "count": number})


def add(engine: Any, owner: Any, subject: Any, name: str, number: int, source: str) -> None:
    if subject is not None and subject.active and number > 0:
        _set(engine, owner, subject, name, count(engine, owner, subject, name) + number, source)


def spend(engine: Any, owner: Any, subject: Any, name: str, source: str, number: int = 1) -> bool:
    held = count(engine, owner, subject, name)
    if held < number or number <= 0:
        return False
    _set(engine, owner, subject, name, held - number, source)
    return True


def _declared(stacking: Any) -> tuple[Any, str | None]:
    """A declared cap and the shared pool it counts toward. ``{"cap": ..., "shared": name}`` puts every mark of this
    owner that declares the same name in one pool (42_karma.md:21, "Maintain up to PB combined Imprints"); a plain
    cap (true, an integer, "PB") counts only its own mark."""
    if isinstance(stacking, dict):
        return stacking.get("cap"), str(stacking.get("shared") or "") or None
    return stacking, None


def _pool(owner: Any, subject: Any, shared: str, *, exclude: str) -> int:
    """How many of the owner's marks in the pool the subject holds, not counting the mark ``exclude``."""
    held = [c for c in subject.conditions.values() if c.condition_id != exclude]
    return sum(max(1, int((c.data or {}).get("count") or 1)) for c in held
               if (c.data or {}).get("shared") == shared and (c.data or {}).get("owner") == owner.entity_id)


def placed(ctx: Any, effect: dict[str, Any], subject: Any, expires: str, data: dict[str, Any] | None) -> bool | None:
    stacking = _stacking(effect)
    if stacking is None:
        return None
    name = str(effect.get("mark") or "")
    cap_value, shared = _declared(stacking)
    cap = _cap(ctx, cap_value)
    number = count(ctx.engine, ctx.actor, subject, name) + 1
    if cap:
        number = min(number, cap)
    if shared is None:
        _set(ctx.engine, ctx.actor, subject, name, number, ctx.source, expires=expires, data=data)
        return True
    if cap:
        number = min(number, cap - _pool(ctx.actor, subject, shared, exclude=_mark_id(name, ctx.actor.entity_id)))
    # A full pool leaves the held mark as it is; True still answers the caller, so the mark is not placed as an ordinary one.
    if number > count(ctx.engine, ctx.actor, subject, name):
        _set(ctx.engine, ctx.actor, subject, name, number, ctx.source, expires=expires,
             data={**(data or {}), "shared": shared, "owner": ctx.actor.entity_id})
    return True


def _counted(owner: Any, subject: Any, name: str) -> bool:
    """Whether the mark on the subject is a counted one (placed with a stacking declaration)."""
    mark = _mark(owner, subject, name)
    return mark is not None and ("count" in (mark.data or {}) or _key(name, subject) in owner.turn_flags)


def spent(ctx: Any, effect: dict[str, Any], subject: Any) -> bool | None:
    name = str(effect.get("mark") or "")
    if not _counted(ctx.actor, subject, name):
        return None
    return spend(ctx.engine, ctx.actor, subject, name, ctx.source, max(1, int(effect.get("count") or 1)))


def _walk(rows: Any):
    for row in rows or []:
        if isinstance(row, dict):
            yield row
            for key in ("on_hit", "on_miss", "on_fail", "on_success", "effects"):
                yield from _walk(row.get(key))


def needs_enough(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    rows = [r for r in _walk(((getattr(action, "parameters", None) or {}).get("typed") or {}).get("effects"))
            if r.get("type") == "spend_mark" and int(r.get("count") or 1) > 1]
    target = engine.state.actors.get(next(iter(getattr(candidate, "target_ids", None) or ()), "")) if rows else None
    if not rows or target is None:
        return None
    return None if all(count(engine, actor, target, str(r["mark"])) >= int(r["count"]) for r in rows) else False
