"""Damage that lands later: a Guardian's Held Harm, or "delay this damage until the end of its next turn".

It waits on its bearer as a condition that says how much. Healing past full Hit Points takes from it, and at the end of the
bearer's turn it lands as it is: defenses were already applied to it when it was dealt."""

from __future__ import annotations

from typing import Any

from .typed_executor import CONDITION_PREFIX, active, effect_expiry

CONDITION = CONDITION_PREFIX + "deferred_damage"
RESERVED = CONDITION_PREFIX + "held_harm_reserved"


def _waiting(actor: Any) -> list[Any]:
    return [held for held in actor.conditions.values() if held.condition_id == CONDITION]


def held(actor: Any, source_id: str) -> int:
    """How much damage waits on this creature from one ability."""
    return sum(row.data["amount"] for row in _waiting(actor) if row.source_definition_id == source_id)


def capacity(engine: Any, actor: Any) -> tuple[str | None, int]:
    """The ability that stores this creature's damage, and how much it can store in all ("3 x CL", more while a state is on)."""
    rows = [row for row in engine.typed_passive_rows.get(actor.entity_id, ()) if row.get("block") == "held_harm"
            and (not row.get("while") or active(engine, actor, *row["while"]))]
    base = next((row for row in rows if row.get("base")), None)
    if base is None:
        return None, 0
    size = sum(row["per_cl"] * row["cl"] for row in rows if "per_cl" in row)
    for row in rows:
        size *= row.get("times", 1)
    return base["feature_id"], size - sum(row.data["amount"] for row in actor.conditions.values() if row.condition_id == RESERVED)


def reservable(engine: Any, actor: Any, effects: list[dict[str, Any]], numbers: dict[str, Any]) -> bool:
    """Whether the empty part of its store is as large as what an answer sets aside."""
    asked = [effect for effect in effects if effect.get("type") == "reserve_held_harm"]
    if not asked:
        return True
    keeper, size = capacity(engine, actor)
    return keeper is not None and size - held(actor, keeper) >= sum(_reserve(effect, numbers) for effect in asked)


def _reserve(effect: dict[str, Any], numbers: dict[str, Any]) -> int:
    return effect.get("flat", 0) + effect.get("per_pb", 0) * int(numbers["pb"])


def reserve(ctx: Any, effect: dict[str, Any]) -> None:
    """Set aside part of the user's empty store for the row's ``duration`` (else until the end of its next turn)."""
    amount = _reserve(effect, ctx.numbers)
    ctx.engine._apply_condition(ctx.actor, RESERVED, ctx.source, ctx.actor.entity_id, expires_on=effect_expiry(ctx, {"duration": effect.get("duration", "until_end_of_your_next_turn")}, ctx.actor, condition=True),
                                data={"amount": amount, "label": f"{amount} of its Held Harm set aside"}, unavoidable=True)


def store(engine: Any, target: Any, pending: int, source_id: str, source_actor_id: str) -> int:
    """What is left of a packet after the bearer's own store has taken what it can hold."""
    if pending <= 0 or target.entity_id not in getattr(engine, "typed_actor_ids", ()) or source_id == CONDITION:
        return pending
    for row in _waiting(target):
        if row.data.get("all") and row.data.get("only") in (None, source_actor_id):
            amount = row.data["amount"] + pending
            engine._update_condition_data(target, row, {**row.data, "amount": amount, "label": f"{row.data['name']}: {amount} damage waiting"}, source_id)
            return 0
    for state in target.conditions.values():
        if name := ((state.data or {}).get("rule") or {}).get("defers"):  # all of it, a sum for each dealer, and nothing takes from it
            defer(engine, target, pending, state.source_definition_id, source_actor_id, name, fixed=True)
            return 0
    keeper, size = capacity(engine, target)
    taken = min(pending, size - held(target, keeper)) if keeper else 0
    if taken > 0:
        defer(engine, target, taken, keeper, source_actor_id, "Held Harm", turns=0)
    return pending - max(0, taken)


def absorb(engine: Any, target: Any, pending: int) -> int:
    """What is left of a packet after a condition that ``absorbs`` a printed amount of damage has taken its share.
    ``shares_reserve`` ("shield") also draws on the source’s named reserve; a spent reserve with ``on_expire`` expires immediately.
    ``falls_at_zero: true`` ends the state at zero and costs the bearer its remaining HP."""
    for held in list(target.conditions.values()):
        bearer = target
        if shared := held.data.get("rule", {}).get("shares_reserve"):
            bearer = engine.state.actors[held.data.get("other_end", held.source_actor_id)]
            held = active(engine, bearer, shared)
        left = held and held.data.get("absorbs")
        if left and pending > 0:
            taken = min(left, pending)
            pending -= taken
            falls = held.data.get("rule", {}).get("falls_at_zero")
            if taken == left and (falls or held.data.get("on_expire")):
                engine._remove_condition_instance(bearer, held.instance_id, held.source_definition_id, expiring=True)
                if falls:
                    return bearer.current_hp + bearer.temporary_hp
                continue
            engine._update_condition_data(bearer, held, {**held.data, "absorbs": left - taken, "label": f"{held.data['label'].rpartition(': ')[0]}: {left - taken}"},
                                          held.source_definition_id)
    return pending


def defer(engine: Any, target: Any, amount: int, source_id: str, source_actor_id: str, name: str, *, turns: int = 1, fixed: bool = False) -> None:
    """Keep ``amount`` waiting on the target until the end of its next turn (``turns`` 0: of its current or next one).
    ``fixed``: healing does not lessen it, and each dealer's damage waits by itself (:func:`strike_out`)."""
    due = target.turns_started + turns
    waiting = next((row for row in _waiting(target) if row.source_definition_id == source_id and row.data["due"] == due
                    and (not fixed or row.data["from"] == source_actor_id)), None)
    amount += waiting.data["amount"] if waiting else 0
    data = {"amount": amount, "due": due, "from": source_actor_id, "name": name, "label": f"{name}: {amount} damage waiting", **({"fixed": True} if fixed else {})}
    if waiting:
        engine._update_condition_data(target, waiting, data, source_id)
    else:
        engine._apply_condition(target, CONDITION, source_id, target.entity_id, expires_on=None, data=data, unavoidable=True)


def defer_all(ctx: Any, row: dict[str, Any]) -> None:
    """The target takes no damage until the end of its ``turns``th turn from now. Then it takes all of it. ``mine``: no damage of the user's."""
    target = ctx.target
    ctx.engine._apply_condition(target, CONDITION, ctx.source, ctx.actor.entity_id, expires_on=None, unavoidable=True, data={
        "amount": 0, "due": target.turns_started + row["turns"], "from": ctx.actor.entity_id, "all": True, "name": ctx.action.display_name,
        **({"only": ctx.actor.entity_id} if row.get("mine") else {}),
        "label": f"{ctx.action.display_name}: no damage until it is over"})


def strike_out(engine: Any, target: Any, dealer: Any, source_id: str) -> None:
    """All the waiting damage that this dealer did is gone."""
    for row in _waiting(target):
        if row.data["from"] == dealer.entity_id:
            engine._remove_condition_instance(target, row.instance_id, source_id)


def reduce(engine: Any, target: Any, amount: int, source_id: str, *, excess=True) -> int:
    """Apply overflowing healing or a direct release against pending damage."""
    waiting = [row for row in _waiting(target) if not row.data.get("fixed")]
    if excess and amount and waiting:
        amount += sum(row["pb"] for row in engine.typed_passive_rows.get(target.entity_id, ()) if row.get("excess_pb"))
    left = amount
    for row in waiting:
        taken = min(left, row.data["amount"])
        if taken <= 0:
            continue
        left -= taken
        rest = row.data["amount"] - taken
        if rest:
            engine._update_condition_data(target, row, {**row.data, "amount": rest, "label": f"{row.data['name']}: {rest} damage waiting"}, source_id)
        else:
            engine._remove_condition_instance(target, row.instance_id, source_id)
    return amount - left


def _put_off(engine: Any, actor: Any) -> bool:
    """A held_harm row with ``waits``: nothing of the store falls due while its state is on."""
    return any(row.get("waits") and active(engine, actor, *row["while"]) for row in engine.typed_passive_rows.get(actor.entity_id, ())
               if row.get("block") == "held_harm")


def on_turn_ended(engine: Any, actor: Any) -> None:
    keeper = capacity(engine, actor)[0] if _waiting(actor) and _put_off(engine, actor) else None
    for row in _waiting(actor):
        if row.source_definition_id == keeper:
            continue
        if row.data["due"] <= actor.turns_started and actor.active:
            land(engine, actor, row)


def land(engine: Any, actor: Any, row: Any, times: int = 1) -> None:
    engine._remove_condition_instance(actor, row.instance_id, row.source_definition_id)
    engine._commit_damage(actor, times * row.data["amount"], "UNTYPED", CONDITION, row.data["from"], None, reaction_depth=0,
                          damage_label=row.data["name"], source_flags=("transferred",))
